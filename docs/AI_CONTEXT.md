# AI 项目入口

> AI 接手项目时必须首先阅读本文件，然后阅读 [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)。

## 项目简介

本地成本台账系统是面向 Windows 本地使用场景的 Python 桌面应用。正式端采用 Tkinter/ttkbootstrap + SQLite，围绕合同主档管理项目、项目分期、跨期分摊、补充、变更、结算、付款、附件、识别、导入导出和看板。

## 阅读顺序

1. 本文件：协作边界与关键入口。
2. [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)：当前阶段、技术决策与已知问题。
3. [README.md](README.md) 与任务关联的专题文档。
4. `main.py`、`src/`、`db_schema.sql`、`tests/`、`packaging/`：实现事实基线。

## 关键约束

- `contract_amount_origin` 的产品语义是签约金额；纳入成本金额 = 签约金额 - 不纳入成本金额。
- AI 修复只处理明显 OCR 异常；无法确认时清空或保留人工填写入口，不得猜测业务数据。
- Schema 迁移必须幂等，不得删除用户业务数据；运行数据、密钥、附件与真实样本不得提交。
- 单实例启动仅唤醒既有窗口，不得终止其他 Python 程序。
- `desktop.ini`、`temp_recover.py`、用户数据文件等非发布内容不得纳入提交。

## 自动维护

修改业务、Schema、服务接口、依赖或部署链路后，运行 `python scripts/update_project_docs.py`，并更新相应人工维护章节。自动区仅限 `AUTO GENERATED` 标记之间。
