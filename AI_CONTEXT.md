# AI 项目入口

## 项目简介

本地成本台账系统（当前 V1.3.4）是面向 Windows 本地使用场景的桌面应用，以合同主档为主线管理项目、项目分期、跨期分摊、补充合同、变更签证、结算、付款、附件、识别、导入导出与统计看板。

## 项目目标

在不破坏既有单机业务能力的前提下，持续提升台账准确性、可追溯性、交付稳定性，以及未来向多用户、局域网和云端演进的可行性。

## AI 阅读顺序

1. 先阅读本文件，了解入口与协作约束。
2. 再阅读 [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)，获取当前阶段、技术决策、已知问题与近期工作。
3. 按任务阅读 [docs/README.md](docs/README.md) 中对应专题文档。
4. 以 `main.py`、`src/`、`db_schema.sql`、`tests/` 和打包脚本作为实现事实基线；文档与代码冲突时，以可运行代码和测试为准。

## 核心位置

- 正式入口：`main.py`；并行 PySide6 原型：`main_qt.py`
- 业务页面：`src/views/`；服务层：`src/services/`；模型与数据库：`src/models/`
- 数据结构：`db_schema.sql`；测试：`tests/`；构建：`packaging/` 与 `scripts/build_release.ps1`
- 知识库维护工具：`scripts/update_project_docs.py`
- Windows 集成：`src/services/windows_integration.py`、`src/services/tray_controller.py`；启动脚本：`launch_desktop.ps1`
- V1.3.4 重点：`src/models/ai_contract_reviewer.py` 的批量识别保守 AI 修复，以及 `src/views/contract_master_view.py` 的可编辑批量预览与附件导入选择。

## 开发注意事项

- 不直接删除或重建用户数据库；`data/` 中的运行数据不提交 Git。
- 不将 API Key、附件、业务数据或脱敏前样本写入代码、文档、日志或发布包。
- 修改 Schema、服务接口、模块边界、依赖或部署链路时，运行知识库维护脚本并补充相关人工说明。
- 自动内容仅位于 `AUTO GENERATED` 标记之间；不要在标记内手工编辑。
- 金额口径：`contract_amount_origin` 为兼容字段，产品含义是“签约金额”；纳入成本金额 = 签约金额 - 不纳入成本金额。
- AI 修复只处理明显 OCR 异常；不确定时必须保留或清空字段，不能猜测业务数据。
- 单实例逻辑会唤醒既有窗口；不得通过启动脚本或维护操作终止其他 Python 程序。
- 当前工作区可能含用户数据删除、`desktop.ini` 与 `temp_recover.py` 等非发布内容；每次提交前都必须显式排除并重新检查 `git status --short`。

## 当前重点任务

维护并验证 V1.3.4 的批量识别修复、附件预览、托盘和单实例行为；持续补齐业务规则与真实样本验收基线；在需求明确后再推进权限、多用户、局域网或云端部署。
