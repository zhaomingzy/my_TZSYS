# 综合台账管理系统 — 项目进展状态

> 文档用途：团队交接与后续规划参考。本文基于项目实际代码、文档与 Git 工作树状态整理，力求与代码一致。
> 整理日期：2026-07-12
> 信息来源：`README.md`、`db_schema.sql`、`综合台账沟通接力说明_2026-07-03.md`、`综合台账数据结构草图/正式字段清单/页面流程/数据库设计说明/6表优化初稿_说明`（均 2026-07-06）、`src/` 全部源码、`tests/`、`scripts/`、`git status` / `git diff --stat`。

---

## 0. 一句话结论

一个**已达到"业务可用、数据层扎实"深度的 Windows 桌面应用**：以「合同主档」为主线，围绕 1 张项目分期台账 + 1 张合同主档 + 6 类业务台账（非跨期、跨期分摊、补充合同、变更签证、结算、产值付款）建立了完整的 SQLite 数据层、Tkinter 桌面 UI、真实文档识别（docx/pdf + Windows OCR + 可选 AI 复核）、导出中心与单元测试。

**当前状态要点：**
- Tkinter 版 9 个导航模块均为**真实实现**（含增删改查、汇总刷新、附件、识别导入），非占位。
- 数据层（`db_manager`）是完整的数据中枢，所有视图均经其真实 SQL 读写。
- 识别层（`contract_recognizer`）已是**真实工程化实现**，README 中"OCR 为占位"的描述已过时（见 §9 待固化事项）。
- 另有一套 `PySide6` 新版 UI（`main_qt.py` / `src/qt_app/`）处于**并行迁移中**：目前仅"数据概览/合同台账"两块可用，其余模块显示迁移提示，需继续使用 Tkinter 版。
- 截至本文整理，存在**一批尚未提交到 Git 的庞大改动**（约 +3596/-386 行，28 个已修改文件 + 14 个未跟踪文件 / 新模块）。详见 §8。

---

## 1. 目标定位

面向地产项目的**综合台账管理**桌面系统，核心目标：

- 以「合同主档」为索引，统一管理项目分期、合同及 6 类业务台账的全生命周期数据。
- 支持合同文档（docx/pdf）自动识别录入，减少人工录入成本。
- 提供合同金额动态汇总（原始额 + 补充 + 变更 → 动态合同额）、结算/产值/付款的多口径汇总与跨期分摊。
- 提供搜索、导出（CSV）能力，支撑台账上报与核对。

非目标（当前不覆盖）：Web 多端协同、多人并发服务端、在线审批流引擎、原生移动端。

---

## 2. 总体架构

```
┌─────────────────────────────────────────────────────────────┐
│ 入口层                                                       │
│  main.py (Tkinter 正式入口, pythonw 无控制台)               │
│  main_qt.py (PySide6 原型入口, 迁移中)                      │
├─────────────────────────────────────────────────────────────┤
│ 视图/界面层 (src/views/  Tkinter)  +  src/qt_app/ (PySide6)  │
│  dashboard / contract(主档) / cross(跨期) / non_cross /     │
│  supplement / change / settlement / payment /               │
│  export_center / project_period / search / upload / theme / │
│  date_picker                                                 │
├─────────────────────────────────────────────────────────────┤
│ 服务层 (src/services/ UI 无关封装)                          │
│  dashboard_service / contract_service /                     │
│  contract_deletion_service                                  │
├─────────────────────────────────────────────────────────────┤
│ 模型层 (src/models/)                                        │
│  db_manager(数据中枢+迁移+汇总) / attachment_manager /      │
│  contract_recognizer(识别) / ai_contract_reviewer(AI复核)    │
├─────────────────────────────────────────────────────────────┤
│ 工具层 (src/utils/) export_utils (CSV 导出)                 │
├─────────────────────────────────────────────────────────────┤
│ 存储/外部  SQLite (data/ledger.db) + data/files/(附件)      │
│           scripts/ (pdfjs 抽取 / Windows OCR / 校验 / 种子)  │
└─────────────────────────────────────────────────────────────┘
```

分层原则：**视图层只负责交互，所有数据读写经 `db_manager`；业务规则与汇总计算集中在数据层与服务层（UI 无关），便于 Tkinter 与 PySide6 双界面前端复用同一套后端**。`src/services/` 即为该"UI 无关封装"的体现，主要供 PySide6 侧调用，Tkinter 侧部分直接调用 `db_manager`。

---

## 3. 技术栈与运行方式

| 项 | 说明 |
|---|---|
| 语言 | Python 3（Tkinter 标准库 GUI） |
| 正式 GUI | Tkinter（入口 `main.py`，`pythonw` 无控制台启动；`run.bat` 带控制台调试） |
| 并行原型 GUI | PySide6（`main_qt.py`，`requirements.txt` 限定 `PySide6>=6.7,<7`），迁移中 |
| 数据库 | SQLite（`data/ledger.db`），WAL 模式；金额 `DECIMAL(18,2)`；状态用 `INTEGER` + 字典 |
| 文档识别 | `python-docx`（docx）、`pdfjs-dist`（PDF 文本抽取，Node 脚本 `extract_pdf_text.mjs`）、Windows Runtime OCR（`ocr_images_windows.ps1`，仅 Windows 扫描件兜底） |
| AI 复核（可选） | 阿里云百炼 / Agnes AI / OpenAI 兼容，通过 `urllib` 直连，无 SDK 依赖；默认关闭 |
| 测试 | `unittest`，19 个测试文件，临时 SQLite 库 |
| 校验 | `scripts/validate_database.py`（表结构 + 字典数量 + 外键 + 唯一索引） |
| 打包 | 未强制依赖 PyInstaller；网络受限不主动安装依赖（见 README 打包说明） |

运行方式：
- Tkinter 正式版：双击 `综合台账管理系统.lnk`（或 `python main.py` / `run.bat`）。
- PySide6 原型：`pip install -r requirements.txt` 后 `python main_qt.py`（仅合同台账+看板可用）。
- 首次启动自动创建 `data/ledger.db` 并按 `db_schema.sql` 初始化表结构与基础字典。

---

## 4. 数据库进展（`db_schema.sql`）

### 4.1 表结构（当前 `db_schema.sql` 定义 **12 张表**）

| 表 | 作用 | 关键字段/关联 |
|---|---|---|
| `project_period` | 项目分期主数据 | 分期ID、项目、分期、状态（字典）、起止 |
| `contract_master` | 合同主档（索引核心） | 合同主ID、名称/编号（仅检索）、分期、原始额、动态额、结算状态、OCR复核状态 |
| `contract_non_cross` | 非跨期合同业务视图 | 合同主ID FK，汇总补充/变更/结算/产值/付款 |
| `contract_cross_master` | 跨期合同主档 | 跨期合同主ID、虚拟跨期分期、总额 |
| `contract_cross_allocation` | 跨期分摊明细 | 跨期主ID FK、目标分期、分摊金额/比例 |
| `contract_cross_allocation_mode` | 跨期分摊模式 | ratio / manual 两种模式 |
| `contract_supplement` | 补充合同台账 | 合同主ID FK、补充类型、影响原金额、金额 |
| `contract_change` | 变更签证台账 | 合同主ID FK、签证内容、增减金额、审批状态 |
| `contract_settlement` | 结算台账 | 合同主ID FK、结算额，自动同步主档结算状态 |
| `contract_payment` | 产值付款台账（双口径） | 合同主ID FK、付款批次、确认产值/已付款（双口径）、累计只读字段 |
| `attachment` | 附件 | 文件ID、受管路径、关联表+记录（`related_table`/`related_id`） |
| `dict_config` | 字典配置 | 7 组枚举，24 条 |

### 4.2 预置字典（7 组 24 条）

`approval_status`(4)、`data_source`(2)、`payment_status`(4)、`performance_status`(4)、`project_period_status`(3)、`recognition_status`(4)、`settlement_status`(3)。

### 4.3 增量迁移（向后兼容）

`DatabaseManager` 在连接时执行兼容迁移，不破坏已有数据：
- `_ensure_virtual_cross_period_column`：虚拟跨期分期列
- `_ensure_contract_settlement_required_column`
- `_ensure_contract_ocr_review_status_column`
- `_migrate_dict_config_if_needed`：`dict_config` 唯一索引迁移
- `_migrate_existing_cross_contract_periods`：既有跨期合同自动迁移到虚拟跨期分期

### 4.4 ⚠️ 已知不一致（建议修复）

`scripts/validate_database.py` 的 `EXPECTED_TABLES` 仅含 **11 张表**，漏校验 `contract_cross_allocation_mode`。即：**schema 定义 12 张表，校验脚本只验证 11 张**。README 所述"11 表 + 24 字典"是校验脚本口径，与当前 schema 不符，建议在提交前补齐校验项。

---

## 5. 数据层（`src/models/`）

### 5.1 `db_manager.py`（43KB，数据中枢）— ✅ 完整
- 封装 `execute_query` / `execute_write` / `execute_transaction`。
- `refresh_contract_rollups`：动态合同额 = 原始额 + 补充(影响额) + 变更；结算额、确认产值、已付款由子台账汇总。
- `refresh_cross_allocation_rollups`：ratio（按比例）/ manual（手工）双模式分摊；剩余额自动填充、完成度校验。
- `get_contract_detail` / `get_contract_statistics_rows`（contract / project_period 两种统计口径）。
- `search_contracts`（关键词检索）。
- `get_contract_export_field_catalog` / `build_contract_export_preview`：支持多字段、多筛选条件（项目/分期/跨期/履约/结算/签约日期区间）的真实 SQL 构建与预览。
- `ensure_all_non_cross_records` / 跨期相关 `ensure_cross_allocation_modes` 等数据补全方法。

### 5.2 `attachment_manager.py` — ✅ 完整（真实）
- `create_attachment_record`：拷贝文件到 `data/files/YYYYMMDD/` 受管目录 + 写 `attachment` 表行。
- `list_attachments(related_table, related_id)`：按表+记录列出附件。
- `delete_attachment_record`：删除附件行 + 文件（无其它引用时）。
- `bind_attachment` / `get_attachment`：绑定与查询；通过 `related_table`+`related_id` 与合同/补充/变更/结算/付款记录关联。

### 5.3 `contract_recognizer.py`（28KB，识别）— ✅ 完整（真实，非占位）
- `extract_text_from_file`：docx 用 `python-docx` + XML 兜底；PDF 调用 `scripts/extract_pdf_text.mjs`，文本不足时回退 `scripts/ocr_images_windows.ps1` 做 Windows OCR。明确**不支持旧版 `.doc`**。
- 正则保守抽取：合同编号 / 甲乙方 / 签约 / 起止日期 / 付款方式 / 金额。
- OCR 噪声修复：全角转半角、机构名截断、"顶目→项目"等。
- `score_amount_candidate` 排除违约金/暂估价/税金；`score_party_candidate` 优选完整组织名；文件名修复标题；`estimate_confidence` 置信度估计。
- 单文件 + 批量识别；对接 `ai_contract_reviewer` 做可选 AI 复核。

### 5.4 `ai_contract_reviewer.py` — ✅ 完整（可选增强）
- 阿里云百炼 / Agnes AI / 自定义 OpenAI 兼容的设置读写、连接测试、字段复核。
- `should_ai_review` 按置信度与必填字段触发；prompt 约束金额取原始总价、不编造。
- 默认 `enabled=False`，属"可选增强"，缺失不影响主流程。

---

## 6. 视图/界面层（`src/views/`，Tkinter）

主窗口 `main_window.py`：4 区块布局（顶部工具栏 + 左侧导航 + 右侧内容区 + 滚动画布），9 个导航模块，默认进仪表看板；自定义滚动/主题。`switch_view()` 对未实现页面有占位分支，但当前 9 项均有真实视图。

| 视图 | 实现状态 | 核心能力 |
|---|---|---|
| `dashboard_view.py`（仪表看板） | ✅ 真实统计聚合 | 多条件筛选 + 7 指标卡（合同数/已结算数/原始/动态/结算/确认产值/已付款）+ 2 环形图（履约/结算分布）+ 付款进度仪表盘；数据来自 `dashboard_service`（真实 SQL 聚合），图表 `tk.Canvas` 手绘 |
| `contract_master_view.py`（合同台账，75KB，最核心） | ✅ 真实深入 | 合同清单（排序/勾选/搜索）、详情（基础+金额汇总+附件树+OCR标记）、新建/修改对话框、批量识别导入、AI 复核设置、5 秒冷却高风险删除；对接 rollups/附件/识别/级联删除 |
| `contract_cross_view.py`（跨期分摊，41KB） | ✅ 真实完整 | 跨期主档同步(backfill)、分摊明细增删改查、ratio/manual 双模式、剩余额自动填充、完成度校验与超 100% 预警 |
| `contract_non_cross_view.py`（非跨期台账） | ✅ 真实，只读汇总 | 非跨期业务汇总视图（补充/变更/结算/产值/付款）；**无独立增删改入口**（数据由各业务台账写入，属设计定位，非缺失） |
| `contract_supplement_view.py`（补充合同） | ✅ 真实 | 清单+详情+新建/修改/删除；保存触发 `refresh_contract_rollups` |
| `contract_change_view.py`（变更签证） | ✅ 真实 | 清单+详情+新建/修改/删除；增减金额、审批状态、附件 |
| `contract_settlement_view.py`（结算） | ✅ 真实 | 清单+详情+新建/修改/删除；保存自动将主档结算状态同步为"已结算" |
| `contract_payment_view.py`（产值付款，40KB） | ✅ 真实严谨 | 清单+详情+新建/修改/删除；自动算批次号/累计值（双口径）；仅允许删"最后一次"付款；系统字段只读、手工字段可编辑有样式区分 |
| `export_center_view.py`（导出中心） | ✅ 真实（单数据集） | 多条件筛选（关键词语/项目/分期/跨期/履约/结算/签约日期区间）+ 字段多选 + 预览 + 导出 CSV；**数据集下拉目前写死仅"合同汇总"一项** |
| `search_view.py`（搜索） | ✅ 真实 | 关键词弹窗，列出匹配合同及金额汇总 |
| `upload_view.py`（上传对话框） | ⚠️ 游离早期入口 | 真实但**未被主窗口接线**；写 `related_table='unlinked_upload'`。主上传流程在 `contract_master_view` 内。疑为早期原型残留 |
| `date_picker.py` | ✅ 真实 | 自绘日历弹窗（无第三方依赖），被导出中心与合同主档对话框使用 |
| `ui_theme.py` | ✅ 真实完整 | iOS 风格 ttk 主题、按钮层级着色、横向滚动条自动隐藏、Treeview 列宽自适应 |

> ⚠️ 注意：`non_cross` 视图的"只读汇总"与 `export_center` 的"单数据集"均属已知定位/局限，不是缺陷。

---

## 7. 服务层 / 工具层 / 脚本

### 7.1 服务层 `src/services/`（UI 无关）— ✅ 真实（主要供 PySide6 侧）
- `dashboard_service.py`：聚合查询（指标/分布/进度）。
- `contract_service.py`：合同增删改查封装（含 `save_recognized_contract`），主要供 Qt 侧。
- `contract_deletion_service.py`：依赖感知的级联删除（事务 + 文件清理）。

### 7.2 工具层 `src/utils/export_utils.py` — ✅ 真实
- `export_dict_rows_to_csv`（UTF-8 BOM）、`export_treeview_to_csv`（导出当前 Treeview）、`export_selected_fields_to_csv`（按字段定义稳定列序导出）。

### 7.3 脚本 `scripts/`
| 文件 | 用途 | 状态 |
|---|---|---|
| `extract_pdf_text.mjs` | pdfjs-dist 从文本型 PDF 抽文本，经 stdout 返回 | ✅ 真实，被 recognizer 调用 |
| `ocr_images_windows.ps1` | Windows Runtime OCR 对 PNG 列表做中文 OCR | ✅ 真实，被 recognizer 在扫描 PDF 时调用（仅 Windows） |
| `validate_database.py` | 校验 schema：外键、必需表、字典数量、唯一索引 | ✅ 真实（⚠️ 仅校验 11 表，见 §4.4） |
| `seed_demo_data.py` | 生成演示数据（项目分期/合同/补充/变更/结算/付款/附件占位） | ✅ 真实，约 33KB |

---

## 8. Git 工作树状态（截至 2026-07-12，尚未提交）

> 当前分支 `main`，与 `origin/main` 同步；存在**一批未提交改动**，属于进行中的增量开发，尚未纳入提交历史。

### 8.1 已修改文件（28 个，约 +3596 / -386 行）

按主题归纳：

| 主题 | 涉及文件 | 改动量（示意） |
|---|---|---|
| 数据中枢增强 | `src/models/db_manager.py` | +438（表头级扩展） |
| 识别能力增强 | `src/models/contract_recognizer.py` | +223 |
| 合同主档 UI 大幅扩展 | `src/views/contract_master_view.py` | +1386 |
| 跨期分摊 UI 扩展 | `src/views/contract_cross_view.py` | +446 |
| 产值付款 UI 扩展 | `src/views/contract_payment_view.py` | +491 |
| 主窗口导航/框架 | `src/views/main_window.py` | +190 |
| 各业务台账 UI 微调 | `supplement`(+22)/`settlement`(+52)/`change`(+32)/`non_cross`(+3)/`project_period`(+3)/`search`(+3)/`export_center`(+16)/`ui_theme`(+60) | 中小 |
| 入口/文档/库表 | `main.py`(+49)/`README.md`(+29)/`db_schema.sql`(+24)/`.gitignore`(+1) | 中小 |
| 测试同步 | `test_contract_master_db`(+92)/`test_contract_payment_db`(+109)/`test_contract_recognizer`(+86)/`test_cross_contract_db`(+48)/`test_contract_settlement_db`(+33)/`test_rollups`(+6)/`test_supplement_db`(+2)/`test_attachment_manager`(+50)/`test_database_initialization`(+40) | 同步扩充 |

### 8.2 未跟踪（新增）文件 / 目录（14 项）

| 新增 | 说明 |
|---|---|
| `main_qt.py` | PySide6 原型入口（新增） |
| `requirements.txt` | `PySide6>=6.7,<7`（新增） |
| `src/qt_app/` | PySide6 新版 UI（MainWindow + DashboardPage + ContractPage，其余 8 模块占位） |
| `src/services/` | UI 无关服务层（dashboard/contract/deletion） |
| `src/views/dashboard_view.py` | 仪表看板视图（新增） |
| `src/models/ai_contract_reviewer.py` | 可选 AI 复核（新增） |
| `tests/test_ai_contract_reviewer.py` | AI 复核测试 |
| `tests/test_contract_deletion_service.py` | 级联删除测试 |
| `tests/test_cross_period_statistics.py` | 跨期统计测试 |
| `tests/test_dashboard_service.py` | 仪表盘服务测试 |
| `tests/test_qt_contract_model.py` | Qt 合同模型测试 |
| `启动PySide6原型.bat` | PySide6 启动快捷方式 |

### 8.3 结论
这批改动**实质上是一次较大的功能增量**：新增了 PySide6 并行 UI、UI 无关服务层、仪表看板、AI 复核、以及大量 Tkinter 视图与数据层的增强，并配套同步了测试。在正式交接/发版前，建议将这些改动整理为有意义的分组提交（如"add PySide6 prototype + services layer"、"enhance contract & cross views"、"sync tests"），并补齐 §4.4 的校验脚本不一致。

---

## 9. 测试与验证

### 9.1 测试覆盖（19 个测试文件）
- **业务数据层**（覆盖率高，约 70–80%）：`test_contract_master_db`、`test_contract_supplement_db`、`test_contract_change_db`、`test_contract_settlement_db`、`test_contract_payment_db`、`test_non_cross_contract_db`、`test_cross_contract_db`、`test_cross_period_statistics`、`test_contract_rollups`、`test_contract_recognizer`（28 个方法，覆盖抽取/OCR回退/金额/名称/甲方乙方/批量/规范化）、`test_attachment_manager`、`test_contract_deletion_service`、`test_database_initialization`、`test_ai_contract_reviewer`。
- **服务/工具/Qt**：`test_dashboard_service`、`test_export_utils`、`test_qt_contract_model`。
- **UI 逻辑片段**：`test_project_period_view`（少量逻辑/模型，tkinter 交互基本无自动化测试）。

### 9.2 验证命令（README 记录，最近一次 2026-07-09）
```bat
python scripts\validate_database.py          # 通过：11 表 + 24 字典（注：实为 schema 12 表，校验 11 表）
python -m unittest discover -s tests -v       # 通过：52 个测试全部成功
python -m compileall -q main.py src scripts tests   # 通过
```
> 注：README 的"52 个测试、11 表"是 2026-07-09 的快照；当前工作树已新增多个测试文件（§8.2），实际测试数已超过 52。建议重新跑一次验证并更新 README 数字。

---

## 10. 已固定的设计原则与关键不变量

（源自 `综合台账沟通接力说明_2026-07-03` 与 `数据库设计说明`，代码已落实）

1. **标识体系**：合同名称/编号只做检索展示，**不做唯一键**；内部统一用 `合同主ID / 分期ID / 台账记录ID / 文件ID`。
2. **跨期处理**：跨期合同按"主档(`contract_cross_master`) + 分摊明细(`contract_cross_allocation`) + 模式(`contract_cross_allocation_mode`)"建模，支持 ratio/manual 双分摊模式。
3. **金额口径**：动态合同额 = 原始额 + 补充(影响额) + 变更；结算额/确认产值/已付款由各子台账汇总（`refresh_contract_rollups`）。
4. **人工修正入口**：所有自动识别字段（编号/甲乙方/日期/金额）均保留人工可改入口；识别结果带置信度与 OCR 复核状态。
5. **枚举字典化**：状态类字段统一走 `dict_config`，避免散落硬编码。
6. **向后兼容迁移**：`DatabaseManager` 连接时自动增量迁移，不破坏已有业务数据。

---

## 11. 待固化 / 需关注事项

| 项 | 状态 | 说明 |
|---|---|---|
| **OCR 占位描述过时** | ⚠️ 文档与代码不符 | README「待确认事项」称"OCR 为上传后的提示占位"，实际 `contract_recognizer` 已是真实 docx/pdf 抽取 + Windows OCR 兜底 + 可选 AI 复核。**需更新 README。** |
| `validate_database` 漏表 | ⚠️ 缺陷 | 校验脚本只验 11 表，漏 `contract_cross_allocation_mode`（schema 12 表）。建议补齐。 |
| 业务状态/金额口径/跨期分摊规则/结算付款联动/汇总口径 | 🟡 待业务确认固化 | 当前实现已可用，但需按最终业务规则复核与固化（README「待确认事项」）。 |
| 导出中心多数据集 | 🟡 局限 | 目前仅"合同汇总"一种数据集；补充/变更等明细导出尚未实现。 |
| CSV 导出 Excel 复核 | 🟡 建议 | 已实现 UTF-8 BOM 基础导出，正式交付前建议用真实 Excel 复核中文编码/金额格式/字段顺序。 |
| `upload_view.UploadDialog` 游离 | 🟡 清理项 | 未被主窗口接线、写 `unlinked_upload`；与 `contract_master_view` 内主上传流程重复，建议统一或删除。 |
| PySide6 迁移度 | 🟡 进行中 | 仅"数据概览 + 合同台账"可用；其余 8 模块占位。生产仍以 Tkinter 为主。 |
| 前端 UI 自动化测试 | ⚪ 缺失 | 仅少量模型级测试，tkinter 控件交互靠人工回归。 |
| PyInstaller 打包 | 🟡 未强制 | 网络受限不主动装依赖；本机可手动打包（README 已给命令）。 |
| 工作树未提交改动 | 🟠 待整理 | 约 +3596/-386 行 + 14 新文件尚未提交（§8），建议分组提交并复核。 |

---

## 12. 后续建议（按优先级）

1. **立即可做（低风险）**：更新 README 的"OCR 占位"描述；补齐 `validate_database.py` 漏表；重新跑验证脚本并更新"52 测试/11 表"数字。
2. **整理工作树**：将 §8 的未提交改动分组成语义化提交。
3. **业务规则固化**：与业务方确认状态/金额口径/跨期分摊/结算付款联动/汇总口径，并以测试锁定（已有 `test_contract_rollups` 等可扩展）。
4. **导出增强**：扩展导出中心数据集（补充/变更/结算/付款明细）。
5. **PySide6 迁移推进**：按业务价值优先级将剩余 8 模块迁入 `qt_app/`，复用 `src/services/`；迁移完成后收敛 Tkinter 与 Qt 双入口。
6. **清理**：统一上传入口（移除游离 `upload_view` 或接入主流程）。
7. **可选**：补充前端 UI 自动化测试；评估 PyInstaller 正式打包与发布流程。

---

## 13. 快速定位索引（接手时优先读）

| 想了解 | 先看 |
|---|---|
| 数据怎么存、汇总怎么算 | `src/models/db_manager.py` |
| 合同文档识别 | `src/models/contract_recognizer.py` + `scripts/extract_pdf_text.mjs` + `scripts/ocr_images_windows.ps1` |
| 界面主框架/导航 | `src/views/main_window.py` |
| 最核心的合同台账 | `src/views/contract_master_view.py` |
| 跨期分摊逻辑 | `src/views/contract_cross_view.py` + `db_manager.refresh_cross_allocation_rollups` |
| 仪表盘/统计 | `src/services/dashboard_service.py` + `src/views/dashboard_view.py` |
| 导出 | `src/views/export_center_view.py` + `src/utils/export_utils.py` + `db_manager.build_contract_export_preview` |
| 表结构 | `db_schema.sql` |
| 测试 | `tests/` |

---

*本状态文档由代码与文档实测整理，若后续代码有实质更新，建议同步修订本文相关章节，尤其是 §8（工作树）、§9（验证数字）与 §11（待固化事项）。*
