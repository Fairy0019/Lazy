"""Rule-based helpers for reference-answer cards (subjective / translation / cloze).

No language model is involved here:

* :func:`split_answer_points` splits a reference answer into points using
  explicit enumerations (``（1）`` / ``第一，`` / ``一是`` ...) or paragraphs;
* :func:`extract_keywords` picks key terms per point with the offline ``jieba``
  dictionary (with pure-regex fallbacks if jieba is unavailable);
* :func:`coverage_for_points` performs literal keyword-coverage hints for typed
  answers.  It is only a hint — the full reference answer is always shown and
  the learner makes the final self-assessment.
"""

from __future__ import annotations

import re
import unicodedata

from .logging_setup import get_logger
from .textnorm import clean_multiline, clean_text

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Answer point splitting
# ---------------------------------------------------------------------------

_POINT_MARKER_RE = re.compile(
    r"(?:（\s*\d{1,2}\s*）|\(\s*\d{1,2}\s*\)|[①②③④⑤⑥⑦⑧⑨⑩]"
    r"|第\s*[一二三四五六七八九十]+\s*[，,、：:]"
    r"|[一二三四五六七八九十]+\s*是"
    r"|首先\s*[，,、]?|其次\s*[，,、]?|再次\s*[，,、]?|最后\s*[，,、]?)"
)
_POINT_PREFIX_RE = re.compile(
    r"^\s*(?:（\s*\d{1,2}\s*）|\(\s*\d{1,2}\s*\)|[①②③④⑤⑥⑦⑧⑨⑩]"
    r"|第\s*[一二三四五六七八九十]+\s*[，,、：:]\s*"
    r"|[一二三四五六七八九十]+\s*是\s*"
    r"|首先\s*[，,、]?\s*|其次\s*[，,、]?\s*|再次\s*[，,、]?\s*|最后\s*[，,、]?\s*)"
)
_SENTENCE_BOUNDARY = set("。；;！!？?\n")


def _strip_point_prefix(text: str) -> str:
    return _POINT_PREFIX_RE.sub("", text, count=1).strip()


def _split_inline_markers(paragraph: str) -> list[str]:
    """Split one paragraph at enumeration markers preceded by sentence boundaries."""

    positions: list[int] = []
    for match in _POINT_MARKER_RE.finditer(paragraph):
        start = match.start()
        if start == 0:
            positions.append(start)
            continue
        prefix = paragraph[:start]
        # Skip whitespace before the marker and look at the previous character.
        stripped_prefix = prefix.rstrip()
        if stripped_prefix and stripped_prefix[-1] in _SENTENCE_BOUNDARY:
            positions.append(start)
    if len(positions) < 2:
        return [paragraph]
    segments: list[str] = []
    for index, start in enumerate(positions):
        end = positions[index + 1] if index + 1 < len(positions) else len(paragraph)
        segment = paragraph[start:end].strip()
        if segment:
            segments.append(segment)
    return segments


def split_answer_points(reference_answer: str) -> list[str]:
    """Split a reference answer into 1..N study points.

    Conservative by design: only splits on clear inline enumerations (two or
    more markers) or on multiple paragraphs/semicolon-separated items.  A plain
    paragraph stays a single point.
    """

    text = clean_multiline(reference_answer or "")
    if not text:
        return []
    paragraphs = [part.strip() for part in text.split("\n") if part.strip()]

    points: list[str] = []
    for paragraph in paragraphs:
        segments = _split_inline_markers(paragraph)
        if len(segments) >= 2:
            # A short preamble such as "具体包含三层意思：" is kept with point 1.
            points.extend(segments)
        else:
            points.append(paragraph)

    # A leading overview paragraph ending with "：" introduces the following
    # enumerated point ("具体包含三层意思：第一，...").  Fold it into point 1
    # instead of showing it as a separate point.
    merged_points: list[str] = []
    for point in points:
        stripped = point.strip()
        if not stripped:
            continue
        if merged_points and merged_points[-1].endswith(("：", ":")):
            previous = merged_points.pop()
            merged_points.append(previous.rstrip() + stripped)
        else:
            merged_points.append(stripped)
    points = merged_points

    # A single paragraph without enumerations but many semicolon clauses can
    # still be split if there are at least 2 substantial clauses.
    if len(points) == 1 and "；" in points[0]:
        clauses = [clause.strip() for clause in points[0].split("；") if clause.strip()]
        if len(clauses) >= 2 and all(len(clause) >= 4 for clause in clauses):
            points = [clause + "；" for clause in clauses[:-1]] + [clauses[-1] + "。"]

    cleaned: list[str] = []
    for point in points:
        value = _strip_point_prefix(point).strip()
        value = re.sub(r"^\s*[:：]\s*", "", value).strip()
        if value:
            cleaned.append(value)
    return cleaned or [clean_text(text)]


# ---------------------------------------------------------------------------
# Keyword extraction (offline jieba dictionary + rule fallbacks)
# ---------------------------------------------------------------------------

_STOPWORDS = {
    "问题", "实际", "内容", "意义", "作用", "要求", "任务", "目标", "方面",
    "运用", "具有", "不断", "实现", "推进", "加强", "促进", "坚持", "总结",
    "阐述", "主要", "基本", "重要", "伟大", "正确", "全面", "关系", "过程",
    "历史", "时代", "内涵", "发展", "建设", "改革", "革命", "实践", "理论",
    "中国", "中华", "人民", "国家", "社会", "社会主义", "现代化", "课题",
    "经历", "情况", "时候", "工作", "条件", "前提", "基础", "根本", "核心",
}
_QUOTED_RE = re.compile(r"《([^》]{2,30})》|“([^”]{2,40})”|【([^】]{2,30})】|\"([^\"]{2,40})\"")
_SHORT_PHRASE_RE = re.compile(r"[一二三四五六七八九十两]+个[\u4e00-\u9fff]{1,4}")
_ASCII_WORD_RE = re.compile(r"[A-Za-z][A-Za-z\-']{1,24}")
_CJK_SEGMENT_RE = re.compile(r"[\u4e00-\u9fff]{2,}")
_ASCII_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "are",
    "was", "were", "will", "would", "should", "can", "could", "not", "but",
    "you", "your", "they", "their", "its", "into", "about", "which", "what",
    "when", "where", "who", "how", "than", "then", "also", "more", "most",
    "such", "been", "being", "our", "out", "all", "any", "one", "two",
}
_NOUN_POS = ("n", "nz", "ns", "nr", "nt", "nrt", "nrfg", "ng", "eng")


def _clean_term(term: str) -> str:
    return str(term or "").strip(" \t\u3000，。、；：:;,.!?！？（）()《》“”\"'‘’【】[]")


def _usable_term(term: str) -> bool:
    if len(term) < 2:
        return False
    lowered = term.lower()
    if lowered in _ASCII_STOPWORDS:
        return False
    if term in _STOPWORDS:
        return False
    if term.isdigit():
        return False
    return True


def _merge_terms(existing: list[str], new_term: str) -> list[str]:
    term = _clean_term(new_term)
    if not _usable_term(term):
        return existing
    lowered = term.lower()
    for index, old in enumerate(existing):
        old_low = old.lower()
        if old_low == lowered:
            return existing
        if lowered in old_low:
            return existing
        if old_low in lowered:
            existing[index] = term
            return existing
    existing.append(term)
    return existing


def _extract_keywords_with_jieba(text: str) -> list[str]:
    try:
        import logging

        import jieba
        import jieba.analyse as analyse

        # Keep the first-use "Building prefix dict..." log out of CLI/GUI output.
        jieba.setLogLevel(logging.ERROR)
    except Exception as exc:
        logger.warning("加载 jieba 关键词组件失败，将跳过关键词提示：%s", exc)
        return []
    try:
        tags = analyse.extract_tags(text, topK=14, allowPOS=_NOUN_POS)
    except Exception as exc:
        logger.warning("jieba 关键词提取失败：%s", exc)
        return []
    return [str(tag) for tag in tags]


def extract_keywords(point_text: str, max_terms: int = 5) -> list[str]:
    """Extract up to ``max_terms`` key terms for one answer point."""

    text = clean_text(point_text)
    if not text:
        return []
    terms: list[str] = []

    # 1) Quoted titles / concepts and political set phrases are always meaningful.
    for match in _QUOTED_RE.finditer(text):
        for group in match.groups():
            if group:
                terms = _merge_terms(terms, group)
    for match in _SHORT_PHRASE_RE.finditer(text):
        terms = _merge_terms(terms, match.group(0))

    # 2) Offline jieba TF-IDF over noun-like words.
    for tag in _extract_keywords_with_jieba(text):
        terms = _merge_terms(terms, tag)
        if len(terms) >= max_terms + 3:
            break

    # 3) Rule fallback: numbers/dates and short ASCII words (useful for translation).
    for match in re.finditer(r"\d{2,4}\s*年(?:代)?|\d+(?:\.\d+)?\s*(?:%|％|倍|天|年|月|日|小时|分钟)?", text):
        terms = _merge_terms(terms, match.group(0))
    for match in _ASCII_WORD_RE.finditer(text):
        word = match.group(0)
        if len(word) >= 3:
            terms = _merge_terms(terms, word)

    # 4) If still too few, use longest CJK segments (2-8 chars) as coarse terms.
    if len(terms) < 2:
        for segment in _CJK_SEGMENT_RE.findall(text):
            for size in (6, 4):
                for start in range(0, max(0, len(segment) - size + 1), size):
                    piece = segment[start : start + size]
                    terms = _merge_terms(terms, piece)
                    if len(terms) >= max_terms:
                        break
                if len(terms) >= max_terms:
                    break
            if len(terms) >= max_terms:
                break

    return terms[:max(1, int(max_terms))]


def build_answer_points(reference_answer: str, *, max_keywords: int = 5) -> list[dict]:
    """Split an answer into points and attach automatically extracted keywords."""

    points: list[dict] = []
    for point_text in split_answer_points(reference_answer):
        points.append(
            {
                "text": point_text,
                "keywords": extract_keywords(point_text, max_terms=max_keywords),
            }
        )
    return points


# ---------------------------------------------------------------------------
# Literal keyword coverage hints (no semantic model)
# ---------------------------------------------------------------------------


def normalize_for_match(text: str) -> str:
    """NFKC + lowercase + keep only letters / digits / CJK (drop punctuation/space)."""

    normalized = unicodedata.normalize("NFKC", str(text or "")).lower()
    return "".join(ch for ch in normalized if ch.isalnum())


def keyword_aliases(term: str) -> list[str]:
    """Split an alias group like ``两个结合|同中国具体实际相结合``."""

    aliases = [normalize_for_match(part) for part in str(term or "").split("|")]
    return [alias for alias in aliases if alias]


def match_point_keywords(user_text: str, point: dict) -> list[dict]:
    """Return ``[{"term": original, "hit": bool}, ...]`` for one point."""

    normalized_answer = normalize_for_match(user_text)
    results: list[dict] = []
    for term in point.get("keywords") or []:
        aliases = keyword_aliases(term)
        # Ignore one-character aliases (too many accidental hits); require >= 2.
        usable = [alias for alias in aliases if len(alias) >= 2]
        if not usable:
            continue
        hit = bool(normalized_answer) and any(alias in normalized_answer for alias in usable)
        results.append({"term": str(term), "hit": hit})
    return results


def coverage_for_points(user_text: str, points: list[dict]) -> list[dict]:
    """Compute per-point keyword hit summaries for typed-answer hints."""

    summary: list[dict] = []
    for index, point in enumerate(points or [], start=1):
        hits = match_point_keywords(user_text, point)
        hit_count = sum(1 for item in hits if item["hit"])
        summary.append(
            {
                "index": index,
                "hits": hits,
                "hit_count": hit_count,
                "keyword_count": len(hits),
            }
        )
    return summary


def reference_category_label(question: dict) -> str:
    """Display label for a reference card (category if given, else type label)."""

    category = str(question.get("category") or "").strip()
    if category:
        return category
    from .schema import TYPE_LABELS

    return TYPE_LABELS.get(str(question.get("type", "")), "对照题")
