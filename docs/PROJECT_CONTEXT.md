# 项目核心上下文

> AI 与新开发者的第二阅读入口；详细实现说明见 [10-项目上下文.md](10-项目上下文.md)。

## 当前阶段

项目处于 V1.x 单机交付与稳定性完善阶段。Tkinter/ttkbootstrap 为正式交付端，PySide6 为并行原型。当前重点是合同台账统一、项目分期主数据、运行稳定性、文档自动维护及真实业务规则验收。

## 技术决策

- SQLite 用于单机离线部署；未来多人协作需重新设计服务端数据库、权限和并发模型。
- `db_schema.sql` 创建新库，`DatabaseManager` 执行兼容迁移；迁移必须保留业务数据并有自动化测试。
- 文档区分人工章节与自动生成区；根目录仅保留入口文件，完整知识库集中在 `docs/`。

## 已知风险

- OCR/AI 识别、金额与跨期分摊规则仍需真实脱敏样本验收。
- 删除已废弃的非跨期投影表前，需确认本地历史库迁移和备份策略。
- Windows 系统托盘依赖在源码环境可安全降级，正式安装包仍须打包依赖。

## 自动维护区域

<!-- AUTO GENERATED START -->
以下信息由工具生成，帮助 AI 判断当前代码基线；业务判断以人工维护章节为准。

- 当前 Git 基线：`cf86686`
- Python 源文件：100 个
- 数据表：13 张（来自 `db_schema.sql`）
- 待提交业务相关文件：46 个

最近变更摘要：
- `.gitignore`
- `README.md`
- `db_schema.sql`
- `main.py`
- `packaging/app_version.py`
- `packaging/installer.iss`
- `packaging/version_info.txt`
- `project_status.md`
- `requirements.txt`
- `scripts/build_release.ps1`
- `scripts/run_auto_tests.py`
- `scripts/run_user_workflow_tests.py`
- `scripts/seed_demo_data.py`
- `scripts/validate_database.py`
- `src/models/db_manager.py`
- `src/qt_app/window.py`
- `src/services/app_settings.py`
- `src/services/contract_deletion_service.py`
- `src/services/credential_store.py`
- `src/services/project_period_migration.py`
<!-- AUTO GENERATED END -->
