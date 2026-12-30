# LazyQuiz · 离线题库与刷题助手

[![CI](https://github.com/Fairy0019/Lazy/actions/workflows/ci.yml/badge.svg)](https://github.com/Fairy0019/Lazy/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue.svg)](pyproject.toml)

把老师发的 `.docx` / `.doc` / `.pdf` 题库，在**不联网**的情况下，变成可审校、可刷题的本地题库。

> **v0.7.5**：在完整离线产品（提取审校、本地题库、六种客观题刷题模式、模拟考试、错题本、历史记录、可选 AI 兜底、OCR、Windows 打包）之上，新增**主观题与对照卡片**：A 浏览背诵 / B 回忆自评 / C 待巩固，离线 jieba 关键词提示、可配置间隔复习、可打印导出，并预留翻译 / 填空等对照题型扩展。v0.7.1 修复首页题目数与深色标题栏；v0.7.2 重设计「开始练习」；v0.7.3 统一左右两栏模式列表并全界面圆角化；v0.7.4 更名 **LazyQuiz** 并改为主从布局的参考答案面板；v0.7.5 在 B / C 主观题窗口新增可点击的「显示参考答案（空格）」按钮，修复 A/B/C 弹出窗口深色模式标题栏仍为白色的问题。

![首页](docs/images/home.png)

## 为什么是 LazyQuiz

- **离线优先**：核心链路（读文档 → 规则解析 → 审校 → 刷题 → 错题 / 历史）全部在本机完成，不联网、无遥测、不需要账号。
- **规则驱动，而不是“AI 一把梭”**：题号、选项、答案表、章节 / 题型作用域这些结构问题用确定性规则解决——快、免费、可测试、可复现。
- **本地 AI 只是可选兜底**：为排版混乱、规则失败的文档预留了本地模型（llama.cpp / Ollama 的 OpenAI 兼容接口）与可选在线 API；**绝不拿模型猜答案**。
- **面向非计算机专业同学**：一个窗口、八个页面；双击即用的 Windows 包；命令行只是给开发者和脚本用的附加入口。
- **开源**：MIT 协议，欢迎贡献脱敏题库样本与解析规则。

## 功能清单（v0.7.5）

| 模块 | 能力 |
|---|---|
| **主观题与对照题** | 识别简答 / 论述 / 材料分析 / 名词解释（`subjective`）以及翻译（`translation`）、填空（`cloze`）、通用对照（`reference`）小节；保留无答案卡片；逐题编辑参考答案、要点与关键词、分类标签；新侧边栏「主观题」页；A 浏览背诵（不记录）/ B 回忆自评（纸笔或键盘）/ C 待巩固；不会 / 模糊进入待巩固，掌握后按间隔（默认 1/3/7/15/30 天，可配置）安排复习，冲刺模式可忽略到期日；导出 Markdown / 可打印 HTML / 纯文本 |
| **导入与审校** | 打开 `.docx` / `.doc` / `.pdf`（文字层）；后台线程解析、进度条、可取消；提示清单点击跳题；逐题编辑题型 / 章节 / 题干 / 选项 / 答案 / 解析（对照卡片可编辑参考答案、要点与关键词）；添加 / 删除选项自动重排字母；实时校验；保存为 JSON；完整题库自动加入本地题库列表 |
| **文档读取** | `.docx` 段落 / 表格 / Word 自动编号还原；`.doc` 离线转换（LibreOffice → Word COM → PowerShell Word COM）；PDF 文字层与表格（自动修复表格吞行） |
| **规则解析** | 章节 / 题型 / 题号 / 选项（含 `A鸦片战争`、同一行多选项、`（A）甲`）/ 行内 `答案：`、`解析：` / 章节末、节末、文末答案表 / 表格答案；主观题 / 翻译 / 填空 / 通用对照小节由独立的第二遍扫描提取，题干副本与答案区重复题目按章节 + 规范化题干配对 |
| **题库管理** | 本地题库目录（按用户数据目录保存）；导入 JSON、查看题目、删除、打开文件夹；格式错误文件单独提示 |
| **刷题模式** | 快速练习（选择即判、自动下一题）、顺序练习、随机练习、模拟考试、错题练习、背题模式 |
| **模拟考试** | 多选题库（可多选）、题型筛选、题量、限时（到点自动交卷）；交卷后统一判分；未作答计错并进入错题本 |
| **错题本** | 客观题最近一次作答错误的题；做对后自动移出；累计答错次数；一键重练（主观题使用独立的“待巩固”卡片组） |
| **历史记录** | SQLite 本地保存每次练习 / 考试；双击查看逐题结果、你的答案与正确答案 |
| **本地 AI 兜底（可选）** | 调用 OpenAI 兼容 `/chat/completions`：本地 llama-server / Ollama 或在线 API；“AI 识别文档…”入口；分块、失败续跑、逐段进度、取消；结果仍走同一套校验与人工审校。当前 AI 提示词只抽取客观题；主观题 / 对照卡片由规则解析提取 |
| **OCR（可选）** | RapidOCR（ONNX，CPU 可跑）自动识别没有文字层的 PDF 页面；检测被识别为扫描页的页面并提示；`--no-ocr` 可关闭 |
| **外观** | 浅色 / 深色模式一键切换（设置页“外观”或侧边栏底部按钮），立即生效并保存到本机设置；设置页支持鼠标滚轮滚动 |
| **打包分发** | PyInstaller onedir + 图标 + 版本资源；`LazyQuiz-v0.7.5-windows-x64.zip`（含 OCR 与 jieba 词典）；GitHub Actions 构建与发布工作流 |

| 首页 | 审校工作台 | 刷题 |
|---|---|---|
| ![首页](docs/images/home.png) | ![审校](docs/images/review-workbench.png) | ![刷题](docs/images/study.png) |
| **主观题卡片页（v0.7）** | **B 回忆自评 + 关键词标签** | **C 待巩固** |
| ![主观题页](docs/images/subjective.png) | ![回忆自评](docs/images/subjective-card.png) | ![待巩固](docs/images/subjective-review.png) |

## 快速开始

### 方式 A：Windows 免安装包（推荐给同学）

1. 下载 / 解压 `LazyQuiz-v0.7.5-windows-x64.zip`（完整离线包，约 196MB，已包含 OCR 与 jieba 离线词典）。
2. 双击 `LazyQuiz.exe`。**不要只把 exe 单独拿出去**，旁边的 `_internal` 文件夹是运行必需的。
3. 数据保存在 `%APPDATA%\LazyQuiz`（题库、`history.db`、`settings.json`），不写注册表，不联网。
4. 未签名的 exe 可能触发 Windows SmartScreen：点“更多信息 → 仍要运行”。

> 完整包内含的本地 AI 模型**不由仓库分发**（约 5GB）。需要离线 AI 识别时，按 [ai-pack/README.md](ai-pack/README.md) 把 `llama-server` 与 GGUF 模型放进 exe 旁边的 `ai-pack\`，或在“设置”里填写已有 Ollama / llama-server 地址。

### 方式 B：源码运行

环境：Python 3.11+（Windows 10/11 优先）。

```powershell
git clone https://github.com/Fairy0019/Lazy.git
cd Lazy
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev,ocr]"   # 不需要 OCR 可去掉 ocr
```

启动应用（统一窗口：刷题 + 审校 + 设置）：

```powershell
lazyquiz gui                      # 或 lazyquiz-gui / python -m lazyquiz.gui
lazyquiz gui examples\demo_bank.docx   # 直接打开一份文档进入审校
```

命令行（可选）：

```powershell
lazyquiz scan examples\demo_bank.docx -o examples\demo_bank.json
lazyquiz scan 扫描版题库.pdf --no-ocr     # 关闭 OCR（默认在安装 rapidocr 时自动启用）
lazyquiz validate examples\demo_bank.json
lazyquiz gui --help
```

`scan` 退出码：`0` 全部识别成功；`2` 已生成草稿但有需要人工检查的提示；`1` 失败。

## 使用指南

1. **导入文档**：左侧点“导入审校” → “打开文档…”（或“AI 识别文档…”）。解析完成后左侧列出待处理提示，点击任意提示跳到对应题目。
2. **审校保存**：修改题干 / 选项 / 勾选答案 / 解析 / 题型 / 章节。内容类提示实时更新；解析器的建议类提示可点“已核对，忽略此项提示”。全部提示处理完后点“保存为 JSON…”：完整题库默认保存到本地题库目录并自动加入题库列表；仍有缺答案时只能另存为草稿（不会进入题库，避免错误题库被拿来刷题）。
3. **主观题 / 对照题**：左侧点“主观题”，题库里的简答 / 论述 / 材料分析 / 名词解释 / 翻译 / 填空 / 通用对照卡片会出现在左侧卡片列表中（“全部卡片 / 待巩固 / 今日到期 / 新卡”四个视图）；**单击任意卡片**，右侧大面板会完整显示题干、来源章节与参考答案（可滚动），并可直接点“B 从这张回忆”或“A 浏览”。也可以选 A 浏览背诵（不记录进度）、B 回忆自评（先回忆，再展开完整参考答案并自评）或 C 待巩固（只练不会 / 模糊的卡片）。详见下方“主观题卡片（v0.7）”。
4. **开始练习（客观题）**：首页选择题库与模式（快速 / 顺序 / 随机 / 错题 / 背题），右上角设置本次题量（0 = 全部）。快速练习选择即判并约 1 秒后自动进入下一题；多选需要点“确认作答”。主观题不会混入客观题练习、考试、错题本或历史统计。
5. **组卷考试**：左侧多选题库（Ctrl 多选），右侧勾选题型、题量、时长（0 = 不限时）→ “开始考试”。交卷或时间到统一判分，未作答计错并进入错题本。
6. **错题本 / 历史记录**：错题本列出最近一次作答错误的客观题，做对后自动移出，可一键重练；历史记录双击查看逐题详情。
7. **设置**：顶部“外观”可切换浅色 / 深色模式（侧边栏底部也有“切换到深色 / 浅色模式”快捷按钮），立即生效并记住选择；下方配置本地 AI、在线 API（可选）、主观题复习间隔 / 冲刺模式与数据目录，页面内容可用鼠标滚轮滚动。

> 关闭练习、交卷、退出等确认框默认聚焦在“否 / 取消”，避免按回车或误触时直接确认。

快捷键：`Ctrl+O` 打开文档（审校）、`Ctrl+S` 保存（审校）、`Alt+←/→` 审校中上/下一题。主观题卡片窗口：点右下角「显示参考答案（空格）」或按 `空格 / 回车` 显示参考答案（A 浏览中空格切换关键词提示）、`← / →` 上/下一张、`1 / 2 / 3` 自评不会 / 模糊 / 掌握、`Esc` 关闭；键盘作答时 `Ctrl+Enter` 显示参考答案。

![深色模式设置页](docs/images/dark-settings.png)

## 主观题卡片（v0.7）

- **完全离线、不依赖大模型**：要点拆分、关键词提取与字面匹配均在本机完成；关键词使用 `jieba` 离线词典（打包时收集 `dict.txt`），不联网、不做语义评判。
- **A / B / C 三种方式**：
  - **A 浏览背诵**：题目 + 完整参考答案 + 要点 / 关键词同屏，翻卡浏览；**不写任何进度记录**，适合快速过一遍或考前突击。
  - **B 回忆自评**：先只看题目，自己作答——可选**纸笔**（先写在纸上）或**键盘**（在输入框打字）；揭晓后完整参考答案始终展示，再点 `不会 / 模糊 / 掌握`（或按 `1 / 2 / 3`）自评。
  - **C 待巩固**：只抽 `不会 / 模糊` 的卡片；标记 `掌握` 后移出待巩固，并按间隔安排下次复习。新卡默认不在待巩固里，需要在 B 中自评后进入。
- **关键词提示（仅提示，不判分）**：B / C 中可独立开关“显示关键词提示”。键盘作答时，每个要点下方用标签显示 `✓ 已提及 / ○ 未提及` 的关键词（规范化后做字面子串匹配，支持在审校中用 `|` 配置同义写法）；纸笔模式只列关键词，不显示命中状态。**参考答案永远完整展示，系统不显示分数、不判定对错**，最终由你自评。
- **待巩固与复习间隔**：`不会 / 模糊` → 进入独立于客观题错题本的“待巩固”卡片组，无固定日期；`掌握` → 移出待巩固，按 `1 → 3 → 7 → 15 → 30` 天的间隔安排（可在“设置 → 主观题复习间隔”改成任意 1–365 天的序列，最多 10 个）。在“设置”勾选**冲刺模式**可忽略到期日：所有卡片随时可练，“今日到期”也直接显示全部卡片。
- **无答案卡片**：原文只有题干没有参考答案时不会被丢弃，也不会阻塞保存；审校时可以稍后补充参考答案、分类标签、要点和关键词。已经保存进本地题库的卡片，也可以在主观题页点击 **“编辑题库…”** 把该题库 JSON 重新打开到审校工作台，补充后覆盖保存即可生效。无答案卡片仍可在 B / C 中自评。
- **可编辑要点**：解析器按枚举 / 段落保守拆分要点并用 jieba 提取关键词；审校页可编辑分类标签、参考答案、要点正文、关键词（`；` 分隔关键词，`|` 分隔同义写法），也可“重新提取要点/关键词”。卡片身份由“规范化章节 + 题干”决定，**修改参考答案或要点不会重置学习进度**。
- **导出可打印卡片**：主观题页右上角“导出卡片 ▾”支持 **Markdown（.md）/ 可打印 HTML（.html）/ 纯文本（.txt）**，导出当前列表（跟随题库 / 题型 / 搜索 / 当前视图筛选）；HTML 自带打印样式与“打印 / 另存为 PDF”按钮。
- **扩展题型**：`translation`（翻译题 / 英译汉 / 汉译英）、`cloze`（填空题 / 完形填空）和 `reference`（通用对照题，如计算 / 证明 / 默写 / 案例）共用同一套“参考答案卡片”框架，只是没有自动判分，直接对照与自评；`category` 字段保留原文小节名用于显示。
- **离线理科题边界**：本版本不引入 Agent / LLM 自动出题；后续如做离线理科题，优先考虑“人工整理 / 导入的题库 + 确定性模板 / 参数化生成 + 可校验的数值 / 符号答案”，而不是让生成模型自由出题。

## AI 识别（可选增强，v0.4）

- 规则解析永远是主路径；只有你在审校页显式点击 **“AI 识别文档…”** 才会调用模型。
- 当前 AI 识别通道只抽取客观题（单选 / 多选 / 判断）；主观题 / 翻译 / 填空 / 通用对照卡片由规则解析提取，不依赖模型。
- 支持两种后端（在“设置 → AI 识别”里选择并填写）：
  - **本地 AI（默认，可完全离线）**：任意 OpenAI 兼容的本地服务，例如
    - Ollama：`http://127.0.0.1:11434/v1`，模型 `qwen3:8b`（先运行 `ollama serve`）；
    - llama-server：`http://127.0.0.1:18080/v1`（如端口被占用可在设置中换成其它端口）。如果留空可执行文件路径，程序会自动在应用旁 `ai-pack\` 里查找 `llama-server` 和 `models\*.gguf` 并启动（需要 8GB 显存以上；建议 Qwen3-8B Q4_K_M，关闭 thinking）。
  - **在线 API（可选）**：默认示例为 DeepSeek（`https://api.deepseek.com/v1`，`deepseek-chat`）；调用前会弹窗确认将把文档文字发送到该地址，费用按你的账号结算。
- 模型只负责“照录抽取”：提示词强制不推测答案；原文无答案时 `answer` 留空并进入人工审校；所有 AI 结果都经过与规则解析相同的归一化、校验与审校界面。
- 调用按题目边界分块（约 4000 字 / 块），逐块显示进度，可取消；单块失败不会中断其它块，失败详情作为提示列出；全部失败时给出可读错误。
- 首次使用请点“测试本地连接 / 测试在线连接”。未配置好时点击“AI 识别文档…”会引导去设置页。

> 说明：仓库与默认安装包**不包含**模型文件或 `llama-server`。本地 AI 路径已在测试中用兼容 OpenAI 协议的模拟服务验证；真实模型的硬件与耗时请参考 [docs/roadmap.md](docs/roadmap.md) 的预算（8GB 显存档位）。

## OCR（扫描版 PDF，v0.5）

- 安装 `.[ocr]`（或使用完整离线包）后，PDF 中没有文字层的页面会自动用 **RapidOCR**（ONNX，CPU）识别；识别结果会与文字层页面一起进入解析。
- OCR 会尽量合并被拆开的题号 / 选项标记（如 `"1."` + `"题干"`、`"A."` + `"选项"`），但识别错误（漏字、符号误读）仍需在审校界面人工核对；**这是有意设计**，不会靠猜补全。
- 未安装 OCR 组件或识别不到文字的页面会在提示清单中列出页码；`--no-ocr` 可在命令行关闭 OCR。
- 已知限制：复杂双栏、手写批注、公式、图片型选项不在保证范围内。

## 支持的输入与排版

- 输入仅支持 `.docx` / `.doc` / `.pdf`。客观题（单选 / 多选 / 判断）走主解析状态机；主观题 / 对照卡片走独立的第二遍扫描：
  - 识别小节标题：`主观题 / 简答题 / 论述题 / 材料分析题 / 名词解释 / 辨析题 / 问答题 / 分析题` → `subjective`；`翻译题 / 英译汉 / 汉译英` → `translation`；`填空题 / 完形填空` → `cloze`；`计算题 / 证明题 / 案例题 / 默写题 / 改错题 / 阅读理解 / 写作` 等 → `reference`（显示原文小节名）。
  - 支持题下 `答案要点：` / `参考答案：` / `参考译文：` 等标记与多行答案；答案区（`参考答案：` 之后）没有逐题标记时，按“题干行 + 后续段落”归入答案。
  - 很多题库把同一道主观题在“题目部分”和“答案部分”各印一次：题干副本按“章节 + 题型 + 规范化题干”与带答案的重复题配对（同题取更完整的答案）；未能配对的题干保留为无答案卡片。
  - 材料分析题小节开头的公共材料段落会自动并入该小节每道小题的题干。
  - Word / PDF 的软换行会按句末标点与枚举标记合并为自然段，再保守拆分要点（枚举标记 / 段落 / 分号；不明确时保持单要点）；关键词由离线 jieba 词典提取，可在审校中修改。
- `.docx`：段落、表格按顺序读取；还原 Word 自动编号（`1.`、`（一）`、`A.`、中文数字 `第一章` 等）；暂不支持 `w:txbxContent` 文本框、艺术字、批注、OMML 公式。
- `.doc`：离线转换（LibreOffice headless → Word COM（pywin32）→ PowerShell Word COM）；需要本机安装 LibreOffice 或 Microsoft Word。
- PDF：文字层与表格；无文字层页自动 OCR（若已安装）。
- 题号：`1.`、`1、`、`1）`、`第1题`，以及 `2.1938年……` / `11.20世纪50年代……`；还有题号与题干粘连的笔误 `2标志着……`（仅上一题已有选项时启用）。
- 选项：`A.`、`A、`、`A）`、`A．`、`（A）`，以及无分隔符的 `A鸦片战争`；支持同一行多个选项和空选项标记后换行。
- 答案：行内 `答案：A`、`【答案】A`、`正确答案：AB`、`答案：对/√/×/T/F`、`答案：A 解析：…`；答案表支持 `1.A 2.B`、`1.AB`、`1-5 DCBAA`、`答案：1.B`、`1.A|2.B`、笔误 `17B.`，以及表格题号-答案行 / 范围表 / 两列行；支持章末、节末、文末答案表，按章节和题型作用域匹配（每章题号从 1 开始也不串）。
- 缺答案 / 答案越界 / 题型冲突 / 选项重复：一律以提示列出，不猜测、不静默丢题。

> 实战验证：一份真实《毛中特》题库（9 章、主客观混排、章末答案表、多种排版变体、主观题题干与参考答案分区重复排版）被识别为 346 题：客观题 311 道（单选 195 / 多选 116，311/311 有答案）+ 主观题卡片 35 张（35/35 有参考答案），0 条提示；该题库不随仓库分发。

## 题库 JSON（schema_version 1.0）

```json
{
  "schema_version": "1.0",
  "bank": {
    "name": "题库名称",
    "subject": "",
    "description": "",
    "source_file": "原文件名.docx",
    "generator": "lazyquiz 0.7.5"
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
    },
    {
      "no": 2,
      "type": "subjective",
      "stem": "简述……的内涵。",
      "category": "简答题",
      "reference_answer": "第一，……。\n第二，……。",
      "answer_points": [
        {"text": "第一，……。", "keywords": ["马克思主义", "两个结合|同中国具体实际相结合"]}
      ],
      "analysis": "",
      "chapter": "第一章"
    }
  ]
}
```

- 客观题 `type`：`single` / `multiple` / `judge`；判断题固定 `A`=对、`B`=错，`options` 可省略；多选题 `answer` 列出全部正确选项；`analysis`、`chapter` 可为空；可选 `tags`、`difficulty`（1–5）。
- 对照卡片 `type`：`subjective`（主观题）/ `translation`（翻译）/ `cloze`（填空）/ `reference`（通用对照）；使用 `category`、`reference_answer`、`answer_points`（`[{"text": "...", "keywords": ["词", "别名1|别名2"]}]`），**不使用 `options` / `answer`**；`reference_answer` 可为空（无答案卡片）。
- 与常见 schema 1.0 客观题题库兼容；完整字段说明见 [docs/format.md](docs/format.md)。

## 项目结构

```
src/lazyquiz/
  documents/          文档 → 块级 IR
    docx_reader.py    DOCX 读取 + Word 自动编号还原
    doc_convert.py    .doc → .docx 离线转换（LibreOffice / Word COM）
    pdf_reader.py     PDF 文字层、表格与（可选）OCR 调度
    ocr.py            RapidOCR 适配 + OCR 行修复
    loader.py         按扩展名分发
  patterns.py         行级识别（章节 / 题型 / 客观题与对照题小节 / 题号 / 选项 / 答案 / 解析）
  answer_key.py       答案行与答案表识别
  parser.py           状态机 + 答案作用域索引 + 题目定型 + 第二遍对照卡片提取入口
  reference_extract.py 主观题 / 翻译 / 填空 / 通用对照小节扫描、答案配对与软换行合并
  reference.py        要点拆分、离线 jieba 关键词提取、字面关键词覆盖提示
  reference_export.py 对照卡片导出（Markdown / 可打印 HTML / 纯文本）
  cards.py            对照卡片牌组：SQLite 进度、间隔复习、待巩固、冲刺模式
  schema.py           数据模型、JSON 校验、稳定题目 key
  pipeline.py         文件 → 结果（bank + 提示）
  review.py           审校会话模型（不依赖 Tk）
  storage.py          用户数据目录 / 路径工具
  library.py          本地题库管理（导入 / 扫描 / 去重 / 删除）
  history.py          SQLite 历史记录与错题本（客观题）
  study.py            刷题 / 考试会话引擎（纯逻辑）
  settings.py         AI / 偏好设置持久化（含主观题间隔与冲刺模式）
  ai.py               AI 识别（OpenAI 兼容接口、分块、提示词、校验）
  llama_runtime.py    可选本地 llama-server 自动发现与启动
  cli.py              命令行（scan / validate / gui）
  gui/
    app.py            LazyApp 主窗口 + 内嵌审校工作台（含对照卡片编辑器）
    study_pages.py    首页 / 组卷考试 / 题库 / 错题本 / 历史 / 设置
    subjective_pages.py 主观题页面（卡片列表 / 待巩固 / 导出）
    subjective_window.py A 浏览 / B 回忆自评 / C 待巩固卡片窗口
    study_window.py   刷题窗口、结果窗口、题库预览
    theme.py          配色与 Tk 小工具
ai-pack/              可选本地 AI 增强包说明（模型不随仓库分发）
packaging/            PyInstaller 入口与版本资源
scripts/build_windows.py  Windows 打包脚本
docs/                 截图、架构、格式、路线图
examples/             示例题库（docx 与生成的 json）
tests/                单元测试 + 可选 GUI / Word 集成测试
```

设计细节见 [docs/architecture.md](docs/architecture.md)，完整路线与决策见 [docs/roadmap.md](docs/roadmap.md)。

## 开发、测试与打包

```powershell
.\.venv\Scripts\python -m pytest -q              # 核心测试（180+ 用例，可选 GUI / Word 测试默认跳过）
.\.venv\Scripts\python -m ruff check src tests scripts   # 代码检查
```

可选的本地集成测试（CI 默认跳过）：

```powershell
# 需要桌面环境：真实驱动 GUI 完成“打开→修复→保存→练习→历史”
$env:LAZY_TEST_GUI = "1"; .\.venv\Scripts\python -m pytest tests\test_gui_smoke.py -q

# 需要本机 Microsoft Word：.doc 转换
$env:LAZY_TEST_WORD = "1"; .\.venv\Scripts\python -m pytest tests\test_word_integration.py -q
```

Windows 打包：

```powershell
.\.venv\Scripts\python -m pip install -e ".[ocr,build]"
.\.venv\Scripts\python scripts\build_windows.py          # 含 OCR；--no-ocr 生成精简包；--skip-zip 不压缩
# 输出：
#   dist\LazyQuiz\LazyQuiz.exe
#   dist\LazyQuiz-v0.7.5-windows-x64.zip
```

- 打包为 PyInstaller `--onedir --windowed`，含图标、版本资源、示例题库、文档、`ai-pack/README.md`、OCR 模型/运行库与 jieba 离线词典数据；本地 `ai-pack` 中的大型运行时与模型文件不会被打进压缩包（仅复制说明文件），成功构建后自动清理 `build\` 中间目录。
- `.github/workflows/release.yml`：手动触发或推送 `v*` 标签时在 windows-latest 上测试、打包、冒烟测试并上传制品（标签构建会附加到 GitHub Release）。
- 运行时可用 `LazyQuiz.exe --diagnose-out report.json` 自检（版本、示例解析、OCR 是否可用及 OCR 实测）。
- 注意：PyInstaller 产物未做代码签名，分发时提醒同学 SmartScreen 提示。

## 数据与隐私

- 核心提取、审校、题库、刷题记录、错题本全部保存在本机 `%APPDATA%\LazyQuiz`（可用 `LAZYQUIZ_DATA_DIR` 或 `--data-dir` 覆盖），不联网、无遥测。
- `.doc` 转换通过本机安装的 Word / LibreOffice 完成。
- AI 识别只在用户主动点击时触发：默认连接本机地址；选择在线 API 时会先弹窗确认，并只把所选文档文字发送到用户填写的服务商。
- API Key 仅保存在本机 `settings.json`（明文），请勿把该文件分享给他人。

## 已知限制（v0.7.5）

- 本地 AI 需要用户自备 `llama-server` / Ollama 或使用在线 API；仓库不分发模型。低配电脑建议仅用规则 + OCR，或在线 API。当前 AI 通道只抽取客观题，不抽取主观题 / 对照卡片。
- OCR 为尽力而为：清晰扫描件效果较好，复杂版面、手写、公式与图片型选项可能出错，需要人工审校。
- 提供浅色 / 深色两种界面主题（不支持跟随系统自动切换）；仅提供 Windows 打包（源码可在其它桌面系统运行）。
- 主观题 / 对照卡片不做自动判分：关键词提示只是字面匹配（不识别语义近义，同义写法需在审校中用 `|` 配置），评分始终由你自评；要点自动拆分和 jieba 关键词提取是保守的辅助，可在审校中修改。
- 翻译 / 填空 / 通用对照题型目前共用“参考答案卡片”框架（直接对照 + 自评），没有专门的逐空自动批改或翻译相似度评分；不支持除 `.docx` / `.doc` / `.pdf` 外的输入格式。
- 题库 JSON 中 API Key / 设置不做加密；内存占用随题库大小增长（万题级无压力）。

## License

[MIT](LICENSE) © 2026 Fairy0019 and LazyQuiz contributors
