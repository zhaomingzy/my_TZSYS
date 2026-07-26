"""Searchable in-app guidance for the desktop ledger."""

import tkinter as tk
from tkinter import ttk


HELP_TOPICS = (
    {'category': '系统介绍', 'title': '系统介绍概览',
     'keywords': '系统介绍 系统概览 系统是干什么的 用途 合同管理 适用人员 业务流程 输入 输出 台账 统计', 'sections': (
        ('系统定位', '本系统是一套面向合同全过程管理的 Windows 本地台账工具，用于统一管理项目分期、合同主档、补充合同、变更签证、结算、产值付款及相关附件，重点解决合同资料分散、金额口径难统一、跨期归属复杂和导出整理工作量大的问题。'),
        ('适用人员', '适合合同管理、成本管理、工程管理、财务协同及项目管理人员使用。系统面向单机、本地数据管理场景，当前不是多人在线审批平台。'),
        ('核心业务主线', '先建立项目分期，再维护合同主档；补充、变更、结算和付款记录与合同主档关联，系统自动汇总动态合同金额、结算和付款数据。跨期合同通过分摊明细归属到实际目标分期。'),
        ('主要输入内容', '主要输入包括合同和子台账业务字段、DOCX/PDF/扫描件等合同附件、跨期分摊比例或手工金额，以及项目、分期和各类筛选条件。'),
        ('主要输出结果', '系统可形成合同全生命周期台账、项目和分期维度统计看板、动态金额与结算/产值/付款汇总、多条件和自选字段的 Excel，以及清单与关联附件打包文件。'),
        ('自动化能力', '支持合同附件识别、批量识别导入和可选 AI 辅助校核，并提供金额联动、结算状态同步、付款风险提醒和跨期分摊统计。自动化用于减少重复录入，合同编号、金额、甲乙方和日期等关键字段仍需人工确认。'),
        ('数据与安全', '业务数据和受管附件默认保存在本机。系统支持数据库完整性检查、数据与附件备份和恢复；AI API Key 存放在 Windows 凭据库，不进入业务数据库、普通配置、业务备份或交付材料。'),
        ('重要边界', '补充、变更、结算和产值付款采用“录入即生效”，系统当前不提供审批工作流。本系统是台账管理与分析工具，不替代正式合同审批、财务支付审批或法律审核；看板和导出结果取决于录入数据及当前筛选条件。'))},
    {'category': '快速开始', 'title': '首次使用', 'keywords': '开始 顺序 新手', 'page': 'project_period', 'sections': (
        ('推荐顺序', '先维护项目分期，再建立合同主档；随后录入补充、变更、结算和产值付款，最后通过看板与导出中心检查结果。'),
        ('第一步：建立项目分期', '进入“项目分期”，新增项目名称、分期名称、项目编码、分期编码和状态。项目编码与分期编码分别使用1～4位大写字母或数字；一个项目存在多个开发期时，应分别建立分期。'),
        ('第二步：建立合同主档', '进入“合同台账”，点击新增，选择项目分期并填写合同名称、编号、甲乙方、金额和日期。也可选择 Word/PDF 识别后逐项复核再保存。'),
        ('第三步：登记过程业务', '根据实际业务进入补充合同、变更签证、结算台账或产值付款。每条记录都必须先选择关联合同，系统会自动带出其项目分期。'),
        ('第四步：核对与输出', '在仪表看板核对数量和金额，在导出中心设置筛选条件及字段，先生成预览，确认口径后导出 Excel。'),
        ('重要提示', '合同编号和名称用于展示与检索，系统内部关联使用记录 ID。保存前请核对项目分期和合同归属，避免同名合同选错。'),)},
    {'category': '系统功能亮点', 'title': '系统功能亮点',
     'keywords': '亮点 全局搜索 扫描识别 AI 跨期 分摊 导出附件 看板 风险 备份 生命周期', 'sections': (
        ('全局搜索与快速定位', '顶部全局搜索可统一检索项目、分期、业务模块、系统设置和使用说明，并直接跳转到对应页面或说明章节。搜索用于定位和筛选，不会修改业务数据。'),
        ('附件识别与 AI 辅助校核', '支持从 DOCX、文本型 PDF 和扫描 PDF 中识别合同名称、编号、甲乙方、金额及日期等关键信息，并支持批量识别导入。本地结果不充分时可选用 AI 辅助校核；AI 只提供候选结果，仍需人工确认，API Key 保存在 Windows 凭据库。'),
        ('跨期合同精细化分摊', '支持合同跨项目分期管理。纳入成本金额、补充、变更、结算、申报、确认产值和付款等字段可分别采用比例或手工金额分摊，并提供未分摊金额和完成度提示；项目统计按目标分期归属。'),
        ('多口径组合导出', '支持按项目、分期、日期、合同主体、履约状态、结算状态和跨期属性等条件组合筛选，自选导出字段并先预览后生成 Excel。导出口径以系统提供的筛选条件和字段为准，不属于自定义公式引擎。'),
        ('清单与附件一并导出', '各业务台账可在导出清单时选择同时打包关联附件。结果包含格式化 Excel 和附件目录，并提示缺失的附件源文件；导出不会修改原台账或受管附件。'),
        ('合同全生命周期集中管理', '以合同主档为核心，关联项目分期、补充合同、变更签证、结算和产值付款。子台账金额自动汇总到合同主档；补充、变更、结算和付款采用“录入即生效”，无需额外维护审批状态。'),
        ('可视化经营看板', '按项目、分期和业务状态展示合同数量、动态金额、结算与付款进度及状态分布。指标和图表共用同一组筛选条件；看板只读，异常数据需回到原始台账核查。'),
        ('金额联动与风险提醒', '动态合同金额自动综合纳入成本金额、有效补充和变更金额；最终结算记录与合同结算状态自动联动；付款台账对接近或超过控制金额的记录提供醒目提示。'),
        ('受管附件与数据可追溯', '附件统一复制到受管目录，并通过记录 ID 与业务台账关联。支持附件预览、下载、删除及同名文件防冲突；删除合同或附件时会提示关联影响。'),
        ('本地化数据与安全维护', '正式版使用本机 SQLite 和受管附件目录，核心台账可离线使用。系统支持数据库完整性检查、数据库及附件备份，以及恢复前自动安全备份；AI 凭据不进入数据库、普通配置、业务备份、日志或交付包。'),
        ('识别质量分层控制', '支持控制自动识别、低置信度提醒和识别后人工复核标记。AI 服务不可用时仍保留本地识别和人工录入能力，不阻断台账基本操作。'))},
    {'category': '核心业务规则', 'title': '录入即生效与金额口径', 'keywords': '审批 生效 动态金额 规则', 'sections': (
        ('录入即生效', '补充合同、变更签证、结算和产值付款保存后即进入业务汇总。当前系统没有审批工作流，也不需要维护审批状态。'),
        ('动态合同金额', '无最终结算时，动态合同金额由纳入成本金额、影响原金额的补充合同金额和变更签证金额共同组成；存在最终结算时取最终结算金额。减少金额应录入负数。'),
        ('结算联动', '存在最终结算记录时合同主档自动标记为已结算；删除最后一条最终结算记录后会恢复相应状态。'),)},
    {'category': '各业务模块', 'title': '仪表看板', 'keywords': '统计 图表 筛选', 'page': 'dashboard', 'sections': (
        ('适用场景', '按项目、分期、履约状态和结算状态查看合同规模及金额进度。'), ('前置条件', '项目分期和合同主档已经录入。'),
        ('操作步骤', '选择筛选条件，查看使用同一筛选口径的指标和图表。'), ('关键字段', '项目名称、分期名称、履约状态、结算状态。'),
        ('指标解释', '合同数量按当前筛选范围内的合同主档计算；动态金额包含原合同、有效补充和变更；结算及付款金额来自对应子台账汇总。'),
        ('筛选方法', '项目、分期和状态条件可组合使用。顶部全局搜索在本页用于匹配项目或分期，选择建议项可快速缩小范围。'),
        ('保存后的影响', '本模块只读，不修改业务数据。'), ('常见问题与注意事项', '筛选后无数据时，先清除状态条件并检查项目分期归属。金额与预期不一致时，应回到合同及子台账核对原始记录，而不是直接修改看板。'))},
    {'category': '各业务模块', 'title': '合同台账', 'keywords': '主档 附件 识别 批量导入', 'page': 'contract', 'sections': (
        ('适用场景', '集中维护合同主档、受管附件和识别结果。'), ('前置条件', '先建立项目分期。'),
        ('人工新增步骤', '点击新增，选择项目分期，依次填写合同名称、编号、甲乙方、签订日期、履约日期、签约金额、不纳入成本金额、履约及结算属性；选择附件后保存。'),
        ('单份识别步骤', '在新增或编辑窗口选择 .docx/PDF 文件并执行识别。识别结果只负责回填候选值，查看识别摘要后逐项核对，再决定是否保存。'),
        ('批量导入步骤', '点击“批量识别导入”，先选择统一归属的项目分期，再选择多份文件。逐份查看成功或失败结果；缺少编号的记录需要后续人工补齐。'),
        ('关键字段', '合同编号、名称、项目分期、签约金额、不纳入成本金额、甲乙方和日期。'), ('保存后的影响', '主档成为补充、变更、结算和付款记录的关联基础。'),
        ('编辑与删除', '编辑合同不会自动改写子台账历史内容。删除合同时系统会统计关联记录；存在依赖时必须仔细确认级联影响和附件处理。'),
        ('常见问题与注意事项', 'AI 复核仅辅助识别，不代表审批或最终确认；金额、编号、甲乙方和日期必须人工核验。同名合同应结合编号、项目和分期判断。'))},
    {'category': '各业务模块', 'title': '跨期分摊', 'keywords': '跨期 比例 手工金额', 'page': 'cross', 'sections': (
        ('适用场景', '把跨期合同的金额按目标项目分期进行分析。'), ('前置条件', '合同已标记为跨期合同。'),
        ('建立跨期合同', '先在合同台账把合同标记为跨期。系统将其归入虚拟“跨期”分期，实际项目统计由分摊明细决定。'),
        ('比例分摊步骤', '为合同新增多个目标分期并填写比例。比例模式下，相应金额按比例计算；全部目标分期的比例通常应合计为 100%。'),
        ('手工金额步骤', '当某个分析字段不能按统一比例拆分时，将该字段切换为手工模式，再逐分期填写金额。正负变更金额应保留原符号。'),
        ('示例', '合同签约金额 1000 万元、不纳入成本金额 200 万元时，纳入成本金额为 800 万元；A 分期 60%、B 分期 40%，则分别分摊纳入成本 480 万元和 320 万元。'),
        ('关键字段', '目标项目分期、分摊比例、纳入成本金额、补充、变更、结算、申报、确认产值和付款。'),
        ('保存后的影响', '项目统计按分摊明细归属，不改变合同主档本身。'), ('常见问题与注意事项', '使用前核对分摊合计及未完成字段提示。'))},
    {'category': '各业务模块', 'title': '补充合同', 'keywords': '补充协议 原金额', 'page': 'supplement', 'sections': (
        ('适用场景', '登记补充协议及金额影响。'), ('前置条件', '关联合同已存在。'), ('操作步骤', '点击新增，搜索并确认关联合同，填写补充编号、名称、类型、金额、签订/生效日期、是否影响原金额，按需添加附件和备注后保存。'),
        ('关键字段', '补充编号、名称、金额、生效日期、是否影响原金额。'), ('保存后的影响', '影响原金额的记录立即参与动态合同金额。'),
        ('是否影响原金额', '选择“是”时补充金额计入动态合同金额；选择“否”时保留业务记录，但不改变动态金额。该选项应按合同管理口径确认。'),
        ('编辑与附件', '编辑时未选择新附件会保留已有主附件；如需删除附件，应在附件列表中单独操作。'),
        ('常见问题与注意事项', '录入即生效，无需登记审批状态。金额必须使用数字，日期按 YYYY-MM-DD 录入。'))},
    {'category': '各业务模块', 'title': '变更签证', 'keywords': '设计变更 工程签证 增减', 'page': 'change', 'sections': (
        ('适用场景', '记录设计变更或工程签证造成的金额增减。'), ('前置条件', '关联合同已存在。'), ('操作步骤', '点击新增，选择关联合同和变更类型，填写编号、名称、内容、金额、签署日期、附件及备注后保存。'),
        ('关键字段', '变更编号、类型、内容、金额和签署日期。'), ('保存后的影响', '变更金额立即参与动态合同金额。'),
        ('金额正负规则', '增加合同金额录入正数，减少合同金额录入负数，金额不确定时不要用备注替代金额字段。'),
        ('识别注意事项', '设计变更和工程签证使用不同字段称谓。识别无法确定类型时，应先人工选择类型，再核对编号、名称、内容和金额。'),
        ('常见问题与注意事项', '录入即生效，不存在审批流程。历史数据库字段不表示需要用户维护审批状态。'))},
    {'category': '各业务模块', 'title': '结算台账', 'keywords': '阶段结算 最终结算', 'page': 'settlement', 'sections': (
        ('适用场景', '登记阶段或最终结算资料。'), ('前置条件', '关联合同已存在。'), ('操作步骤', '点击新增，选择合同，填写结算编号、名称、类型、金额、日期、结算依据、附件和备注后保存。'),
        ('关键字段', '结算类型、金额、日期和依据。'), ('保存后的影响', '最终结算会联动合同主档结算状态。'),
        ('阶段与最终结算', '阶段结算可存在多条，用于过程记录；最终结算代表合同最终结算结果，同一合同只允许一条。'),
        ('删除影响', '删除最终结算后，系统会重新检查该合同剩余结算记录并同步合同主档状态。'),
        ('常见问题与注意事项', '保存最终结算提示重复时，应查找并编辑已有最终结算，不要改成阶段结算来绕过限制。录入即生效。'))},
    {'category': '各业务模块', 'title': '产值付款', 'keywords': '申请 确认产值 实际付款', 'page': 'payment', 'sections': (
        ('适用场景', '登记申请金额、确认产值和实际付款。'), ('前置条件', '关联合同已存在。'), ('操作步骤', '点击新增并选择合同，系统带出上期累计值和建议批次；填写本次申请、确认产值、付款日期、方式及备注后保存。'),
        ('关键字段', '本次申请金额、本次确认产值、付款日期和付款方式。'), ('保存后的影响', '立即汇总至合同主档和仪表看板。'),
        ('累计口径', '上期累计由该合同此前付款记录汇总，本次记录保存后形成新的累计。不要把累计金额重复填入“本次”字段。'),
        ('风险提示', '当申请、确认产值或付款接近或超过合同控制金额时，列表会显示提醒；提醒用于核查，不会自动修改记录。'),
        ('删除顺序', '为保护累计链路，通常只允许从最后一条记录开始删除。需要调整历史记录时优先使用编辑。'),
        ('常见问题与注意事项', '录入即生效，请在保存前确认累计与本次口径，金额不得为负数。'))},
    {'category': '各业务模块', 'title': '导出中心', 'keywords': 'Excel 字段 筛选', 'page': 'export_center', 'sections': (
        ('适用场景', '按筛选条件预览并导出合同汇总。'), ('前置条件', '已有合同数据。'), ('操作步骤', '设置项目/分期、日期、合同主体和状态条件；勾选导出字段；点击生成预览；核对记录数和列顺序后导出 Excel。'),
        ('关键字段', '项目分期、履约状态、结算状态和导出字段。'), ('保存后的影响', '只生成外部文件，不修改台账。'),
        ('默认目录', '可在系统设置中指定默认导出目录。目录为空或不可用时，系统会要求重新选择保存位置。'),
        ('字段与附件', '导出中心用于合同汇总字段；各台账的一键下载导出可按当前列表导出并选择是否打包附件。'),
        ('常见问题与注意事项', '导出结果严格使用当前筛选口径。结果为空时先生成预览并逐步清除筛选条件。'))},
    {'category': '各业务模块', 'title': '项目分期', 'keywords': '基础数据 项目 分期', 'page': 'project_period', 'sections': (
        ('适用场景', '维护合同归属的项目与分期基础信息。'), ('前置条件', '无。'), ('操作步骤', '点击新增，填写项目名称、分期名称、项目编码、分期编码和状态；保存后可在合同台账中选择。需要调整时先选中记录，再点击编辑。'),
        ('关键字段', '项目名称、分期名称、项目编码、分期编码和状态。'), ('保存后的影响', '供合同关联、自动编号、看板筛选和导出使用。'),
        ('编码与状态', '项目编码和分期编码分别只能使用1～4位大写字母或数字；同一项目编码下分期编码不得重复。历史不合规编码不会被静默截断，编辑保存时需要修正。虚拟跨期分期固定使用 KQ。'),
        ('删除限制', '已被合同或其他业务记录引用的项目分期不能直接删除，应先检查关联数据。系统生成的跨期虚拟分期不作为普通维护对象。'),
        ('常见问题与注意事项', '已有业务数据的项目分期应谨慎修改，尤其不要仅为显示效果随意更名。'))},
    {'category': '系统设置', 'title': '项目、分期与成本科目编码及自动合同编号',
     'keywords': '项目编码 分期编码 成本科目编码 合同编号 自动生成 顺序号 占位 补位 B001 规则变更', 'page': 'settings', 'sections': (
        ('两种编号模式', '“自动识别／手动填写”模式保留附件识别或人工录入的合同编号；“根据系统规则自动生成”模式会把编号框置为只读，并在保存时正式分配号码。识别和台账导入中的源编号在系统模式下不会写入正式编号。'),
        ('固定组合顺序', '编号段固定按“项目编码－分期编码－成本科目编码－自定义段1－自定义段2－顺序号”组合。各段可勾选，未启用或为空的段会跳过，段之间用短横线连接。'),
        ('成本科目编码', '土地成本、建安成本、管理费用、营销费用和财务费用默认分别为 TD、JA、GL、YX、CW。五个编码均为1～4位大写字母或数字且不能重复；合同所选成本科目决定编号中使用哪个科目编码。'),
        ('顺序号与示例', '顺序号在完整非顺序前缀内独立计数，从001开始；超过999后自动扩展为1000。设置页示例只展示格式，不会读取、分配或占用真实号码。合同新增页显示的预计号码也以最终保存时重新分配的结果为准。'),
        ('删除后占位与补位', '默认开启“删除合同后保留原序号占位”，删除001后下一份仍在历史最大号后继续。关闭后，仅在项目、分期、科目和自定义段完全相同的前缀内优先补最小已删除空号。切换策略不修改已有编号。'),
        ('规则变更批量更新', '修改已使用的项目、分期、科目编码、自定义段或勾选组合时，系统先提示受影响合同数量。确认后只重编系统生成的合同，并同步相关补充合同编号；手动或识别填写的合同不变。操作可能影响搜索、导出和外部引用，建议先备份。'),
        ('补充合同编号', '系统规则模式下，补充合同按原合同编号加“-B001”生成，同一原合同独立计数，超过999后扩展为B1000。删除的补充编号永久保留，不参与补空号；原合同重编号时补充编号同步更新并保留原顺序。'),
        ('冲突与安全', '规则变更会先检查系统合同之间以及与手动编号之间的冲突；发生冲突时整次数据库更新回滚。普通修改合同名称、金额或日期不会触发重编号。'))},
    {'category': '文件识别与AI复核', 'title': '识别、AI复核与人工确认', 'keywords': 'OCR API Key 外部服务', 'page': 'settings', 'sections': (
        ('处理顺序', '系统先执行本地文档或 OCR 识别，仅在启用且本地结果不充分时调用 AI 复核。'),
        ('人工责任', 'AI 结果只是候选修正，不代表审批或最终确认。金额、合同编号、甲乙方和日期必须人工核验。'),
        ('凭据安全', 'API Key 保存在当前 Windows 用户的凭据管理器，不进入业务数据库、说明文档、备份或交付包。识别文本可能发送至所选外部服务。'),
        ('为什么 API Key 输入框为空', '这是有意的安全设计。即使该服务商的 API Key 已成功保存，重新打开设置时输入框仍会保持空白，不会回显密钥明文。请查看输入框下方的“Windows 凭据库：已配置（已脱敏）”提示来确认是否已保存。'),
        ('保存、替换与保留', '首次配置或需要更换 Key 时，在 API Key 输入框输入新值并点击保存，新值会写入当前服务商的 Windows 凭据。输入框留空后点击保存，不会删除或覆盖已保存的 Key，而是继续沿用原有凭据。'),
        ('切换服务商', '阿里云百炼、Agnes AI 和 OpenAI 兼容自定义服务的 API Key 分别独立保存。切换服务商后输入框会保持空白，并显示该服务商自己的凭据状态；一个服务商的 Key 不会覆盖或删除另一个服务商的 Key。'),
        ('清除与恢复', '只有在系统设置中点击“清除凭据”并确认后，当前服务商的 API Key 才会被删除，同时 AI 复核会关闭。备份和恢复不会包含、覆盖或清除 Windows 凭据管理器中的 API Key。'),
        ('连接排查', '如 AI 连接失败，请依次确认已启用 AI 复核、当前服务商显示“已配置（已脱敏）”、模型名和 API 地址正确，再使用“测试连接”。即使 AI 不可用，本地 OCR 和人工录入仍可正常使用。'))},
    {'category': '文件识别与AI复核', 'title': '附件管理', 'keywords': '上传 预览 删除 文件 重名', 'page': 'contract', 'sections': (
        ('受管附件', '选择附件并保存业务记录后，系统会把文件复制到受管附件目录并建立数据库关联。保存完成后，不再依赖最初选择的外部文件路径。'),
        ('预览与打开', '先在附件列表选中文件，再执行预览。无法内嵌预览的格式仍可保留，可通过文件所在位置检查。'),
        ('替换与保留', '编辑记录时未选择新附件表示保留已有主附件；选择新文件后，保存状态提示会说明新增或替换结果。'),
        ('删除附件', '删除附件记录可能同时删除受管文件。操作前确认该文件无需保留，并在重要资料删除前完成外部备份。'),
        ('重名文件', '同名附件上传时系统会自动生成不冲突的文件名。不要直接在受管目录中改名或移动文件，否则数据库关联可能失效。'))},
    {'category': '数据安全、备份与恢复', 'title': '备份与恢复', 'keywords': '数据库 附件 覆盖 安全', 'page': 'settings', 'sections': (
        ('备份范围', '备份包含 SQLite 数据库和受管附件，不包含 AI API Key。'),
        ('执行备份', '进入系统设置，点击“备份数据与附件”，选择有足够空间的目标目录。系统会新建带时间戳的独立备份文件夹。'),
        ('检查备份', '备份完成后确认目录中存在 ledger.db；若系统已有附件，还应看到 files 文件夹。只复制数据库而遗漏附件并不是完整备份。'),
        ('恢复步骤', '选择有效备份后，系统先自动备份当前数据，再覆盖数据库和备份中包含的附件。'),
        ('恢复前检查', '恢复会替换当前业务数据。先核对备份日期与来源，完成正在编辑的内容，并确保没有其他程序同时使用数据库。'),
        ('重要提示', '恢复完成后必须重新启动软件。恢复不会覆盖 Windows 凭据库中的 AI Key。'))},
    {'category': '常见问题', 'title': '常见故障排查', 'keywords': '找不到 无数据 失败', 'sections': (
        ('找不到合同或分期', '清除筛选条件，核对项目分期状态和合同归属。'), ('附件无法预览', '检查原文件是否仍位于受管附件目录。'),
        ('识别失败', '确认文件为 .docx 或 PDF，并检查系统设置中的识别开关。'), ('AI连接失败', '检查服务商、模型、API地址和凭据状态；本地台账功能不受影响。'))},
    {'category': '常见问题', 'title': '金额或统计不一致', 'keywords': '汇总 动态金额 看板 跨期 不一致', 'sections': (
        ('先确认筛选范围', '看板和导出可能应用项目、分期、日期及状态条件。先清除筛选，再判断是否确有差异。'),
        ('核对动态金额', '检查签约金额、不纳入成本金额、补充合同的“是否影响原金额”和变更签证金额正负号。'),
        ('核对跨期合同', '跨期合同按目标分期的分摊明细统计。检查比例是否完整、字段是否使用手工模式，以及是否仍有未分摊金额。'),
        ('核对结算与付款', '阶段结算、最终结算、本次付款和累计付款是不同口径。不要把累计金额重复填入本次字段。'),
        ('仍无法定位', '记录合同编号、筛选条件和预期/实际金额，再复制脱敏诊断摘要辅助排查。'))},
    {'category': '常见问题', 'title': '无法保存、编辑或删除', 'keywords': '校验 外键 关联 删除失败 日期格式', 'sections': (
        ('无法保存', '检查必填字段、金额格式、日期格式和关联合同。日期使用 YYYY-MM-DD，金额字段不要输入单位或说明文字。'),
        ('无法选择合同', '确认合同主档已经保存，并使用合同编号、名称、项目或分期关键词搜索。'),
        ('无法删除', '记录可能被其他台账引用，或付款记录不是最后一条。根据提示处理依赖关系，不要直接操作数据库文件。'),
        ('编辑后未变化', '确认点击了保存而不是关闭窗口，并刷新列表。涉及汇总时返回合同台账或看板重新查看。'))},
    {'category': '常见问题', 'title': '导出与文件问题', 'keywords': 'Excel 空 文件夹 权限 附件打包', 'page': 'export_center', 'sections': (
        ('导出为空', '先生成预览；若预览为空，逐项清除筛选条件，重点检查日期范围和多选状态。'),
        ('无法写入文件', '确认目标目录存在且有写入权限，关闭 Excel 中正在打开的同名文件，再重新导出。'),
        ('字段缺失', '重新勾选所需字段并检查预览列顺序。导出中心与各台账的一键导出字段范围不同。'),
        ('附件未打包', '只有支持附件打包的台账导出入口才会生成附件目录，并且导出时需要选择包含附件。'))},
    {'category': '系统设置', 'title': '设置的作用范围', 'keywords': '偏好 配置 默认', 'page': 'settings', 'sections': (
        ('可配置内容', '识别提醒、AI服务、默认导出目录、备份恢复和系统诊断。'),
        ('不可配置内容', '审批流程、金额公式、跨期口径和业务状态字典不是用户设置项。'),
        ('恢复默认', '只重置非敏感本机偏好，不清除 API Key，也不修改历史业务数据。'))},
    {'category': '系统设置', 'title': 'AI服务配置步骤', 'keywords': '服务商 模型 地址 测试连接 凭据', 'page': 'settings', 'sections': (
        ('第一步：选择服务商', '选择预置服务商时系统给出推荐模型和 API 地址；选择自定义服务时，需要填写兼容接口地址和模型。'),
        ('第二步：填写凭据', '输入新 API Key 后点击保存或“替换凭据”。已保存的 Key 不会回显，留空保存不会覆盖原凭据。'),
        ('第三步：测试连接', '点击测试连接。成功只显示模型信息；失败时检查网络、凭据、模型和地址，不要把完整 Key 放入截图或文档。'),
        ('第四步：启用复核', '连接成功后勾选启用 AI 复核并保存。AI 只在本地识别不充分时调用。'),
        ('清除凭据', '点击“清除凭据”并确认后，当前服务商的 Key 从 Windows 凭据库删除，同时 AI 复核关闭。'))},
    {'category': '系统设置', 'title': '识别与诊断设置', 'keywords': '低置信度 人工复核 完整性 诊断', 'page': 'settings', 'sections': (
        ('合同识别开关', '关闭后，单份和批量识别入口会提示在系统设置中开启；人工维护台账不受影响。'),
        ('低置信度提醒', '开启后，对识别可信度不足的合同显示提醒，便于优先人工核查。'),
        ('默认人工复核', '开启后，识别导入的合同默认标记为待人工复核；这是识别质量确认，不是业务审批。'),
        ('数据库完整性检查', '执行 SQLite 只读完整性检查。显示正常代表数据库结构可读取，但不能替代定期备份和业务金额核对。'),
        ('脱敏诊断摘要', '复制运行环境、路径和配置状态，不包含 API Key。发送前仍应检查是否包含本单位敏感路径或业务名称。'))},
    {'category': '版本与规则变化', 'title': '当前规则', 'keywords': '版本 变化 审批', 'sections': (
        ('录入规则', '补充合同、变更签证、结算和产值付款已经统一为录入即生效。'),
        ('审批规则', '前台不提供审批状态维护；数据库中的历史兼容字段不代表审批工作流。'))},
)


def get_help_search_entries():
    """Expose stable toolbar targets for help topics and their individual sections."""
    entries = []
    for topic_index, topic in enumerate(HELP_TOPICS):
        entries.append({
            'kind': 'help', 'category': '使用说明', 'topic_index': topic_index,
            'label': f'使用说明 · {topic["title"]}', 'keywords': topic.get('keywords', ''),
            'detail': topic['category'], 'target_id': f'help.topic.{topic_index}',
        })
        for section_index, (heading, text) in enumerate(topic['sections']):
            entries.append({
                'kind': 'help', 'category': '使用说明', 'topic_index': topic_index,
                'section_index': section_index, 'label': f'使用说明 · {topic["title"]} · {heading}',
                'keywords': f'{topic.get("keywords", "")} {heading} {text}',
                'detail': topic['category'], 'target_id': f'help.topic.{topic_index}.section.{section_index}',
            })
    return entries


class HelpView:
    def __init__(self, parent, navigate=None):
        self.parent, self.navigate = parent, navigate
        self.query_var, self.current_index = tk.StringVar(), 0
        main = ttk.Frame(parent, padding=10); main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(1, weight=1); main.rowconfigure(1, weight=1)
        search = ttk.Frame(main); search.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 10))
        ttk.Label(search, text='查找说明:').pack(side=tk.LEFT)
        ttk.Entry(search, textvariable=self.query_var, width=38).pack(side=tk.LEFT, padx=8)
        ttk.Button(search, text='清除', command=lambda: self.query_var.set('')).pack(side=tk.LEFT)
        self.query_var.trace_add('write', lambda *_: self.refresh_list())
        self.tree = ttk.Treeview(main, columns=('title', 'category'), show='headings', height=18)
        self.tree.heading('title', text='主题'); self.tree.heading('category', text='分类')
        self.tree.column('title', width=170); self.tree.column('category', width=120)
        self.tree.grid(row=1, column=0, sticky='ns', padx=(0, 12)); self.tree.bind('<<TreeviewSelect>>', self.on_select)
        content = ttk.LabelFrame(main, text='操作指引', padding=16); content.grid(row=1, column=1, sticky='nsew')
        content.columnconfigure(0, weight=1); content.rowconfigure(1, weight=1)
        self.title_var = tk.StringVar(); ttk.Label(content, textvariable=self.title_var, style='PageTitle.TLabel').grid(row=0, column=0, sticky='w')
        self.body = tk.Text(content, wrap='word', relief='flat', background='#FFFFFF', font=('Segoe UI', 10), padx=4, pady=4)
        self.body.grid(row=1, column=0, sticky='nsew', pady=(12, 0))
        scrollbar = ttk.Scrollbar(content, command=self.body.yview)
        scrollbar.grid(row=1, column=1, sticky='ns', pady=(12, 0))
        self.body.configure(yscrollcommand=scrollbar.set)
        self.body.tag_configure('heading', font=('Segoe UI Semibold', 11), foreground='#17365D', spacing1=8, spacing3=4)
        self.body.tag_configure('highlight', background='#FFF2A8')
        self.goto_button = ttk.Button(content, text='前往该模块', command=self.go_to_page)
        self.goto_button.grid(row=2, column=0, sticky='e', pady=(10, 0)); self.current_page = None
        self.refresh_list()

    def searchable_text(self, topic):
        return ' '.join((topic['category'], topic['title'], topic.get('keywords', ''), *(text for pair in topic['sections'] for text in pair))).lower()

    def refresh_list(self):
        query = self.query_var.get().strip().lower(); self.tree.delete(*self.tree.get_children()); visible = []
        for index, topic in enumerate(HELP_TOPICS):
            if query and query not in self.searchable_text(topic): continue
            visible.append(index); self.tree.insert('', tk.END, iid=str(index), values=(topic['title'], topic['category']))
        if visible:
            selected = self.current_index if self.current_index in visible else visible[0]
            self.tree.selection_set(str(selected)); self.show_topic(selected)
        else: self.show_empty(query)

    def on_select(self, _event=None):
        if self.tree.selection(): self.show_topic(int(self.tree.selection()[0]))

    def show_topic(self, index):
        self.current_index = index; topic = HELP_TOPICS[index]; self.current_page = topic.get('page')
        self.title_var.set(topic['title']); self.body.configure(state=tk.NORMAL); self.body.delete('1.0', tk.END)
        for heading, text in topic['sections']:
            self.body.insert(tk.END, heading + '\n', 'heading'); self.body.insert(tk.END, text + '\n\n')
        query = self.query_var.get().strip()
        if query:
            start = '1.0'
            while True:
                pos = self.body.search(query, start, stopindex=tk.END, nocase=True)
                if not pos: break
                end = f'{pos}+{len(query)}c'; self.body.tag_add('highlight', pos, end); start = end
        self.body.configure(state=tk.DISABLED)
        self.goto_button.grid() if self.current_page and self.navigate else self.goto_button.grid_remove()

    def show_empty(self, query):
        self.current_page = None; self.title_var.set('未找到匹配说明'); self.goto_button.grid_remove()
        self.body.configure(state=tk.NORMAL); self.body.delete('1.0', tk.END)
        self.body.insert('1.0', f'没有找到“{query}”。可尝试：合同、分期、金额、识别、备份、审批。'); self.body.configure(state=tk.DISABLED)

    def go_to_page(self):
        if self.current_page and self.navigate: self.navigate(self.current_page)

    def locate_search_entry(self, entry, query=''):
        """Select a toolbar result and highlight its topic/section content."""
        topic_index = int(entry.get('topic_index', 0))
        self.current_index = topic_index
        if query:
            self.query_var.set(query)
        else:
            self.refresh_list()
        item_id = str(topic_index)
        if self.tree.exists(item_id):
            self.tree.selection_set(item_id)
            self.tree.focus(item_id)
            self.tree.see(item_id)
        self.show_topic(topic_index)
        section_index = entry.get('section_index')
        if section_index is not None:
            heading = HELP_TOPICS[topic_index]['sections'][int(section_index)][0]
            position = self.body.search(heading, '1.0', stopindex=tk.END, nocase=True)
            if position:
                self.body.see(position)
