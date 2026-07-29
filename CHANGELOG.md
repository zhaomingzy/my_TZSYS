# 变更记录

本文件记录项目的长期演进。自动工具仅维护“待发布”自动区域；已发布版本由人工归档，避免覆盖发布说明。

## [Unreleased]

<!-- AUTO GENERATED START -->
更新日期：2026-07-29

### 待发布变更摘要

- 数据库模型或迁移实现
- 内部接口或业务服务
- 桌面端功能或界面
- 工程化、依赖或交付链路
- 自动化测试

### 涉及文件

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
- `src/services/tray_controller.py`
- `src/views/attachment_preview.py`
- `src/views/contract_change_view.py`
- `src/views/contract_cross_view.py`
- `src/views/contract_master_view.py`
- `src/views/contract_non_cross_view.py`
- `src/views/contract_payment_view.py`
- `src/views/contract_settlement_view.py`
- `src/views/contract_similarity_review.py`
- `src/views/contract_supplement_view.py`
- `src/views/dashboard_view.py`
- `src/views/dialog_positioning.py`
- `src/views/ledger_export.py`
- `src/views/ledger_import.py`
- `src/views/main_window.py`
- `src/views/project_period_view.py`
- `src/views/search_view.py`
- `src/views/settings_view.py`
- `src/views/upload_view.py`
- `tests/test_app_settings.py`
- `tests/test_contract_deletion_service.py`
- `tests/test_database_initialization.py`
- `tests/test_dialog_positioning.py`
- `tests/test_non_cross_contract_db.py`
- `tests/test_project_period_migration.py`
- `tests/test_windows_integration.py`

发布时请将本区内容人工整理到对应版本标题下；该动作不由脚本自动完成。
<!-- AUTO GENERATED END -->

## [1.3.5] - 2026-07-29

状态：待发布构建验证。

### 修改

- 知识库完整内容统一归档至 `docs/`，根目录保留 AI 与项目上下文入口；根目录 `CHANGELOG.md` 继续作为唯一正式版本记录。
- 移除废弃的非跨期投影表与旧页面，统一主合同台账入口并优化对话框与桌面运行行为。

## [1.3.4] - 2026-07-28

状态：待发布构建验证。

### 修改

- 统一应用、构建、安装器、知识库与 AI 接管入口版本标识为 V1.3.4 / 1.3.4.0。
- 缺少可选 `pystray` 依赖时，系统托盘功能安全降级，不再阻断桌面端启动。

## [1.3.1] - 2026-07-28

状态：待发布构建验证。

### 新增

- Windows 单实例唤醒、系统托盘和新的应用图标资源。
- 批量识别的保守 AI 字段修复、可编辑全屏预览与附件导入选择。

### 修改

- 附件预览窗口复用并适配高分辨率显示；优化合同及子台账附件预览入口。
- 启动脚本不再终止其他 Python 进程，改为唤醒已有应用实例。
- 统一运行、构建、安装器和 Windows 文件版本为 V1.3.1 / 1.3.1.0。

## [1.3.0] - 2026-07-26

状态：待发布构建验证。

### 新增

- 项目主数据、项目—分期层级迁移及面积指标余额校验。
- 合同相似度复核与批量识别预览。

### 修改

- 优化合同、结算、付款、补充、变更、跨期台账交互与导出。
- 统一构建、安装器和 Windows 文件版本为 V1.3.0 / 1.3.0.0。

## [1.2.2] - 2026-07-26

状态：待发布构建验证。

### 新增

- 原生高 DPI 仪表看板，支持指标与状态分布下钻、合同明细查看和 Excel 导出。
- 合同导入重复检测，以及台账列宽拖拽和单元格全文悬停提示。

### 修改

- 统一签约金额、不纳入成本金额、纳入成本金额的业务口径。
- 统一应用、打包、安装器和 Windows 文件版本标识为 V1.2.2 / 1.2.2.0。

## 已发布版本

- 暂无人工归档的发布记录。
