# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.5] - 2027-01-01

> 探索期阶段包（仅本地构建，暂不对外发布）：项目仍处于功能探索期，本版本是阶段可用快照；本轮只构建包含 OCR 的普通 Windows 包，不同步 Agent 完整版，也不扩新功能。

### Added

- **数据备份与恢复**：新增 `backup.py` 与设置页「导出备份… / 导入备份…」。备份 ZIP 含 `manifest.json`、有效题库 `banks/*.json`、SQLite 在线备份快照 `history.db` 与脱敏后的 `settings.json`（API Key 永不写入）；恢复前自动在数据目录下 `backups/` 创建安全备份，校验 manifest / 路径 / 题库 / SQLite 完整性后原子替换；损坏或非法备份不会改动现有数据。
- **审校批量操作**：题目列表支持 Ctrl / Shift 多选与「全选当前列表」；支持批量修改章节、批量修改题型（转换前确认风险）与批量确认建议提示（自动跳过仍有内容问题的题目）。
- **诊断信息导出**：新增 `support.py`，导出应用版本 / 平台 / 题库与历史统计 / 设置摘要 / 日志末尾，自动隐藏 API Key、Authorization、Bearer 与 `sk-*` 字符串。
- **学习侧收尾**：错题本支持按题干 / 题库 / 章节 / 选项 / 答案搜索；历史记录支持按题库 / 模式 / 日期搜索；设置页「清空学习记录…」可清空刷题历史、错题与主观题进度（保留题库与设置，清空前自动备份；若备份失败、不可读或缺少 `history.db`，则中止清空并提示错误）。
- **高数出题练习（试点）**：新增 `generator.py` 与 `generator_page.py`（侧边栏「出题练习」）。使用确定性模板生成单项选择题：极限（有理式 0/0 型、x→∞ 有理式）、导数与微分（多项式求导、切线斜率）、定积分（多项式定积分）；每题给出可验证的正确答案与解析，不调用 AI。支持知识点筛选、1–30 题随机预览、直接开始快速练习（自动判分并进入历史 / 错题本）以及「保存为题库…」加入本地题库。

### Changed

- **版本收口与阶段定位**：`pyproject.toml`、`lazyquiz.__version__`、Windows 版本资源、示例题库 `generator` 与文档统一为 **1.0.5**；包元数据 Development Status 调整为 Beta，以反映项目仍处功能探索期、本包是阶段可用快照的定位。本轮只构建普通 Windows 包（含 OCR），不发布 Agent 完整版或其它分档包。

### Fixed

- **失效 DOCX 关系导致崩溃**：Word 文件关系表里存在指向缺失部件的内部关系（如 `Target="../NULL"`）时，`read_docx` 会清理无效关系后重试，并生成一条 `reader_warning` 提示；真实样本《马克思主义基本原理》题库（无答案）从直接崩溃变为正常读取 150 题。
- **同段全角选项与答案后解析无法识别**：支持 `1．题干（ ）。A．… B．… C．… D．…` 与 `【答案】B。解析…` 格式；真实样本《金融学拓展题库（含答案）》从 8 题有答案 / 126 条提示改善为 **62/62 题有答案、0 条提示**。
- **编程题分部与跨章参考卡**：识别 `第X部分 … 编程题汇总` 分部，客观题解析器在分部内保持跳过状态（跨子章节），参考卡提取器按子章节生成 `reference/编程题` 卡片并保留代码换行；真实样本 `Java习题汇总.docx` 从 144 题混入 37 道伪客观题（86 条提示）改善为 **107 道客观题 + 37 张编程参考卡、0 条提示**。同时修复选项行中 `int d)` 这类小写变量被误当选项标记、以及 `【答案】B（提示…）` 括号备注无法解析的问题。
- **金融学 A–E 卷分卷答案解析**：试卷标题（`《金融学》期末考试（闭卷）试卷A`）作为章节作用域；支持 `参考答案与评分要点` 标题、`一、单项选择题：1. B 2. A（每小题 3 分）` 这类带题型前缀与分值备注的同组答案行；填空题按行解析并配对为 `cloze` 卡答案，计算 / 综合题答案段落按题号配对为 `reference` 卡参考答案；真实样本 **80 题全部有答案、0 条提示**（25 单选 + 25 填空 + 30 对照卡）。
- **PDF 乱码文字层回退 OCR**：新增 `_is_garbled_text()` 检测异常控制字符 / `½¾¹»` 等字体映射乱码；OCR 开启且可用时对乱码页渲染后 OCR，OCR 关闭或失败时丢弃乱码文本并给出可读提示（不再把 229 道乱码题送入审校）。`马原题库1.pdf` 的 22 个乱码页会被识别；扫描版 `马原题库丨云大集市(1).pdf` 仍走整页 OCR。
- **复习提纲定义行过滤**：过滤 `1．货币：从商品世界…` 这类编号名词解释行，同时保留 `马克思说：“……”` 这类带引号的客观题题干；真实样本 `金融学复习重点与题库 (1).docx` 从 194 题 / 168 条提示收敛为 **130 条、40 条警告**。当时遗留：40 条警告来自第十三章 20 道简答题各产生 `too_few_options` + `missing_answer` 两条（不是“20 条提示”）；另有 20 道计算题（第十四章 10 道 + 第二十一章“二、计算与分析题”10 道）未被提取且无任何警告（该问题随后由下方 `7f53e69` 修复）。
- **复习提纲章级简答题与计算题参考卡（`7f53e69`）**：识别以题型命名的章级标题（`第十三章 简答题与论述题`、`第十四章 计算与分析题`）与 `二、计算与分析题` 这类复合小节标题，按“题干一段、参考答案下一段”提取主观题与计算题参考卡，并将 `计算题 N：` 前缀纳入题号。真实样本复验实测 **150 条 = 65 单选 + 45 判断 + 20 主观参考卡 + 20 计算 / 分析参考卡，`reference_total=40`，缺答案 0，警告 0**；40 张参考卡的参考答案与源 DOCX 段落逐字一致。
- **清空学习记录的数据安全保护**：清空前必须成功生成并校验包含 `history.db` 的有效 ZIP 安全备份；`create_safety_backup` 返回空、创建 / 写入异常（如 `backups` 目录无权限）、ZIP 不可读或缺少历史数据库时，显示错误并中止，不再继续清空，也不再显示“已备份到（无）”。没有可清空的学习记录时直接提示无记录。
- **模块统计与文档**：README / 架构 / 路线图同步新增模块与阶段功能，并记录真实题库审计中已修复的格式与仍待处理的 PDF OCR 速度等。

### Tests

- 新增 `tests/test_backup.py`、`tests/test_support.py`、`tests/test_generator.py` 与解析 / 审校 / 学习侧回归测试（含编程题分部、分卷试卷答案、乱码 PDF、复习提纲定义行与章级简答 / 计算参考卡等合成夹具）；另补清空学习记录安全备份回归测试（备份为空 / 抛 `PermissionError` / ZIP 不可读 / 缺少 `history.db` / 历史库损坏导致快照缺失 / 无记录 / 正常备份并清空）。核心测试 **277 passed, 2 skipped**（默认跳过 GUI 与 Word 可选集成测试）；`ruff check src tests scripts` 通过；Word `.doc` 集成测试未运行。

## [1.0.4] - 2026-12-31

### Added

- **在线 API Key 系统凭据存储**：新增 `credentials.py`（标准库 `ctypes` 调用 Windows `advapi32!CredWriteW / CredReadW / CredDeleteW`），在线 API Key 保存到 **Windows 凭据管理器**（generic credential，目标 `LazyQuiz:online_api_key`），不再写入 `settings.json`。
  - 旧版 `settings.json` 中的明文 Key 在首次加载时自动迁移到系统凭据并清除明文；系统凭据优先，残留明文会被清理；清空 Key 并保存时删除系统凭据。
  - 非 Windows、凭据 API 不可用或写入失败时自动回退到本机 `settings.json` 明文保存并记录警告（错误日志不包含 Key 内容）。
  - 设置页显示当前存储位置说明并新增“清除密钥”按钮；`AppSettings.load/save` 增加可选 `credential_store` 参数，旧调用与测试保持兼容。
- **运行日志**：新增 `logging_setup.py`（`setup_logging(data_dir)`，`<data_dir>/lazyquiz.log`，1MB × 4 轮转），GUI 启动与 CLI `main()` 自动挂载；支持 `LAZYQUIZ_LOG_LEVEL` 调整级别。
- **关键路径异常可观测**：设置 / 题库 / 历史 / 对照卡片 / 解析 / 文档读取（loader、`.doc` 转换、DOCX、PDF、OCR）/ AI / 本地 `llama-server` 中原本静默 `except Exception: pass` 的容错分支均补充 `logger.warning/debug/exception` 记录，并新增 `tests/test_logging.py` 覆盖日志写入、损坏设置 / 题库 / AI 返回的错误记录与静默异常不变量。

### Changed

- **拆分超大界面文件**：`gui/app.py` 从约 2700 行缩减到主窗口壳（初始化、DPI 感知与跨屏重建、ttk 样式、入口），审校工作台拆到 `review_page.py`（加载 / 列表 / 筛选 / 编辑 / 关闭）、`review_save.py`（保存校验 / 草稿确认 / 目标选择 / 入库）、`review_editor.py`（客观题编辑器与编辑事件）、`reference_editor.py`（对照卡片 / cloze / numeric 编辑器），共用常量在 `review_constants.py`；`gui/study_pages.py` 从约 2400 行缩减为 `StudyPagesMixin` 汇总（侧栏、页面切换、刷题启动），各页面拆到 `home_page.py`、`exam_page.py`、`banks_page.py`、`wrong_page.py`、`history_page.py`、`settings_page.py`，静态导航 / 模式常量在 `page_constants.py`。原有 `lazyquiz.gui.app` / `lazyquiz.gui.study_pages` 的公开名称保持兼容导出。
- **拆分长函数**：设置页按外观 / AI / 主观题间隔 / 数据卡片拆分；审校编辑器按页头 / 元信息 / 材料 / 题干 / 选项 / 解析 / 底部操作拆分；对照卡片编辑器按分类 / 参考答案 / 填空 / 数值 / 要点拆分；首页、组卷考试页、`_setup_style` 与审校保存流程（`_refresh_before_save` / `_check_save_blockers` / `_confirm_incomplete_save` / `_choose_save_target` / `_save_session_to` / `_add_saved_bank_note` / `_save_breakdown`）同样拆为职责单一的小方法。
- **生成器版本号**：`schema.GENERATOR` 改为读取 `__version__`（当前 `lazyquiz 1.0.4`），示例与格式文档同步。

### Fixed

- **文档与元数据一致性**：修正 README 中重复的 v1.0.3 说明、像素字号映射、Agent 完整版命名与模型分发说明；`pyproject.toml` 开发状态改为 Production/Stable；更新 `docs/architecture.md` 中已过时的单文件界面 / 系统对话框描述与模块结构；明确 Agent 完整版当前仍为 v1.0.3，以及后续「小体积基础便携版 / 功能较全版本」的 Windows 优先规划。
- **未实现项明确说明**：AI 通道仍只抽取客观题（主观题 / 对照卡片由规则解析提取）；系统凭据存储已在本版本实现。

### Tests

- 新增 `tests/test_credentials.py`（凭据读写 / 迁移 / 回退 / 清除 / 不泄露日志 / Windows 原生凭据往返）与 `tests/test_logging.py`；GUI 冒烟测试覆盖设置页凭据提示、保存到系统凭据、清除密钥与回读。
- 核心测试 **228 passed, 2 skipped**（默认跳过 GUI 与 Word 可选集成测试）；可选 GUI 集成测试通过；`ruff check src tests scripts` 通过。

## [1.0.3] - 2026-12-30

### Fixed

- **像素字体“标准”和“大”字号看起来完全一样**：v1.0.2 为避免英文侧栏拥挤，把“大”字号的 9 / 10pt 正文留在 12px 网格，结果与“标准”几乎没有区别。现重新划分四档像素字号层级：
  - 小（0.9）：正文 12px，部分标题 12 / 24px（最小档）。
  - 标准（1.0）：正文 / 按钮 12px，标题 / 品牌 24px。
  - 大（1.1）：正文 / 按钮 / 标题统一切到 2 倍 24px 网格，仅 8pt 微小提示保留 12px；与“标准”差异明显，侧栏宽度按中文布局固定为 284px（三语言一致）。
  - 特大（1.2）：正文 / 章节标题 24px，页标题与品牌标题（15pt+）升到 3 倍 36px，与“大”字号在每页页头即可区分。
- 其余功能与 v1.0.2 完全一致；版本号更新到 **1.0.3**，发布包 `LazyQuiz-v1.0.3-windows-x64.zip`。

### Tests

- 更新像素字号映射断言（大字号 9 / 10 / 11pt→24px、8pt→12px；特大字号 15 / 18pt→36px、8 / 9pt→24px）；核心测试 **213 passed, 2 skipped**；GUI 集成测试通过；`ruff` 通过；人工截图确认标准 / 大 / 特大三档在首页与侧栏的可见差异。

## [1.0.2] - 2026-12-30

### Fixed

- **切换语言时左侧栏宽度大幅变化**：此前侧栏宽度由当前语言最宽的子控件决定，English（尤其在“特大字号 + 像素字体”下）品牌副标题过长会把侧栏撑宽近一倍。现 `_build_sidebar` 用简体中文源标签按当前字体 / 字号 / DPI 计算固定宽度（`_sidebar_width()`，中文“特大 + 像素字体”为 284px），设置 `pack_propagate(False)` 并给品牌副标题 / 页脚加换行保护；简体中文、繁體中文、English 使用完全相同的侧栏宽度；同时精简英文品牌副标题 / 页脚 / 主题切换按钮文案（"Offline question bank" / "Data stays on device" / "Use light mode" 等）避免固定宽度下被截断。
- **界面字体选项更名**：设置 → 外观 → 界面字体改为 **系统默认（微软雅黑）** / **像素字体（建议用特大字号）** / **Inter**（原“像素字体（我的世界风）”“OpenCode 同款（Inter）”）。
- **像素字体“大”字号层级错位**：修正像素字号映射：小 / 标准 / 大字号正文统一 12px 网格（标题 24px），特大字号正文自动切到 2 倍 24px 网格（品牌标题 36px）；不再出现“大”字号下导航按钮突然 24px、品牌副标题仍 12px 导致英文侧栏异常变宽的问题。
- 像素字体在“小 / 标准 / 大”字号下仍可能因 Windows ClearType 亚像素渲染在 1px 笔画边缘出现轻微绿边；界面选项文案已直接注明“建议用特大字号”，特大字号下 24px 笔画更厚、彩边明显减少。
- 版本号统一更新到 **1.0.2**，发布包 `LazyQuiz-v1.0.2-windows-x64.zip`。

### Tests

- 新增像素字号映射断言（大字号 10pt→12px / 11pt→24px、特大字号 9pt→24px / 18pt→36px）；GUI 集成测试新增语言切换前后 `sidebar.winfo_width()` 相等的断言；核心测试 **213 passed, 2 skipped**；GUI 集成测试通过；`ruff` 通过；人工截图检查简体 / English / 繁體 / 三套字体 × 四档字号下侧栏宽度恒为中文宽度且无截断。

## [1.0.1] - 2026-12-30

### Fixed

- **字体切换差异不明显、像素字体 / Inter 发糊、缺笔画与 ClearType 彩边**：
  - **像素字体升级到最新 Fusion Pixel 12px**（2026.11 版，合并 Fontsource 12px proportional SC 全部字符子集），字形覆盖 3.6 万字符；修复旧 2022 版部分汉字笔画不完整（如“系”等）。
  - **像素字体不再请求合成粗体**：Fusion Pixel 没有粗体字重，过去中文 / 英文标题使用 `bold` 会被 GDI 伪加粗，导致笔画糊、缺笔画；现改用 12px 整数像素网格尺寸（Tk 负字号，正文 12px / 标题 24px / 特大 36px）表现层级，三档字号在 100% / 125% / 150% DPI 下均按物理像素对齐，不再因小数缩放发糊。
  - **OpenCode 同款字体改为静态混合字体 `Inter Hybrid`（Regular + Bold）**：西文 / 数字 / 符号用 Inter 500 Medium 与 700 Bold（OpenCode 界面同款），中文用 Noto Sans SC 500 Medium / 700 Bold 合并并子集化（GB2312 + 全部界面字符）；不再使用可变字体，也不再因缺少中文字形而回退到细宋体；Tk 可匹配真实粗体字重，中文笔画完整清晰；字号略增 8% 更接近系统默认视觉大小且辨识度更高。
  - **Windows Per-Monitor V2 DPI 感知**：进程 DPI 感知从 System 升级为 Per-Monitor V2，并监听窗口所在显示器的 DPI；主窗口跨到不同缩放比例的显示器时自动更新 `tk scaling`、布局缩放并重建界面（保留审校中的题库草稿），避免 Windows 位图拉伸造成的外接屏 / 高分屏模糊与彩边。
  - 字体资源随包更新：`assets/fonts/fusion-pixel.ttf`（6.4MB，最新版）、`InterHybrid-Regular.ttf` / `InterHybrid-Bold.ttf`（各约 2.6MB），附 `Inter-OFL.txt`、`NotoSansSC-OFL.txt`、`Fusion-Pixel-OFL.txt`；移除旧 `InterVariable.ttf`。
  - 版本号统一更新到 **1.0.1**，发布包 `LazyQuiz-v1.0.1-windows-x64.zip`。

### Tests

- 新增像素字体像素尺寸 / 禁用合成粗体 / Inter 字号补偿单元测试；核心测试 **213 passed, 2 skipped**；可选 GUI 集成测试通过；`ruff check src tests scripts` 通过；人工截图检查三套字体在中文 / English / 繁體中文下的对比与布局，以及模拟 DPI 切换（1120×760 ↔ 1400×950）重建。

## [1.0.0] - 2026-12-30

**首个正式版（First stable release）**。在 0.9.x 全部功能基础上补齐导入审校收尾、科目管理、全局字体与多语言，并完整替换系统文件对话框。

### Added

- **界面语言切换（简体中文 / English / 繁體中文）**：新增 `i18n.py`（`tr()` 支持 `{0}` / `{name}` 模板）+ `i18n_en.py`（全部界面字符串英文翻译）+ `zh_hant_data.py`（OpenCC 简繁字符映射 + 常用界面用语短语修正）；设置页「外观 → 界面语言」即时切换并持久化到 `settings.json`，全部页面、弹窗、练习 / 考试 / 主观题窗口、文件选择器随之切换；题库名称与题目内容保持原文。
- **全局界面字体切换**：设置页「外观 → 界面字体」可选 **系统默认（微软雅黑）** / **像素字体（我的世界风，Fusion Pixel）** / **OpenCode 同款（Inter）**；`assets/fonts/` 随包离线自带 `fusion-pixel.ttf` 与 `InterVariable.ttf`（均为 SIL OFL 1.1，附许可证文本）；通过 Windows `AddFontResourceExW` 仅进程内加载，不写系统字体目录。
- **科目可自行修改**：新增常见科目预设（语文 / 数学 / 英语 / 思想政治 / 历史 / 地理 / 物理 / 化学 / 生物 / 计算机基础 / 专业课 / 其他）与自定义科目名称；审校页摘要卡新增「科目」可编辑下拉框；首页题库卡片新增「修改科目」按钮；题库管理页新增「修改科目」按钮；`BankLibrary.update_subject()` 原子写回题库 JSON 的 `bank.subject`。
- **自绘文件选择 / 保存对话框**：新增 `dialogs.FileDialog` / `ask_open_file` / `ask_save_file`，支持位置栏、上一级、常用位置、类型筛选、双击进入 / 选择、覆盖确认；按钮 `takefocus=0`、不调用 `focus_set` / `focus_force`，打开时焦点停留在对话框本身，**不会自动跳到“保存(S)”**。全部 GUI 代码不再使用 `tkinter.filedialog`。
- **关闭文档 / 保存后返回选择界面**：审校页顶部新增「关闭文档」按钮（未保存修改先确认放弃）；保存为 JSON 成功提示后自动关闭当前文档并回到导入选择界面，不再停留在已载入界面。
- 新增 `tests/test_i18n.py`：语言规范化与模板、全部界面与动态字符串英文翻译覆盖 + 占位符一致性、繁简用语、科目规范化、设置持久化、字体资源存在、题库修改科目、审校科目录入、题库名称默认取导入文件名。
- 新增 `tests/test_gui_smoke.py` 覆盖：保存后回到选择界面、审校科目录入、首页修改科目、字体 / 语言即时切换、自绘文件对话框不聚焦按钮。

### Changed

- 题库名称默认始终取导入文件主文件名（源码提取与 AI 提取一致），仍可随时在审校页手动修改。
- 版本号统一更新到 **1.0.0**（`__version__`、`pyproject.toml`、Windows 版本资源、`GENERATOR`、示例题库、文档与发布包名 `LazyQuiz-v1.0.0-windows-x64.zip`）。
- 打包脚本将 `assets/fonts` 一并打入安装包与 zip，字体随包离线可用。

### Tests

- 核心测试 **212 passed, 2 skipped**；可选 GUI 集成测试通过（`LAZY_TEST_GUI=1`）；`ruff check src tests scripts` 通过；人工截图检查三套字体、简体 / 繁體 / English 界面与自绘文件 / 科目 / 确认对话框。

## [0.9.1] - 2026-12-30

### Fixed

- **系统 messagebox 仍会自动聚焦“是(Y)”/首个按钮**：即使移除了 `default=`，Windows 原生 MessageBox 仍会默认聚焦第一个按钮（结束考试时跳到“是(Y)”）。现新增 `gui/dialogs.py` 自绘对话框（`MessageDialog` / `ask_yes_no` / `ask_yes_no_cancel` / `show_info` / `show_warning` / `show_error`）：
  - 全部确认、提示、警告、错误弹窗替换原生 messagebox（退出练习、结束练习、交卷、退出考试、删除题库、AI 配置提示、保存/导出提示等）；
  - 按钮使用 Canvas `RoundedButton`（`takefocus=0`），不指定默认按钮，不调用 `focus_set` / `focus_force`，按钮无焦点环 / 默认高亮；
  - 不绑定 Enter / 空格默认确认，只保留 `Esc` 取消；鼠标指针完全不动，需要用户明确点击按钮；
  - 对话框以圆角卡片 + 图标徽标 + 消息文本 + 圆角按钮呈现，自动居中于父窗口并适配深浅主题 / 字号；关闭时恢复父窗口原有的 grab 状态（不抢焦点）；
  - 退出练习三选一按钮文案改为「保存 / 不保存 / 取消」。
- 测试全部改为 patch `lazyquiz.gui.dialogs.*`；`test_second_batch.py` 增加源码不变量：GUI 中不得再出现 `messagebox.`、`default=messagebox`、`focus_force`。
- 版本号统一更新到 0.9.1。

### Tests

- 核心测试 **203 passed, 2 skipped**；可选 GUI 集成测试通过；手动检查自绘确认对话框（`focus_get()` 为对话框本身而非按钮，两个按钮 `takefocus=0`，无焦点高亮）。

## [0.9.0] - 2026-12-30

第二批功能与体验升级。

### Added

- **学习概览与章节统计**：
  - `HistoryStore.overview()`（练习次数、累计作答、累计正确率、当前错题数）与 `chapter_stats()`（按题库 + 章节汇总每题最近一次作答的正确率）；`SubjectiveDeck.count_needs_work()`。
  - 历史记录页顶部新增 5 张统计卡（练习次数 / 累计作答 / 累计正确率 / 当前错题 / 待巩固卡片）；工具栏新增「章节统计」按钮，打开只读 `ChapterStatsWindow` 列表（题库 / 章节 / 已练 / 正确 / 正确率），不自动选中行、不抢焦点。
- **填空题逐空自动批改（`cloze.blanks`）**：
  - `auto_grade.py`：`count_cloze_blanks` / `split_cloze_answers` / `build_cloze_blanks` / `grade_cloze`。支持 `blanks: [{"answers": ["答案", "同义写法"], "case_sensitive": false}]`；规范化（NFKC、合并空白、去首尾标点、可选大小写）后做字面比较；参考答案为空或拆分歧义时不猜测。
  - 解析器提取 `cloze` 卡片时，自动按题干空标记（`____` / `（ ）` / `【 】`）与参考答案（换行 / 分号 / 顿号 / 逗号）尝试生成 `blanks`。
  - 审校工作台 `cloze` 类型新增「逐空答案（自动批改）」编辑区：每空一行（`|` 分隔同义答案）、添加 / 删除空、“按题干/参考答案拆分”；实时写入 `blanks`。
  - B / C 回忆窗口对已配置 `blanks` 的 `cloze` 卡片显示逐空输入框；揭晓后逐空显示 `✓ 正确` / `✗ 你的答案 / 参考答案` 及汇总 `逐空批改 X / N 空正确`，参考答案仍完整显示；A 浏览模式显示逐空参考答案列表；仍由用户自评 `不会 / 模糊 / 掌握` 进入待巩固 / 间隔复习。
- **数值题自动批改（`numeric`）**：
  - 新增对照卡片类型 `numeric`（数值题），字段 `numeric_answer`（标准数值）、`numeric_tolerance`（非负绝对误差）、`numeric_unit`（可选单位，仅提示 / 自动剥离）。
  - `auto_grade.py`：`parse_number`（小数、千分位、`a/b` 分数）、`grade_numeric`（绝对误差 ≤ tolerance + 1e-9）、`format_numeric_expected`、`normalize_numeric_answer`。
  - 审校工作台 `numeric` 类型新增「标准答案 / 允许误差 / 单位」编辑区；解析器新增小节标题别名 `数值题 / 数值填空 / 计算填空题` → `numeric`（仅作为对照卡片，不自动从参考答案猜数值）。
  - B / C 回忆窗口对已配置数值答案的卡片显示数值输入框（含单位提示、误差 / 单位说明）；揭晓后显示 `数值批改：✓ 正确 / ✗ 错误` 及你的答案 / 参考答案；A 浏览模式显示数值参考答案。
- **内容字体适配**：`theme.content_font_family()` / `content_font()`：不含中文的代码片段使用 Consolas 等宽字体；含 `∫ ∑ √ ≤ ≥ 等` 数学符号的公式文本使用 Cambria Math；中文内容保持 Microsoft YaHei UI。刷题窗口的题干 / 材料 / 选项与主观题参考答案应用该字体选择。

### Changed / Fixed

- **移除所有确认对话框的强制默认按钮 / 焦点**：删除 GUI 中全部 `default=messagebox.NO` / `default=messagebox.CANCEL` 传参（退出练习、结束练习、交卷、退出考试、删除题库、AI 配置提示等），不再自动把焦点/光标跳到“否(N)”；对话框按钮由系统自然处理。
- `library.py` / `review.py` / `schema.py`：`cloze.blanks`、`numeric_*` 完整保留、校验与类型转换；`Type_counts` 增加 `numeric`；`TYPE_LABELS["numeric"] = "数值题"`；主观题页题型筛选新增“数值题”。
- 解析器统计新增 `numeric` 计数；B / C 窗口专用输入框内输入空格 / 数字 / 回车不会触发全局快捷键（仅 `Ctrl+Enter` 揭晓）；不再自动聚焦任何输入框。
- 版本号统一更新到 0.9.0。

### Tests

- 新增 `tests/test_second_batch.py`（12 用例）：填空空数 / 拆分 / 规范化 / 同义答案 / 格式错误、数值解析 / 公差 / 单位 / 分数、schema 与审校校验、解析器 `cloze` 自动拆空与 `numeric` 标题、学习概览与章节统计按最近一次作答、待巩固计数、代码 / 公式字体选择、确认框不再强制默认按钮的源码不变量。
- 扩展 `tests/test_gui_smoke.py`：历史统计卡与章节统计窗口、`cloze` 逐空批改与 `numeric` 数值批改全流程。
- 核心测试 **203 passed, 2 skipped**；可选 GUI 集成测试通过；人工截图检查填空 / 数值批改、历史概览与章节统计窗口。

## [0.8.0] - 2026-12-30

第一批跨科目与体验升级（讨论确认后实施）。

### Added

- **界面字号设置**：`AppSettings.font_scale`（0.9 小 / 1.0 标准 / 1.1 大 / 1.2 特大）；设置页“外观”新增单选，选择后立即重建界面并持久化；弹窗 / 刷题 / 主观题窗口的字体同步缩放；`theme.set_font_scale()` / `scaled_size()` 全局字号缩放；表格行高、模式行高等固定尺寸随字号调整。扫描中或练习 / 主观题窗口打开时拒绝修改并提示。
- **按章节筛选**：
  - 首页练习面板新增“章节”下拉，随所选题库更新；快速 / 顺序 / 随机 / 背题与“模拟考试”入口按章节过滤，去考试页时自动预选章节。
  - 组卷考试新增“章节”下拉，支持多选题库章节并集，可用题数 / 题量上限按章节实时更新。
  - 主观题页工具栏新增“章节”下拉（与题库 / 题型 / 搜索组合过滤，导出与 A/B/C 模式都生效）。
  - 错题本新增“题库 / 章节”筛选，列表与“重练错题”只针对当前筛选结果，计数显示筛选后 / 全部数量。
- **客观题共享材料 / 阅读段落**：
  - `schema.py`：客观题新增可选 `material` 字段（字符串），`Question.to_dict` / `validate_bank` / `library._clean_question` / `ReviewSession` 完整保留与校验；旧题库无需迁移即可继续使用。
  - `parser.py`：在客观题小节中识别显式材料标记（`材料：`、`材料一：`、`阅读下面的材料 / 短文 / 文本 / 文章`、`根据材料……`、`Passage N`、`Text N`），收集材料并赋给后续同组题目；新材料标记 / 新章节 / 新题型 / 参考答案 / 主观题小节会重置材料；未带标记的普通段落不误判为材料。`阅读理解 / 阅读题` 标题不再作为对照卡片处理，改由客观题解析处理。
  - 审校工作台新增“材料（可选，同组题共用 / 阅读段落）”编辑框（对照卡片自动隐藏），实时写入草稿并参与搜索。
  - 刷题窗口在题干上方以圆角材料卡显示材料；结果窗口、错题本、历史记录、题库预览通过 `format_question_text` 显示材料。
  - `history.py`：`attempt_items` 新增 `material` 列，自动为旧 `history.db` 执行 `ALTER TABLE` 迁移；`study.py` 的 `grade_items` / `stored_item_to_question` 透传材料。
- **界面质感升级**：
  - Pillow 4× 超采样圆角渲染（`_rounded_pil` / `paint_rounded_bg`，带 LRU 缓存），卡片 / 按钮 / 输入框 / 下拉框 / 数字输入框 / 图标徽标全部抗锯齿圆角；`pillow>=10` 提升为核心依赖，缺少 Pillow 时保留 Canvas 回退。
  - 柔和浅色主题：背景 `#edf0f4`、卡片 `#f8f9fb`、输入框 `#fbfcfe`（不再使用纯白 `#ffffff` 卡片背景，降低晃眼感），文字 `#0f172a` / 次要文字 `#5f6b7c`、边框 `#ced6e1` 略加深；深色主题改为分层蓝灰（背景 `#0e1116`、卡片 `#171c24`、次级面 `#1d2430`、边框 `#333d4c`、文字 `#eef2f8`、主色 `#5b9bff`）。
  - 表格行高从 29 提升到 32 并随字号缩放；统一字号阶梯与控件配色。
- 版本号统一更新到 0.8.0。

### Fixed

- 修复 `RoundedEntry` 重写 `delete()` 后覆盖 Canvas 的 `delete("all")`，导致输入框圆角边框无法绘制的问题（`paint_rounded_bg` 改为显式调用 `tk.Canvas.delete`）。
- `make_badge` 参数 `font` 遮蔽同名函数时默认字体解析错误的问题。
- 新 `history.db` 与旧库迁移后的 `attempt_items.material` 读写一致；错题本筛选刷新不会丢失已选中的有效筛选值。

### Tests

- 新增 `tests/test_batch_v08.py`：阅读理解共享材料解析、材料分组与章节重置、材料不破坏主观题跳过逻辑、schema / library / history 材料保留与旧库迁移、章节辅助与筛选、字号设置校验、主题字号缩放、柔和浅色配色断言。
- 扩展 `tests/test_gui_smoke.py`：首页 / 主观题章节下拉、错题本筛选控件、设置字号字段收集；保留此前审校、刷题、主观题 A/B/C、导出、编辑题库补答案、结果窗口无自动选中等断言。
- 核心测试 **190 passed, 2 skipped**；可选 GUI 集成测试通过；人工检查深色 / 浅色首页、设置页（含 1.2 特大字号）、审校页与共享材料刷题显示。

## [0.7.6] - 2026-12-30

### Fixed

- 去掉所有会自动移动焦点 / 选中光标 / 文本光标的跳跃行为：
  - 结束练习 / 交卷后打开的结果窗口不再自动 `selection_set("0")` / `tree.focus("0")` 选中第一行；详情区先显示“点击上方任意题目查看详情。”，由用户自己点击才显示某题详情。
  - 结果窗口与题库预览窗口不再 `grab_set()` 抢占键盘焦点；预览窗口仍只读、点击列表查看内容。
  - 主观题 A / B / C 窗口不再在每张卡片加载、切换作答方式（纸笔 / 键盘）或揭晓答案后调用 `focus_set()`：不会自动把光标塞进输入框或抢占窗口焦点；键盘快捷键仍由当前活动窗口接收。
  - 已经打开练习 / 主观题窗口时再次点击开始，不再 `focus_force()` 抢焦点，只把已有窗口提到前面并提示。
  - 打开练习 / 主观题窗口前先清除主窗口内残留的输入框焦点（`self.focus_set()` 到顶层窗口），练习窗口结束或关闭、结果窗口关闭后，光标不会跳回之前的“本次题量”等输入框；`_on_study_finished` 同样先归零焦点再创建结果窗口。
- 版本号统一更新到 0.7.6。

### Tests

- 扩展可选 GUI 集成测试：结束练习后断言结果窗口 `tree.selection() == ()`、详情区为引导文案而不是自动显示第一题。核心测试 180 用例（2 个可选测试默认跳过），可选 GUI 测试通过。

## [0.7.5] - 2026-12-30

### Added

- 主观题 B 回忆自评 / C 待巩固窗口在提问阶段底部右侧新增显眼的圆角主按钮 **「显示参考答案（空格）」**：纯鼠标操作（尤其纸笔模式下）可直接点击揭晓答案；揭晓后按钮自动隐藏并切换为「不会 / 模糊 / 掌握」自评按钮；A 浏览模式不显示该按钮。底部提示与上方纸笔提示同步改为“点击右下角「显示参考答案」或按空格 / 回车”。

### Fixed

- 深色模式下主观题 A / B / C 弹出窗口（以及其它 Toplevel 弹出窗口）原生标题栏仍显示白色：原因是 `apply_icon()` 在构造早期调用 DWM 深色标题栏设置，随后 `transient()` / 几何布局重置了标题栏状态。现改为在 `apply_icon()` 内同时绑定 `<Map>` 事件并在 80ms 后重新调用 `apply_titlebar_theme()`，确保窗口映射、owner 确定后 DWM 属性（20/19，Windows 11 另含 34/35/36）仍然生效；实测 C 窗口标题栏 DWM 属性 20 由 0 变为 1，与主窗口一致为深色。
- 版本号统一更新到 0.7.5。

### Tests

- 扩展可选 GUI 集成测试：校验 B 模式下「显示参考答案」按钮初始可见、通过 `.invoke()` 点击后成功揭晓且按钮隐藏；A 浏览模式不显示该按钮。核心测试 180 用例（2 个可选测试默认跳过），可选 GUI 测试通过。
- 实测深色模式主观题窗口标题栏为深色、无白边；重新生成 B / C 截图。

## [0.7.4] - 2026-12-30

### Changed

- **应用更名为 LazyQuiz**：主窗口标题改为 `LazyQuiz · 离线题库与刷题助手`，侧边栏品牌字样改为 `LazyQuiz`，刷题 / 结果窗口标题后缀改为 `· LazyQuiz`，导出 HTML 页脚、CLI 描述、Windows 版本资源（ProductName / FileDescription / CompanyName）、README 标题与文档称呼同步更新；仓库地址 / 包名 / 可执行文件名 `LazyQuiz.exe` 保持兼容。
- **主观题 / 对照题页参考答案阅读体验重做**：
  - 去掉底部矮条状 `tk.Text` 详情框（原来只有 5 行高、长答案需要在小框里挤着滚动，阅读很难受）。
  - 改为**主从布局**：卡片列表缩到左侧（状态 / 题型 / 题干 / 下次复习四列），右侧是占据整块高度的圆角「参考答案」面板，单击卡片即可舒适阅读。
  - 右侧面板包含：状态与题型、下次复习 / 尚未学习、完整题干（自动换行）、来源题库 · 章节 · 已复习次数 / 上次自评、可独立滚动的完整参考答案区域（带行距与内边距，无内部方框感）。
  - 面板底部新增「A 浏览」「B 从这张回忆」按钮，不用再记“双击列表”才能开始；无答案卡片在面板中给出清晰说明。
  - 未选择卡片时右侧显示引导占位内容，按钮禁用；切换筛选 / 搜索 / 视图时保留当前选中卡片并刷新右侧详情。
- 版本号统一更新到 0.7.4。

### Tests

- 可选 GUI 集成测试（`LAZY_TEST_GUI=1`）继续通过（首页、审校、刷题、主观题 A/B/C、导出、编辑题库补答案全流程）；核心测试 180 用例（2 个可选测试默认跳过）。
- 人工检查深色 1280×820 主观题页新主从布局及参考答案面板显示效果；首页 / 主观题文档截图同步更新。

## [0.7.3] - 2026-12-30

### Changed

- 「开始练习」页面精简与重排：
  - 删除题库列表右侧多余的「当前题库」摘要卡，题库列表恢复全宽，保留“管理题库 →”入口与分列统计（题库名称 / 科目 / 客观题 / 对照卡）。
  - 「选择练习模式」从六张独立卡片改成一个统一的圆角面板：两栏、每栏三行（快速 / 顺序 / 随机；模拟考试 / 错题练习 / 背题模式），左右两栏等宽、每行等高，中间以细线分隔；每行包含圆角色块图标、标题、说明和右箭头，悬停时标题与箭头变为强调色。
  - 底部提示移入模式面板内，本次题量控件保留在面板标题右侧；整体留白更干净。
- 全界面圆角化（保持朴素风格，不引入第三方依赖）：
  - `gui/theme.py` 新增 `RoundedCard`（圆角卡片背景 + 边框 Canvas，可继续作为普通 Frame 使用）、`RoundedButton`（兼容 tk.Button 常用 API 的 Canvas 圆角按钮）、`RoundedEntry` / `RoundedCombobox` / `RoundedSpinbox`（圆角胶囊输入框）和 `make_badge`（圆角图标徽标）。
  - 所有 `_card` / `make_card` 卡片统一圆角；按钮、侧边栏导航选中项、主题切换按钮、主观题页选项卡、导出菜单按钮、练习模式图标、练习选项行与反馈条统一圆角；输入框 / 下拉框 / 数字输入框改为圆角外观并保留原有的 `textvariable`、`values`、`configure(show=...)`、`configure(to=...)` 等调用方式。
  - 修复 `RoundedCard` 在部分场景下需要延迟重绘的问题；浅色 / 深色主题同步适配。
- 版本号统一更新到 0.7.3。

### Tests

- 可选 GUI 集成测试（`LAZY_TEST_GUI=1`）继续覆盖首页题库分列、复习 / 刷题 / 主观题全流程并通过；核心测试 180 用例（2 个可选测试默认跳过）。
- 人工截图检查深色 1280×820、浅色 1040×680 首页以及审校页、刷题窗口、主观题页，确认圆角卡片 / 输入框 / 按钮显示正常、无截断。

## [0.7.2] - 2026-12-30

### Changed

- 重新设计「开始练习」首页布局（保持朴素风格，不引入花哨装饰）：
  - 题库区域改为左右两栏：左侧紧凑题库列表，右侧“当前题库”摘要卡（题库名、科目、客观题数量、对照卡片数量），右上角增加“管理题库 →”入口；标题旁副说明改为“从本地题库中选一份开始复习”。
  - 练习模式卡片改为固定高度的紧凑卡片（约 112px），不再被拉伸成大片空白；内容为左侧色块图标、中间标题 + 描述、右侧箭头；描述随卡片宽度自动换行；鼠标悬停时卡片描边与箭头变为主题强调色，保持可点击反馈。
  - 模式区域标题补充“点一下卡片即可开始”；页面底部增加一行提示，说明本页只练客观题，主观题 / 翻译 / 填空 / 对照卡片请到左侧「主观题」页。
  - 本次题量控件保留在模式标题右侧，沿用深色主题样式。
- 版本号统一更新到 0.7.2。

### Tests

- 扩展 `tests/test_gui_smoke.py`：校验首页“当前题库”摘要卡的客观题 / 对照卡片数值与科目显示；核心测试 180 用例（2 个可选测试默认跳过），可选 GUI 测试通过。

## [0.7.1] - 2026-12-30

### Fixed

- 首页题库列表“题目数”列被截断且无法看全：拆分为独立的“客观题 / 对照卡”两列（如 `311 道` / `35 张`），题库名称列自适应剩余宽度，其余列保留最小宽度；列表高度随题库数量自动收缩（最多 5 行，超出滚动）；顶部“当前题库”提示同时显示客观题与对照卡数量。
- 深色模式窗口顶部原生标题栏 / 窗口外框仍是白色：Windows 下通过 DWM 设置 immersive dark mode（属性 20，旧版回退 19）以及 Windows 11 的边框 / 标题栏 / 标题文字颜色（属性 34/35/36），标题栏与顶栏配色一致；所有主窗口与弹出窗口（练习 / 结果 / 预览 / 主观题卡片）统一应用，浅色 / 深色切换时同步刷新。非 Windows 或旧系统上属性调用失败会被安全忽略。同时去掉 `ttk.Treeview` 外层的 clam 浅色 1px 边框，深色模式下列表不再出现亮框。
- 首页 / 考试 / 设置里的 `ttk.Spinbox`（如“本次题量”“题目数量”“时长”）在深色模式下仍是白底黑字：补充 `TSpinbox` 主题样式（含聚焦 / 禁用 / 只读状态），并同步 `ttk.Combobox` 下拉列表的背景 / 文字 / 选中颜色。

### Tests

- `tests/test_theme.py` 增加 Windows `COLORREF` 转换测试；扩展 `tests/test_gui_smoke.py` 校验首页题库列表分列后的客观题 / 对照卡显示；核心测试仍为 180 用例（2 个可选测试默认跳过），可选 GUI 测试通过。

## [0.7.0] - 2026-12-30

### Added

- **主观题 / 对照卡片题型**：`schema.py` 新增 `subjective`（主观题）、`translation`（翻译）、`cloze`（填空）、`reference`（通用对照）及 `category` / `reference_answer` / `answer_points` 字段；无答案卡片合法、不阻塞保存；客观题与对照卡片可通过 `type` 混排在同一个题库 JSON 中。卡片身份使用 `reference + 规范化章节 + 规范化题干`，修改参考答案 / 要点不会重置学习进度。
- **对照卡片提取第二遍扫描**（`reference_extract.py` + `patterns.py`）：识别 `主观题 / 简答题 / 论述题 / 材料分析题 / 名词解释 / 辨析题`、`翻译题 / 英译汉 / 汉译英`、`填空题 / 完形填空` 以及 `计算题 / 证明题 / 案例题 / 默写题 / 改错题 / 阅读题` 等小节；支持 `答案要点：` / `参考答案：` / `参考译文：` 标记、答案区无逐题标记的写法、重复题干配对（优先保留更完整的答案）、未配对题干保留为无答案卡片、材料分析题公共材料并入小题、Word / PDF 软换行合并。
- **规则要点拆分与离线关键词**（`reference.py`）：枚举 / 段落 / 分号保守拆分要点，开头引导段并入首个枚举要点；jieba 离线词典（仅名词类词性）+ 书名号 / 引号 / 数量短语提取关键词；同义写法用 `|` 分隔；覆盖提示只做规范化后的字面子串匹配，不显示分数、不判对错，参考答案始终完整展示。
- **侧边栏「主观题」页与卡片窗口**（`gui/subjective_pages.py`、`gui/subjective_window.py`）：全部卡片 / 待巩固 / 今日到期 / 新卡视图；A 浏览背诵（不写进度）、B 回忆自评（纸笔 / 键盘，独立关键词提示开关，键盘逐要点显示 `✓ 已提及 / ○ 未提及` 关键词标签）、C 待巩固；不会 / 模糊进入待巩固，掌握移出并按 `1 → 3 → 7 → 15 → 30` 天安排下次复习；快捷键 `空格 / 回车 / ← / → / 1 / 2 / 3 / Esc`，输入框内 `Ctrl+Enter` 揭晓。
- **卡片牌组与调度**（`cards.py`）：`reference_cards` / `reference_reviews` 两张 SQLite 表（与历史记录同库）；可配置复习间隔、冲刺模式忽略到期日；题库删除后仍保留待巩固快照；`build_deck` / `filter_deck` / `deck_stats` 纯函数可测。
- **审校工作台对照卡片编辑**（`gui/app.py`）：题型单选扩展到 7 种并支持客观题 ↔ 对照卡片互转；可编辑分类标签、参考答案、要点正文、关键词，支持添加 / 删除要点、重新提取要点/关键词；无答案时显示信息提示；统计新增“对照卡”，题型筛选与搜索覆盖对照卡片。
- **后续补充已保存的无答案卡片**：`review.session_from_bank_file()` 可将本地题库 JSON 重新打开为审校会话；主观题页新增“编辑题库…”按钮（有未保存审校修改时先确认），补充参考答案后覆盖保存原 JSON 即可生效，卡片进度不重置。
- **导出**（`reference_export.py`）：Markdown / 可打印 HTML（自带打印 CSS、HTML 转义、打印按钮）/ 纯文本；主观题页“导出卡片 ▾”导出当前筛选列表。
- **设置**：新增 `subjective_intervals`（默认 `[1, 3, 7, 15, 30]`）与 `subjective_cram`（默认关闭）。
- **打包**：`pyproject.toml` 增加 `jieba>=0.42` 依赖；`scripts/build_windows.py` 使用 `--collect-data jieba` 收集离线词典；版本号更新至 0.7.0。

### Changed

- 客观题练习、组卷考试、错题本、历史记录只处理 `OBJECTIVE_TYPES`；主观题不混入客观题池与统计；首页题库数量显示“客观 / 对照”拆分；题库管理列表显示客观题与对照卡片数量。
- `parser.py` 不再丢弃主观题内容：`parse_document()` 在客观题结果后追加对照卡片并重新统计（`reference_total`、`subjective`、`translation`、`cloze`、`reference`、`no_answer_cards`）。
- `library.py` 保留对照卡片字段；`review.py` 增加对照卡片校验、要点重建、混合类型转换；`settings.py` 支持间隔序列与冲刺模式持久化；CLI 摘要显示对照卡片数量与无答案卡片数量。
- README / `docs/format.md` / `docs/architecture.md` / `docs/roadmap.md` 更新到 v0.7（含英语翻译 / 填空扩展与离线理科题的讨论记录）。

### Tests

- 新增 `tests/test_reference.py`（要点拆分、jieba 关键词、字面覆盖与同义写法、schema 校验、稳定卡片 key、审校重建 / 类型转换、调度序列与重置、SQLite 牌组与快照、孤立卡片、筛选与统计、三种导出与 HTML 转义、翻译 / 填空 / 无答案 / 软换行提取）。
- 扩展 `tests/test_gui_smoke.py`（可选 GUI 测试）：真实驱动主观题页面 → A 浏览不记录（含隐藏关键词提示）→ B 键盘作答 / 关键词标签 / 隐藏提示 / 自评 → 无答案卡片自评 → C 待巩固只含不会 / 模糊 → 设置字段 → HTML 导出 → “编辑题库…”重新打开已保存题库并补充无答案卡片后覆盖保存。
- 核心测试 179 用例（另 2 个可选 GUI / Word 测试默认跳过）；真实《毛中特》题库验证：346 题 = 311 客观题 + 35 主观题卡片，0 提示。

## [0.6.1] - 2026-12-30

### Added

- 浅色 / 深色主题切换：设置页“外观”单选 + 侧边栏底部快捷按钮；切换立即生效并保存到 `settings.json`；首页、审校工作台、刷题 / 结果 / 预览窗口、设置页统一深色配色（`gui/theme.py` 的 `LIGHT` / `DARK` 色板与动态 `T.*` 令牌）。
- `tests/test_theme.py` 与设置 `theme_mode` 校验测试；深色模式截图 `docs/images/dark-settings.png`。

### Fixed

- 设置页鼠标滚轮不生效：`ScrollArea` 为 Canvas 绑定滚轮，并在设置页 / 刷题内容区对全部子控件递归绑定 `<MouseWheel>`、Button-4/5。
- 退出 / 结束 / 交卷 / 保存草稿 / 删除等确认框不再默认聚焦“是 / 确认”：统一设置 `default=NO`（`askyesnocancel` 为 `CANCEL`）。
- 本地 AI 默认端口由 8080 改为 18080，避免与 Steam 等程序冲突；启动失败错误补充端口占用 / 显存 / 驱动排查提示。
- AI 连接测试改用非 JSON 模式；AI 识别与测试提示加入 `/no_think`，关闭 Qwen3 思考模式，显著缩短等待时间（本机 Qwen3-8B Q4：2 题约 3 秒）。
- 打包脚本成功后清理 `build/` 中间目录并打印正确可运行路径（该目录的 exe 只是中间产物，运行会提示缺少 python312.dll）；`ai-pack/` 中运行时与模型加入 `.gitignore`，打包时仅复制 README，避免把约 6GB 模型打进发布包。

### Verified locally

- 在 `ai-pack/` 安装并实测：llama.cpp b13810 CUDA 13.5 x64（`llama-server.exe` + `cudart` 运行库）+ `Qwen3-8B-Q4_K_M.gguf`（5.03GB）；本机 RTX 5060 Laptop 8GB 上服务启动约 4 秒，测试连接返回“连接成功”，AI 识别示例文档 2 题约 3 秒。

## [0.6.0] - 2026-12-30

完整离线产品版本：v0.3 刷题引擎、v0.4 本地 AI 兜底、v0.5 OCR、v0.6 打包一起发布。

### Added — v0.3 刷题引擎与统一主窗口

- 统一应用窗口 `LazyApp`（`lazyquiz gui` / `lazyquiz-gui` / `python -m lazyquiz.gui`）：侧边栏导航「开始练习 / 组卷考试 / 题库管理 / 错题本 / 历史记录 / 导入审校 / 设置」，原审校工作台作为「导入审校」页内嵌；打开文档自动切到审校页。
- `storage.py`：用户数据目录（Windows `%APPDATA%\LazyQuiz`，可用 `LAZYQUIZ_DATA_DIR` / `--data-dir` 覆盖）、安全文件名、资源定位（示例 / 图标 / `ai-pack`）。
- `library.py`：本地题库管理——扫描与校验、导入 JSON（内容相同去重、同名不同内容自动加后缀、原子写入）、删除、`flatten_questions` 附加 `qkey` 与题库名。
- `history.py`：SQLite `history.db` 保存练习 / 考试记录与逐题结果；`wrong_questions` 按 `qkey` 取最近一次作答为错的题，做对自动移出，统计累计答错次数；写入使用事务。
- `study.py`：纯逻辑刷题引擎 `StudySession`——快速 / 顺序 / 随机 / 错题 / 背题 / 模拟考试六种模式；单选 / 多选 / 判断选择逻辑；提交锁定；绝对截止时间（睡眠不延长限时考试）；统一判分与摘要；`pick_questions` / `sample_exam` / 错题快照转换 / 文本预览。
- 刷题窗口 `StudyWindow`：题号进度条、倒计时 / 用时、选项卡片反馈、多选「确认作答」、即时模式自动下一题、背题模式展示答案与解析、退出确认；结果窗口 `ResultWindow` 逐题回顾；`BankPreviewWindow` 只读预览题库。
- 主窗口页面：首页（选题库 + 6 种模式卡片 + 本次题量）、组卷考试（多选题库 / 题型 / 题量 / 时长 / 可用题数）、题库管理（导入 / 查看 / 删除 / 打开目录 / 格式错误提示）、错题本（列表 + 详情 + 重练）、历史记录（双击查看结果）、设置。
- 审校保存流程联动题库：完整题库默认保存到本地题库目录并自动入库；仍有提示时只能另存为草稿且不允许写入题库目录，避免不完整题库进入刷题列表。
- `settings.py`：`AppSettings` 持久化（AI 后端与接口、练习 / 考试默认值）。

### Added — v0.4 本地 AI 兜底（可选）

- `ai.py`：OpenAI 兼容 `/chat/completions` 调用（`urllib`，无新依赖）；`response_format` 不支持时自动回退；对 429/5xx 与连接 / 超时做有限重试；`parse_json_content` 容错；`test_connection`。
- AI 抽取提示词硬性约束「只照录原文、禁止猜测答案、无答案则留空」；按章节 / 题型 / 题目边界分块（约 4000 字，单块过大时硬拆）；单块失败记录 `ai_chunk_failed` 并继续其它块；去重；结果经 `parser._finalize_question` 统一归一化与校验，缺失答案进入审校提示。
- `llama_runtime.py`：发现已有的本地服务（`GET /models`）或自动启动配置 / 随包 `ai-pack` 中的 `llama-server` 与 `GGUF` 模型（`--host/--port/-c 8192/-ngl 99`），启动失败 / 超时给出可操作提示；应用退出时关闭自启动进程。
- 审校页新增「AI 识别文档…」：读取设置、在线模式调用前弹窗确认、后台线程逐段进度与取消（`threading.Event`）；识别结果同样进入审校界面。
- 设置页：本地 AI / 在线 API 两组配置、浏览可执行文件 / 模型、显示 / 隐藏 API Key、测试连接（后台线程）；`ai-pack/README.md` 说明模型与运行库放置方式。

### Added — v0.5 扫描版 PDF OCR（可选）

- `documents/ocr.py`：RapidOCR（ONNX，CPU）延迟加载；行清洗（去 CJK 间空格、标点修正）与检测框拆行修复 `merge_ocr_lines`（合并 `1.` + 题干、`A.` + 选项、`（` + `）。`、`二、` + `判断题` 等）。
- `pdf_reader.read_pdf(..., ocr="auto"|True|False)`：无文字层且无表格的页面渲染 200dpi 后 OCR；成功页记入 `metadata["ocr_pages"]`，失败 / 未安装 / 关闭时写入明确提示；`loader` / `pipeline` / CLI 透传 `ocr`，`lazyquiz scan --no-ocr` 可关闭。
- 打包版默认包含 OCR 组件（`.[ocr]`）。

### Added — v0.6 打包与发布

- 应用图标 `assets/app.ico` / `app.png`（自绘，窗口与 exe 图标）；主窗口 / 刷题 / 结果 / 预览窗口统一设置图标。
- `packaging/entry_gui.py`、`packaging/version_info.txt`、`scripts/build_windows.py`：PyInstaller `--onedir --windowed` 构建，含图标、版本资源、示例、文档、`ai-pack/README.md`、OCR 运行库与模型；自动生成 `dist/LazyQuiz-v0.6.0-windows-x64.zip`。
- 隐藏自检参数 `--diagnose-out report.json`（版本、示例解析、OCR 可用性与实测）；主循环异常写入数据目录 `crash.log` 并弹窗。
- `.github/workflows/release.yml`：手动或 `v*` 标签触发，在 windows-latest 上测试、构建、冒烟测试并上传 / 发布 ZIP。

### Changed

- 版本号统一提升到 0.6.0（`lazyquiz.__version__`、`schema.GENERATOR`、示例 JSON、文档、打包版本资源）。
- `extract_file` 增加 `ocr` 参数；`load_document` / `read_pdf` 支持 OCR 调度；CLI `scan` 增加 `--no-ocr`；GUI 入口增加隐藏的 `--data-dir` / `--page` / `--diagnose-out`。
- README 重写为 v0.6 完整使用文档并新增首页 / 审校 / 刷题截图。

### Tests

- 新增 `test_study.py`、`test_history.py`、`test_library.py`、`test_ai.py`（本地模拟 OpenAI 服务）、`test_ocr.py`（含扫描 PDF 真 OCR，未安装 RapidOCR 时跳过）；更新 `test_gui_smoke.py` 覆盖「审校 → 保存入库 → 快速练习 → 历史」全流程。核心测试 150+ 用例。

## [0.2.0] - 2026-12-30

### Added

- **审校工作台（GUI）**：`lazyquiz gui [文件]`、`lazyquiz-gui`、`python -m lazyquiz.gui`；tkinter 单窗口，零新增依赖。
  - 打开 `.docx` / `.doc` / `.pdf`；后台线程解析、进度条、可取消；
  - 概要统计、题库名称编辑、待处理提示列表（点击跳题）、题目列表（搜索 / 题型筛选 / 只看待处理）；
  - 逐题编辑：题型、章节、题干、选项文字、答案勾选、解析；添加 / 删除选项并自动重排字母、同步答案；
  - 实时重算内容类提示；解析器建议类提示可“已核对”收起；修改题型后冲突提示自动失效；
  - 保存 JSON：缺答案可确认存为草稿；结构错误拦截并定位；原子写入；
  - 快捷键 `Ctrl+O` / `Ctrl+S` / `Alt+←` / `Alt+→`。
- `lazyquiz.review`：不依赖 Tk 的审校会话模型（`ReviewSession`、`check_question`、`SaveValidationError`）及单元测试。
- 真实题库排版适配（来自 311 题《毛中特》题库实测）：
  - 无分隔符选项：`A鸦片战争`；
  - 以年份 / 年代开头的题干：`2.1938年……`、`11.20世纪50年代……`；
  - 题号与题干粘连的笔误：`2标志着……`（仅在上一题已有选项时启用，避免误判）；
  - 跳过 `二、主观题` 等主观题部分及其答案，直到下一章节 / 题型 / 答案部分；
  - 答案表笔误 `17B.` → 题号 17 答案 B。
- 可选 GUI 集成测试（`LAZY_TEST_GUI=1`）与文档说明。

### Changed

- 版本号提升到 0.2.0；示例题库 JSON 的 `generator` 更新。
- README / 路线图 / 架构说明补充审校工作台的使用与设计。

## [0.1.0] - 2026-12-30

### Added

- 文档读取：`.docx`（段落、表格、Word 自动编号还原）、`.pdf`（文字层与表格，扫描页检测提示）、`.doc`（LibreOffice / Word COM / PowerShell Word COM 三种离线转换后端）。
- 规则解析引擎：章节 / 题型小节 / 题号 / 选项（含同一行多选项、`（A）甲`、空选项标记续行）/ 行内 `答案：` 与 `解析：`。
- 答案表：`1.A 2.B`、`1.AB`、`1-5 DCBAA`、`答案：1.B`、`1.A|2.B`，Word/PDF 表格（题号-答案行、范围表、两列行）。
- 答案作用域：按章节（规范化 `chapter_key`）与题型索引，支持每章题号从 1 开始、章末 / 文末答案表、带标题与不带标题的答案块；在题号全卷连续时支持文末全局答案表的回退匹配。
- 题型推断与冲突修正；判断题答案 `对/错/√/×/正确/错误/T/F` 等归一化。
- 诊断模型 `Issue` 与统计：缺答案、答案越界、题型不符、无效范围、重复答案等。
- 题库 JSON（`schema_version 1.0`）输出、`validate_bank` 校验与稳定的 `question_key`。
- CLI：`lazyquiz scan`、`lazyquiz validate`；退出码 0 / 2 / 1。
- 示例题库 `examples/demo_bank.docx` 与生成的 `examples/demo_bank.json`。
- 测试：70+ 用例，覆盖读取器、答案表、状态机、schema、CLI；可选的 Word `.doc` 集成测试。
- 文档：README、架构说明、格式说明、路线图、贡献指南；GitHub Actions CI。
