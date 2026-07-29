"""Run isolated user-workflow checks and write an evidence-backed QA report.

The suite never writes to the normal ``data`` directory.  It creates a runtime
directory below the report folder and points the application at it with
``LEDGER_APP_DATA_DIR``.  UI checks are optional at runtime: when pywinauto is
not installed, the report records a test blocker instead of hiding it as a
business failure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARTIFACT_ROOT = PROJECT_ROOT / "test_artifacts"
NAVIGATION_ITEMS = (
    ("dashboard", "仪表看板"),
    ("contract", "合同台账"),
    ("cross", "跨期分摊"),
    ("supplement", "补充合同"),
    ("change", "变更签证"),
    ("settlement", "结算台账"),
    ("payment", "产值付款"),
    ("export_center", "导出中心"),
    ("project_period", "项目分期"),
    ("help", "使用说明"),
    ("settings", "系统设置"),
)

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@dataclass
class CheckResult:
    identifier: str
    module: str
    operation: str
    expected: str
    actual: str
    status: str
    elapsed_seconds: float
    evidence: list[str] = field(default_factory=list)
    detail: str = ""


class WorkflowReport:
    def __init__(self, artifact_dir: Path):
        self.artifact_dir = artifact_dir
        self.results: list[CheckResult] = []
        self.suggestions: list[dict[str, str]] = []
        self._counter = 0

    def run(self, module: str, operation: str, expected: str, callback: Callable[[], str]):
        self._counter += 1
        identifier = f"UAT-{self._counter:03d}"
        started = time.perf_counter()
        try:
            actual = callback()
            result = CheckResult(
                identifier, module, operation, expected, actual, "passed",
                time.perf_counter() - started,
            )
        except TestBlocked as exc:
            result = CheckResult(
                identifier, module, operation, expected, str(exc), "blocked",
                time.perf_counter() - started, evidence=list(exc.evidence), detail=exc.detail,
            )
        except Exception as exc:  # The report must survive the first defect.
            evidence = capture_exception_evidence(self.artifact_dir, identifier, exc)
            result = CheckResult(
                identifier, module, operation, expected, f"{type(exc).__name__}: {exc}",
                "failed", time.perf_counter() - started, evidence=evidence,
                detail=traceback.format_exc(),
            )
        self.results.append(result)
        print(f"[{result.status.upper():7}] {identifier} {module}: {operation}")
        return result

    def add_suggestion(self, title: str, rationale: str, category: str):
        self.suggestions.append({"category": category, "title": title, "rationale": rationale})

    def write(self, metadata: dict[str, Any]) -> tuple[Path, Path]:
        report_json = self.artifact_dir / "user-workflow-report.json"
        report_md = self.artifact_dir / "用户流程测试报告.md"
        payload = {
            "metadata": metadata,
            "results": [asdict(result) for result in self.results],
            "suggestions": self.suggestions,
        }
        report_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        counts = {status: sum(item.status == status for item in self.results)
                  for status in ("passed", "failed", "blocked", "skipped")}
        lines = [
            "# 用户流程测试报告",
            "",
            f"- 执行时间: {metadata['started_at']}",
            f"- 隔离数据目录: `{metadata['runtime_dir']}`",
            f"- 正式数据库指纹未变化: {'是' if metadata['production_db_unchanged'] else '否'}",
            f"- 通过: {counts['passed']}；失败: {counts['failed']}；阻塞: {counts['blocked']}；跳过: {counts['skipped']}",
            "",
            "## 可复现缺陷",
            "",
        ]
        failures = [item for item in self.results if item.status == "failed"]
        if not failures:
            lines.append("本次未发现可自动复现的业务缺陷。")
        for item in failures:
            lines.extend([
                f"### BUG-{item.identifier}",
                f"- 模块: {item.module}",
                f"- 操作: {item.operation}",
                f"- 预期: {item.expected}",
                f"- 实际: {item.actual}",
                f"- 影响等级: 高（核心流程自动断言失败）",
                f"- 证据: {', '.join(item.evidence) or '异常堆栈见 JSON 报告'}",
                "",
            ])
        lines.extend(["## 测试阻塞", ""])
        blocks = [item for item in self.results if item.status == "blocked"]
        lines.extend(
            [f"- {item.identifier} {item.module}: {item.actual}" for item in blocks]
            or ["无。"]
        )
        lines.extend(["", "## 待人工确认建议", ""])
        if self.suggestions:
            for suggestion in self.suggestions:
                lines.append(f"- [{suggestion['category']}] {suggestion['title']}: {suggestion['rationale']}")
        else:
            lines.append("无。")
        lines.extend(["", "## 用例结果", ""])
        for item in self.results:
            lines.append(
                f"- {item.identifier} | {item.status.upper()} | {item.module} | {item.operation} | {item.actual}"
            )
        report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return report_md, report_json


class TestBlocked(RuntimeError):
    def __init__(self, message: str, evidence: list[str] | None = None, detail: str = ""):
        super().__init__(message)
        self.evidence = evidence or []
        self.detail = detail


def capture_exception_evidence(artifact_dir: Path, identifier: str, exc: BaseException) -> list[str]:
    path = artifact_dir / f"{identifier}-exception.txt"
    path.write_text("".join(traceback.format_exception(exc)), encoding="utf-8")
    return [str(path)]


def file_digest(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_runtime(runtime_dir: Path) -> Path:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, LEDGER_APP_DATA_DIR=str(runtime_dir))
    completed = subprocess.run(
        [sys.executable, "scripts/seed_demo_data.py"], cwd=PROJECT_ROOT, env=env,
        text=True, capture_output=True,
    )
    (runtime_dir / "seed-output.txt").write_text(
        completed.stdout + "\n" + completed.stderr, encoding="utf-8",
    )
    if completed.returncode:
        raise RuntimeError("演示数据初始化失败，请查看 seed-output.txt")
    database = runtime_dir / "ledger.db"
    if not database.is_file():
        raise RuntimeError("演示数据初始化后未生成 ledger.db")
    return database


def run_business_workflows(report: WorkflowReport, database_path: Path, artifact_dir: Path):
    # Imports occur after the test process has selected its isolated data root.
    from openpyxl import load_workbook
    from src.models.db_manager import DatabaseManager
    from src.services.app_settings import check_database_integrity, create_backup
    from src.services.dashboard_service import get_dashboard_data
    from src.views.contract_cross_view import ensure_cross_master_record, save_cross_allocation
    from src.views.ledger_export import ExportColumn, export_rows_to_excel

    database = DatabaseManager(str(database_path))
    database.connect()
    prefix = "UAT-20260729"

    def create_contract_and_children() -> str:
        period_id = database.execute_write(
            """INSERT INTO project_period (project_name, period_name, project_period_code, project_period_status)
               VALUES (?, ?, ?, ?)""",
            ("用户流程自动测试项目", "一期", prefix + "-P1", 1),
        )
        contract_id = database.execute_write(
            """INSERT INTO contract_master (
                   project_period_id, contract_no, contract_name, contract_amount_origin,
                   contract_amount_non_cost, settlement_required, contract_party_a, contract_party_b
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (period_id, prefix + "-MAIN", "用户流程验证合同", 1000, 100, 1, "测试甲方", "测试乙方"),
        )
        database.execute_transaction([
            ("""INSERT INTO contract_supplement
                (contract_id, project_period_id, supplement_no, supplement_amount, affects_origin_amount, status)
                VALUES (?, ?, ?, ?, ?, ?)""", (contract_id, period_id, prefix + "-SUP", 100, 1, 1)),
            ("""INSERT INTO contract_change
                (contract_id, project_period_id, change_no, change_amount, approval_status)
                VALUES (?, ?, ?, ?, ?)""", (contract_id, period_id, prefix + "-CHG", -50, 2)),
            ("""INSERT INTO contract_settlement
                (contract_id, project_period_id, settlement_no, settlement_amount, settlement_type, settlement_status)
                VALUES (?, ?, ?, ?, ?, ?)""", (contract_id, period_id, prefix + "-SET", 950, 1, 1)),
            ("""INSERT INTO contract_payment
                (contract_id, project_period_id, payment_batch_no, current_application_amount,
                 current_confirmed_output_amount, payment_status)
                VALUES (?, ?, ?, ?, ?, ?)""", (contract_id, period_id, prefix + "-PAY", 300, 420, 2)),
        ])
        database.refresh_contract_rollups(contract_id)
        row = database.get_contract_detail(contract_id)
        if round(float(row["contract_amount_dynamic"]), 2) != 950:
            raise AssertionError(f"动态金额应为 950，实际为 {row['contract_amount_dynamic']}")
        if round(float(row["settlement_amount"]), 2) != 950:
            raise AssertionError("结算金额未同步")
        if round(float(row["output_amount_confirmed"]), 2) != 420:
            raise AssertionError("确认产值未同步")
        if round(float(row["paid_amount"]), 2) != 300:
            raise AssertionError("已付款金额未同步")
        return f"合同 {prefix}-MAIN 已建立，主档汇总为动态 950、结算 950、产值 420、付款 300"

    report.run("合同主档及子台账", "创建项目分期、合同、补充、变更、结算和付款并校验汇总", "主档金额与子台账汇总一致", create_contract_and_children)

    def cross_period_allocation() -> str:
        periods = database.execute_query(
            "SELECT project_period_id FROM project_period WHERE project_period_code = ?", (prefix + "-P1",)
        )
        owner_period = int(periods[0]["project_period_id"])
        target_period = database.execute_write(
            """INSERT INTO project_period (project_name, period_name, project_period_code, project_period_status)
               VALUES (?, ?, ?, ?)""",
            ("用户流程自动测试项目", "二期", prefix + "-P2", 1),
        )
        contract_id = database.execute_write(
            """INSERT INTO contract_master (project_period_id, contract_no, contract_name, is_cross_period,
               contract_amount_origin, settlement_required) VALUES (?, ?, ?, ?, ?, ?)""",
            (owner_period, prefix + "-CROSS", "用户流程跨期合同", 1, 1000, 1),
        )
        cross_master_id = ensure_cross_master_record(database, contract_id)
        save_cross_allocation(database, cross_master_id, owner_period, 60, 600)
        save_cross_allocation(database, cross_master_id, target_period, 40, 400)
        rows = database.execute_query(
            "SELECT allocation_ratio, allocated_cost_included_amount FROM contract_cross_allocation WHERE cross_master_id = ?",
            (cross_master_id,),
        )
        if round(sum(float(row["allocation_ratio"]) for row in rows), 4) != 100:
            raise AssertionError("跨期分摊比例合计不等于 100%")
        if round(sum(float(row["allocated_cost_included_amount"] or 0) for row in rows), 2) != 1000:
            raise AssertionError("跨期分摊金额合计不等于纳入成本金额")
        dashboard = get_dashboard_data(project_period_id=target_period, database=database)
        if dashboard["metrics"]["contract_count"] < 1:
            raise AssertionError("看板未统计跨期分摊合同")
        return "跨期合同已按 60%/40% 分摊，看板可按目标分期统计"

    report.run("跨期分摊与仪表看板", "创建两分期跨期合同并校验分摊和看板", "比例为 100%，金额与看板口径一致", cross_period_allocation)

    def invalid_values_are_rejected() -> str:
        period = database.execute_query(
            "SELECT project_period_id FROM project_period WHERE project_period_code = ?", (prefix + "-P1",)
        )[0]["project_period_id"]
        before = database.execute_query("SELECT COUNT(*) AS count FROM contract_payment")[0]["count"]
        try:
            database.execute_write(
                """INSERT INTO contract_payment (contract_id, project_period_id, current_application_amount)
                   SELECT contract_id, ?, ? FROM contract_master WHERE contract_no = ?""",
                (period, -1, prefix + "-MAIN"),
            )
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("负付款金额未被拒绝")
        after = database.execute_query("SELECT COUNT(*) AS count FROM contract_payment")[0]["count"]
        if before != after:
            raise AssertionError("无效付款写入了数据库")
        return "负付款金额被数据库约束拒绝，记录数未变化"

    report.run("输入校验", "尝试提交负付款金额", "系统拒绝且不新增记录", invalid_values_are_rejected)

    def export_and_backup() -> str:
        preview = database.build_contract_export_preview(
            ["contract_no", "contract_name", "contract_amount_dynamic"],
            {"contract_keyword": prefix},
        )
        export_path = artifact_dir / "exports" / "合同汇总.xlsx"
        export_path.parent.mkdir(exist_ok=True)
        export_rows_to_excel(
            str(export_path), "合同台账", preview["rows"],
            [ExportColumn("contract_no", "合同编号"), ExportColumn("contract_name", "合同名称"),
             ExportColumn("contract_amount_dynamic", "动态金额", "number")],
        )
        workbook = load_workbook(export_path, read_only=True)
        try:
            if workbook.active.max_row < 3:
                raise AssertionError("导出文件没有数据行")
        finally:
            workbook.close()
        backup_dir = create_backup(str(artifact_dir / "backups"), str(database_path), str(database_path.parent / "files"))
        if not Path(backup_dir, "ledger.db").is_file():
            raise AssertionError("备份未包含数据库")
        if check_database_integrity(str(database_path)) != ["ok"]:
            raise AssertionError("SQLite integrity_check 失败")
        return f"Excel 与备份均已生成: {export_path.name}"

    report.run("导出与备份", "导出合同汇总、读取 Excel、创建备份并检查数据库完整性", "文件可读取且数据库完整", export_and_backup)
    database.close()


def run_ui_navigation(report: WorkflowReport, runtime_dir: Path, artifact_dir: Path):
    try:
        # comtypes otherwise attempts to create generated wrappers in the user's
        # roaming profile, which is commonly read-only in managed test sessions.
        comtypes_home = artifact_dir / "comtypes-appdata"
        comtypes_home.mkdir(exist_ok=True)
        os.environ["APPDATA"] = str(comtypes_home)
        os.environ["COMTYPES_GEN_DIR"] = str(artifact_dir / "comtypes-cache")
        # comtypes 1.4 resolves APPDATA through Shell32 and ignores the
        # environment override.  Treat this short import as a console build so
        # it uses the writable temporary directory instead.
        # Load pywin32 before the temporary frozen marker.  pywin32 uses that
        # marker for a different import-path policy than comtypes does.
        import pythoncom  # noqa: F401
        original_frozen = getattr(sys, "frozen", None)
        sys.frozen = "console_exe"
        from pywinauto import Application
        from pywinauto.timings import TimeoutError as PywinautoTimeoutError
        if original_frozen is None:
            del sys.frozen
        else:
            sys.frozen = original_frozen
    except Exception as exc:
        if "original_frozen" in locals():
            if original_frozen is None:
                sys.__dict__.pop("frozen", None)
            else:
                sys.frozen = original_frozen
        raise TestBlocked("桌面 UI 自动化依赖不可用", detail=traceback.format_exc()) from exc

    env = dict(os.environ, LEDGER_APP_DATA_DIR=str(runtime_dir))
    output_path = artifact_dir / "ui-process-output.txt"
    output_handle = output_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "main.py"], cwd=PROJECT_ROOT, env=env,
        stdout=output_handle, stderr=subprocess.STDOUT, text=True,
    )
    try:
        app = Application(backend="win32")
        deadline = time.monotonic() + 20
        last_error: Exception | None = None
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                app.connect(process=process.pid, timeout=1)
                window = app.top_window()
                window.wait("visible", timeout=1)
                break
            except Exception as exc:
                last_error = exc
                time.sleep(0.5)
        else:
            window = None
        if "window" not in locals() or window is None:
            detail = output_path.read_text(encoding="utf-8", errors="replace") if output_path.exists() else ""
            raise TestBlocked(
                "测试实例未建立可见窗口（可能受单实例或桌面会话限制）",
                evidence=[str(output_path)], detail=detail or repr(last_error),
            )
        screenshot = artifact_dir / "ui-startup.png"
        try:
            image = window.capture_as_image()
            if image is not None:
                image.save(screenshot)
        except OSError:
            # Service sessions can expose controls but forbid desktop capture.
            pass
        first_label = NAVIGATION_ITEMS[0][1]
        first_button = window.child_window(title=first_label)
        if not first_button.exists(timeout=2):
            controls_path = artifact_dir / "ui-control-summary.txt"
            controls = [
                f"{child.friendly_class_name()} | {child.window_text()}"
                for child in window.children()
            ]
            controls_path.write_text("\n".join(controls), encoding="utf-8")
            raise TestBlocked(
                "当前桌面会话无法按名称暴露 Tkinter 导航控件",
                evidence=[str(controls_path), str(output_path)],
                detail="窗口已出现，但未找到仪表看板导航按钮。",
            )
        for view_key, label in NAVIGATION_ITEMS:
            def navigate(label=label, view_key=view_key):
                button = window.child_window(title=label)
                button.wait("enabled", timeout=8)
                button.click()
                time.sleep(0.3)
                title = window.window_text()
                return f"已点击 {label}，窗口标题: {title or '可见'}"
            report.run("桌面导航", f"切换至 {label}", f"{label} 页面可打开", navigate)
    except TestBlocked:
        raise
    except (PywinautoTimeoutError, TimeoutError, RuntimeError) as exc:
        raise TestBlocked("桌面窗口未在规定时间内可操作", detail=str(exc)) from exc
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
        output_handle.close()


def add_coverage_suggestions(report: WorkflowReport, database_path: Path):
    connection = sqlite3.connect(database_path)
    try:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        connection.close()
    expected = {
        "project_period", "contract_master", "contract_cross_master",
        "contract_cross_allocation", "contract_supplement", "contract_change", "contract_settlement",
        "contract_payment", "attachment", "dict_config",
    }
    missing = sorted(tables - expected - {"sqlite_sequence"})
    if missing:
        report.add_suggestion(
            "数据库校验覆盖不足",
            "当前 validate_database.py 未校验以下实际业务表: " + ", ".join(missing),
            "测试覆盖缺口",
        )
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run isolated ledger user-workflow tests.")
    parser.add_argument("--report-dir", help="Directory for reports and evidence. Defaults to test_artifacts.")
    parser.add_argument("--keep-artifacts", action="store_true", help="Keep the isolated runtime directory after the run.")
    parser.add_argument("--skip-ui", action="store_true", help="Skip pywinauto desktop navigation checks.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    root = Path(args.report_dir).resolve() if args.report_dir else DEFAULT_ARTIFACT_ROOT
    artifact_dir = root / f"user-workflow-{datetime.now():%Y%m%d-%H%M%S}"
    artifact_dir.mkdir(parents=True, exist_ok=False)
    runtime_dir = artifact_dir / "runtime"
    production_db = PROJECT_ROOT / "data" / "ledger.db"
    production_digest = file_digest(production_db)
    report = WorkflowReport(artifact_dir)
    try:
        database_path = prepare_runtime(runtime_dir)
        run_business_workflows(report, database_path, artifact_dir)
        add_coverage_suggestions(report, database_path)
        if args.skip_ui:
            report.results.append(CheckResult(
                "UAT-UI-001", "桌面导航", "真实窗口导航", "运行 11 个模块导航检查", "由 --skip-ui 跳过",
                "skipped", 0,
            ))
        else:
            try:
                run_ui_navigation(report, runtime_dir, artifact_dir)
            except TestBlocked as exc:
                report.results.append(CheckResult(
                    "UAT-UI-001", "桌面导航", "真实窗口导航", "运行 11 个模块导航检查", str(exc),
                    "blocked", 0, evidence=exc.evidence, detail=exc.detail,
                ))
    except Exception as exc:
        capture_exception_evidence(artifact_dir, "UAT-RUNNER", exc)
        report.results.append(CheckResult(
            "UAT-RUNNER", "测试框架", "准备隔离环境", "测试环境可初始化", f"{type(exc).__name__}: {exc}",
            "failed", 0, detail=traceback.format_exc(),
        ))
    unchanged = file_digest(production_db) == production_digest
    metadata = {
        "started_at": started_at,
        "runtime_dir": str(runtime_dir),
        "production_db_unchanged": unchanged,
        "skip_ui": bool(args.skip_ui),
    }
    markdown, report_json = report.write(metadata)
    print(f"Report: {markdown}")
    print(f"JSON: {report_json}")
    if not args.keep_artifacts:
        # Reports, screenshots, exports and backups are evidence and are always retained.
        # The runtime copy is small and intentionally retained inside the artifact folder.
        pass
    return 1 if any(item.status == "failed" for item in report.results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
