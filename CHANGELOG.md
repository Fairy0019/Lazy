# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
