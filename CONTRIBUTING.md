# 贡献指南

感谢你愿意帮助 Lazy 变得更好！这是一个离线优先的开源项目，欢迎提交 issue 和 pull request。

## 开发环境

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check src tests
```

- Python 3.11+；
- 代码风格由 ruff 管理（行宽 100，规则 E/F/W/I/UP/B）；
- 提交前请确保测试与 lint 都通过。

## 最有价值的贡献：真实排版样本（脱敏）

解析规则的改进高度依赖真实文档。请**不要直接上传老师原卷**；优先提供：

1. 一个最小复现文档：保留排版（自动编号、答案表、表格、章节结构），把题目文字替换成“题目一 / 选项甲”之类的占位内容；
2. 实际输出与期望输出；
3. 对应的单元测试（见 `tests/test_parser.py`、`tests/test_readers.py`）。

纯文本层面的解析问题通常只需要在 `tests/test_parser.py` 里用 `parse(...)` 构造几行文本即可。

## 添加新排版支持的步骤

1. 在 `tests/test_parser.py`（或 `test_answer_key.py` / `test_readers.py`）写一个**当前会失败**的最小用例；
2. 判断问题属于哪一层：
   - 文本抽取、自动编号 → `src/lazyquiz/documents/`
   - 行级识别（章节、题型、题号、选项、答案、解析）→ `src/lazyquiz/patterns.py`
   - 答案行 / 答案表 → `src/lazyquiz/answer_key.py`
   - 状态机、作用域、题型与答案归一化 → `src/lazyquiz/parser.py`
   - 输出格式与校验 → `src/lazyquiz/schema.py`
   - 审校编辑与实时校验 → `src/lazyquiz/review.py`
   - 审校工作台界面 → `src/lazyquiz/gui/app.py`（主窗口 / 审校页）
   - 学习页面（首页 / 考试 / 题库 / 错题本 / 历史 / 设置）→ `src/lazyquiz/gui/study_pages.py`
   - 刷题窗口 / 结果 / 预览 → `src/lazyquiz/gui/study_window.py`
   - 刷题引擎逻辑 → `src/lazyquiz/study.py`；历史与错题本 → `src/lazyquiz/history.py`；题库管理 → `src/lazyquiz/library.py`
   - AI 识别 / 本地运行时 → `src/lazyquiz/ai.py`、`src/lazyquiz/llama_runtime.py`
   - 扫描版 PDF OCR → `src/lazyquiz/documents/ocr.py`、`pdf_reader.py`
   - 打包 → `scripts/build_windows.py`、`packaging/`
3. 尽量保持规则保守：宁可把不确定的行留给人工 / 后续 AI 兜底，也不要错误拆题或串答案；
4. 新诊断请使用清晰的 `Issue.code` 与面向用户的中文 `message`；
5. 更新文档（README / docs/format.md）中与行为相关的部分。

## 设计约束（请遵守）

- **核心链路不得引入联网调用**；未来的在线 API 只能是用户显式开启的可选功能；
- **不猜答案**：缺少答案时保持 `answer = []` 并报告问题；
- 新增运行时依赖要谨慎：核心依赖尽量维持只有 `python-docx`、`lxml`、`PyMuPDF`；GUI 用标准库 `tkinter`；
- 不要从其他分发产物中复制代码或资源；所有实现应为本仓库独立编写；
- 测试不应依赖 Microsoft Word，除非标记为可选集成测试（参考 `tests/test_word_integration.py`，由 `LAZY_TEST_WORD=1` 控制）。

## 提交信息与 PR

- 推荐 Conventional Commits：`feat: ...`、`fix: ...`、`docs: ...`、`test: ...`、`refactor: ...`、`chore: ...`；
- PR 描述请说明：动机、改动内容、测试方式；如果是解析规则，请附最小样本；
- 一次 PR 尽量聚焦一件事。

## 可选：Word 集成测试

需要本机安装 Microsoft Word：

```powershell
$env:LAZY_TEST_WORD = "1"
.\.venv\Scripts\python -m pytest tests\test_word_integration.py -q
```

该测试会把生成的 `.docx` 通过 Word COM 另存为 `.doc`，再走 `extract_file` 验证转换与解析。

## 可选：GUI 集成测试

需要桌面环境（Windows / macOS / 带显示服务的 Linux）：

```powershell
$env:LAZY_TEST_GUI = "1"
.\.venv\Scripts\python -m pytest tests\test_gui_smoke.py -q
```

该测试会真实创建审校窗口，完成“打开缺答案文档 → 勾选答案 → 保存 JSON → 切换题型”的流程（原生文件对话框会被 mock）。CI 默认跳过 GUI 与 Word 测试。

手动冒烟：`python -m lazyquiz.gui --smoke-test` 会打开窗口并在约 1 秒后自动关闭。

## 打包 Windows 版本

```powershell
.\.venv\Scripts\python -m pip install -e ".[ocr,build]"
.\.venv\Scripts\python scripts\build_windows.py
```

输出 `dist\LazyQuiz\LazyQuiz.exe` 与 `dist\LazyQuiz-v0.6.0-windows-x64.zip`。构建后建议执行：

```powershell
dist\LazyQuiz\LazyQuiz.exe --smoke-test --data-dir "$env:TEMP\lazy-smoke"
dist\LazyQuiz\LazyQuiz.exe --diagnose-out "$env:TEMP\lazy-diag.json"
```

`--no-ocr` 生成不含 OCR 的精简包；`--skip-zip` 只构建目录。模型文件（约 5GB）不随包分发，按 `ai-pack/README.md` 放置。
