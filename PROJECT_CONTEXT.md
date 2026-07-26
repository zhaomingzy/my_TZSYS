# 项目核心上下文

> AI 与新开发者的第二阅读入口。详细专题内容位于 `docs/`，其中 [docs/10-项目上下文.md](docs/10-项目上下文.md) 是持续维护的详细上下文。

## 项目简介

地产成本综合台账管理系统是基于 Python 的 Windows 单机桌面应用，围绕合同主档及其下游成本台账提供本地化管理能力。

## 当前开发阶段

当前处于 V1.x 单机交付与能力完善阶段：Tkinter/ttkbootstrap 为正式交付界面，PySide6 为复用同一 SQLite 数据库的并行原型。

## 已完成内容

已交付项目分期、合同主档、跨期分摊、补充合同、变更签证、结算、付款、附件、识别导入、查询、导出、看板、设置、备份恢复、数据库校验、单元测试及 Windows 打包链路。

## 当前开发内容

本阶段建立项目知识库自动维护机制：文档中心、AI 接管入口、变更记录、可追踪自动区域及提交前 Git 钩子。

近期业务口径已调整：合同原始金额的产品名称统一为“签约金额”；新增“不纳入成本金额”，纳入成本金额按“签约金额 - 不纳入成本金额”派生，动态合同金额和跨期成本分摊以纳入成本金额为基础。`contract_amount_origin` 作为数据库兼容键保留。

## 技术决策与原因

- Tkinter + ttkbootstrap：当前正式交付链路成熟，适合 Windows 本地桌面应用。
- SQLite：便于单机离线部署、备份和升级；演进到多人协作时需迁移到服务端数据库。
- `db_schema.sql` + `DatabaseManager` 兼容迁移：新库可初始化，旧库升级不应删除业务数据。
- 文档自动区与人工区分离：自动索引可复现，业务判断和发布结论不被脚本覆盖。

## 已知问题

- 真实脱敏样本上的 OCR/AI 识别准确率尚需建立验收基线。
- 跨期分摊、金额口径、结算付款联动规则仍需业务最终确认。
- PySide6 是否替代 Tkinter 尚未决策。

## 后续规划

优先完成真实业务规则验收、发布稳定性和数据一致性；后续按明确需求演进权限系统、多用户、局域网/云端部署与数据库升级。

## 自动维护区域

<!-- AUTO GENERATED START -->
以下信息由工具生成，帮助 AI 判断当前代码基线；业务判断以人工维护章节为准。

- 当前 Git 基线：`e037a72`
- Python 源文件：88 个
- 数据表：13 张（来自 `db_schema.sql`）
- 待提交业务相关文件：33 个

最近变更摘要：
- `README.md`
- `db_schema.sql`
- `packaging/installer.iss`
- `packaging/ledger_app.spec`
- `packaging/version_info.txt`
- `project_status.md`
- `scripts/build_release.ps1`
- `src/models/contract_recognizer.py`
- `src/models/db_manager.py`
- `src/qt_app/window.py`
- `src/services/contract_service.py`
- `src/services/dashboard_service.py`
- `src/views/contract_change_view.py`
- `src/views/contract_cross_view.py`
- `src/views/contract_master_view.py`
- `src/views/contract_non_cross_view.py`
- `src/views/contract_payment_view.py`
- `src/views/contract_settlement_view.py`
- `src/views/contract_supplement_view.py`
- `src/views/dashboard_html.py`
<!-- AUTO GENERATED END -->
