# 变更记录

本文件记录项目的长期演进。自动工具仅维护“待发布”自动区域；已发布版本由人工归档，避免覆盖发布说明。

## [Unreleased]

<!-- AUTO GENERATED START -->
更新日期：2026-07-28

### 待发布变更摘要

- 内部接口或业务服务
- 桌面端功能或界面
- 工程化、依赖或交付链路
- 自动化测试

### 涉及文件

- `assets/app-icon.png`
- `assets/app.ico`
- `launch_desktop.ps1`
- `main.py`
- `packaging/app_version.py`
- `packaging/installer.iss`
- `packaging/ledger_app.spec`
- `packaging/version_info.txt`
- `requirements.txt`
- `scripts/build_release.ps1`
- `src/models/ai_contract_reviewer.py`
- `src/services/credential_store.py`
- `src/services/tray_controller.py`
- `src/services/windows_integration.py`
- `src/views/attachment_preview.py`
- `src/views/contract_change_view.py`
- `src/views/contract_master_view.py`
- `src/views/contract_selector.py`
- `src/views/contract_settlement_view.py`
- `src/views/contract_supplement_view.py`
- `src/views/main_window.py`
- `src/views/settings_view.py`
- `tests/test_ai_contract_reviewer.py`
- `tests/test_attachment_preview.py`
- `tests/test_contract_master_db.py`
- `tests/test_contract_supplement_db.py`
- `tests/test_windows_integration.py`

发布时请将本区内容人工整理到对应版本标题下；该动作不由脚本自动完成。
<!-- AUTO GENERATED END -->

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
