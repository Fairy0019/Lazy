# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
