"""Static navigation/mode metadata shared by the main-window page mixins."""

from __future__ import annotations

NAV_ITEMS = [
    ("home", "开始练习"),
    ("subjective", "主观题"),
    ("exam", "组卷考试"),
    ("generator", "出题练习"),
    ("banks", "题库管理"),
    ("wrong", "错题本"),
    ("history", "历史记录"),
    ("review", "导入审校"),
    ("settings", "设置"),
]


PAGE_META = {
    "home": ("开始练习", "客观题（单选 / 多选 / 判断）：选择题库和练习模式，开始今天的复习"),
    "subjective": (
        "主观题与对照题",
        "简答 / 论述 / 材料分析 / 名词解释 / 翻译 / 填空等参考答案卡片：浏览、回忆自评与待巩固",
    ),
    "exam": ("组卷考试", "多选题库与客观题型，设置题量和时长，交卷后统一判分"),
    "generator": (
        "高数出题练习",
        "选择知识点与题量，由本地确定性模板生成高数练习题；自动判分，错题进入错题本",
    ),
    "banks": ("题库管理", "导入 JSON 题库、查看或删除已有题库"),
    "wrong": ("错题本", "客观题最近一次作答错误的题目；重做正确后自动移出"),
    "history": ("历史记录", "双击任意记录查看每次答题的详情"),
    "review": ("导入与审校", "把 Word / PDF 题库文档变成可练习的 JSON"),
    "settings": ("设置", "本地 AI、在线 API（可选）、主观题复习间隔与数据目录"),
}


STUDY_MODE_CARDS = [
    ("quick", "快速练习", "选择即判，自动进入下一题", "快"),
    ("sequential", "顺序练习", "按题库顺序，逐题练习", "序"),
    ("random", "随机练习", "随机抽题，避免记位置", "随"),
    ("exam", "模拟考试", "自定题量与时长，交卷后统一评分", "考"),
    ("wrong", "错题练习", "重做做错的题，做对后自动移出", "错"),
    ("recite", "背题模式", "直接看题干与答案，快速过知识点", "背"),
]


# Simplified-Chinese source labels used to compute the fixed sidebar width.
# The width is calculated from these labels once and then kept identical for
# every interface language, so switching 简体 / 繁體 / English never makes the
# sidebar jump wider or narrower.
SIDEBAR_WIDTH_LABELS: tuple[str, ...] = (
    "离线题库 · 刷题助手",
    "切换到浅色模式",
    "切换到深色模式",
    "数据只保存在本机",
)

