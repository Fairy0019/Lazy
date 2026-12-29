# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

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
