# 题库 JSON 格式（schema_version 1.0）

Lazy 输出的题库文件是 UTF-8 编码的 JSON，`ensure_ascii=False`、两空格缩进。结构如下：

```json
{
  "schema_version": "1.0",
  "bank": {
    "name": "题库名称",
    "subject": "科目（可空）",
    "description": "说明（可空）",
    "source_file": "原文件名.docx",
    "generator": "lazyquiz 0.6.0"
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
    }
  ]
}
```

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
| `generator` | string | 生成工具及版本（Lazy 附加字段，读取方可忽略） |

### `questions[]`

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `no` | integer | 建议 | 输出时统一重排为 1..N（与原文题号无关） |
| `type` | string | 是 | `single` 单选 / `multiple` 多选 / `judge` 判断 |
| `stem` | string | 是 | 题干，非空；不包含选项文本 |
| `options` | array | 是* | `{"key": "A"-"H", "text": "非空"}`；单选 / 多选至少 2 项；判断题可省略（读取时按 A=对、B=错 处理） |
| `answer` | array | 是 | 答案字母数组，取值 `A`-`H`；单选题恰好 1 个；判断题恰好 1 个且为 `A`（对）或 `B`（错） |
| `analysis` | string | 否 | 解析，可为空 |
| `chapter` | string | 否 | 章节标题，可为空 |
| `tags` | string[] | 否 | 标签 |
| `difficulty` | integer | 否 | 1–5 |

\* 判断题的 `options` 在输出中始终是 `[{"key":"A","text":"对"},{"key":"B","text":"错"}]`。

## 约定

- 判断题答案使用 `A` 表示“对”、`B` 表示“错”，界面 / 后续刷题引擎负责显示成“对 / 错”；
- 多选题答案是正确选项字母的升序数组，例如 `["A","B","D"]`；
- 缺答案的草稿题 `answer` 为 `[]`，属于不完整题库：`lazyquiz validate` 默认会报错，加
  `--allow-missing-answers` 可只检查结构；
- 读取方可忽略不认识的附加字段；写入方不应依赖 `generator` 等扩展字段。

## 兼容性

字段命名与常见的 schema 1.0 刷题题库保持一致（`schema_version` / `bank` / `questions` /
`no` / `type` / `stem` / `options` / `answer` / `analysis` / `chapter` / `tags` / `difficulty`）。
`generator` 是 Lazy 额外写入的元信息，忽略即可。因此 Lazy 的输出可以直接交给兼容该格式的刷题工具使用。

## 校验

`lazyquiz validate <file.json>`（或 Python 中的 `lazyquiz.validate_bank(data)`）会检查：

- 顶层类型、`schema_version`、`questions` 非空；
- 每题题型、题干、选项数量 / 编号唯一性 / 文本非空；
- 答案项是否合法、是否在选项范围内、单选 / 判断题答案个数；
- `tags`、`difficulty`、`analysis`、`chapter` 类型。

返回的是一组 `Issue`（`code`、`message`、`severity` 等），而不是第一个错误，方便一次修完。

## CLI 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功且没有需要人工检查的提示 |
| `2` | 已生成草稿，但存在缺答案、答案越界等提示，需要人工核对 |
| `1` | 失败：文件不存在、格式不支持、没有识别到题目、写入失败等 |
