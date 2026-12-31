# 架构说明

本文记录 LazyQuiz 提取引擎的设计取舍与内部结构，方便贡献者理解“为什么这样写”。

## 设计原则

1. **离线优先**：核心链路不依赖网络与任何云端服务。
2. **规则先行，AI 兜底**：结构清晰的部分（题号、选项、答案表）用确定性规则解决；AI 只作为后续可选插件处理规则失败的区块。
3. **产出草稿而不是静默失败**：能提取的题先提取，问题全部以 `Issue` 列出来，交给审校界面 / 用户判断。
4. **不猜答案**：原文没有答案时 `answer` 为空并报 `missing_answer`；模型也不允许补全答案。
5. **可测试**：所有解析规则都能用纯文本块构造用例；文档读取器用小型生成夹具测试。

## 处理管线

```
 .docx ──► docx_reader ─┐
 .doc  ──► doc_convert ─┼─► Document(blocks) ──► Parser(state machine) ──► ParseResult
 .pdf  ──► pdf_reader ──┘     (TextBlock / TableBlock)      │                │
                                                             │                ├─ questions: list[Question]
                                                             │                ├─ issues: list[Issue]
                                                             │                └─ stats
                                                             └─ answer_key.py: 纯答案行 / 答案表识别
```

- `documents/ir.py`：与格式无关的块级中间表示。`TextBlock` 保存一段正文（可含多行），`TableBlock` 保存表格的二维文本。
- `documents/loader.py`：按扩展名分发；`.doc` 会在临时目录转换后再按 `.docx` 读取，临时目录用完即删。
- `parser.py`：行级状态机，输出客观题模型对象与诊断信息；`parse_document()` 随后运行第二遍对照卡片提取并合并结果。
- `reference_extract.py`（v0.7）：独立的对照卡片扫描器，识别主观题 / 翻译 / 填空 / 通用对照小节，收集题干与答案块，配对重复题干、保留无答案卡片；合并 Word / PDF 软换行。
- `pipeline.py`：把 `Document` 变成 `ExtractionResult`（`Bank` + `Issue` 列表 + 统计）。
- `schema.py`：输出格式的模型与严格校验（`validate_bank`），以及历史错题本 / 对照卡片进度用的 `question_key`（客观题 `type + stem + answer`；对照卡片 `reference + 规范化章节 + 规范化题干`）。

## 读取器细节

### DOCX：自动编号还原

Word 的列表编号存在 `word/numbering.xml`，不在段落文本里。`paragraph.text` 因此会丢失题号，而题号正是后续分块与答案表匹配的基础。

`docx_reader.NumberingResolver` 做以下事情：

- 解析 `w:abstractNum` 中每个层级的 `numFmt` / `lvlText` / `start`，以及 `w:num` 的 `abstractNumId` 映射和 `startOverride`；
- 按 `numId` 维护计数器，遇到段落 `w:numPr` 时递增对应层级并清空更深层计数器；
- 支持 `decimal`、`decimalZero`、`lowerLetter` / `upperLetter`、`lowerRoman` / `upperRoman`、中文计数（`chineseCounting` 等）、`bullet`；
- 把 `%1.%2` 之类的模板替换为实际标号，例如 `1.`、`（一）`、`A.`、`第一章`；
- 生成的标号前缀与段落文本拼接，例如 `"1. 第一题题干"`。

表格按正文顺序读取；合并单元格的重复文本暂未去重（答案表场景下通常不影响）。

### PDF：文字层与表格

- `page.get_text("blocks")` 取文字块，跳过图片块；
- `page.find_tables()` 检测表格；
- **修复表格吞行**：PyMuPDF 有时会把答案表旁边的正文（例如最后一个选项 `B. 乙`、`参考答案`）当成表格首/尾的单格行。`_split_table_blocks` 把这些“只有一个非空格子”的首尾行重新输出为 `TextBlock`，中间的多列表格保留为 `TableBlock`；
- 与表格区域重叠的文字块，只有在其每一行都确实出现在表格单元格里时才会被丢弃，避免丢内容；
- 一页可提取字符少于 15 且没有表格时记为疑似扫描页，写入 `Document.warnings`，由上层转成 `reader_warning` 提示。

### .doc 转换

`documents/doc_convert.py` 依次尝试三个离线后端：

1. LibreOffice headless（`soffice --headless --convert-to docx`）；
2. Word COM（需要 `pywin32`，可选安装）；
3. PowerShell Word COM（Windows + Microsoft Word，零额外依赖，默认路径）。

三者都失败时抛出 `DocConversionError`，CLI 以退出码 1 结束并说明原因。转换完全在本机进行。

## 解析器状态机

### 两种模式

- `questions`：识别章节标题、题型小节、题目开头、选项、行内答案 / 解析；
- `answers`：识别纯答案行、答案表和按章节 / 题型组织的答案表；下一道真正的题目出现时切回 `questions`。

### 行级识别顺序（questions 模式）

1. 纯答案行（`scan_key_line` 非空）→ 关闭当前题、进入答案模式、记录答案（继承当前章节 / 题型上下文）；
2. 当前题已有上下文时：`解析：` / `【解析】` 行 → 追加解析；`答案：` / `【答案】` 行 → 记录行内答案（可同时拆出解析）；
3. `参考答案` 等独立标题 → 进入由标题发起的答案块（见下节）；
4. 章节标题 → 更新章节并清空题型；题型标题 → 更新题型；
5. 题号行（`1.`、`1、`、`第1题` 等，且 `.` 后不能紧跟数字，避免把 `1.5倍` 当成题号）→ 开始新题；
6. 选项行（含同一行多选项拆分、`（A）甲` 形式、空选项标记）→ 追加选项；
7. 其他行 → 根据当前字段追加到题干 / 最后一个选项 / 解析。

`answers` 模式中，章节 / 题型标题只更新“答案上下文”，不会产生假题目；只有当真正的题号行出现时才切回题目模式。因此“文末答案表里又出现了第一章、第二章”不会制造幽灵题。

### 答案作用域：`(chapter_key, section_type, number)`

难点在于题号经常每章、每种题型从 1 重新开始，而答案表可能在：

- 每题后面（行内答案）；
- 每节 / 每章末尾（`参考答案` 之后直接跟答案，或根本没有标题）；
- 全文末尾（可能带章节 / 题型小标题，也可能不带）。

处理方式：

1. **章节规范化**：`chapter_key("第一章 导论")` 与 `chapter_key("第一章")` 都归一到 `"第一章"`，题目标题与答案表标题才能对上；`专题一`、`导论` 等也支持。
2. **显式分组的答案表**：答案块内的章节 / 题型标题覆盖继承的上下文，答案按 `(chapter_key, type, number)` 建立索引。
3. **不带标题的答案块**：
   - 隐式进入（直接出现纯答案行）：沿用在它之前的章节 / 题型上下文（章末 / 节末答案表）；
   - 由 `参考答案` 标题进入：保留继承上下文作为作用域索引，同时把键记录为“全局候选”。
4. **全局候选是否生效，在 `finish()` 时判断**：如果题号在不同章节间重复出现（说明每章从 1 重新编号），全局候选全部禁用，避免章节之间串答案；只有题号在全卷唯一/连续时，才允许其他章节的题目回退到全局候选。
5. 查找顺序：`(chapter, type)` → `(chapter, 无 type)` → `(无 chapter, type)` → `(无, 无)` → 同章节唯一候选 → 全卷唯一全局候选。出现多个不同候选时返回 `ambiguous_answer_key` 而不是猜。

### 题型判定

1. 优先采用题型小节（`single` / `multiple` / `judge`）；
2. 小节缺失时按线索推断：
   - 答案符号是 `对 / 错 / √ / × / 正确 / 错误 / T / F` 且不是纯字母 → `judge`；
   - 答案包含多个不同字母 → `multiple`；
   - 选项正好是“对 / 错”两项 → `judge`；
   - 否则 `single`；
3. 小节与答案冲突时：单选题给出多个字母 → 改判多选；单选 / 多选给出判断符号 → 改判判断；这两种情况都会附加 `type_adjusted` 警告，提示人工核对。

### 答案归一化

- 字母答案：`AB`、`A、B`、`A B`、`选A`、`A.`、全角 `Ａ` 等都能解析；超出已识别选项的字母报 `answer_not_in_options`；
- 判断题：`A / 对 / 正确 / √ / ✓ / T / TRUE / Y / YES / 是 / 1` → `A`；`B / 错 / 错误 / × / ✗ / X / F / FALSE / N / NO / 否 / 0` → `B`；
- 判断题统一输出 `options = [{"A","对"}, {"B","错"}]`，无论原文是否写了选项；
- 缺答案 → `missing_answer`；有答案但无法解析成合法值 → 具体错误（`answer_token_invalid` / `judge_answer_count` 等）或 `answer_unresolved`；不会编造。

### 选项同一行拆分

`A. 甲 B. 乙 C. 丙 D. 丁` 通过标记正则切分，但只接受**从首字母开始连续**的标记序列（A→B→C→D）。如果后续标记不连续，则整行当作首个选项的文本，避免把选项说明里的字母误拆。解析进入 `analysis` 字段后，以 `A.` 开头的行一律视为解析文本，不再当作选项。

## 诊断（Issue）

所有可预期的问题都是 `Issue(code, message, severity, question_no, page)`：

- 读取器警告：`reader_warning`（如扫描页提示）；
- 答案表：`invalid_range_key`、`duplicate_answer_key`、`ambiguous_answer_key`；
- 题目：`empty_stem`、`too_few_options`、`duplicate_option_key`、`empty_option_text`、`type_adjusted`、`missing_answer`、`answer_not_in_options`、`answer_token_invalid`、`single_answer_count`、`judge_answer_count`、`answer_unresolved`。

`ExtractionResult.has_problems()` 只要存在 `warning` / `error` 就为真，CLI 对应退出码 2。

## 审校会话与桌面界面（v0.2）

### 分层

```
ExtractionResult ──► ReviewSession (review.py) ──► LazyApp (gui/app.py + gui/review_page.py)
                      可编辑 Bank + 实时诊断                tkinter 控件与交互
```

- `review.py` **不依赖 tkinter**，可单独单元测试：
  - `ReviewSession` 深拷贝提取结果中的题目，保留原始 `Issue`；
  - `check_question(question)` 根据**当前编辑后的内容**重新计算内容类问题（空题干、选项不足 / 重复 / 文本为空、缺答案、答案不在选项、单 / 多选答案个数、判断题答案等）；
  - 内容类问题实时重算，修好即消失；解析器给出的“建议类”问题（如 `type_adjusted`）与内容类问题分开管理，在内容无误后可由用户点击“已核对，忽略此项提示”收起（`acknowledge`）；修改题型后 `type_adjusted` 也会自动失效；
  - 文档级问题（如扫描页提示）始终保留；
  - `blocking_errors()` 用 `validate_bank(..., allow_missing_answers=True)` 拦截会导致 JSON 不合法的结构错误（例如少于 2 个选项、选项文字为空）；缺答案允许保存为草稿；
  - `save()` 使用临时文件 + `replace` 原子写入，成功后清除 dirty 标记。
- `gui/app.py` 保留主窗口壳（初始化、DPI、样式、入口）；审校工作台逻辑由 `review_page.py` / `review_save.py` / `review_editor.py` / `reference_editor.py` 混入 `LazyApp`：
  - 左侧：概要卡片 + 待处理提示列表 + 题目列表（搜索 / 题型筛选 / 只看待处理）；
  - 右侧：空状态引导或题目编辑器（题型单选、章节、题干、选项与答案、解析）；
  - 后台扫描线程只通过 `queue.Queue` 回传结果，Tk 主线程用 `after` 轮询，避免跨线程操作控件；取消时递增 token，迟到的结果会被丢弃；
  - 所有编辑直接写入 `ReviewSession`，界面刷新做 180ms 防抖；过滤视图激活时重建题目列表，否则只更新当前行，避免打断输入；
  - 文本框使用 `wrap="char"`，避免中文长句被按“单词”换行时在标点后出现过早折行；
  - 文件对话框 / 保存流程封装在 `review_save.py` 的 `_on_save` 与校验 / 目标选择 / 写盘辅助方法中，便于测试时 mock 自绘对话框。

### 测试策略

- `tests/test_review.py`：会话与实时校验逻辑（14+ 用例）；
- `tests/test_gui_smoke.py`：真实驱动统一主窗口完成“打开缺答案文档 → 修复 → 保存并入库 → 切换题型 → 首页快速练习 → 历史记录”全流程，默认跳过，设置 `LAZY_TEST_GUI=1` 后在本机桌面环境运行（CI 不跑 GUI）；
- CI 只跑无桌面依赖的核心测试；Word 与 GUI 集成测试为可选。

## 刷题引擎、题库与统一主窗口（v0.3）

```
%APPDATA%/LazyQuiz/
├─ banks/*.json       本地题库（BankLibrary 管理，可混排客观题与对照卡片）
├─ history.db         SQLite（HistoryStore 客观题历史/错题 + SubjectiveDeck 对照卡片进度）
├─ lazyquiz.log       运行日志（RotatingFileHandler，1MB × 4 轮转）
├─ backups/           手动备份目标目录 + 恢复 / 清空学习记录前自动生成的安全备份
└─ settings.json      AppSettings（AI 端点、默认题量、主题、主观题间隔 / 冲刺模式；在线 API Key 留空，存于系统凭据）
```

- `generator.py`：确定性离线出题模板（高数试点）。每模板由随机参数计算题干、正确答案与解析，统一输出单选 `Question` 字典（4 个不重复选项）；`questions_to_bank_dict()` 可转成 schema 合法题库。无 LLM 调用，答案可验证。
- `backup.py`：`export_backup()` 打包 manifest + 有效题库 + SQLite 快照 + 脱敏设置（API Key 不入包）；`inspect_backup()` 校验 manifest / 路径 / 题库 / SQLite 完整性；`restore_backup()` 先创建安全备份再原子替换题库与数据库，设置恢复时清空 API Key 字段（系统凭据不受影响）。`support.py` 导出诊断 JSON 并脱敏日志。
- `storage.py`：数据目录解析（`--data-dir` / `LAZYQUIZ_DATA_DIR` / 平台默认）、安全文件名、资源定位（示例、文档、图标、`ai-pack`）。
- `credentials.py`：在线 API Key 的系统凭据存储。Windows 通过 `ctypes` 调用 `advapi32!CredWriteW / CredReadW / CredDeleteW` 写入 Windows 凭据管理器（generic credential `LazyQuiz:online_api_key`），不写入 `settings.json`；`AppSettings.load/save` 支持注入 `CredentialStore`，首次加载自动迁移旧版明文并清理，清空密钥时删除系统凭据；非 Windows 或 API 失败时回退本机 `settings.json` 明文保存并记录警告，日志不包含密钥。
- `library.py`：`BankLibrary.scan()` 返回有效题库与无效文件 + 问题列表；`import_json()` 校验后原子写入，相同内容返回已有文件、同名不同内容自动加数字后缀；`flatten_questions()` 为题目附加 `qkey`、`bank_name`、`bank_file` 并补全判断题选项。
- `history.py`：`attempts` + `attempt_items` 两张表（外键级联）；写入用 `with self.conn:` 包裹（失败整体回滚）；错题本 SQL 用 `ROW_NUMBER() OVER (PARTITION BY qkey ORDER BY id DESC)` 取每题最近一次作答，仅保留最近一次为错误的题，并统计历史累计答错次数。`qkey = sha1(type + stem + answer)[:20]`，修改答案后会被视为新题，旧错题不会串到新答案上。
- `study.py`：`StudySession` 纯逻辑状态机——六种模式；`choose()` 处理单选替换、多选切换（考试与即时模式规则一致）；即时模式 `submit_answer()` 提交后锁定，考试 / 背题禁止提交；`finish()` 对考试判全部题（未作答计错），对即时模式只判已提交的题，背题不保存；限时考试使用绝对截止时间 `deadline_ts`，不因系统休眠 / 界面卡顿而延长。`pick_questions` / `sample_exam` 负责抽题。
- `gui/study_window.py`：`StudyWindow` 用 `ScrollArea` + 卡片式选项展示题目；根据 `StudySession` 状态渲染选中 / 正确 / 错误 / 置灰样式；即时模式单选点击即交、多选需“确认作答”，快速 / 错题模式约 1 秒自动下一题；考试模式只记录选择，交卷 / 时间到统一判分；背题模式直接展示答案与解析。`ResultWindow` 提供得分、逐题结果与详情；`BankPreviewWindow` 只读预览题库。
- `gui/study_pages.py`（`StudyPagesMixin`）：侧边栏导航与页面切换骨架，各学习页面分别拆在 `home_page.py` / `exam_page.py` / `banks_page.py` / `wrong_page.py` / `history_page.py` / `settings_page.py`；静态导航常量在 `page_constants.py`。所有页面与审校页共享同一个 `LazyApp` 根窗口，避免多 Tk 根进程 / 多窗口割裂。
- 主题（v0.6.1）：`gui/theme.py` 保存 `LIGHT` / `DARK` 两套同名色板，颜色令牌通过模块全局变量暴露，其他 GUI 模块一律以 `T.BG` 等方式动态读取；切换时 `apply_theme()` 更新令牌并调用 `_rebuild_ui_for_theme()` 重建界面（保留 `ReviewSession` 与当前题目）。`theme_mode` 持久化在 `settings.json`。刷题窗口打开或文档扫描进行中时拒绝切换并提示，避免状态丢失。
- 对话框与焦点（v0.9.1 / v1.0.0 起）：全部改用 `gui/dialogs.py` 自绘无焦点对话框与文件选择器（`takefocus=0`，不调用 `focus_set` / `focus_force`），不再使用系统 `messagebox` / `filedialog`，也不设置默认按钮。
- 滚轮（v0.6.1）：`ScrollArea` 在构造时给 Canvas 绑定 `<MouseWheel>` / Button-4/5，设置页在全部子控件创建后调用 `bind_wheel()` 递归绑定；刷题窗口每次渲染后同样递归绑定。
- 审校保存联动：完整题库默认保存到 `banks/` 并自动出现在题库列表；仍有待处理提示时只允许另存为草稿且拒绝直接写入 `banks/`，防止不完整题库被用于刷题。

## 本地 AI 兜底（v0.4）

- 入口：审校页「AI 识别文档…」；`settings` 页配置默认后端（本地 / 在线）、接口地址、模型、密钥、`llama-server` / GGUF 路径。**规则解析仍是主路径**；AI 是显式触发的替代抽取通道，不自动混入规则结果。
- `ai.py`：
  - `AIConfig` + `chat_completion()` 调用任意 OpenAI 兼容 `/chat/completions`（`urllib`，零新依赖）；`response_format={"type":"json_object"}` 不被支持（HTTP 400 且报错提及）时自动去掉并重试一次；429/5xx 与连接 / 超时错误做有限重试；
  - `SYSTEM_PROMPT` 强制只抽取、不猜答案、无答案留空、只输出 JSON；`parse_json_content()` 兼容代码块与前后说明文字；
  - `make_chunks()` 按章节 / 题型 / 题目边界切分（约 4000 字；最小 500 字），超大单块再按行 / 硬拆；
  - `extract_questions_from_text()` 逐块调用；单块失败记录 `ai_chunk_failed` 后继续；按 `stem|type` 去重；每道题经 `_raw_question_from_ai()` 映射为 `RawQuestion` 后调用现有 `_finalize_question()`（同一套答案归一化、判断题规范化、缺答案提示），保证 AI 结果与规则结果质量门槛一致；
  - `extract_file_with_ai()` 复用 `load_document()`（含 `.doc` 转换与 OCR），把文本块与表格拍平成文字后送入上述管线，产出 `ExtractionResult`，直接进入审校工作台。
- `llama_runtime.py`：`is_service_up()` 通过 `GET <base>/models` 判断本地服务；`ensure_local_server()` 在服务未运行时从设置路径或 `ai-pack/` 查找 `llama-server(.exe)` 与最大 `.gguf`，以 `-m <model> --host --port -c 8192 -ngl 99` 子进程启动并轮询就绪；失败 / 超时提供针对性错误。应用退出时终止自启动进程。
- 隐私：本地后端默认 `http://127.0.0.1:18080/v1`（避开常见的 8080 端口占用；Ollama 可用 `http://127.0.0.1:11434/v1`）；在线后端调用前弹窗确认会把所选文档文字发送到填写的地址。只有用户点击 AI 识别才会发起请求。
- 测试：`tests/test_ai.py` 用本地 `ThreadingHTTPServer` 模拟 OpenAI 服务，覆盖请求结构 / 鉴权、`response_format` 回退、503 重试、HTTP 错误、分块、失败续跑、取消、归一化与缺答案提示、设置切换、`llama_runtime` 发现逻辑与缺失提示。

## 扫描版 PDF OCR（v0.5）

- `documents/ocr.py`：可选依赖 RapidOCR（`rapidocr_onnxruntime`，ONNX，CPU）。首次使用时才实例化引擎；`ocr_available()` 检查模块可导入（`LAZYQUIZ_DISABLE_OCR=1` 可强制关闭）；`clean_ocr_line()` 去掉 CJK 字符之间多余空格；`merge_ocr_lines()` 修复检测框拆行：孤立的题号 / 选项标记 / 题型序号与下一行合并，行尾开括号与下一行闭括号合并。
- `pdf_reader.read_pdf(path, ocr="auto"|True|False)`：对文字字符少于 15 且无表格的页面，按 200dpi 渲染为 PNG 后调用 `recognize_image()`；识别文本作为 `style="ocr"` 的 `TextBlock` 与其它页面内容一起进入解析器；记录 `metadata["ocr_pages"]`；未安装 OCR、关闭 OCR、OCR 无结果或异常分别给出不同提示并列入 `empty_pages`。
- `loader` / `pipeline.extract_file` 透传 `ocr` 参数；CLI `scan --no-ocr` 关闭；默认 `auto` 在安装了 OCR 时自动识别。
- 测试：`tests/test_ocr.py` 覆盖行清洗 / 合并；无 OCR 标记提示；安装 RapidOCR 时把文字 PDF 栅格化为纯图片 PDF 再 OCR，断言 `ocr_pages`、识别文本与题目 / 答案提取（未安装 OCR 时该用例自动跳过）。

## 主观题 / 对照卡片（v0.7）

### 数据模型与提取

- `schema.py`：`OBJECTIVE_TYPES = (single, multiple, judge)`；`REFERENCE_TYPES = (subjective, translation, cloze, reference)`。对照卡片字段为 `category` / `reference_answer` / `answer_points`（不使用 `options` / `answer`）；`reference_answer == ""` 是合法的无答案卡片，`validate_bank` 与 `ReviewSession.check_question` 都不会因此报错。
- `patterns.py`：`detect_reference_header()` 把小节标题映射为 `(kind, category)`（简答 / 论述 / 材料分析 / 名词解释等归入 `subjective`，翻译题 → `translation`，填空题 / 完形填空 → `cloze`，计算 / 证明 / 案例 / 默写 / 改错 / 阅读 / 写作等归入 `reference`，同时保留原文小节名到 `category`）；`detect_skip_header()` 让客观题状态机遇到这些标题时停止吞入客观题。
- `reference_extract.py`：对 IR 做第二遍扫描（与客观题状态机互不影响）：
  - 逐块跟踪章节与对照小节；遇到题号行开启一张卡片，未出现 `答案要点：` 等标记前的内容归入题干，标记后的内容（含后续段落）归入参考答案；
  - 看到 `参考答案：` 等全局答案标题后设置 `answer_context`：后续对照小节若没有逐题答案标记（题目后直接跟答案段落），题干后的第一行即视为答案；例子：`1. 马克思主义中国化` + 解释段落；
  - 材料分析题小节开头的公共材料段落会复制到该小节每道小题的题干；
  - `join_wrapped_lines()` 按句末标点 / 枚举标记识别自然段边界，其余软换行用 `smart_join` 合并（修复 Word 段落内折行导致关键词按断行拆散的问题）；
  - 配对：带答案卡片先按 `(chapter_index, kind, normalized_stem)` 去重并保留更完整的答案；无答案题干副本先按章节 + 题型 + 规范化题干配对，再按同章节 + 同题型 + 同题号唯一候选配对，仍未匹配的保留为无答案卡片；最终按章节与原出现顺序排序。
- `reference.py`：
  - `split_answer_points()` 只在明确枚举（`（1）` / `①` / `第一，` / `一是` / `首先` 等）、段落或分号子句时拆分；开头以冒号结尾的引导段并入第一个枚举要点；不明确时保持单要点；所有要点均可在审校中编辑；
  - `extract_keywords()` 先抓取书名号 / 引号 / 术语与数量短语，再用离线 `jieba.analyse.extract_tags()`（仅名词类词性）排序、过滤停用词、去重 / 包含归并；jieba 不可用时退化为规则切分；
  - `coverage_for_points()` 只做规范化（NFKC + 小写 + 仅保留字母 / 数字 / 汉字）后的字面子串匹配；关键词中的 `|` 拆分等价写法，长度 < 2 的别名忽略；不调用任何模型、不做语义推断，也不产生分数或对错结论。

### 牌组与间隔复习

- `cards.py::SubjectiveDeck` 与客观题历史共用 `history.db`：
  - `reference_cards`：`qkey` 主键，保存 `needs_work`、`stage`、`due_at`、`last_rating`、`last_reviewed_at`、`review_count` 以及最近一次题干 / 章节 / 分类 / 参考答案 / 要点快照（用于题库被删除后“待巩固”卡片仍可复习）；
  - `reference_reviews`：每次自评一行（rating、mode、reviewed_at、stage_after、due_after），供追溯与测试。
- 调度（`rate_progress()` 纯函数）：`unknown`（不会）/ `fuzzy`（模糊）→ `needs_work=True`、`stage=0`、`due_at=None`；`mastered`（掌握）→ `needs_work=False`、`stage=min(stage+1, len(intervals))`、`due_at=now + intervals[stage-1]`，默认 `[1,3,7,15,30]` 天，打满后按最后一个间隔循环。设置页可修改间隔序列，`subjective_cram=True` 时忽略到期日（“今日到期”视图返回全部卡片）。
- `build_deck()` 合并当前加载题库中的对照卡片与进度记录；题库被删除但仍有进度快照的卡片作为孤立卡片保留（`include_orphans`），可按题库 / 题型 / 视图（全部、待巩固、今日到期、新卡、已掌握）过滤。`deck_stats()` 统计各状态数量。

### 界面与导出

- `gui/subjective_pages.py`（`SubjectivePagesMixin`，混入 `StudyPagesMixin`）：侧边栏「主观题」页；纯函数筛选 / 刷新 / 模式启动 / 导出；双击卡片从该卡开始 B 回忆自评；导出菜单显式提供 Markdown（`.md`）/ 可打印 HTML（`.html`）/ 纯文本（`.txt`），导出当前列表（含筛选）。
- `gui/subjective_window.py`（`SubjectiveCardWindow`）：
  - **A 浏览**：题目 + 完整参考答案 + 要点 / 关键词同屏，`←/→` 翻卡、空格切换关键词提示，不调用 `deck.rate()`（测试断言进度表为空）；
  - **B 回忆**：先看题，可选纸笔或键盘输入；揭晓时完整参考答案始终显示；键盘输入会计算每个要点的关键词标签（`✓ 已提及` / `○ 未提及`），纸笔模式只显示关键词标签；关键词提示复选框独立于输入方式，可随时隐藏 / 重新显示；
  - **C 待巩固**：同一界面只加载 `needs_work` 卡片；
  - 自评 `不会 / 模糊 / 掌握`（或 `1/2/3`）写入 SQLite 并自动进入下一张；本次会话内已评卡片不重复记录；最后一张评完显示本组统计。无答案卡片显示提示但仍可自评；
  - 快捷键事件在顶层窗口处理；焦点在输入框内时普通空格 / 回车 / 数字照常输入，仅 `Ctrl+Enter` 揭晓答案。
- `gui/review_editor.py` + `gui/reference_editor.py` 审校编辑器：`type` 单选扩展到 7 种，支持客观题 ↔ 对照卡片互相转换；对照卡片编辑区可编辑分类标签、参考答案、要点正文、关键词（`；` 分隔，`|` 表示同义写法），支持添加 / 删除要点、“重新提取要点/关键词”；无答案时只显示信息提示、不阻塞保存；左侧统计新增“对照卡”计数，题型筛选 / 搜索覆盖对照卡片。
- `review.session_from_bank_file()` + 主观题页“编辑题库…”：把本地题库 JSON 通过 `load_bank_file()` 重新构造成 `ReviewSession` 并在审校工作台打开，解决“保存后才想补充无答案卡片”的后续编辑问题；保存覆盖原 JSON 后题库列表自动刷新，卡片进度因 `qkey` 不依赖答案而保持不变。
- `reference_export.py`：纯函数 `export_markdown` / `export_html` / `export_text`；HTML 自包含打印 CSS、对题干 / 答案 / 关键词全部做 HTML 转义、带“打印 / 另存为 PDF”按钮（`@media print` 隐藏）。
- 客观题隔离：首页练习 / 组卷考试只从 `OBJECTIVE_TYPES` 抽题；错题本与历史仍然是客观题模型，对照卡片进度只写入 `reference_cards` / `reference_reviews`。

### 代码结构与日志（v1.0.4）

- `gui/app.py` 只保留主窗口壳（初始化、DPI 感知与跨屏重建、ttk 样式、入口）；审校工作台按职责拆到 `review_page.py`（加载 / 列表 / 筛选 / 编辑 / 关闭）、`review_save.py`（保存校验 / 草稿确认 / 目标选择 / 入库）、`review_editor.py`（客观题编辑器与编辑事件）、`reference_editor.py`（对照卡片 / cloze / numeric 编辑器），共用常量在 `review_constants.py`。
- `gui/study_pages.py` 只保留 `StudyPagesMixin` 汇总（侧栏、页面切换、刷题启动、设置持久化辅助）；各页面拆到 `home_page.py`、`exam_page.py`、`banks_page.py`、`wrong_page.py`、`history_page.py`、`settings_page.py`，静态导航/模式常量在 `page_constants.py`；各长页面构建函数继续拆为卡片/字段级小方法。
- `credentials.py`：`CredentialStore` + `WindowsCredentialBackend`，系统凭据优先、失败回退 `settings.json`，并负责旧明文迁移 / 清除。
- `logging_setup.py`：`setup_logging(data_dir)` 在数据目录挂载 `RotatingFileHandler`（`lazyquiz.log`，1MB × 4）；`LazyApp` 启动与 CLI `main()` 调用。核心关键路径（settings / library / history / cards / ai / llama_runtime / pipeline / reference / documents）中所有会被容错的 `except Exception` 均补充 `logger.warning/debug/exception` 记录，不再静默 `pass`。
- `docx_reader.py`：`read_docx` 在 python-docx 打开失败时扫描 zip 内 `.rels`，移除目标不存在的内部关系后重建临时 DOCX 重试，并写入 reader_warning；`patterns.split_inline_options` + `parser._start_question` 拆分与题干同段的全角 `A．… B．…` 选项，`_split_inline_answer_note` 拆分 `【答案】B。解析…` 的答案与说明。
- 解析器补充：`detect_reference_part` 处理跨子章节的 `第X部分 … 编程题汇总` 参考分部；`detect_chapter` 将试卷标题作为章节作用域；`answer_key.scan_key_line` 支持带题型前缀 / 分值备注的同组答案行并携带 `section_type`；`reference_extract` 解析填空与计算 / 综合题答案区并与题干桩配对。
- `pdf_reader.py`：`_is_garbled_text` 检测字体编码异常的文字层（控制字符 / `½¾¹»` 等）；OCR 可用时改走 200dpi OCR，不可用或关闭时丢弃乱码页并写入警告，metadata 记录 `garbled_pages`。
- 兼容性：`lazyquiz.gui.app` 继续导出 `LazyApp`、`ReviewApp`、`main`、`TYPE_FILTERS`、`RADIO_TYPE_LABELS` 等旧名称；`lazyquiz.gui.study_pages` 继续导出 `NAV_ITEMS`、`PAGE_META`、`STUDY_MODE_CARDS`、`SIDEBAR_WIDTH_LABELS`。

## 打包（v0.6）

- `packaging/entry_gui.py` 为 PyInstaller 入口；`packaging/version_info.txt` 提供 Windows 版本资源；`scripts/build_windows.py` 执行构建并生成 zip：
  - `--onedir --windowed --name LazyQuiz --icon assets/app.ico --version-file ...`；
  - 通过 `--add-data` 把 `examples/`、`assets/`、`docs/`、`ai-pack/README.md`、`LICENSE`、`README.md` 放进 `_internal`（`storage.resource_dir()` 在冻结时指向 `sys._MEIPASS`）；同时把 README / LICENSE / `examples` / `docs` / `ai-pack` 复制到 exe 旁边，便于用户查看与放置 AI 增强包；
  - 安装 `rapidocr_onnxruntime` 时使用 `--collect-all rapidocr_onnxruntime --collect-all onnxruntime`（含 ONNX 模型与配置 / DLL）并收集 `cv2`、`pyclipper`、`shapely`、`yaml` 等隐藏导入；`--no-ocr` 则显式排除这些模块；
  - v0.7 起使用 `--collect-data jieba` 把离线词典 `dict.txt` 打进包，保证打包环境也能离线提取关键词；`pyproject.toml` 把 `jieba>=0.42` 列为正式依赖。
- 自检：`LazyQuiz.exe --diagnose-out report.json` 输出 `version / frozen / data_dir / example_path / ocr_available / bundled_llama_server / bundled_model / example_extract / ocr_test_lines`；`--smoke-test` 用于启动冒烟（打开文档时等待扫描结束后自动退出）。
- `gui.main()` 对主循环异常写 `data_dir/crash.log` 并弹窗；`_on_close` 关闭自启动的 llama-server 与 SQLite 连接。
- `.github/workflows/release.yml`：`workflow_dispatch` 或 `v*` 标签触发，在 windows-latest 上 `pip install -e ".[ocr,build]"` → 测试 → 构建 → 冒烟 → 上传 artifact，标签构建附加到 GitHub Release。

## v1.0.x additions (1.0.0–1.0.4)

- `src/lazyquiz/i18n.py` (+ `i18n_en.py`, `zh_hant_data.py`): UI localization (Simplified Chinese source, English dictionary, phrase + character conversion to Traditional Chinese), `tr(text, *args, **kwargs)`.
- `src/lazyquiz/gui/dialogs.py`: self-drawn `MessageDialog`, `InputDialog` (subject picker), `FileDialog` (open/save with no auto-focused button), all modal dialogs keep focus on the dialog itself and restore the previous grab.
- `assets/fonts/`: bundled `fusion-pixel.ttf` (Fusion Pixel 12px, OFL 1.1) and `InterHybrid-Regular.ttf` / `InterHybrid-Bold.ttf` (Inter + Noto Sans SC static hybrid, OFL 1.1); `gui/theme.py` loads them privately via `AddFontResourceExW` and switches UI font family (`system` / `pixel` / `opencode`). Pixel font uses negative Tk sizes snapped to 12/24/36px and strips synthetic bold; Inter Hybrid uses a +8% size factor and real Bold face.
- `gui/theme.py` also enables Windows Per-Monitor V2 DPI awareness; `LazyApp` polls `GetDpiForWindow`, rescales layout (`T.set_ui_scale`, `tk scaling`) and rebuilds the UI when the window moves to a monitor with a different DPI.
- `StudyPagesMixin._build_sidebar()` fixes the sidebar width from Simplified-Chinese label metrics (`SIDEBAR_WIDTH_LABELS`, current font/size/DPI) with `pack_propagate(False)`, so switching between 简体中文 / 繁體中文 / English never changes the sidebar width.
- `AppSettings.language` (`zh-Hans` / `zh-Hant` / `en`) and `AppSettings.font_family` (`system` / `pixel` / `opencode`); changing either rebuilds the UI in place while preserving the `ReviewSession`.
- `BankLibrary.update_subject()` writes `bank.subject` atomically; `ReviewSession.set_subject()` edits the draft subject; subject presets live in `lazyquiz.i18n.COMMON_SUBJECTS` with free-form custom names supported.
- Review flow: `LazyApp._on_close_document()` / `_close_review_session()` return to the import selection screen; `_on_save()` closes the loaded document after the success dialog.
