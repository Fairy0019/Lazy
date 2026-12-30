"""Export reference-answer cards as Markdown, printable HTML or plain text."""

from __future__ import annotations

import html
from pathlib import Path

from .cards import type_display_label
from .schema import REFERENCE_TYPES


def _points(question: dict) -> list[dict]:
    points: list[dict] = []
    for point in question.get("answer_points") or []:
        if not isinstance(point, dict):
            continue
        text = str(point.get("text") or "").strip()
        if not text:
            continue
        keywords = [str(keyword).strip() for keyword in point.get("keywords") or [] if str(keyword).strip()]
        points.append({"text": text, "keywords": keywords})
    return points


def _meta_parts(question: dict) -> list[str]:
    parts: list[str] = []
    label = type_display_label(question)
    if label:
        parts.append(label)
    chapter = str(question.get("chapter") or "").strip()
    if chapter:
        parts.append(chapter)
    bank = str(question.get("bank_name") or "").strip()
    if bank:
        parts.append(bank)
    return parts


def _reference_text(question: dict) -> str:
    reference = str(question.get("reference_answer") or "").strip()
    return reference or "（原文未提供参考答案）"


def export_markdown(questions: list[dict], *, title: str = "主观题卡片") -> str:
    """Render cards as a Markdown study sheet."""

    lines: list[str] = [f"# {title}", ""]
    total = len(questions)
    lines.append(f"共 {total} 张卡片。答案要点和关键词仅作复习提示，不参与自动评分。")
    lines.append("")
    for index, question in enumerate(questions, start=1):
        meta = " · ".join(_meta_parts(question))
        stem = str(question.get("stem") or "").strip()
        lines.append(f"## {index}. {stem}")
        lines.append("")
        if meta:
            lines.append(f"*{meta}*")
            lines.append("")
        lines.append("**参考答案**")
        lines.append("")
        reference = _reference_text(question)
        for line in reference.splitlines() or [reference]:
            lines.append(f"> {line}" if line.strip() else ">")
        lines.append("")
        points = _points(question)
        if points:
            lines.append("**答案要点**")
            lines.append("")
            for point_index, point in enumerate(points, start=1):
                lines.append(f"{point_index}. {point['text']}")
                if point["keywords"]:
                    lines.append(f"   - 关键词：{' / '.join(point['keywords'])}")
            lines.append("")
        analysis = str(question.get("analysis") or "").strip()
        if analysis:
            lines.append(f"**解析**：{analysis}")
            lines.append("")
        lines.append("---")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def export_text(questions: list[dict], *, title: str = "主观题卡片") -> str:
    """Render cards as a plain-text study sheet (easy to print or paste)."""

    lines: list[str] = [title, "=" * 40, f"共 {len(questions)} 张卡片", ""]
    for index, question in enumerate(questions, start=1):
        meta = " · ".join(_meta_parts(question))
        lines.append(f"【{index}】{str(question.get('stem') or '').strip()}")
        if meta:
            lines.append(f"    {meta}")
        lines.append("    参考答案：")
        reference = _reference_text(question)
        for line in reference.splitlines() or [reference]:
            lines.append(f"      {line}")
        points = _points(question)
        if points:
            lines.append("    答案要点：")
            for point_index, point in enumerate(points, start=1):
                lines.append(f"      {point_index}. {point['text']}")
                if point["keywords"]:
                    lines.append(f"         关键词：{' / '.join(point['keywords'])}")
        analysis = str(question.get("analysis") or "").strip()
        if analysis:
            lines.append(f"    解析：{analysis}")
        lines.append("")
        lines.append("-" * 40)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


_HTML_STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0 auto; max-width: 860px; padding: 32px 24px 64px;
  color: #111827; background: #ffffff;
  font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC",
               "Noto Sans CJK SC", "SimSun", sans-serif;
  font-size: 15px; line-height: 1.75;
}
header { border-bottom: 2px solid #111827; padding-bottom: 14px; margin-bottom: 22px; }
h1 { font-size: 26px; margin: 0 0 6px; }
.subtitle { color: #4b5563; font-size: 13px; }
.toolbar { margin: 16px 0 0; }
.toolbar button {
  padding: 8px 16px; border: 1px solid #111827; border-radius: 6px;
  background: #111827; color: #ffffff; font: inherit; cursor: pointer;
}
article.card {
  border: 1px solid #d1d5db; border-radius: 10px;
  padding: 18px 20px; margin: 0 0 20px;
  break-inside: avoid; page-break-inside: avoid;
}
.card-head { display: flex; gap: 10px; align-items: baseline; margin-bottom: 8px; }
.card-no { font-weight: 700; color: #2563eb; white-space: nowrap; }
.card-meta { color: #6b7280; font-size: 12px; }
.stem { font-size: 17px; font-weight: 700; margin: 0 0 12px; white-space: pre-wrap; }
.label { font-weight: 700; font-size: 13px; color: #374151; margin: 12px 0 4px; }
.answer { white-space: pre-wrap; }
ol.points { margin: 4px 0 0; padding-left: 22px; }
ol.points li { margin: 6px 0; }
.keywords { color: #4b5563; font-size: 13px; margin-top: 2px; }
.keywords span {
  display: inline-block; border: 1px solid #d1d5db; border-radius: 999px;
  padding: 1px 9px; margin: 2px 6px 2px 0; background: #f9fafb;
}
.analysis { color: #4b5563; font-size: 13px; margin-top: 10px; }
.empty { color: #6b7280; font-style: italic; }
footer { color: #6b7280; font-size: 12px; margin-top: 28px; text-align: center; }
@page { margin: 16mm; }
@media print {
  body { max-width: none; padding: 0; font-size: 12pt; }
  .toolbar { display: none; }
  article.card { border-color: #9ca3af; }
}
"""


def export_html(questions: list[dict], *, title: str = "主观题卡片") -> str:
    """Render a self-contained, print-friendly HTML page."""

    escaped_title = html.escape(title)
    parts: list[str] = [
        "<!DOCTYPE html>",
        '<html lang="zh-CN">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escaped_title}</title>",
        f"<style>{_HTML_STYLE}</style>",
        "</head>",
        "<body>",
        "<header>",
        f"<h1>{escaped_title}</h1>",
        f'<div class="subtitle">共 {len(questions)} 张卡片 · 答案要点和关键词仅作复习提示，不参与自动评分</div>',
        '<div class="toolbar"><button type="button" onclick="window.print()">打印 / 另存为 PDF</button></div>',
        "</header>",
    ]
    for index, question in enumerate(questions, start=1):
        stem = html.escape(str(question.get("stem") or "").strip())
        meta = html.escape(" · ".join(_meta_parts(question)))
        reference = html.escape(_reference_text(question))
        parts.append('<article class="card">')
        parts.append('<div class="card-head">')
        parts.append(f'<span class="card-no">第 {index} 张</span>')
        if meta:
            parts.append(f'<span class="card-meta">{meta}</span>')
        parts.append("</div>")
        parts.append(f'<div class="stem">{stem}</div>')
        parts.append('<div class="label">参考答案</div>')
        empty_class = " empty" if not str(question.get("reference_answer") or "").strip() else ""
        parts.append(f'<div class="answer{empty_class}">{reference}</div>')
        points = _points(question)
        if points:
            parts.append('<div class="label">答案要点</div>')
            parts.append('<ol class="points">')
            for point in points:
                parts.append("<li>")
                parts.append(f'<div>{html.escape(point["text"])}</div>')
                if point["keywords"]:
                    chips = "".join(
                        f"<span>{html.escape(keyword)}</span>" for keyword in point["keywords"]
                    )
                    parts.append(f'<div class="keywords">关键词：{chips}</div>')
                parts.append("</li>")
            parts.append("</ol>")
        analysis = str(question.get("analysis") or "").strip()
        if analysis:
            parts.append(f'<div class="analysis">解析：{html.escape(analysis)}</div>')
        parts.append("</article>")
    parts.append("<footer>由 LazyQuiz 离线导出 · 可直接打印或另存为 PDF</footer>")
    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts) + "\n"


def export_format_for_path(path: str | Path) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in (".html", ".htm"):
        return "html"
    if suffix in (".txt", ".text"):
        return "txt"
    return "md"


def render_export(questions: list[dict], fmt: str, *, title: str = "主观题卡片") -> str:
    if fmt == "html":
        return export_html(questions, title=title)
    if fmt in ("txt", "text"):
        return export_text(questions, title=title)
    return export_markdown(questions, title=title)


def write_export(
    questions: list[dict],
    path: str | Path,
    *,
    fmt: str | None = None,
    title: str = "主观题卡片",
) -> Path:
    target = Path(path)
    chosen = fmt or export_format_for_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_export(questions, chosen, title=title), encoding="utf-8")
    return target


def count_reference_questions(questions: list[dict]) -> int:
    return sum(1 for question in questions if question.get("type") in REFERENCE_TYPES)
