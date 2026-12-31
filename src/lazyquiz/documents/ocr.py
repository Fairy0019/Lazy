"""Optional OCR backend (RapidOCR, ONNX runtime, CPU friendly).

The OCR dependency is optional: core installs can still read text-layer PDFs,
and scanned pages produce a warning.  Install with ``pip install lazyquiz[ocr]``
or use the full offline package.
"""

from __future__ import annotations

import importlib.util
import os
import re
import threading
from pathlib import Path

from ..logging_setup import get_logger

logger = get_logger(__name__)


class OCRUnavailableError(RuntimeError):
    """Raised when OCR is requested but RapidOCR is not installed."""


_ENGINE = None  # noqa: ANN001 - lazy RapidOCR instance
_LOCK = threading.Lock()
_CJK = r"\u3400-\u4dbf\u4e00-\u9fff"
_CJK_PUNCT = "，。、；：？！（）【】《》“”‘’"


def ocr_available() -> bool:
    """Whether RapidOCR can be imported in this environment."""

    if os.environ.get("LAZYQUIZ_DISABLE_OCR") == "1":
        return False
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except Exception as exc:
        logger.debug("检测 OCR 组件失败：%s", exc)
        return False


def _get_engine():  # noqa: ANN001
    global _ENGINE
    if _ENGINE is None:
        with _LOCK:
            if _ENGINE is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                except Exception as exc:
                    raise OCRUnavailableError(
                        "未安装 OCR 组件（rapidocr-onnxruntime）。"
                        '请运行 pip install "lazyquiz[ocr]" 或使用完整离线包。'
                    ) from exc
                _ENGINE = RapidOCR()
    return _ENGINE


def clean_ocr_line(line: str) -> str:
    """Tidy a raw OCR line: drop spaces between CJK characters, collapse runs."""

    text = str(line or "").strip()
    if not text:
        return ""
    text = re.sub(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])", "", text)
    text = re.sub(rf"(?<=[{_CJK}])\s+(?=[{_CJK_PUNCT}])", "", text)
    text = re.sub(rf"(?<=[{_CJK_PUNCT}])\s+(?=[{_CJK}])", "", text)
    text = re.sub(r"[ \t\u3000]+", " ", text)
    return text.strip()


_BARE_QUESTION_RE = re.compile(r"^\d{1,3}\s*[.、．)）]$")
_BARE_OPTION_RE = re.compile(r"^[（(]?\s*[A-Ha-h]\s*(?:[）)]|[.、．:：)）])?$")
_BARE_SECTION_RE = re.compile(r"^[一二三四五六七八九十]+\s*[、.．]$")


def merge_ocr_lines(lines: list[str]) -> list[str]:
    """Re-join fragments that OCR detectors often split onto separate lines.

    Examples seen in practice: ``"1."`` + ``"题干……（"`` + ``"）。"`` and
    ``"A."`` + ``"选项内容"``; ``"二、"`` + ``"判断题"``.
    """

    merged: list[str] = []
    index = 0
    total = len(lines)
    while index < total:
        line = str(lines[index] or "").strip()
        if not line:
            index += 1
            continue
        while index + 1 < total:
            nxt = str(lines[index + 1] or "").strip()
            if not nxt:
                break
            if (
                _BARE_QUESTION_RE.match(line)
                or _BARE_OPTION_RE.match(line)
                or _BARE_SECTION_RE.match(line)
            ):
                line = f"{line} {nxt}"
                index += 1
                continue
            if line.endswith(("（", "(", "【")) and nxt[0] in "）)】。，、；：？！":
                line = line + nxt
                index += 1
                continue
            break
        merged.append(line)
        index += 1
    return merged


def recognize_image(image: bytes | str | Path, *, min_score: float = 0.45) -> list[str]:
    """Run OCR on raw image bytes / a path and return cleaned text lines."""

    engine = _get_engine()
    try:
        result, _elapse = engine(image)
    except Exception as exc:
        logger.warning("OCR 识别图像失败：%s", exc)
        raise OCRUnavailableError(f"OCR 识别失败：{exc}") from exc
    if not result:
        return []
    lines: list[str] = []
    for entry in result:
        if not isinstance(entry, (list, tuple)) or len(entry) < 2:
            continue
        text = str(entry[1])
        try:
            score = float(entry[2]) if len(entry) > 2 and entry[2] is not None else 1.0
        except (TypeError, ValueError):
            score = 1.0
        if score < min_score:
            continue
        cleaned = clean_ocr_line(text)
        if cleaned:
            lines.append(cleaned)
    return lines
