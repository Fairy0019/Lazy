# 题库 JSON 格式（schema_version 1.0）

LazyQuiz 输出的题库文件是 UTF-8 编码的 JSON，`ensure_ascii=False`、两空格缩进。结构如下：

```json
{
  "schema_version": "1.0",
  "bank": {
    "name": "题库名称",
    "subject": "科目（可空）",
    "description": "说明（可空）",
    "source_file": "原文件名.docx",
    "generator": "lazyquiz 1.0.3"
  },
  "questions": [
    {
      "no": 1,
      "type": "single",
      "stem": "题干文字（  ）。",
      "options": [
        {"key": "A", "text": "选项一"},
        {"key": "B", "text": "选项二"},
        {"key": "C", "text": "选项三"},
        {"key": "D", "text": "选项四"}
      ],
      "answer": ["B"],
      "analysis": "解析文字，可为空字符串。",
      "chapter": "第一章 导论"
    },
    {
      "no": 2,
      "type": "subjective",
      "stem": "简述马克思主义中国化时代化的内涵。",
      "category": "简答题",
      "reference_answer": "第一，坚持马克思主义立场、观点和方法。\n第二，总结实践经验并上升为理论。",
      "answer_points": [
        {"text": "坚持马克思主义立场、观点和方法。", "keywords": ["马克思主义", "立场", "观点"]},
        {"text": "总结实践经验并上升为理论。", "keywords": ["实践经验", "两个结合|同中国具体实际相结合"]}
      ],
      "analysis": "",
      "chapter": "第一章 导论"
    }
  ]
}
```

`questions` 中可混排客观题与对照卡片；两者通过 `type` 区分。

## 字段说明

### 顶层

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `schema_version` | string | 建议 | 固定 `"1.0"`；校验器只接受 `"1.0"` 或省略 |
| `bank` | object | 否 | 题库元信息 |
| `questions` | array | 是 | 至少 1 题 |

### `bank`

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | string | 题库名称；提取时默认取文件名（不含扩展名），可用 `--name` 覆盖 |
| `subject` | string | 科目，可为空 |
| `description` | string | 说明，可为空 |
| `source_file` | string | 原始文件名 |
| `generator` | string | 生成工具及版本（LazyQuiz 附加字段，读取方可忽略） |

### `questions[]`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `no` | integer | 建议 | 输出时统一重排为 1..N（与原文题号无关） |
| `type` | string | 是 | 客观题：`single` 单选 / `multiple` 多选 / `judge` 判断；对照卡片：`subjective` 主观题 / `translation` 翻译 / `cloze` 填空 / `numeric` 数值题 / `reference` 通用对照 |
| `stem` | string | 是 | 题干，非空；不包含选项文本 |
| `options` | array | 客观题是* | `{"key": "A"-"H", "text": "非空"}`；单选 / 多选至少 2 项；判断题可省略（读取时按 A=对、B=错 处理）；对照卡片不带 `options` |
| `answer` | array | 客观题是 | 答案字母数组，取值 `A`-`H`；单选题恰好 1 个；判断题恰好 1 个且为 `A`（对）或 `B`（错）；对照卡片不带 `answer` |
| `analysis` | string | 否 | 解析，可为空 |
| `chapter` | string | 否 | 章节标题，可为空 |
| `material` | string | 否 | 共享材料 / 阅读段落（如英语阅读理解、政治材料题、法学案例题）；同一组客观题可重复此字段。显示在题干上方；`lazyquiz 0.8.0` 起写入，旧读取方可忽略。 |
| `tags` | string[] | 否 | 标签 |
| `difficulty` | integer | 否 | 1–5 |

\* 判断题的 `options` 在输出中始终是 `[{"key":"A","text":"对"},{"key":"B","text":"错"}]`。

#### 共享材料 / 阅读段落的提取规则（v0.8）

- 解析器把以小标题 `阅读理解`、`阅读题` 等开头的客观题小节当作普通阅读章节（不再归入对照卡片）。
- 在客观题小节中，遇到以下显式标记且后面尚未进入具体选项时，开始收集材料：
  - `材料：` / `材料一：` / `材料 1：`；同一组材料可连续出现 `材料一`、`材料二` 等，直到第一道题开始前会合并；
  - `阅读下面的材料 / 短文 / 文本 / 文章，完成……`、`根据材料……`、`Passage 1`、`Text 1` 等。
- 材料持续作用于后续题目，直到出现新的材料标记、下一章节 / 题型标题、参考答案标题或主观题小节；每道题把当前材料写入自己的 `material` 字段（同组题内容相同）。
- 为保守起见，没有显式材料标记的普通段落不会被当作材料；材料收集期间遇到题号行即结束收集并开始出题。审校页可手动编辑每题的 `material`。

### 对照卡片字段（`type` 为 `subjective` / `translation` / `cloze` / `reference`）

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `category` | string | 否 | 原文小节名或自定义分类，例如“简答题”“论述题”“材料分析题”“名词解释”“翻译题”“填空题” |
| `reference_answer` | string | 是（可为空） | 完整参考答案；空字符串表示**无答案卡片**，合法且不阻塞保存 |
| `answer_points` | array | 否 | 答案要点数组；每项 `{"text": "非空要点", "keywords": ["关键词", "同义写法1|同义写法2"]}` |
| `analysis` / `chapter` / `tags` / `difficulty` | — | 否 | 与客观题相同 |

- 对照卡片不使用 `options` 与 `answer`；`keywords` 中的 `|` 表示同一个关键词的等价写法（字面匹配时任一出现即算“已提及”）；`keywords` 只做回忆提示，不参与自动评分。
- 无答案卡片仍会出现在“主观题”页面，可稍后在审校中补充参考答案和要点。

#### 逐空自动批改（`type == "cloze"`，可选字段，v0.9）

```json
{
  "type": "cloze",
  "stem": "马克思主义中国化时代化是____同中国具体实际相结合、同____相结合。",
  "reference_answer": "马克思主义基本原理；中华优秀传统文化",
  "blanks": [
    {"answers": ["马克思主义基本原理"], "case_sensitive": false},
    {"answers": ["中华优秀传统文化"], "case_sensitive": false}
  ]
}
```

- `blanks` 为数组，每项 `{"answers": ["答案", "同义答案"], "case_sensitive": false}`；`answers` 必须是非空字符串数组，`case_sensitive` 可省略（默认 `false`）。
- 比较规则：NFKC 规范化、合并空白、去掉首尾空白与常见句末标点；`case_sensitive=false` 时忽略大小写；任一 `answers` 项完全相等即该空正确。不做语义判断。
- 提取器会在填空题小节中按题干空标记（`____` / `（ ）` / `【 】`）与参考答案（换行 / `；` / `、` / `，` 分隔）自动尝试拆分；拆不出来时留空，由审校页手动编辑或“按题干/参考答案拆分”。
- 未配置 `blanks` 的 `cloze` 卡片仍按普通对照卡片自评。

#### 数值自动批改（`type == "numeric"`，v0.9）

```json
{
  "type": "numeric",
  "stem": "小车的速度是多少？",
  "reference_answer": "12.5 m/s",
  "numeric_answer": "12.5",
  "numeric_tolerance": 0.1,
  "numeric_unit": "m/s"
}
```

- `numeric_answer`：标准数值（字符串或数字，可解析为浮点数；空字符串表示不自动批改，按对照卡片自评）。
- `numeric_tolerance`：非负绝对误差（默认 0，即精确匹配）。
- `numeric_unit`：可选单位，仅用于提示与从作答末尾剥离（如 `m/s`、`%`）。
- 比较规则：NFKC、去空格 / 千分位逗号、支持 `a/b` 简单分数；作答数值与标准值差的绝对值 ≤ 公差 + 1e-9 即正确。填空 / 数值批改结果仅在 B / C 回忆窗口展示，参考答案仍完整显示；卡片进入待巩固 / 复习间隔仍由用户自评 `不会 / 模糊 / 掌握` 决定。
- 卡片进度保存在本机 `history.db` 的 `reference_cards` / `reference_reviews` 表中，键由 `reference + 规范化章节 + 规范化题干` 生成；修改参考答案、要点、关键词不会重置进度。

## 约定

- 判断题答案使用 `A` 表示“对”、`B` 表示“错”，界面 / 后续刷题引擎负责显示成“对 / 错”；
- 多选题答案是正确选项字母的升序数组，例如 `["A","B","D"]`；
- 客观题缺答案的草稿题 `answer` 为 `[]`，属于不完整题库：`lazyquiz validate` 默认会报错，加
  `--allow-missing-answers` 可只检查结构；对照卡片 `reference_answer` 为空是合法的无答案卡片，不需要 `--allow-missing-answers`；
- 读取方可忽略不认识的附加字段；写入方不应依赖 `generator` 等扩展字段。

## 兼容性

字段命名与常见的 schema 1.0 刷题题库保持一致（`schema_version` / `bank` / `questions` /
`no` / `type` / `stem` / `options` / `answer` / `analysis` / `chapter` / `tags` / `difficulty`）。
`generator` 是 LazyQuiz 额外写入的元信息，忽略即可。因此 LazyQuiz 的输出可以直接交给兼容该格式的刷题工具使用。

## 校验

`lazyquiz validate <file.json>`（或 Python 中的 `lazyquiz.validate_bank(data)`）会检查：

- 顶层类型、`schema_version`、`questions` 非空；
- 每题题型、题干、`tags`、`difficulty`、`analysis`、`chapter`、`material` 类型；
- 客观题：选项数量 / 编号唯一性 / 文本非空；答案项是否合法、是否在选项范围内、单选 / 判断题答案个数；
- 对照卡片：`category` 为字符串、`reference_answer` 为字符串（可为空）、`answer_points` 为数组且每个要点 `text` 非空、`keywords` 为非空字符串数组（字符串内部可用 `|` 分隔等价写法）。

返回的是一组 `Issue`（`code`、`message`、`severity` 等），而不是第一个错误，方便一次修完。

## CLI 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功且没有需要人工检查的提示 |
| `2` | 已生成草稿，但存在缺答案、答案越界等提示，需要人工核对 |
| `1` | 失败：文件不存在、格式不支持、没有识别到题目、写入失败等 |
