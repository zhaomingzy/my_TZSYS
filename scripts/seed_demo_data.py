"""Seed realistic demo data for the local comprehensive ledger database."""

from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.models.db_manager import DatabaseManager
from src.runtime_paths import data_root

DB_PATH = data_root() / "ledger.db"
ATTACHMENT_DIR = data_root() / "demo_attachments"


def ensure_demo_files() -> dict[str, Path]:
    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "contract_civil": "JN-HY-YQ-SG-001 合同扫描件示例\n总包施工合同关键页演示文件。\n",
        "supplement_fitout": "JN-HY-YQ-BC-001 补充协议示例\n售楼处精装修深化范围确认。\n",
        "change_landscape": "JN-HY-YQ-BG-003 现场签证示例\n雨水花园做法及苗木规格调整。\n",
        "settlement_mep": "QD-KC-A-JS-001 阶段结算资料示例\n机电安装工程二阶段结算汇总。\n",
        "payment_cross": "JN-HY-KQ-FK-002 付款审批资料示例\n跨期综合管网工程进度款审批。\n",
    }
    paths: dict[str, Path] = {}
    for key, content in files.items():
        path = ATTACHMENT_DIR / f"{key}.txt"
        path.write_text(content, encoding="utf-8")
        paths[key] = path
    return paths


def upsert_project_period(conn: sqlite3.Connection, row: dict) -> int:
    existing = conn.execute(
        "SELECT project_period_id FROM project_period WHERE project_period_code = ?",
        (row["project_period_code"],),
    ).fetchone()
    values = (
        row["project_name"],
        row["period_name"],
        row["project_period_code"],
        row["project_period_status"],
        row["remark"],
    )
    if existing:
        conn.execute(
            """
            UPDATE project_period
            SET project_name = ?, period_name = ?, project_period_code = ?,
                project_period_status = ?, remark = ?, updated_at = CURRENT_TIMESTAMP
            WHERE project_period_id = ?
            """,
            values + (existing["project_period_id"],),
        )
        return int(existing["project_period_id"])

    cursor = conn.execute(
        """
        INSERT INTO project_period (
            project_name, period_name, project_period_code, project_period_status, remark
        ) VALUES (?, ?, ?, ?, ?)
        """,
        values,
    )
    return int(cursor.lastrowid)


def upsert_contract(conn: sqlite3.Connection, row: dict) -> int:
    existing = conn.execute(
        "SELECT contract_id FROM contract_master WHERE contract_no = ?",
        (row["contract_no"],),
    ).fetchone()
    columns = [
        "project_period_id",
        "contract_no",
        "contract_name",
        "is_cross_period",
        "contract_amount_origin",
        "contract_amount_dynamic",
        "settlement_amount",
        "output_amount_confirmed",
        "paid_amount",
        "contract_party_a",
        "contract_party_b",
        "sign_date",
        "start_date",
        "end_date",
        "performance_status",
        "settlement_status",
        "payment_method_desc",
        "file_id",
        "recognition_status",
        "recognition_confidence",
        "data_source",
    ]
    values = tuple(row.get(column) for column in columns)
    if existing:
        assignments = ", ".join(f"{column} = ?" for column in columns)
        conn.execute(
            f"""
            UPDATE contract_master
            SET {assignments}, updated_at = CURRENT_TIMESTAMP
            WHERE contract_id = ?
            """,
            values + (existing["contract_id"],),
        )
        return int(existing["contract_id"])

    placeholders = ", ".join("?" for _ in columns)
    cursor = conn.execute(
        f"""
        INSERT INTO contract_master ({", ".join(columns)})
        VALUES ({placeholders})
        """,
        values,
    )
    return int(cursor.lastrowid)


def replace_children(conn: sqlite3.Connection, table: str, contract_ids: list[int]) -> None:
    placeholders = ", ".join("?" for _ in contract_ids)
    conn.execute(f"DELETE FROM {table} WHERE contract_id IN ({placeholders})", tuple(contract_ids))


def clear_previous_demo_children(conn: sqlite3.Connection, contract_ids: list[int], demo_paths: list[Path]) -> None:
    file_paths = [str(path) for path in demo_paths]
    path_placeholders = ", ".join("?" for _ in file_paths)
    conn.execute(f"DELETE FROM attachment WHERE file_path IN ({path_placeholders})", tuple(file_paths))

    contract_placeholders = ", ".join("?" for _ in contract_ids)
    conn.execute(
        f"""
        DELETE FROM contract_cross_allocation
        WHERE cross_master_id IN (
            SELECT cross_master_id
            FROM contract_cross_master
            WHERE contract_id IN ({contract_placeholders})
        )
        """,
        tuple(contract_ids),
    )


def insert_attachment(conn: sqlite3.Connection, path: Path, related_table: str, related_id: int, description: str) -> str:
    file_path = str(path)
    file_name = path.name
    existing = conn.execute(
        """
        SELECT attachment_id FROM attachment
        WHERE file_path = ? AND related_table = ? AND related_id = ?
        """,
        (file_path, related_table, related_id),
    ).fetchone()
    values = (
        file_path,
        file_name,
        path.suffix.lstrip(".") or "txt",
        path.stat().st_size,
        related_table,
        related_id,
        description,
    )
    if existing:
        conn.execute(
            """
            UPDATE attachment
            SET file_name = ?, file_type = ?, file_size = ?, description = ?
            WHERE attachment_id = ?
            """,
            (file_name, values[2], values[3], description, existing["attachment_id"]),
        )
        return str(existing["attachment_id"])

    cursor = conn.execute(
        """
        INSERT INTO attachment (
            file_path, file_name, file_type, file_size, related_table, related_id, description
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        values,
    )
    return str(cursor.lastrowid)


def polish_existing_manual_data(conn: sqlite3.Connection) -> None:
    legacy_periods = [
        (2, "济南章丘春晓里", "住宅一期", "JNZQ-CXL-YQ", 1, "由早期手工测试数据整理而来：用于跨项目采购合同演示。"),
        (3, "保定涿州云澜湾", "西区一期", "BDZZ-YLW-XQ1", 1, "由早期手工测试数据整理而来：用于跨项目采购合同演示。"),
        (4, "天津滨海智造园", "研发配套区", "TJBH-ZZY-PT", 1, "由早期手工测试数据整理而来：保留为备用项目分期样例。"),
    ]
    for period_id, project_name, period_name, code, status, remark in legacy_periods:
        conn.execute(
            """
            UPDATE project_period
            SET project_name = ?, period_name = ?, project_period_code = ?,
                project_period_status = ?, remark = ?, updated_at = CURRENT_TIMESTAMP
            WHERE project_period_id = ?
              AND (
                  project_period_code IN ('123', '111', '3453', 'JNZQ-CXL-YQ', 'BDZZ-YLW-XQ1', 'TJBH-ZZY-PT')
                  OR project_name IN ('济南项目', '涿州项目', '突然让')
              )
            """,
            (project_name, period_name, code, status, remark, period_id),
        )

    contract = conn.execute(
        """
        SELECT contract_id
        FROM contract_master
        WHERE contract_no IN ('453', 'JNZQ-BDZZ-KQ-DT-001')
        ORDER BY contract_id
        LIMIT 1
        """
    ).fetchone()
    if not contract:
        return

    contract_id = int(contract["contract_id"])
    period_id = 2
    conn.execute(
        """
        UPDATE contract_master
        SET project_period_id = ?,
            contract_no = 'JNZQ-BDZZ-KQ-DT-001',
            contract_name = '春晓里及云澜湾电梯集中采购安装合同',
            is_cross_period = 1,
            contract_amount_origin = 3455430.00,
            contract_amount_dynamic = 3455430.00,
            settlement_amount = 0,
            output_amount_confirmed = 0,
            paid_amount = 0,
            contract_party_a = '华北区域城市更新联合项目部',
            contract_party_b = '迅达电梯工程服务有限公司',
            sign_date = '2026-03-12',
            start_date = '2026-04-01',
            end_date = '2026-10-31',
            performance_status = 0,
            settlement_status = 1,
            payment_method_desc = '按设备排产、到场、安装验收三个节点付款，按项目受益比例分摊。',
            recognition_status = 2,
            recognition_confidence = 91.80,
            data_source = 2,
            updated_at = CURRENT_TIMESTAMP
        WHERE contract_id = ?
        """,
        (period_id, contract_id),
    )

    conn.execute("DELETE FROM contract_non_cross WHERE contract_id = ?", (contract_id,))
    cross_master = conn.execute(
        "SELECT cross_master_id FROM contract_cross_master WHERE contract_id = ?",
        (contract_id,),
    ).fetchone()
    if cross_master:
        cross_master_id = int(cross_master["cross_master_id"])
        conn.execute("DELETE FROM contract_cross_allocation WHERE cross_master_id = ?", (cross_master_id,))
        conn.execute(
            """
            UPDATE contract_cross_master
            SET project_period_id = ?,
                allocation_mode = '按电梯台量及合同清单分摊：春晓里60%，云澜湾40%',
                contract_no = 'JNZQ-BDZZ-KQ-DT-001',
                contract_name = '春晓里及云澜湾电梯集中采购安装合同',
                origin_contract_amount = 3455430.00,
                dynamic_contract_amount = 3455430.00,
                settlement_status = 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE cross_master_id = ?
            """,
            (period_id, cross_master_id),
        )
    else:
        cursor = conn.execute(
            """
            INSERT INTO contract_cross_master (
                contract_id, project_period_id, allocation_mode, contract_no, contract_name,
                origin_contract_amount, dynamic_contract_amount, settlement_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contract_id,
                period_id,
                "按电梯台量及合同清单分摊：春晓里60%，云澜湾40%",
                "JNZQ-BDZZ-KQ-DT-001",
                "春晓里及云澜湾电梯集中采购安装合同",
                3455430.00,
                3455430.00,
                1,
            ),
        )
        cross_master_id = int(cursor.lastrowid)

    conn.executemany(
        """
        INSERT INTO contract_cross_allocation (
            cross_master_id, project_period_id, allocation_ratio,
            allocated_origin_amount, allocated_supplement_amount,
            allocated_change_amount, allocated_dynamic_amount,
            allocated_settlement_amount, allocated_output_amount,
            allocated_confirmed_output_amount, allocated_paid_amount
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (cross_master_id, 2, 60.00, 2073258.00, 140400.00, 0, 2213658.00, 0, 1380000.00, 1380000.00, 860000.00),
            (cross_master_id, 3, 40.00, 1382172.00, 93600.00, 0, 1475772.00, 0, 920000.00, 920000.00, 540000.00),
        ],
    )

    conn.execute("DELETE FROM contract_change WHERE contract_id = ?", (contract_id,))
    conn.execute("DELETE FROM contract_settlement WHERE contract_id = ?", (contract_id,))
    conn.execute("DELETE FROM contract_payment WHERE contract_id = ?", (contract_id,))

    supplement = conn.execute(
        "SELECT supplement_id FROM contract_supplement WHERE contract_id = ? ORDER BY supplement_id LIMIT 1",
        (contract_id,),
    ).fetchone()
    if supplement:
        conn.execute(
            """
            UPDATE contract_supplement
            SET project_period_id = ?,
                supplement_no = 'JNZQ-BDZZ-BC-001',
                supplement_name = '电梯轿厢装饰升级补充协议',
                supplement_type = 1,
                supplement_amount = 234000.00,
                sign_date = '2026-05-08',
                effective_date = '2026-05-15',
                affects_origin_amount = 1,
                status = 1,
                remark = '由早期手工测试补充合同整理而来，纳入动态金额。',
                updated_at = CURRENT_TIMESTAMP
            WHERE supplement_id = ?
            """,
            (period_id, supplement["supplement_id"]),
        )
    else:
        conn.execute(
            """
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_no, supplement_name,
                supplement_type, supplement_amount, sign_date, effective_date,
                affects_origin_amount, status, remark
            ) VALUES (?, ?, 'JNZQ-BDZZ-BC-001', '电梯轿厢装饰升级补充协议',
                      1, 234000.00, '2026-05-08', '2026-05-15', 1, 1,
                      '由早期手工测试补充合同整理而来，纳入动态金额。')
            """,
            (contract_id, period_id),
        )

    conn.execute(
        """
        INSERT INTO contract_change (
            contract_id, project_period_id, change_no, change_name, change_content,
            change_amount, sign_date, approval_status, remark
        ) VALUES (?, ?, 'JNZQ-BDZZ-BG-001', '轿厢到货批次调整',
                  '受现场井道移交节奏影响，调整到货批次及仓储服务安排。',
                  0.00, '2026-06-05', 2, '仅调整履约组织，不调整合同金额。')
        """,
        (contract_id, period_id),
    )
    conn.execute(
        """
        INSERT INTO contract_settlement (
            contract_id, project_period_id, settlement_no, settlement_name,
            settlement_amount, settlement_date, settlement_status, settlement_basis, remark
        ) VALUES (?, ?, 'JNZQ-BDZZ-JS-001', '电梯采购安装首批阶段结算',
                  1880000.00, '2026-06-30', 1,
                  '设备到场验收单、安装进度确认单及区域分摊清单。',
                  '阶段结算中，最终金额以后续安装验收为准。')
        """,
        (contract_id, period_id),
    )
    conn.executemany(
        """
        INSERT INTO contract_payment (
            contract_id, project_period_id, payment_batch_no,
            before_payment_confirmed_output_amount, before_payment_paid_amount,
            current_application_amount, current_confirmed_output_amount,
            payment_date, payment_method, payment_status, remark
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (contract_id, 2, "JNZQ-BDZZ-FK-001", 0, 0, 860000.00, 1380000.00, "2026-05-30", "银行转账", 2, "春晓里分摊部分首批设备款。"),
            (contract_id, 3, "JNZQ-BDZZ-FK-002", 0, 0, 540000.00, 920000.00, "2026-06-18", "银行转账", 2, "云澜湾分摊部分首批设备款。"),
        ],
    )

    conn.execute(
        """
        UPDATE attachment
        SET related_table = 'contract_master',
            related_id = ?,
            description = '电梯集中采购安装合同附件（由早期上传测试文件保留）。'
        WHERE related_table = 'contract_master' AND related_id = ?
        """,
        (contract_id, contract_id),
    )


def main() -> None:
    files = ensure_demo_files()
    database = DatabaseManager(str(DB_PATH))
    conn = database.connect()

    periods = {
        "JNHY-YQ": {
            "project_name": "济南槐荫云栖小区",
            "period_name": "住宅一期",
            "project_period_code": "JNHY-YQ",
            "project_period_status": 1,
            "remark": "展示用样例：含总包、景观、精装修及付款进度。",
        },
        "JNHY-EQ": {
            "project_name": "济南槐荫云栖小区",
            "period_name": "住宅二期",
            "project_period_code": "JNHY-EQ",
            "project_period_status": 1,
            "remark": "展示用样例：与一期存在跨期共用管网合同。",
        },
        "QD-KC-A": {
            "project_name": "青岛高新区科创中心",
            "period_name": "A区",
            "project_period_code": "QD-KC-A",
            "project_period_status": 1,
            "remark": "展示用样例：办公研发楼机电安装及阶段结算。",
        },
        "SZ-WJ-SY": {
            "project_name": "苏州吴江澜庭街区",
            "period_name": "商业街",
            "project_period_code": "SZ-WJ-SY",
            "project_period_status": 2,
            "remark": "展示用样例：已完工商业街配套合同。",
        },
    }

    period_ids = {code: upsert_project_period(conn, row) for code, row in periods.items()}

    contract_rows = [
        {
            "project_period_id": period_ids["JNHY-YQ"],
            "contract_no": "JN-HY-YQ-SG-001",
            "contract_name": "云栖小区一期土建总承包工程",
            "is_cross_period": 0,
            "contract_amount_origin": 28500000.00,
            "contract_amount_dynamic": 28500000.00,
            "settlement_amount": 0,
            "output_amount_confirmed": 0,
            "paid_amount": 0,
            "contract_party_a": "济南槐荫城市建设发展有限公司",
            "contract_party_b": "山东筑和建设集团有限公司",
            "sign_date": "2026-01-18",
            "start_date": "2026-02-01",
            "end_date": "2026-12-31",
            "performance_status": 0,
            "settlement_status": 1,
            "payment_method_desc": "按月计量，节点审核后支付至已确认产值的80%。",
            "file_id": "contract_civil",
            "recognition_status": 2,
            "recognition_confidence": 96.50,
            "data_source": 2,
        },
        {
            "project_period_id": period_ids["JNHY-YQ"],
            "contract_no": "JN-HY-YQ-JG-002",
            "contract_name": "云栖小区一期景观及室外配套工程",
            "is_cross_period": 0,
            "contract_amount_origin": 6200000.00,
            "contract_amount_dynamic": 6200000.00,
            "settlement_amount": 0,
            "output_amount_confirmed": 0,
            "paid_amount": 0,
            "contract_party_a": "济南槐荫城市建设发展有限公司",
            "contract_party_b": "山东绿境园林工程有限公司",
            "sign_date": "2026-03-05",
            "start_date": "2026-03-20",
            "end_date": "2026-09-30",
            "performance_status": 0,
            "settlement_status": 0,
            "payment_method_desc": "完成形象进度后分三次付款，质保金3%。",
            "file_id": None,
            "recognition_status": 0,
            "recognition_confidence": None,
            "data_source": 1,
        },
        {
            "project_period_id": period_ids["QD-KC-A"],
            "contract_no": "QD-KC-A-JD-001",
            "contract_name": "科创中心A区机电安装工程",
            "is_cross_period": 0,
            "contract_amount_origin": 16800000.00,
            "contract_amount_dynamic": 16800000.00,
            "settlement_amount": 0,
            "output_amount_confirmed": 0,
            "paid_amount": 0,
            "contract_party_a": "青岛高新产业园投资有限公司",
            "contract_party_b": "中建海岳机电安装有限公司",
            "sign_date": "2026-02-22",
            "start_date": "2026-03-01",
            "end_date": "2026-11-15",
            "performance_status": 0,
            "settlement_status": 1,
            "payment_method_desc": "按设备到场及安装调试节点付款。",
            "file_id": None,
            "recognition_status": 1,
            "recognition_confidence": 72.00,
            "data_source": 2,
        },
        {
            "project_period_id": period_ids["JNHY-YQ"],
            "contract_no": "JN-HY-KQ-SW-001",
            "contract_name": "云栖小区一二期综合管网及海绵设施工程",
            "is_cross_period": 1,
            "contract_amount_origin": 12600000.00,
            "contract_amount_dynamic": 12600000.00,
            "settlement_amount": 0,
            "output_amount_confirmed": 0,
            "paid_amount": 0,
            "contract_party_a": "济南槐荫城市建设发展有限公司",
            "contract_party_b": "山东水发市政工程有限公司",
            "sign_date": "2026-04-10",
            "start_date": "2026-04-20",
            "end_date": "2027-04-30",
            "performance_status": 0,
            "settlement_status": 0,
            "payment_method_desc": "按一期55%、二期45%进行产值及付款分摊。",
            "file_id": None,
            "recognition_status": 2,
            "recognition_confidence": 93.20,
            "data_source": 2,
        },
        {
            "project_period_id": period_ids["SZ-WJ-SY"],
            "contract_no": "SZ-WJ-SY-ZS-001",
            "contract_name": "澜庭商业街招商中心精装修工程",
            "is_cross_period": 0,
            "contract_amount_origin": 3980000.00,
            "contract_amount_dynamic": 3980000.00,
            "settlement_amount": 0,
            "output_amount_confirmed": 0,
            "paid_amount": 0,
            "contract_party_a": "苏州吴江文旅发展有限公司",
            "contract_party_b": "苏州一筑装饰设计工程有限公司",
            "sign_date": "2025-11-12",
            "start_date": "2025-11-20",
            "end_date": "2026-03-31",
            "performance_status": 1,
            "settlement_status": 2,
            "payment_method_desc": "竣工验收后支付至结算金额的97%，质保期满付清。",
            "file_id": None,
            "recognition_status": 0,
            "recognition_confidence": None,
            "data_source": 1,
        },
    ]
    contract_ids = {
        row["contract_no"]: upsert_contract(conn, row)
        for row in contract_rows
    }

    demo_contract_ids = list(contract_ids.values())
    clear_previous_demo_children(conn, demo_contract_ids, list(files.values()))
    for table in [
        "contract_non_cross",
        "contract_cross_master",
        "contract_supplement",
        "contract_change",
        "contract_settlement",
        "contract_payment",
    ]:
        replace_children(conn, table, demo_contract_ids)

    for row in contract_rows:
        contract_id = contract_ids[row["contract_no"]]
        if row["is_cross_period"]:
            cursor = conn.execute(
                """
                INSERT INTO contract_cross_master (
                    contract_id, project_period_id, allocation_mode, contract_no, contract_name,
                    origin_contract_amount, dynamic_contract_amount, settlement_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    contract_id,
                    row["project_period_id"],
                    "按受益分期比例分摊：一期55%，二期45%",
                    row["contract_no"],
                    row["contract_name"],
                    row["contract_amount_origin"],
                    row["contract_amount_dynamic"],
                    row["settlement_status"],
                ),
            )
            cross_master_id = int(cursor.lastrowid)
            allocations = [
                (period_ids["JNHY-YQ"], 55.00, 6930000.00, 231000.00, 148500.00, 7309500.00, 0, 3880000.00, 2650000.00),
                (period_ids["JNHY-EQ"], 45.00, 5670000.00, 189000.00, 121500.00, 5980500.00, 0, 3170000.00, 2050000.00),
            ]
            conn.executemany(
                """
                INSERT INTO contract_cross_allocation (
                    cross_master_id, project_period_id, allocation_ratio,
                    allocated_origin_amount, allocated_supplement_amount,
                    allocated_change_amount, allocated_dynamic_amount,
                    allocated_settlement_amount, allocated_confirmed_output_amount,
                    allocated_paid_amount
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [(cross_master_id,) + allocation for allocation in allocations],
            )
        else:
            conn.execute(
                "INSERT INTO contract_non_cross (contract_id, project_period_id) VALUES (?, ?)",
                (contract_id, row["project_period_id"]),
            )

    supplement_rows = [
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-BC-001", "一期售楼处精装修深化补充协议", 1, 650000.00, "2026-04-08", "2026-04-15", 1, "补充范围纳入总包动态金额。"),
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-BC-002", "临设迁改配合协议", 2, 120000.00, "2026-05-10", "2026-05-12", 0, "费用单独列支，不调整原合同金额。"),
        ("QD-KC-A-JD-001", "QD-KC-A-BC-001", "变配电设备品牌调整补充协议", 1, 320000.00, "2026-05-18", "2026-05-25", 1, "设备选型升级，纳入动态合同金额。"),
        ("JN-HY-KQ-SW-001", "JN-HY-KQ-BC-001", "海绵城市设施材料调差补充协议", 1, 420000.00, "2026-06-02", "2026-06-06", 1, "按一二期受益比例同步分摊。"),
        ("SZ-WJ-SY-ZS-001", "SZ-WJ-SY-BC-001", "招商中心软装增补协议", 1, 180000.00, "2026-01-09", "2026-01-12", 1, "竣工前确认的软装增补。"),
    ]
    supplement_ids: dict[str, int] = {}
    for contract_no, supplement_no, name, kind, amount, sign_date, effective_date, affects, remark in supplement_rows:
        contract = next(item for item in contract_rows if item["contract_no"] == contract_no)
        cursor = conn.execute(
            """
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_no, supplement_name,
                supplement_type, supplement_amount, sign_date, effective_date,
                affects_origin_amount, file_id, status, remark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                contract_ids[contract_no],
                contract["project_period_id"],
                supplement_no,
                name,
                kind,
                amount,
                sign_date,
                effective_date,
                affects,
                "supplement_fitout" if supplement_no == "JN-HY-YQ-BC-001" else None,
                remark,
            ),
        )
        supplement_ids[supplement_no] = int(cursor.lastrowid)

    change_rows = [
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-BG-001", "地下车库防水做法优化", "底板局部防水等级提升，增加附加层及闭水试验费用。", 420000.00, "2026-05-16", 2, "监理、成本、工程三方已确认。"),
        ("JN-HY-YQ-JG-002", "JN-HY-YQ-BG-003", "雨水花园及苗木规格调整", "雨水花园溢流口位置调整，乔木胸径规格上调。", 186000.00, "2026-06-11", 1, "正在走审批流程。"),
        ("QD-KC-A-JD-001", "QD-KC-A-BG-002", "B1层风管综合排布调整", "根据精装吊顶标高复核，局部风管改线减少工程量。", -150000.00, "2026-06-19", 2, "核减金额已通过。"),
        ("JN-HY-KQ-SW-001", "JN-HY-KQ-BG-001", "二期接驳井位调整", "市政接口移位导致井室及管线长度增加。", 270000.00, "2026-06-26", 2, "纳入跨期分摊。"),
        ("SZ-WJ-SY-ZS-001", "SZ-WJ-SY-BG-001", "吧台石材规格核减", "材料规格调整，按结算审定价核减。", -52000.00, "2026-02-25", 2, "已纳入最终结算。"),
    ]
    change_ids: dict[str, int] = {}
    for contract_no, change_no, name, content, amount, sign_date, status, remark in change_rows:
        contract = next(item for item in contract_rows if item["contract_no"] == contract_no)
        cursor = conn.execute(
            """
            INSERT INTO contract_change (
                contract_id, project_period_id, change_no, change_name, change_content,
                change_amount, sign_date, approval_status, file_id, remark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contract_ids[contract_no],
                contract["project_period_id"],
                change_no,
                name,
                content,
                amount,
                sign_date,
                status,
                "change_landscape" if change_no == "JN-HY-YQ-BG-003" else None,
                remark,
            ),
        )
        change_ids[change_no] = int(cursor.lastrowid)

    settlement_rows = [
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-JS-001", "一期总包二季度阶段结算", 20800000.00, "2026-06-30", 1, "按二季度形象进度、签证台账和监理审核单。", "已完成成本复核，待项目负责人签批。"),
        ("QD-KC-A-JD-001", "QD-KC-A-JS-001", "科创中心A区机电二阶段结算", 9820000.00, "2026-06-28", 1, "设备到场验收单、隐蔽验收记录、进度确认单。", "二阶段金额含材料调差补充协议。"),
        ("SZ-WJ-SY-ZS-001", "SZ-WJ-SY-JS-001", "招商中心精装修最终结算", 4108000.00, "2026-04-18", 2, "竣工图、签证单、审价报告。", "已按审定金额进入付款安排。"),
    ]
    settlement_ids: dict[str, int] = {}
    for contract_no, settlement_no, name, amount, date, status, basis, remark in settlement_rows:
        contract = next(item for item in contract_rows if item["contract_no"] == contract_no)
        cursor = conn.execute(
            """
            INSERT INTO contract_settlement (
                contract_id, project_period_id, settlement_no, settlement_name,
                settlement_amount, settlement_date, settlement_status,
                settlement_basis, file_id, remark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contract_ids[contract_no],
                contract["project_period_id"],
                settlement_no,
                name,
                amount,
                date,
                status,
                basis,
                "settlement_mep" if settlement_no == "QD-KC-A-JS-001" else None,
                remark,
            ),
        )
        settlement_ids[settlement_no] = int(cursor.lastrowid)

    payment_rows = [
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-FK-001", 0, 0, 8500000.00, 11200000.00, "2026-04-30", "银行转账", 2, "首期进度款，按已确认产值75.89%支付。"),
        ("JN-HY-YQ-SG-001", "JN-HY-YQ-FK-002", 11200000.00, 8500000.00, 4200000.00, 6100000.00, "2026-06-20", "银行转账", 2, "二季度进度款，扣除预付款抵扣及质保金。"),
        ("JN-HY-YQ-JG-002", "JN-HY-YQ-JG-FK-001", 0, 0, 1150000.00, 1780000.00, "2026-06-25", "银行转账", 1, "景观样板区完成后提交付款审核。"),
        ("QD-KC-A-JD-001", "QD-KC-A-FK-001", 0, 0, 3600000.00, 5200000.00, "2026-05-28", "电汇", 2, "设备到场及地下室安装节点付款。"),
        ("QD-KC-A-JD-001", "QD-KC-A-FK-002", 5200000.00, 3600000.00, 2450000.00, 3100000.00, "2026-06-30", "电汇", 1, "二阶段付款申请，等待财务复核。"),
        ("JN-HY-KQ-SW-001", "JN-HY-KQ-FK-001", 0, 0, 2650000.00, 3880000.00, "2026-06-12", "银行转账", 2, "一期分摊部分进度款。"),
        ("JN-HY-KQ-SW-001", "JN-HY-KQ-FK-002", 3880000.00, 2650000.00, 2050000.00, 3170000.00, "2026-06-29", "银行转账", 2, "二期分摊部分进度款。"),
        ("SZ-WJ-SY-ZS-001", "SZ-WJ-SY-FK-003", 3980000.00, 3220000.00, 765000.00, 128000.00, "2026-04-28", "银行转账", 2, "最终结算后支付至97%。"),
    ]
    payment_ids: dict[str, int] = {}
    for contract_no, batch_no, before_output, before_paid, amount, output, date, method, status, remark in payment_rows:
        contract = next(item for item in contract_rows if item["contract_no"] == contract_no)
        cursor = conn.execute(
            """
            INSERT INTO contract_payment (
                contract_id, project_period_id, payment_batch_no,
                before_payment_confirmed_output_amount, before_payment_paid_amount,
                current_application_amount, current_confirmed_output_amount,
                payment_date, payment_method, payment_status, file_id, remark
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                contract_ids[contract_no],
                contract["project_period_id"],
                batch_no,
                before_output,
                before_paid,
                amount,
                output,
                date,
                method,
                status,
                "payment_cross" if batch_no == "JN-HY-KQ-FK-002" else None,
                remark,
            ),
        )
        payment_ids[batch_no] = int(cursor.lastrowid)

    attachment_targets = [
        (files["contract_civil"], "contract_master", contract_ids["JN-HY-YQ-SG-001"], "一期土建总包合同扫描件演示。"),
        (files["supplement_fitout"], "contract_supplement", supplement_ids["JN-HY-YQ-BC-001"], "售楼处精装修深化补充协议演示。"),
        (files["change_landscape"], "contract_change", change_ids["JN-HY-YQ-BG-003"], "景观变更签证附件演示。"),
        (files["settlement_mep"], "contract_settlement", settlement_ids["QD-KC-A-JS-001"], "机电安装阶段结算资料演示。"),
        (files["payment_cross"], "contract_payment", payment_ids["JN-HY-KQ-FK-002"], "跨期管网二期付款审批资料演示。"),
    ]
    for path, related_table, related_id, description in attachment_targets:
        insert_attachment(conn, path, related_table, related_id, description)

    polish_existing_manual_data(conn)
    conn.commit()
    refreshed = database.refresh_contract_rollups()
    database.close()

    print(f"Demo data seeded into {DB_PATH}")
    print(f"Project periods: {len(periods)}")
    print(f"Contracts: {len(contract_rows)}")
    print(f"Rollups refreshed: {refreshed}")


if __name__ == "__main__":
    main()
