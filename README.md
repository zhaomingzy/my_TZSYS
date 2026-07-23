# 地产成本台账管理系统

这是一个基于 Python、Tkinter、SQLite 的 Windows 桌面应用，用于管理地产项目地产成本台账数据。当前版本围绕合同主档、项目分期、附件、跨期分摊、补充合同、变更签证、结算、产值付款、搜索和导出建立了本地数据结构和桌面操作界面。

## 项目文档

产品、架构、数据库、模块、接口、代码索引、部署、开发规范、待办、项目上下文和安装包设计统一维护在 [docs/README.md](docs/README.md)。根目录中的早期设计资料继续保留，但如与当前实现冲突，以文档中心标注的源码与测试基线为准。

## 运行方式

推荐在 Windows 环境双击项目根目录中的快捷方式：

```text
地产成本台账管理系统.lnk
```

快捷方式通过 `pythonw.exe` 启动正式 Tkinter 界面，不显示控制台窗口。

开发和故障排查时可使用带控制台输出的调试入口：

```bat
run.bat
```

也可以在项目根目录直接执行：

```bat
python main.py
```

## PySide6 原型界面

保留原有 Tkinter 入口的同时，项目提供了一套并行的 PySide6 原型界面，包含数据概览、合同台账、合同编辑和批量识别导入：

```bat
python -m pip install -r requirements.txt
python main_qt.py
```

该原型复用同一份 `data/ledger.db`；其他业务模块会显示迁移提示，请继续使用 Tkinter 版本处理。

首次启动时，程序会自动创建 `data/ledger.db` 并按 `db_schema.sql` 初始化表结构与基础字典数据。

## 目录结构

```text
.
├── main.py                         应用入口
├── run.bat                         Windows 控制台调试脚本
├── 地产成本台账管理系统.lnk            Windows 无控制台启动快捷方式
├── db_schema.sql                   SQLite 建表和初始化字典脚本
├── data/                           本地数据库和上传文件目录
├── scripts/
│   └── validate_database.py        数据库结构与种子数据校验脚本
├── src/
│   ├── models/                     数据库与附件管理
│   ├── views/                      Tkinter 页面
│   └── utils/                      导出等工具模块
└── tests/                          单元测试
```

## 数据库说明

- 默认数据库路径：`data/ledger.db`
- 数据库文件、SQLite WAL/SHM 临时文件和上传附件不提交到 Git。
- `DatabaseManager` 会在连接数据库时执行初始化或兼容迁移，不会删除已有业务数据。
- 若需要全新空库，可在确认备份后手动移走旧的 `data/ledger.db`，再启动程序自动重建。

## 测试与验证

交付前建议在项目根目录执行以下命令：

```bat
python scripts\validate_database.py
python -m unittest discover -s tests -v
python -m compileall -q main.py src scripts tests
```

最近一次本地验证结果，执行日期：2026-07-22。

- `python scripts\validate_database.py`：通过，校验器当前覆盖 11 张核心表与 25 条字典数据；Schema 另含 2 张未纳入校验的表，已列入项目待办。
- `python -m unittest discover -s tests -v`：通过，269 个测试全部成功。
- `python -m compileall -q main.py src scripts tests`：通过，Python 源文件可编译。

## 已接入模块

- 项目分期台账
- 合同主档台账
- 附件上传与附件记录
- 跨期合同分摊与分析明细
- 补充合同台账
- 变更签证台账
- 结算台账
- 产值付款台账
- 合同汇总金额刷新
- 合同搜索结果窗口
- 合同主档 CSV 导出
- 当前列表 CSV 导出
- 数据库初始化、字典数据校验和单元测试

## 待确认事项

- DOCX、文本 PDF、扫描 PDF OCR 和可选 AI 复核已有实现，仍需用真实脱敏样本建立准确率基线。
- 业务状态、金额口径、跨期分摊规则、结算/付款联动规则和汇总口径仍需按最终业务确认继续固化。
- CSV 导出已实现基础能力，正式交付前建议用用户实际 Excel 环境复核中文编码、金额格式和字段顺序。

## 打包说明

正式交付采用 PyInstaller `onedir` 加 Inno Setup。源码运行时数据仍位于项目的 `data`；打包运行时数据库、附件、日志和设置位于：

```text
C:\ProgramData\地产成本台账管理系统
```

构建前将可再分发依赖放入（该目录不会提交 Git）：

```text
packaging/vendor/node.exe
packaging/vendor/node_modules/pdfjs-dist/
packaging/vendor/poppler/Library/bin/
```

然后安装固定版本的构建依赖并执行：

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File scripts\build_release.ps1 -Version 1.1.0
```

脚本会重新生成脱敏演示库、构建目录包和安装包，并在 `release` 中生成便携 ZIP、安装程序及 SHA-256 文件。若开发机尚未安装 Inno Setup，可加 `-SkipInstaller` 仅验证 PyInstaller 目录包。

打包后重点验证：

- 首次启动仅在数据库不存在时部署演示库，覆盖升级不覆盖业务数据。
- 页面导航、增删改查、附件上传路径均正常。
- Node、pdfjs-dist、Poppler 和 OCR 脚本均从安装包资源目录加载。
- 卸载和重新安装后 ProgramData 中的数据库、附件及设置仍保留。

## 注意事项

- 不要提交 `data/ledger.db` 或上传附件，这些属于本地运行数据。
- 不要直接删除生产或试运行数据库；如需重建，请先备份。
- 中文文档和源码按 UTF-8 保存；在旧版 PowerShell 中若直接 `Get-Content` 出现乱码，可使用 `Get-Content -Encoding UTF8` 查看。
