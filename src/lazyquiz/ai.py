"""Optional AI-assisted extraction (local llama-server / Ollama or online API).

The rules-based extractor remains the primary path.  This module is only used
when the user explicitly asks for AI extraction.  It talks to any
OpenAI-compatible ``/chat/completions`` endpoint; the default configuration
targets a local service so the feature can work fully offline.

Hard rules baked into the prompt and the post-processing:

* the model only *extracts* — it must never guess or invent answers;
* every AI question goes through the same finalisation/validation code as the
  rules-based parser, so type inference, judge canonicalisation and answer
  checks stay consistent;
* calls are chunked and individual chunk failures are reported as issues
  instead of aborting everything.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .diagnostics import Issue
from .documents import Document, load_document
from .documents.ir import TableBlock, TextBlock
from .logging_setup import get_logger
from .parser import (
    RawOption,
    RawQuestion,
    _finalize_question,
    _KeyIndex,
    tokenize_answer_value,
)
from .patterns import (
    ANSWER_HEADER_RE,
    detect_chapter,
    detect_skip_header,
    detect_type_header,
    match_question_start,
    parse_option_line,
)
from .pipeline import ExtractionResult
from .schema import OBJECTIVE_TYPES, Bank, Question
from .textnorm import clean_text, normalize_line

logger = get_logger(__name__)

SYSTEM_PROMPT = """你是一个严谨的题库录入助手。用户会给你一段中文题库文本（可能只是全文的一部分），请只提取其中的【单选题、多选题、判断题】，不要提取填空题、简答题、论述题、材料分析题等主观题。

只输出一个 JSON 对象，不要 Markdown 代码块，不要任何解释文字。格式：
{"questions":[{"no":1,"type":"single","stem":"题干","options":[{"key":"A","text":"选项内容"}],"answer":["A"],"analysis":"","chapter":""}]}

规则：
1. type 只能是 single（单选）、multiple（多选）、judge（判断）。
2. 题干只保留题目文字，不要把 A/B/C/D 选项混进题干；去掉题号。
3. 选项按原文拆分，key 用 A、B、C、D…；判断题没有显式选项时，options 输出 [{"key":"A","text":"对"},{"key":"B","text":"错"}]。
4. 答案必须来自原文，禁止推测、禁止编造。单选 answer 只填 1 个字母；多选列出全部正确字母；判断题用 ["A"] 表示对、["B"] 表示错。
5. 如果原文没有给出某题答案：answer 填 []，analysis 写“原文未提供答案”，绝不要自己补答案。
6. 如果题目与答案分开（例如文末有答案表），先解析答案表再按题号把答案照录回对应题目；答案表本身不要当作题目输出。若片段内没有答案表，就不要猜。
7. 不要漏题，也不要重复；chapter 填该题所属章节标题（如“第一章 …”），识别不到就留空；analysis 原文有解析才保留。
8. 如果这段文本里没有可提取的选择题，输出 {"questions":[]}。"""

DEFAULT_CHUNK_CHARS = 4000
TRANSIENT_HTTP_CODES = {429, 500, 502, 503, 504}


class AIError(RuntimeError):
    """Any AI request / response problem that can be shown to the user."""


@dataclass
class AIConfig:
    base_url: str
    model: str
    api_key: str = ""
    backend: str = "local"  # "local" or "online"
    timeout: float = 180.0
    max_retries: int = 1
    chunk_chars: int = DEFAULT_CHUNK_CHARS
    max_tokens: int = 4096


def config_from_settings(settings) -> AIConfig:  # noqa: ANN001 - avoid import cycle
    active = settings.active_ai()
    return AIConfig(
        base_url=active["base_url"],
        model=active["model"],
        api_key=active["api_key"],
        backend=active["backend"],
    )


class _HTTPStatus(Exception):
    def __init__(self, code: int, detail: str) -> None:
        super().__init__(f"HTTP {code}: {detail}")
        self.code = code
        self.detail = detail


def endpoint_url(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise AIError("未填写 AI 接口地址。")
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise AIError("AI 接口地址格式不正确，应以 http:// 或 https:// 开头。")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _post_json(url: str, payload: dict, api_key: str, timeout: float) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "lazyquiz/0.6",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:800]
        except Exception as read_exc:
            logger.debug("读取 AI HTTP 错误响应失败：%s", read_exc)
            detail = ""
        logger.warning("AI 请求返回 HTTP %s：%s", exc.code, detail[:200])
        raise _HTTPStatus(exc.code, detail) from exc
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError):
            logger.warning("AI 请求超时：%s", url)
            raise AIError("AI 请求超时，请稍后重试或检查服务状态。") from exc
        logger.warning("无法连接 AI 服务 %s：%s", url, reason)
        raise AIError(f"无法连接 AI 服务：{reason}") from exc
    except TimeoutError as exc:
        logger.warning("AI 请求超时：%s", url)
        raise AIError("AI 请求超时，请稍后重试或检查服务状态。") from exc
    try:
        return json.loads(raw)
    except Exception as exc:
        logger.warning("AI 服务返回非 JSON 内容（%d 字符）：%s", len(raw), raw[:200])
        raise AIError("AI 服务返回的不是合法 JSON：" + raw[:200]) from exc


def _validate_config(config: AIConfig) -> str:
    if not (config.base_url or "").strip():
        raise AIError("未填写 AI 接口地址，请到“设置”页配置。")
    if not (config.model or "").strip():
        raise AIError("未填写模型名称，请到“设置”页配置。")
    if config.backend == "online" and not (config.api_key or "").strip():
        raise AIError("在线 API 尚未填写 API Key，请到“设置”页配置。")
    return endpoint_url(config.base_url)


def chat_completion(
    config: AIConfig,
    messages: list[dict[str, str]],
    *,
    max_tokens: int | None = None,
    timeout: float | None = None,
    json_mode: bool = True,
) -> str:
    """Call an OpenAI-compatible chat completion endpoint and return the text.

    ``json_mode`` adds ``response_format={"type":"json_object"}``; it is turned
    off for the plain-text connection test.
    """

    url = _validate_config(config)
    payload: dict[str, Any] = {
        "model": config.model.strip(),
        "messages": messages,
        "temperature": 0,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    if max_tokens is not None:
        payload["max_tokens"] = int(max_tokens)
    effective_timeout = float(timeout if timeout is not None else config.timeout)
    api_key = (config.api_key or "").strip()
    retries = max(0, int(config.max_retries))
    attempt = 0
    response_format_retry_used = False
    last_error = "未知错误"
    while attempt <= retries:
        try:
            data = _post_json(url, payload, api_key, effective_timeout)
            break
        except _HTTPStatus as exc:
            last_error = f"AI 服务请求失败（HTTP {exc.code}）：{exc.detail[:300]}"
            if (
                exc.code == 400
                and not response_format_retry_used
                and ("response_format" in exc.detail or "json_object" in exc.detail)
            ):
                payload.pop("response_format", None)
                response_format_retry_used = True
                continue
            if exc.code in TRANSIENT_HTTP_CODES and attempt < retries:
                attempt += 1
                time.sleep(0.4 * attempt)
                continue
            raise AIError(last_error) from exc
        except AIError as exc:
            last_error = str(exc)
            if attempt < retries and ("超时" in last_error or "无法连接" in last_error):
                attempt += 1
                time.sleep(0.4 * attempt)
                continue
            raise
    else:  # pragma: no cover - loop always breaks/raises/continues
        raise AIError(last_error)

    try:
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:
        logger.warning("AI 服务返回格式不符合预期：%s", type(data).__name__)
        raise AIError("AI 服务返回格式不符合预期（缺少 choices[0].message.content）。") from exc
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return str(content or "")


def test_connection(config: AIConfig) -> str:
    """Send a tiny request to verify the endpoint works; returns the reply."""

    return chat_completion(
        config,
        [{"role": "user", "content": "请只回复四个字：连接成功\n/no_think"}],
        max_tokens=32,
        timeout=min(float(config.timeout), 45.0),
        json_mode=False,
    )


def parse_json_content(text: str) -> Any:
    """Best-effort JSON parsing of a model reply (fences / surrounding prose)."""

    raw = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        return json.loads(raw)
    except Exception as exc:
        logger.debug("AI 返回内容不是纯 JSON，尝试截取 JSON 片段：%s", exc)
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = raw.find(opener), raw.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(raw[start : end + 1])
            except Exception as exc:
                logger.debug("截取 JSON 片段解析失败（%s..%s）：%s", opener, closer, exc)
                continue
    raise AIError("模型返回的内容不是合法 JSON：" + raw[:160])


def _looks_like_boundary(line: str) -> bool:
    return bool(
        detect_chapter(line)
        or detect_type_header(line)
        or detect_skip_header(line)
        or match_question_start(line)
        or ANSWER_HEADER_RE.match(line)
    )


def make_chunks(text: str, limit: int = DEFAULT_CHUNK_CHARS) -> list[str]:
    """Split document text into chunks at chapter/type/question boundaries."""

    limit = max(500, int(limit))
    lines = [normalize_line(line) for line in str(text or "").splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return []

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if current and _looks_like_boundary(line):
            blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)

    chunks: list[str] = []
    current_lines: list[str] = []
    current_len = 0
    for block in blocks:
        block_len = sum(len(line) + 1 for line in block)
        if block_len > limit:
            # Oversized single block: emit what we have, then split it by lines.
            if current_lines:
                chunks.append("\n".join(current_lines))
                current_lines, current_len = [], 0
            for line in block:
                if current_lines and current_len + len(line) + 1 > limit:
                    chunks.append("\n".join(current_lines))
                    current_lines, current_len = [], 0
                # Extremely long single line: hard split.
                while len(line) > limit:
                    chunks.append(line[:limit])
                    line = line[limit:]
                current_lines.append(line)
                current_len += len(line) + 1
            continue
        if current_lines and current_len + block_len > limit:
            chunks.append("\n".join(current_lines))
            current_lines, current_len = [], 0
        current_lines.extend(block)
        current_len += block_len
    if current_lines:
        chunks.append("\n".join(current_lines))
    return chunks


def _coerce_options(raw: Any) -> list[RawOption]:
    result: list[RawOption] = []
    if isinstance(raw, dict):
        raw = [{"key": key, "text": value} for key, value in raw.items()]
    elif isinstance(raw, str):
        raw = [line for line in raw.splitlines() if line.strip()] or [raw]
    if not isinstance(raw, list):
        return result

    def next_key() -> str | None:
        return "ABCDEFGH"[len(result)] if len(result) < 8 else None

    for entry in raw:
        if isinstance(entry, dict):
            key = str(
                entry.get("key") or entry.get("label") or entry.get("letter") or ""
            ).strip().upper()
            text = clean_text(entry.get("text", entry.get("content", "")))
            if not key and text:
                parsed = parse_option_line(text)
                if parsed and len(parsed) == 1:
                    key, text = parsed[0]
            if not key:
                key = next_key() or ""
            if len(key) == 1 and key in "ABCDEFGH":
                result.append(RawOption(key, [text]))
        elif isinstance(entry, str):
            text = clean_text(entry)
            if not text:
                continue
            parsed = parse_option_line(text)
            if parsed and len(parsed) == 1:
                result.append(RawOption(parsed[0][0], [parsed[0][1]]))
            else:
                key = next_key()
                if key:
                    result.append(RawOption(key, [text]))
    return result


def _raw_question_from_ai(item: Any, fallback_no: int) -> RawQuestion | None:
    if not isinstance(item, dict):
        return None
    stem = clean_text(item.get("stem") or item.get("question") or item.get("title") or "")
    if not stem:
        return None
    raw_type = str(item.get("type") or "").strip().lower()
    type_aliases = {
        "single": "single",
        "单选": "single",
        "单选题": "single",
        "单项选择": "single",
        "multiple": "multiple",
        "多选": "multiple",
        "多选题": "multiple",
        "多项选择": "multiple",
        "judge": "judge",
        "判断": "judge",
        "判断题": "judge",
    }
    section_type = type_aliases.get(
        raw_type, raw_type if raw_type in OBJECTIVE_TYPES else None
    )

    raw_answer = item.get("answer")
    tokens: list[str] | None = None
    if isinstance(raw_answer, (list, tuple)):
        flat: list[str] = []
        for value in raw_answer:
            flat.extend(tokenize_answer_value(str(value)))
        tokens = flat or None
    elif isinstance(raw_answer, str) and raw_answer.strip():
        tokens = tokenize_answer_value(raw_answer) or None

    try:
        number = int(item.get("no")) if item.get("no") is not None else fallback_no
    except (TypeError, ValueError):
        number = fallback_no
    analysis = clean_text(item.get("analysis") or "")
    return RawQuestion(
        no=number,
        chapter=clean_text(item.get("chapter") or ""),
        section_type=section_type,
        stem_parts=[stem],
        options=_coerce_options(item.get("options")),
        inline_answer=tokens,
        analysis_parts=[analysis] if analysis else [],
        field="analysis" if analysis else "stem",
    )


def extract_questions_from_text(
    text: str,
    config: AIConfig,
    *,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> tuple[list[Question], list[Issue]]:
    """Run AI extraction over chunks of text; returns questions + issues."""

    chunks = make_chunks(text, config.chunk_chars)
    if not chunks:
        raise AIError("文档中没有可供 AI 识别的文字。")

    questions: list[Question] = []
    issues: list[Issue] = []
    seen: set[str] = set()

    for index, chunk in enumerate(chunks, start=1):
        if cancel_event is not None and cancel_event.is_set():
            raise AIError("已取消 AI 识别。")
        if progress is not None:
            progress(f"正在用 AI 识别第 {index}/{len(chunks)} 段…")
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"下面是题库文本的第 {index} 段（共 {len(chunks)} 段），"
                    "请按系统要求提取其中的选择题并只输出 JSON（不要输出思考过程）：\n\n"
                    + chunk
                    + "\n\n/no_think"
                ),
            },
        ]
        try:
            content = chat_completion(config, messages, max_tokens=config.max_tokens)
            data = parse_json_content(content)
        except AIError as exc:
            logger.warning("AI 识别第 %d/%d 段失败：%s", index, len(chunks), exc)
            issues.append(
                Issue(
                    code="ai_chunk_failed",
                    message=f"AI 识别第 {index}/{len(chunks)} 段失败：{exc}",
                    severity="warning",
                )
            )
            continue

        if isinstance(data, dict):
            items = data.get("questions")
        elif isinstance(data, list):
            items = data
        else:
            items = None
        if not isinstance(items, list):
            issues.append(
                Issue(
                    code="ai_chunk_format",
                    message=f"AI 返回的第 {index}/{len(chunks)} 段缺少 questions 数组，已跳过。",
                    severity="warning",
                )
            )
            continue

        for raw_item in items:
            raw = _raw_question_from_ai(raw_item, len(questions) + 1)
            if raw is None:
                continue
            dedupe_key = clean_text(" ".join(raw.stem_parts)) + "|" + (raw.section_type or "")
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            question = _finalize_question(len(questions) + 1, raw, _KeyIndex(), issues)
            questions.append(question)

    if not questions:
        raise AIError(
            "AI 没有识别到任何题目。"
            + (f"（{len(issues)} 段失败，请检查 AI 服务或稍后重试）" if issues else "")
        )
    return questions, issues


def document_to_text(document: Document) -> str:
    parts: list[str] = []
    for block in document.blocks:
        if isinstance(block, TextBlock):
            parts.append(block.text)
        elif isinstance(block, TableBlock):
            for row in block.rows:
                joined = " | ".join(cell for cell in row if cell and cell.strip())
                if joined:
                    parts.append(joined)
    return "\n".join(parts)


def extract_file_with_ai(
    path: str | Path,
    config: AIConfig,
    *,
    progress: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    ocr: bool | str = "auto",
    bank_name: str | None = None,
) -> ExtractionResult:
    """Full AI extraction pipeline for a document file."""

    document = load_document(path, ocr=ocr)
    text = document_to_text(document)
    if not text.strip():
        raise AIError("文档中没有可读取的文字（扫描版 PDF 请启用 OCR 组件后再试）。")
    questions, issues = extract_questions_from_text(
        text, config, progress=progress, cancel_event=cancel_event
    )
    all_issues: list[Issue] = [
        Issue(code="reader_warning", message=warning, severity="warning")
        for warning in document.warnings
    ]
    all_issues.extend(issues)
    source_name = Path(document.source_path).name if document.source_path else ""
    name = (bank_name or "").strip() or (Path(source_name).stem if source_name else "未命名题库")
    bank = Bank(name=name, questions=questions, source_file=source_name)
    stats = {
        "total": len(questions),
        "single": sum(1 for q in questions if q.type == "single"),
        "multiple": sum(1 for q in questions if q.type == "multiple"),
        "judge": sum(1 for q in questions if q.type == "judge"),
        "answered": sum(1 for q in questions if q.answer),
        "missing_answers": sum(1 for q in questions if not q.answer),
        "chapters": len({q.chapter for q in questions if q.chapter}),
        "warnings": sum(1 for issue in all_issues if issue.severity == "warning"),
        "errors": sum(1 for issue in all_issues if issue.severity == "error"),
        "ai_mode": 1,
    }
    return ExtractionResult(
        bank=bank,
        issues=all_issues,
        stats=stats,
        source_path=document.source_path,
        format=document.format,
    )
