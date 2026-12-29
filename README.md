# Lazy · 离线题库提取与刷题助手

[![CI](https://github.com/Fairy0019/Lazy/actions/workflows/ci.yml/badge.svg)](https://github.com/Fairy0019/Lazy/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)

把老师发的 `.docx` / `.doc` / `.pdf` 题库，在**不联网**的情况下，变成结构化的、可以练习的 JSON。

> **项目状态：v0.2.0。** 核心提取引擎 + 桌面审校工作台（tkinter）已可用；刷题引擎、本地 AI 兜底与 OCR 在路线图中，见 [docs/roadmap.md](docs/roadmap.md)。

## 为什么是 Lazy

- **离线优先**：核心链路（读文档 → 规则解析 → 输出 JSON）全部在本机完成，不发送任何数据，也不需要 API Key。
- **规则驱动，而不是“AI 一把梭”**：题号、选项、答案表、章节/题型作用域这些结构问题用确定性规则解决——快、免费、可测试、可复现。
- **本地 AI 只是可选兜底**：为排版混乱、规则失败的个别分块预留本地模型（llama.cpp + 8B 级模型）与可选在线 API；**绝不拿模型猜答案**。
- **面向非计算机专业同学**：最终形态是双击即用的 Windows 桌面应用；命令行只是核心里程碑。
- **开源**：MIT 协议，欢迎贡献题库样本与解析规则。

## 当前能做什么（v0.2.0）

| 能力 | 状态 |
|---|---|
| **桌面审校工作台**（tkinter）：打开文档、提示清单跳转、逐题编辑、实时校验、保存 JSON | ✅ |
| `.docx` 解析（段落、表格、自动编号还原：`1.` / `（一）` / `第一章` 等） | ✅ |
| `.doc` 解析（调用本机 Word COM 或 LibreOffice 离线转换，不联网） | ✅ 需要安装 Word 或 LibreOffice |
| PDF（文字层）解析 + 表格识别 | ✅ |
| 扫描版 PDF | ⚠️ 检测到无文字页并提示；OCR 见路线图 |
| 题型：单选 / 多选 / 判断 | ✅ |
| 答案：行内 `答案：`、`解析：`，节末 / 章末 / 文末答案表 | ✅ |
| 答案表：`1.A 2.B`、`1.AB`、`1-5 DCBAA`、`答案：1.B`、`1.A|2.B`、表格题号/答案行 | ✅ |
| 章节 + 题型作用域；每章题号从 1 开始；跳过主观题部分 | ✅ |
| 缺答案 / 答案越界 / 题型不符等提示与人工核对清单 | ✅ |
| 刷题模式、错题本、历史记录 | 🚧 v0.3 |
| 本地 AI 兜底、OCR、在线 API | 🚧 后续里程碑 |

## 快速开始

环境：Python 3.11+（Windows 10/11 优先）。

```powershell
git clone https://github.com/Fairy0019/Lazy.git
cd Lazy
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

### 桌面审校工作台（推荐）

![审校工作台界面](docs/images/review-workbench.png)

```powershell
# 打开审校工作台，在里面选择文档
lazyquiz gui

# 或者直接指定要打开的文档
lazyquiz gui examples\demo_bank.docx

# 等价的模块入口
python -m lazyquiz.gui examples\demo_bank.docx
```

工作台流程（只需要鼠标，也支持快捷键）：

1. **选择文档**：点击“打开文档…”或空状态里的“选择文档…”，支持 `.docx` / `.doc` / `.pdf`；也可以直接“打开示例题库”体验。大文档在后台线程解析，进度条可取消。
2. **处理待处理提示**：左侧列出所有提示（缺答案、答案越界、题型不符等），点击任意一条直接跳到对应题目。
3. **逐题核对与修改**：改题型、章节、题干、选项文字、解析；用“正确”勾选框标记答案（单选只能选一个、多选可多选、判断题直接选“对/错”）；可添加 / 删除选项（自动重新编号并同步答案）。所有修改实时生效，提示随内容自动重算。
4. **保存为 JSON**：点击右上角“保存为 JSON…”。如果还有缺答案等提示，会先确认是否保存为草稿；结构错误（例如只有 1 个选项）会被拦下并跳到出错题目。

快捷键：`Ctrl+O` 打开文档、`Ctrl+S` 保存、`Alt+←/→` 上一题 / 下一题；左侧题目列表支持搜索、按题型筛选和“只看待处理”。

### 命令行

扫描一份题库：

```powershell
lazyquiz scan examples\demo_bank.docx -o examples\demo_bank.json
```

输出类似：

```
已生成草稿：examples\demo_bank.json
共 8 题（单选 4 / 多选 1 / 判断 3），已填答案 8，缺答案 0，提示 0 条。
全部题目已识别到答案，可以直接使用。
```

其他用法：

```powershell
# 默认输出到输入文件旁边：<文件名>.lazy.json
lazyquiz scan 我的题库.docx

# JSON 输出到标准输出，提示走 stderr（方便管道 / 脚本）
lazyquiz scan 我的题库.pdf -o - > bank.json

# 覆盖题库名称
lazyquiz scan 毛概题库.docx --name "毛概期末题库"

# 校验题库 JSON
lazyquiz validate examples\demo_bank.json
```

退出码：`0` 全部识别成功；`2` 已生成草稿但仍有需要人工检查的提示；`1` 失败（文件不支持、没有识别到题目等）。

## 支持的输入与排版

### `.docx`

- 正文段落与表格按文档顺序读取；
- **还原 Word 自动编号**（`1.`、`（1）`、`A.`、`第一章` 等）——直接读 `paragraph.text` 是拿不到这些编号的；
- 暂不支持：文本框（`w:txbxContent`）、艺术字、批注、公式（OMML）。如果题目放在文本框中，请先复制到正文或转成纯文本。

### `.doc`

- 离线转换后按 `.docx` 解析，依次尝试：LibreOffice headless → Word COM（pywin32）→ PowerShell Word COM；
- 需要本机安装 **LibreOffice** 或 **Microsoft Word**；也可以直接用 Word 手动另存为 `.docx`。

### `.pdf`

- 文字层 PDF：PyMuPDF 抽取文本块与表格；
- 无文字页（扫描 / 图片页）会列在提示中，当前不自动 OCR，需要人工处理；
- 双栏排版、手写批注、公式仍属于已知限制。

### 题目排版约定

- 题号：`1.`、`1、`、`1）`、`第1题`，以及紧贴年份的 `2.1938年……` / `11.20世纪50年代……`；
- 选项：`A.`、`A、`、`A）`、`A．`、`（A）`，以及没有分隔符的 `A鸦片战争`；支持同一行多个选项（`A. 甲 B. 乙 C. 丙 D. 丁`）和空选项标记后换行继续；
- 题型小节：`一、单选题`、`（二）多项选择题`、`三、判断题` 等（没有小节时会自动推断）；
- 章节：`第一章 …`、`第一节 …`、`专题一 …`、`导论` 等；
- 答案：
  - 行内：`答案：A`、`【答案】A`、`正确答案：AB`、`答案：对` / `√` / `×` / `T` / `F`、`答案：A 解析：…`；
  - 答案表：文末、每章末尾、每题之后均可；支持按章节、按题型分组，支持章内题号重新从 1 开始；
  - 表格：`题号 | 1 | 2 | 3` + `答案 | A | B | C`、`题号 | 1-5 | 6-10` + `答案 | ABCDE | …`、两列 `1 | A` 行、或每行 `1.A | 2.B`；
- 不识别填空题、简答题、论述题等主观题；遇到 `二、主观题` 等标题会自动跳过，直到下一个章节 / 选择题部分 / 答案部分；
- 原文档缺少答案时不会猜测：题目会保留为空答案，并在提示清单里列出。

> 实战验证：一份 311 题的真实《毛中特》题库（9 个章节、选择题与主观题混排、章末答案表、多种排版变体）可被完整识别：311 题全部拿到答案，0 条提示（该题库不随仓库分发）。

更完整的格式说明见 [docs/format.md](docs/format.md)。

## 题库 JSON（schema_version 1.0）

```json
{
  "schema_version": "1.0",
  "bank": {
    "name": "题库名称",
    "subject": "",
    "description": "",
    "source_file": "原文件名.docx",
    "generator": "lazyquiz 0.2.0"
  },
  "questions": [
    {
      "no": 1,
      "type": "single",
      "stem": "题干",
      "options": [{"key": "A", "text": "选项一"}, {"key": "B", "text": "选项二"}],
      "answer": ["A"],
      "analysis": "",
      "chapter": "第一章"
    }
  ]
}
```

- `type`：`single` / `multiple` / `judge`；
- 判断题固定 `A` = 对、`B` = 错，`options` 可省略；
- 多选题 `answer` 列出全部正确选项；`analysis`、`chapter` 可为空字符串；可选 `tags`、`difficulty`（1–5）；
- 该格式与常见的 schema 1.0 刷题题库兼容，方便后续接入刷题界面或现有工具。

## 项目结构

```
src/lazyquiz/
  documents/
    ir.py           与格式无关的块级中间表示（TextBlock / TableBlock）
    docx_reader.py  DOCX 读取 + Word 自动编号还原
    doc_convert.py  .doc → .docx 离线转换（LibreOffice / Word COM）
    pdf_reader.py   PDF 文字层与表格提取
    loader.py       按扩展名分发
  patterns.py       行级识别器（章节 / 题型 / 题号 / 选项 / 答案 / 解析）
  answer_key.py     答案行与答案表识别
  parser.py         状态机 + 答案作用域索引 + 题目定型
  schema.py         数据模型、JSON 校验、稳定题目 key
  pipeline.py       文件 → 结果（bank + 提示）
  review.py         审校会话模型（编辑、实时重算提示、保存校验；不依赖 Tk）
  cli.py            命令行
  gui/
    app.py          tkinter 审校工作台（唯一界面代码）
docs/               架构、格式与路线图
examples/           示例题库（docx 与生成的 json）
tests/              单元测试与集成测试（pytest）；GUI / Word 集成测试为可选项
```

设计细节见 [docs/architecture.md](docs/architecture.md)。

## 开发与测试

```powershell
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m ruff check src tests
```

可选的集成测试（CI 默认跳过）：

```powershell
# 需要本机 Microsoft Word，较慢
$env:LAZY_TEST_WORD = "1"
.\.venv\Scripts\python -m pytest tests\test_word_integration.py -q

# 需要桌面环境：真实驱动审校工作台完成打开→修复→保存全流程
$env:LAZY_TEST_GUI = "1"
.\.venv\Scripts\python -m pytest tests\test_gui_smoke.py -q
```

欢迎贡献：最有价值的是**脱敏后的真实题库样本**（或由其构造的最小复现）+ 对应的单元测试。见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 路线图

- ✅ **v0.2 审校工作台**：tkinter 桌面 GUI（零新增依赖）——选择文档、后台解析与取消、统计与提示列表、点击提示跳转、逐题编辑、实时校验、保存 JSON / 草稿确认。
- **v0.3 刷题引擎（下一步）**：快速 / 顺序 / 随机 / 模拟考试 / 错题本 / 背题模式，SQLite 本地记录。
- **v0.4 本地 AI 兜底（可选增强包）**：`llama-server` + 8B 级中文模型（如 Qwen3-8B，Q4_K_M，8GB 显存），只对规则解析失败的区块做受约束的 JSON 抽取；显存不够自动退回规则模式。
- **v0.5 OCR**：扫描版 PDF / 图片页（RapidOCR，CPU 可跑）。
- **v0.6 可选在线 API + 打包分发**：完整离线包与精简包；不要求同学安装 Python 或任何运行时。

详细的硬件 / 时间预算见 [docs/roadmap.md](docs/roadmap.md)。

## 数据与隐私

- 核心提取完全在本机完成，**不联网、无遥测**；
- `.doc` 转换通过本机安装的 Word / LibreOffice 完成；
- 未来的在线 API 功能必须由用户主动填写 Key 才会发送文本，默认关闭，发送前会明确提示。

## 已知限制（v0.2.0）

- 扫描版 PDF 尚未 OCR；
- 审校工作台只负责“文档 → 可练习 JSON”，刷题界面尚未开始（v0.3）；
- GUI 为浅色主题，暂未做深色模式与小屏触控优化；
- 规则解析无法覆盖极度混乱的自由排版（多栏混合、题目与选项穿插表格、题号缺失），这些将留给后续本地 AI 兜底；
- 公式、图片型选项、`w:txbxContent` 文本框不解析；
- 只有经过测试的排版才能保证高准确率；遇到未覆盖排版时，请按 [CONTRIBUTING.md](CONTRIBUTING.md) 提交最小复现。

## License

[MIT](LICENSE) © 2026 Fairy0019 and Lazy contributors
