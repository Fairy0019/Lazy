"""Text normalisation helpers shared by readers and the parser."""

from __future__ import annotations

import re
import unicodedata

# Whitespace that is common in Word / PDF text (ideographic space, NBSP, etc.).
_SPACE_CHARS = " \t\u3000\u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f"
_SPACE_RE = re.compile(f"[{re.escape(_SPACE_CHARS)}]+")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff\u2060"), None)

_CJK_RANGES = (
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xF900, 0xFAFF),
    (0x20000, 0x2A6DF),
    (0x2A700, 0x2B73F),
    (0x2B740, 0x2B81F),
    (0x2B820, 0x2CEAF),
    (0x2F800, 0x2FA1F),
)
_CJK_PUNCT = set("，。、；：？！（）【】《》“”‘’…—·「」『』〈〉")
_OPENERS = set("([{（【《〈「『")
_CLOSERS = set(".,;:!?)]}%，。、；：？！）》」』】")


def normalize_line(value: object) -> str:
    """Normalise a single line: remove invisible chars, collapse spaces, strip."""

    if value is None:
        return ""
    text = str(value).translate(_INVISIBLE)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # PDF text sometimes embeds newlines inside a "line"; callers split first,
    # but be forgiving if not.
    text = text.replace("\n", " ")
    text = _SPACE_RE.sub(" ", text)
    return text.strip()


def nfkc(value: object) -> str:
    """Full-width / compatibility normalisation, used for tokens & numbers."""

    return unicodedata.normalize("NFKC", str(value))


def clean_text(value: object) -> str:
    """Collapse all whitespace (including newlines) into single spaces."""

    if value is None:
        return ""
    text = str(value).translate(_INVISIBLE)
    text = _SPACE_RE.sub(" ", text)
    text = re.sub(r"[\r\n\t\f\v]+", " ", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def clean_multiline(value: object) -> str:
    """Normalise multi-line text (analysis) while keeping paragraph breaks."""

    if value is None:
        return ""
    text = str(value).translate(_INVISIBLE)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(low <= code <= high for low, high in _CJK_RANGES)


def _needs_space(left: str, right: str) -> bool:
    """Decide whether two wrapped fragments need a space when joined."""

    if _is_cjk(left) or _is_cjk(right):
        return False
    if left in _CJK_PUNCT or right in _CJK_PUNCT:
        return False
    if left in _OPENERS or right in _CLOSERS:
        return False
    return True


def smart_join(parts: list[str]) -> str:
    """Join wrapped line fragments from the same logical field."""

    out = ""
    for part in parts:
        piece = normalize_line(part)
        if not piece:
            continue
        if not out:
            out = piece
        elif _needs_space(out[-1], piece[0]):
            out = f"{out} {piece}"
        else:
            out = f"{out}{piece}"
    return out.strip()


def preview(text: str, limit: int = 24) -> str:
    """Short one-line preview for issue messages."""

    flat = clean_text(text)
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"
