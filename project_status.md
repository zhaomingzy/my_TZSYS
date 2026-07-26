# 地产成本台账管理系统 - 当前项目状态

最后更新：2026-07-16

> **历史快照**：本文保留用于追溯，不再作为当前开发基线。请从 [docs/README.md](docs/README.md) 和 [项目上下文](docs/10-项目上下文.md) 恢复当前状态，并实时执行 `git status --short`。

这份文档是项目恢复入口。切换到其他开发工具、上下文丢失或交接时，先读本文，再查看“当前未提交改动”和相关代码文件。

## 1. 当前结论

项目已是可运行的 Windows 桌面合同台账系统，正式版本使用 **Tkinter + SQLite**。合同主档是业务主线，合同识别、附件、跨期分摊、补充合同、变更签证、结算、付款、仪表看板、搜索与 CSV 导出均已有真实代码实现。

当前不是从零开发阶段，重点应放在：真实业务数据试用、跨期分摊规则确认、合同识别准确率优化、交付前整理提交与打包。

## 2. 启动与日常操作

| 场景 | 方式 |
|---|---|
| 正式启动 | 双击 `地产成本台账管理系统.lnk` |
| 调试启动 | `run.bat` 或 `python main.py` |
| PySide6 原型 | `python main_qt.py`，需先安装 `requirements.txt` |
| 启动错误日志 | `data/logs/startup-error.log` |

正式快捷方式已配置为通过本机 `pythonw.exe` 启动 `main.py`，不显示黑色控制台窗口。`run.bat` 保留给调试使用。

**项目操作约定：每次修改程序后，结束时关闭当前已打开的桌面程序，再重新打开，以便加载最新代码。**

## 3. 当前正式界面

正式入口是 [main.py](/D:/数据治理_by_codex/main.py)，主窗口是 [main_window.py](/D:/数据治理_by_codex/src/views/main_window.py)。程序默认最大化，右侧业务内容区支持整体横向/纵向滚动及鼠标滚轮；滚动条加宽。

左侧导航当前共有 11 个模块：

1. 仪表看板：项目/分期/状态口径下的合同数量、已结算数量、金额指标、状态分布和金额进度图。
2. 合同台账：核心主档，支持详情、附件、识别回填、批量识别导入、搜索、导出、人工编辑。
3. 跨期分摊：跨期合同的项目分期分摊分析，支持比例与手工金额分摊。
4. 补充合同。
5. 变更签证。
6. 结算台账。
7. 产值付款。
8. 导出中心。
9. 项目分期。
10. 使用说明：按模块查看用途、操作步骤、关键字段、结果说明和常见问题，并支持关键词检索。
11. 系统设置：管理本机识别开关、低置信度提醒、识别后人工复核提醒、AI 复核配置、默认导出目录，以及数据库和受管附件的备份/恢复。

“非跨期台账”已从正式导航移除。普通合同直接通过合同台账、仪表看板和导出中心管理；`contract_non_cross` 表及旧视图代码仅为历史兼容保留，当前不应作为新增功能入口。

顶部全局“批量识别导入”已移除；批量导入仅保留在“合同台账”模块内。

## 4. 关键业务规则

- 合同编号、合同名称只用于检索展示；内部关联使用合同 ID、项目分期 ID、台账记录 ID、附件 ID。
- 合同金额区分签约金额、不纳入成本金额和纳入成本金额；`contract_amount_origin` 为兼容字段名，产品语义是签约金额。
- 纳入成本金额 = 签约金额 - 不纳入成本金额；动态合同金额以纳入成本金额为基数叠加影响原金额的补充金额和变更金额。
- 子台账采用“**录入即生效**”规则：补充合同、变更签证、结算、产值付款不再在界面中登记审批状态。保存时自动写入完成态，汇总不再因为审批状态过滤记录。
- 录入结算记录后，合同主档自动标记为“已结算”；删除最后一条结算记录后恢复“未结算”。主档仍保留履约状态、结算状态，供管理和看板筛选使用。
- 跨期合同使用“跨期合同主档 + 分摊明细 + 分摊模式”建模。跨期合同归属虚拟“跨期”分期，实际统计按目标项目分期的分摊明细计算。
- 跨期分摊以纳入成本金额为成本统计基数，同时保留签约金额展示，并支持补充、变更、结算、申报、确认产值、已付款等金额字段按比例或手工分摊；未完成字段允许补录并有完成度提示。

## 5. 核心代码位置

| 关注点 | 首先查看 |
|---|---|
| 数据库、迁移、汇总、统计 | `src/models/db_manager.py` |
| 合同主档与识别导入 | `src/views/contract_master_view.py` |
| 跨期分摊 | `src/views/contract_cross_view.py` |
| 看板统计查询/页面 | `src/services/dashboard_service.py`、`src/views/dashboard_view.py` |
| DOCX/PDF 合同识别 | `src/models/contract_recognizer.py` |
| 可选 AI 识别复核 | `src/models/ai_contract_reviewer.py` |
| 附件受管存储 | `src/models/attachment_manager.py` |
| 导出 | `src/views/export_center_view.py`、`src/utils/export_utils.py` |
| 表结构 | `db_schema.sql` |
| 数据库结构校验 | `scripts/validate_database.py` |

## 6. 数据与技术结构

- 正式 GUI：Tkinter；并行存在 PySide6 原型，原型仅适合继续迁移试验，生产使用 Tkinter。
- 数据库：`data/ledger.db`，SQLite，启用外键；业务附件放在 `data/files/YYYYMMDD/`。
- Schema 当前定义 12 张表：项目分期、合同主档、非跨期兼容表、跨期主档、跨期分摊明细、跨期分摊模式、补充、变更、结算、付款、附件、字典。
- 合同识别支持 `.docx` 与 `.pdf`；旧 `.doc` 不支持。DOCX 采用 `python-docx` 与 XML 兜底，PDF 使用 `pdfjs-dist`，扫描件可在 Windows 下调用 OCR；AI 复核为可选且默认关闭。
- 本机行为设置保存于被 Git 忽略的 `data/app_settings.json`；AI 配置也只保存在本机。API Key 在设置页仅显示为“已配置（已脱敏）”，不得写入文档、日志、截图或交付包。

## 7. 当前 Git 状态

当前分支：`main`。

最近提交：

- `ecfa34d Add Qt dashboard and contract review workflows`
- `03d25d5 Expand contract ledger workflows`
- `87f2dca Update delivery README`

截至本次更新，工作区有 3 个业务代码/测试未提交文件；此外，`project_status.md` 本身也是本次新增的状态文档改动：

| 文件 | 当前修改内容 |
|---|---|
| `src/views/contract_cross_view.py` | 跨期分摊金额字段扩展、分摊完成度汇总、批量编辑未完成字段等增强。 |
| `src/views/contract_master_view.py` | 配合跨期合同/分摊流程的主档调整。 |
| `tests/test_cross_contract_db.py` | 上述跨期分摊增强的测试。 |

接手前务必先执行 `git status --short`；不要回退或覆盖这些未提交改动。

## 8. 验证命令

在项目根目录执行：

```bat
python scripts\validate_database.py
python -m unittest discover -s tests -v
python -m compileall -q main.py src scripts tests
```

验证应覆盖：数据库表和字典、合同主档汇总、跨期分摊、识别、附件、导出、各子台账 CRUD。

最近一次验证：2026-07-16，`unittest` 全量 **211 项通过**；数据库校验通过（当前校验脚本口径为 11 张表、25 条字典数据）；`compileall` 通过。

## 9. 已知事项与下一步

1. `scripts/validate_database.py` 当前只校验 11 张表，漏掉 `contract_cross_allocation_mode`；Schema 实际定义 12 张表。应补齐校验脚本。
2. `README.md` 的测试数量和 OCR “占位”表述已落后于实际代码；后续应同步更新。
3. `upload_view.py` 是早期独立上传入口，主窗口不再接线；当前推荐从合同台账或各子台账的附件入口操作，后续可清理该游离入口。
4. PySide6 原型只覆盖看板/合同台账等部分能力，其余模块仍以 Tkinter 为准；不要误把原型当作正式交付版。
5. 应尽快用真实合同批量试跑识别，记录合同编号、金额、甲乙方、日期的错误样本，再针对性完善规则。
6. 完成真实数据验证后，整理当前未提交的跨期分摊改动并建立清晰提交。

## 10. 给下一位开发者的恢复提示

从本文恢复后，按以下顺序操作：

1. 运行 `git status --short`，保护未提交改动。
2. 运行全量测试和数据库校验。
3. 用快捷方式启动 Tkinter 正式版，检查仪表看板、合同台账、跨期分摊。
4. 若修改程序，结束前关闭并重新打开桌面程序。
5. 对涉及金额汇总或跨期分摊的改动，必须补充数据库测试。
