"""Small dependency-free UI localization helper (简体中文 / English / 繁體中文).

The source strings in the code base are Simplified Chinese.  ``tr(text)``
returns the active language's rendering:

* ``zh-Hans`` – the source string unchanged;
* ``zh-Hant`` – phrase corrections + OpenCC character conversion (``zh_hant_data``),
  or an explicit entry from ``ZH_HANT_PHRASES`` / ``ZH_HANT_OVERRIDES``;
* ``en`` – the translation from ``i18n_en.TRANSLATIONS`` (falls back to source).

Templates with runtime values use ``{name}`` placeholders and are formatted by
``tr("... {name} ...", name=value)``.
"""

from __future__ import annotations

from .i18n_en import TRANSLATIONS as _EN
from .zh_hant_data import S2T_CHARS

LANGUAGES: tuple[str, ...] = ("zh-Hans", "zh-Hant", "en")
LANGUAGE_LABELS: dict[str, str] = {
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
    "en": "English",
}

# Common subjects offered in the bank subject picker; the field still accepts
# any custom subject name typed by the user.
COMMON_SUBJECTS: tuple[str, ...] = (
    "语文",
    "数学",
    "英语",
    "思想政治",
    "历史",
    "地理",
    "物理",
    "化学",
    "生物",
    "计算机基础",
    "专业课",
    "其他",
)

_language = "zh-Hans"

# Common mainland-Chinese UI wording -> Traditional Chinese (Taiwan/HK) wording.
# Applied before character-level conversion; keys/values are both Traditional
# after replacement so the char map leaves them untouched.
ZH_HANT_PHRASES: dict[str, str] = {
    "设置": "設定",
    "软件": "軟體",
    "文件": "檔案",
    "文档": "檔案",
    "文件夹": "資料夾",
    "默认": "預設",
    "信息": "資訊",
    "网络": "網路",
    "打印": "列印",
    "导出": "匯出",
    "导入": "匯入",
    "加载": "載入",
    "界面": "介面",
    "视频": "影片",
    "屏幕": "螢幕",
    "鼠标": "滑鼠",
    "光标": "游標",
    "窗口": "視窗",
    "对话框": "對話框",
    "弹窗": "彈窗",
    "题库": "題庫",
    "这里": "這裡",
    "那里": "那裡",
    "哪里": "哪裡",
    "里面": "裡面",
    "里边": "裡邊",
    "心里": "心裡",
    "家里": "家裡",
    "夜里": "夜裡",
    "题目": "題目",
    "题干": "題幹",
    "选项": "選項",
    "答案": "答案",
    "解析": "解析",
    "章节": "章節",
    "题型": "題型",
    "单选": "單選",
    "多选": "多選",
    "判断": "判斷",
    "主观题": "主觀題",
    "对照卡": "對照卡",
    "对照题": "對照題",
    "错题本": "錯題本",
    "错题": "錯題",
    "历史记录": "歷史記錄",
    "练习": "練習",
    "考试": "考試",
    "交卷": "交卷",
    "复习": "複習",
    "背诵": "背誦",
    "回忆": "回憶",
    "掌握": "掌握",
    "模糊": "模糊",
    "待巩固": "待鞏固",
    "冲刺": "衝刺",
    "间隔": "間隔",
    "到期": "到期",
    "新卡": "新卡",
    "自评": "自評",
    "题目列表": "題目列表",
    "当前文档": "目前檔案",
    "题库名称": "題庫名稱",
    "保存": "儲存",
    "另存": "另存",
    "编辑": "編輯",
    "删除": "刪除",
    "刷新": "重新整理",
    "搜索": "搜尋",
    "筛选": "篩選",
    "复制": "複製",
    "粘贴": "貼上",
    "撤销": "復原",
    "预览": "預覽",
    "主题": "主題",
    "浅色": "淺色",
    "深色": "深色",
    "字号": "字級",
    "字体": "字型",
    "语言": "語言",
    "简体": "簡體",
    "繁体": "繁體",
    "系统": "系統",
    "像素": "像素",
    "同款": "同款",
    "在线": "線上",
    "离线": "離線",
    "本机": "本機",
    "设备": "裝置",
    "保存为": "儲存為",
    "打开": "開啟",
    "选择": "選擇",
    "请选择": "請選擇",
    "已选择": "已選擇",
    "未分类": "未分類",
    "未命名": "未命名",
    "全部": "全部",
    "内容": "內容",
    "程序": "程式",
    "运行": "執行",
    "错误": "錯誤",
    "提示": "提示",
    "确定": "確定",
    "取消": "取消",
    "返回": "返回",
    "关闭": "關閉",
    "退出": "退出",
    "开始": "開始",
    "完成": "完成",
    "成功": "成功",
    "失败": "失敗",
    "格式": "格式",
    "数据": "資料",
    "历史": "歷史",
    "记录": "記錄",
    "统计": "統計",
    "正确": "正確",
    "答案要点": "答案要點",
    "关键词": "關鍵詞",
    "参考答案": "參考答案",
    "学科": "學科",
    "科目": "科目",
    "数学": "數學",
    "英语": "英語",
    "语文": "語文",
    "物理": "物理",
    "化学": "化學",
    "生物": "生物",
    "地理": "地理",
    "思想政治": "思想政治",
    "计算机基础": "計算機基礎",
    "专业课": "專業課",
    "其他": "其他",
    "内容字体": "內容字型",
    "等宽": "等寬",
    "公式": "公式",
    "自动": "自動",
    "批改": "批改",
    "判分": "判分",
    "填空": "填空",
    "数值题": "數值題",
    "材料": "材料",
    "章节统计": "章節統計",
    "学习": "學習",
    "概览": "概覽",
    "进度": "進度",
    "卡片": "卡片",
    "记忆": "記憶",
    "快捷键": "快捷鍵",
    "空格": "空格",
    "回车": "Enter",
    "上一题": "上一題",
    "下一题": "下一題",
    "上一张": "上一張",
    "下一张": "下一張",
    "跳过": "跳過",
}

# Explicit Traditional Chinese overrides for full UI strings when the
# mechanical conversion reads awkwardly.  Optional: add as needed.
ZH_HANT_OVERRIDES: dict[str, str] = {}


def normalize_language(value: object) -> str:
    text = str(value or "").strip()
    aliases = {
        "zh": "zh-Hans",
        "zh-cn": "zh-Hans",
        "zh-hans": "zh-Hans",
        "zh_hans": "zh-Hans",
        "cn": "zh-Hans",
        "zh-tw": "zh-Hant",
        "zh-hk": "zh-Hant",
        "zh-hant": "zh-Hant",
        "zh_hant": "zh-Hant",
        "tc": "zh-Hant",
        "en": "en",
        "en-us": "en",
        "en-gb": "en",
        "english": "en",
    }
    normalized = aliases.get(text.lower())
    if normalized is None:
        normalized = text if text in LANGUAGES else "zh-Hans"
    return normalized


def set_language(value: object) -> str:
    global _language
    _language = normalize_language(value)
    return _language


def get_language() -> str:
    return _language


def _to_traditional(source: str) -> str:
    text = source
    for simplified, traditional in ZH_HANT_PHRASES.items():
        if simplified in text:
            text = text.replace(simplified, traditional)
    return "".join(S2T_CHARS.get(char, char) for char in text)


def tr(text: object, *args, **kwargs) -> str:
    """Translate a Simplified-Chinese source string to the active language.

    Positional/keyword arguments format ``{0}`` / ``{name}`` placeholders.
    """

    source = str(text)
    if not source:
        return source
    if _language == "zh-Hans":
        result = source
    elif _language == "zh-Hant":
        result = ZH_HANT_OVERRIDES.get(source)
        if result is None:
            result = _to_traditional(source)
    else:
        result = _EN.get(source, source)
    if args or kwargs:
        try:
            return result.format(*args, **kwargs)
        except (KeyError, IndexError, ValueError):
            return result
    return result


def has_translation(text: str) -> bool:
    """Return True when an explicit English translation exists for ``text``."""

    return text in _EN


def subject_display(value: object) -> str:
    """Display label for a stored bank subject (empty -> 未分类)."""

    cleaned = str(value or "").strip()
    if not cleaned:
        return tr("未分类")
    if cleaned in COMMON_SUBJECTS:
        return tr(cleaned)
    return cleaned


def subject_from_display(text: object) -> str:
    """Map a picker label (localized preset / 未分类 / custom text) to storage."""

    cleaned = str(text or "").strip()
    if not cleaned or cleaned in (tr("未分类"), "未分类", "Uncategorized", "未分類"):
        return ""
    for preset in COMMON_SUBJECTS:
        if cleaned == tr(preset):
            return preset
    return cleaned


def subject_choices(current: object = "") -> list[str]:
    """Preset labels for the subject combobox, including the current custom one."""

    values = [tr("未分类"), *(tr(subject) for subject in COMMON_SUBJECTS)]
    display = subject_display(current)
    if display not in values:
        values.append(display)
    return values


__all__ = [
    "COMMON_SUBJECTS",
    "LANGUAGES",
    "LANGUAGE_LABELS",
    "get_language",
    "has_translation",
    "normalize_language",
    "set_language",
    "subject_choices",
    "subject_display",
    "subject_from_display",
    "tr",
]
