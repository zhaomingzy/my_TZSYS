# 变更记录

本文件记录项目的长期演进。自动工具仅维护“待发布”自动区域；已发布版本由人工归档，避免覆盖发布说明。

## [Unreleased]

<!-- AUTO GENERATED START -->
更新日期：2026-07-26

### 待发布变更摘要

- 数据库模型或迁移实现
- 内部接口或业务服务
- 桌面端功能或界面
- 工程化、依赖或交付链路
- 自动化测试

### 涉及文件

- `README.md`
- `assets/app-icon.png`
- `assets/app.ico`
- `db_schema.sql`
- `main.py`
- `packaging/app_version.py`
- `packaging/installer.iss`
- `packaging/ledger_app.spec`
- `packaging/version_info.txt`
- `scripts/build_release.ps1`
- `src/models/db_manager.py`
- `src/services/contract_similarity.py`
- `src/services/credential_store.py`
- `src/services/project_period_migration.py`
- `src/views/contract_change_view.py`
- `src/views/contract_cross_view.py`
- `src/views/contract_master_view.py`
- `src/views/contract_payment_view.py`
- `src/views/contract_settlement_view.py`
- `src/views/contract_similarity_review.py`
- `src/views/contract_supplement_view.py`
- `src/views/dashboard_canvas.py`
- `src/views/ledger_export.py`
- `src/views/main_window.py`
- `src/views/project_period_view.py`
- `src/views/settings_view.py`
- `src/views/ui_theme.py`
- `tests/test_contract_master_db.py`
- `tests/test_contract_settlement_db.py`
- `tests/test_contract_similarity.py`
- `tests/test_dashboard_html.py`
- `tests/test_project_hierarchy.py`
- `tests/test_project_period_migration.py`
- `tests/test_project_period_view.py`
- `tests/test_treeview_interactions.py`

发布时请将本区内容人工整理到对应版本标题下；该动作不由脚本自动完成。
<!-- AUTO GENERATED END -->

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
