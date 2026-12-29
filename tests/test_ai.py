from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from docx import Document

from lazyquiz import llama_runtime
from lazyquiz.ai import (
    SYSTEM_PROMPT,
    AIConfig,
    AIError,
    chat_completion,
    config_from_settings,
    endpoint_url,
    extract_file_with_ai,
    extract_questions_from_text,
    make_chunks,
    parse_json_content,
)
from lazyquiz.ai import test_connection as ai_test_connection
from lazyquiz.settings import AppSettings


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A002 - silence test server
        return

    def do_GET(self):  # noqa: N802
        if self.path.endswith("/models"):
            body = json.dumps({"data": [{"id": "mock-model"}]}).encode("utf-8")
            self.send_response(200)
        else:
            body = b"{}"
            self.send_response(404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        self.server.requests.append(  # type: ignore[attr-defined]
            {
                "path": self.path,
                "headers": dict(self.headers),
                "body": json.loads(raw.decode("utf-8")),
            }
        )
        responses = self.server.responses  # type: ignore[attr-defined]
        status, payload = responses.pop(0) if responses else (200, {})
        body = (
            payload.encode("utf-8")
            if isinstance(payload, str)
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class _MockServer(ThreadingHTTPServer):
    daemon_threads = True
    requests: list
    responses: list


def chat_response(content: str):
    return 200, {"choices": [{"message": {"role": "assistant", "content": content}}]}


@pytest.fixture
def mock_ai():
    server = _MockServer(("127.0.0.1", 0), _Handler)
    server.requests = []
    server.responses = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    try:
        yield base_url, server
    finally:
        server.shutdown()
        server.server_close()


def make_config(base_url: str, **kwargs) -> AIConfig:
    params = {"base_url": base_url, "model": "mock-model", "backend": "local", "max_retries": 0, "timeout": 10}
    params.update(kwargs)
    return AIConfig(**params)


# ---------------------------------------------------------------------------
# Endpoint / config basics
# ---------------------------------------------------------------------------


def test_endpoint_url_normalisation_and_errors():
    assert endpoint_url("http://127.0.0.1:8080/v1/") == "http://127.0.0.1:8080/v1/chat/completions"
    assert endpoint_url("https://api.example.com/v1/chat/completions") == "https://api.example.com/v1/chat/completions"
    with pytest.raises(AIError):
        endpoint_url("")
    with pytest.raises(AIError):
        endpoint_url("ftp://example.com/v1")
    with pytest.raises(AIError):
        endpoint_url("example.com/v1")


def test_config_from_settings_selects_active_backend():
    settings = AppSettings(
        ai_backend="online",
        online_base_url="https://api.example.com/v1",
        online_model="m1",
        online_api_key="sk-123",
        local_base_url="http://127.0.0.1:8080/v1",
    )
    config = config_from_settings(settings)
    assert (config.backend, config.base_url, config.model, config.api_key) == (
        "online",
        "https://api.example.com/v1",
        "m1",
        "sk-123",
    )
    settings.ai_backend = "local"
    local = config_from_settings(settings)
    assert local.backend == "local"
    assert local.base_url == "http://127.0.0.1:8080/v1"


def test_online_backend_requires_api_key():
    config = AIConfig(base_url="https://api.example.com/v1", model="m", backend="online")
    with pytest.raises(AIError, match="API Key"):
        chat_completion(config, [{"role": "user", "content": "hi"}])
    with pytest.raises(AIError, match="模型"):
        chat_completion(AIConfig(base_url="http://127.0.0.1:1/v1", model=""), [{"role": "user", "content": "hi"}])


# ---------------------------------------------------------------------------
# HTTP behaviour
# ---------------------------------------------------------------------------


def test_chat_completion_request_shape_and_auth(mock_ai):
    base, server = mock_ai
    server.responses = [chat_response("你好")]
    reply = chat_completion(
        make_config(base, api_key="sk-local"),
        [{"role": "user", "content": "say hi"}],
        max_tokens=64,
    )
    assert reply == "你好"
    request = server.requests[0]
    assert request["path"] == "/v1/chat/completions"
    assert request["headers"]["Authorization"] == "Bearer sk-local"
    body = request["body"]
    assert body["model"] == "mock-model"
    assert body["temperature"] == 0 and body["stream"] is False
    assert body["max_tokens"] == 64
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"] == [{"role": "user", "content": "say hi"}]


def test_chat_completion_without_key_omits_authorization(mock_ai):
    base, server = mock_ai
    server.responses = [chat_response("ok")]
    chat_completion(make_config(base), [{"role": "user", "content": "hi"}])
    assert "Authorization" not in server.requests[0]["headers"]


def test_response_format_400_falls_back_once(mock_ai):
    base, server = mock_ai
    server.responses = [
        (400, {"error": {"message": "response_format is not supported"}}),
        chat_response("fallback ok"),
    ]
    reply = chat_completion(make_config(base), [{"role": "user", "content": "hi"}])
    assert reply == "fallback ok"
    assert len(server.requests) == 2
    assert "response_format" in server.requests[0]["body"]
    assert "response_format" not in server.requests[1]["body"]


def test_transient_503_is_retried(mock_ai):
    base, server = mock_ai
    server.responses = [(503, {"error": "busy"}), chat_response("recovered")]
    config = make_config(base, max_retries=1)
    reply = chat_completion(config, [{"role": "user", "content": "hi"}])
    assert reply == "recovered"
    assert len(server.requests) == 2


def test_http_error_and_bad_payload_raise_ai_error(mock_ai):
    base, server = mock_ai
    server.responses = [(401, {"error": "invalid key"})]
    with pytest.raises(AIError, match="HTTP 401"):
        chat_completion(make_config(base), [{"role": "user", "content": "hi"}])

    server.responses = [(200, {"unexpected": True})]
    with pytest.raises(AIError, match="不符合预期"):
        chat_completion(make_config(base), [{"role": "user", "content": "hi"}])

    server.responses = [(200, "not json at all")]
    with pytest.raises(AIError, match="不是合法 JSON"):
        chat_completion(make_config(base), [{"role": "user", "content": "hi"}])


def test_content_as_list_is_joined(mock_ai):
    base, server = mock_ai
    server.responses = [(200, {"choices": [{"message": {"content": [{"type": "text", "text": "连接"}, {"text": "成功"}]}}]})]
    assert ai_test_connection(make_config(base)) == "连接成功"


def test_parse_json_content_variants():
    assert parse_json_content('{"questions": []}') == {"questions": []}
    assert parse_json_content('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_content('前缀说明 {"a": 2} 后缀') == {"a": 2}
    assert parse_json_content('[{"a": 3}]') == [{"a": 3}]
    with pytest.raises(AIError):
        parse_json_content("not json")


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------


def test_make_chunks_splits_at_question_boundaries():
    lines = ["第一章 测试", "一、单选题"]
    for number in range(1, 31):
        lines.extend([f"{number}. 第{number}题题干内容", "A. 甲选项", "B. 乙选项"])
    text = "\n".join(lines)
    chunks = make_chunks(text, limit=500)
    assert len(chunks) >= 2
    assert all(0 < len(chunk) <= 500 for chunk in chunks)
    joined = "\n".join(chunks)
    assert "第一章 测试" in joined and "30. 第30题题干内容" in joined
    # A question's stem and options stay in the same chunk.
    for chunk in chunks:
        for number in (1, 15, 30):
            if f"{number}. 第{number}题题干内容" in chunk:
                lines_in_chunk = chunk.splitlines()
                start = lines_in_chunk.index(f"{number}. 第{number}题题干内容")
                assert lines_in_chunk[start + 1 : start + 3] == ["A. 甲选项", "B. 乙选项"]


def test_make_chunks_empty_and_oversized_line():
    assert make_chunks("   \n\n", 100) == []
    long_line = "题" * 1200
    chunks = make_chunks(long_line, 500)
    assert "".join(chunks) == long_line
    assert len(chunks) == 3


# ---------------------------------------------------------------------------
# Extraction with a mock model
# ---------------------------------------------------------------------------


def test_extract_questions_from_text_normalises_and_flags_missing_answer(mock_ai):
    base, server = mock_ai
    payload = {
        "questions": [
            {
                "no": 1,
                "type": "single",
                "stem": "第一题（  ）。",
                "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
                "answer": "B",
                "chapter": "第一章",
            },
            {
                "no": 2,
                "type": "multiple",
                "stem": "第二题（  ）。",
                "options": ["A. 甲", "B. 乙", "C. 丙"],
                "answer": "AC",
            },
            {
                "no": 3,
                "type": "判断题",
                "stem": "第三题。",
                "answer": "√",
            },
            {
                "no": 4,
                "type": "single",
                "stem": "第四题没有答案（  ）。",
                "options": {"A": "甲", "B": "乙"},
                "answer": [],
            },
            {"no": 5, "type": "single", "stem": "重复题（  ）。", "options": ["A. 甲", "B. 乙"], "answer": "A"},
            {"no": 6, "type": "single", "stem": "重复题（  ）。", "options": ["A. 甲", "B. 乙"], "answer": "A"},
        ]
    }
    server.responses = [chat_response(json.dumps(payload, ensure_ascii=False))]
    config = make_config(base)
    progress_messages: list[str] = []
    questions, issues = extract_questions_from_text(
        "一、单选题\n1. 第一题……", config, progress=progress_messages.append
    )
    assert len(questions) == 5  # duplicate removed
    assert [q.type for q in questions] == ["single", "multiple", "judge", "single", "single"]
    assert [q.answer for q in questions] == [["B"], ["A", "C"], ["A"], [], ["A"]]
    assert questions[0].options[0].key == "A"
    assert [(o.key, o.text) for o in questions[2].options] == [("A", "对"), ("B", "错")]
    assert [i.code for i in issues] == ["missing_answer"]
    assert issues[0].question_no == 4
    assert progress_messages and "第 1/1 段" in progress_messages[0]
    # The system prompt enforces the "never guess answers" contract.
    sent = server.requests[0]["body"]["messages"]
    assert sent[0]["role"] == "system" and sent[0]["content"] == SYSTEM_PROMPT
    assert "禁止推测" in SYSTEM_PROMPT and "不要自己补答案" in SYSTEM_PROMPT


def test_extract_continues_after_chunk_failure(mock_ai):
    base, server = mock_ai
    # Two chunks: first fails with invalid JSON, second succeeds.
    text = ("甲" * 600 + "\n") + "1. 第二段题目（  ）。\nA. 甲\nB. 乙\n"
    chunks = make_chunks(text, 500)
    assert len(chunks) == 2
    good = json.dumps(
        {"questions": [{"type": "single", "stem": "第二段题目（  ）。", "options": ["A. 甲", "B. 乙"], "answer": "A"}]},
        ensure_ascii=False,
    )
    server.responses = [chat_response("not json"), chat_response(good)]
    config = make_config(base, chunk_chars=500)
    questions, issues = extract_questions_from_text(text, config)
    assert len(questions) == 1
    assert questions[0].answer == ["A"]
    assert any(issue.code == "ai_chunk_failed" for issue in issues)


def test_extract_raises_when_all_chunks_fail(mock_ai):
    base, server = mock_ai
    server.responses = [chat_response("still not json")]
    with pytest.raises(AIError, match="没有识别到任何题目"):
        extract_questions_from_text("1. 题目", make_config(base))


def test_extract_file_with_ai_end_to_end(tmp_path: Path, mock_ai):
    base, server = mock_ai
    doc = Document()
    doc.add_paragraph("第一章 测试章节")
    doc.add_paragraph("一、单选题")
    doc.add_paragraph("1. 第一题（  ）。")
    doc.add_paragraph("A. 甲")
    doc.add_paragraph("B. 乙")
    path = tmp_path / "软件测试题库.docx"
    doc.save(str(path))

    payload = {
        "questions": [
            {
                "type": "single",
                "stem": "第一题（  ）。",
                "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
                "answer": ["B"],
                "chapter": "第一章 测试章节",
            }
        ]
    }
    server.responses = [chat_response(json.dumps(payload, ensure_ascii=False))]
    result = extract_file_with_ai(path, make_config(base))
    assert result.issues == []
    assert result.bank.name == "软件测试题库"
    assert result.bank.source_file == "软件测试题库.docx"
    assert result.stats["total"] == 1
    assert result.stats["ai_mode"] == 1
    assert result.questions[0].answer == ["B"]
    data = result.bank_dict()
    assert data["questions"][0]["stem"] == "第一题（ ）。"


def test_cancel_event_aborts_extraction(mock_ai):
    base, _server = mock_ai
    event = threading.Event()
    event.set()
    with pytest.raises(AIError, match="取消"):
        extract_questions_from_text("1. 题目", make_config(base), cancel_event=event)


# ---------------------------------------------------------------------------
# llama_runtime
# ---------------------------------------------------------------------------


def test_llama_runtime_service_check_and_pack_discovery(tmp_path: Path, mock_ai):
    base, _server = mock_ai
    assert llama_runtime.is_service_up(base) is True
    assert llama_runtime.is_service_up("http://127.0.0.1:1/v1", timeout=0.3) is False

    pack = tmp_path / "ai-pack"
    (pack / "models").mkdir(parents=True)
    name = "llama-server.exe" if llama_runtime.sys.platform == "win32" else "llama-server"
    server_file = pack / name
    server_file.write_bytes(b"fake")
    model_file = pack / "models" / "qwen3-8b-q4.gguf"
    model_file.write_bytes(b"gguf")
    (pack / "models" / "smaller.gguf").write_bytes(b"x")
    assert llama_runtime.find_bundled_server(pack) == server_file
    assert llama_runtime.find_bundled_model(pack) == model_file
    assert llama_runtime.find_bundled_server(tmp_path / "missing") is None
    assert llama_runtime.find_bundled_model(tmp_path / "missing") is None

    command = llama_runtime.build_server_command(server_file, model_file, "http://127.0.0.1:9090/v1")
    assert command[0] == str(server_file)
    assert "-m" in command and str(model_file) in command
    assert command[command.index("--port") + 1] == "9090"
    assert command[command.index("-c") + 1] == "8192"


def test_ensure_local_server_uses_existing_service(mock_ai):
    base, server = mock_ai
    server.responses = []
    settings = AppSettings(local_base_url=base)
    assert llama_runtime.ensure_local_server(settings) is None
    online = AppSettings(ai_backend="online")
    assert llama_runtime.ensure_local_server(online) is None


def test_ensure_local_server_missing_binary_raises_helpful_error(tmp_path: Path):
    settings = AppSettings(local_base_url="http://127.0.0.1:1/v1")
    with pytest.raises(AIError, match="llama-server"):
        llama_runtime.ensure_local_server(settings, pack_dir=tmp_path / "empty", startup_timeout=1)

    fake_server = tmp_path / "server.exe"
    fake_server.write_bytes(b"fake")
    settings.local_server_path = str(fake_server)
    with pytest.raises(AIError, match="GGUF"):
        llama_runtime.ensure_local_server(settings, pack_dir=tmp_path / "empty", startup_timeout=1)
