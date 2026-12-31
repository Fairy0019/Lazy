"""Shared constants/helpers for the review workbench type filters."""

from __future__ import annotations

from ..i18n import tr
from ..schema import TYPES

TYPE_FILTERS = {
    "全部题型": None,
    "单选": "single",
    "多选": "multiple",
    "判断": "judge",
    "主观题": "subjective",
    "翻译": "translation",
    "填空": "cloze",
    "对照题": "reference",
}
TYPE_KEYS = TYPES
RADIO_TYPE_LABELS = {
    "single": "单选",
    "multiple": "多选",
    "judge": "判断",
    "subjective": "主观",
    "translation": "翻译",
    "cloze": "填空",
    "reference": "对照",
    "numeric": "数值",
}


def _type_filter_labels() -> list[str]:
    return [tr(key) for key in TYPE_FILTERS]


def _type_filter_value(label: object) -> str | None:
    """Resolve a (possibly localized) type filter label to its stored code."""

    text = str(label or "")
    for key, value in TYPE_FILTERS.items():
        if text in (key, tr(key)):
            return value
    return None
