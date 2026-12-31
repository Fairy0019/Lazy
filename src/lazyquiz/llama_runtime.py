"""Optional local llama.cpp server management for the offline AI pack.

Users normally either:

* run their own local service (e.g. Ollama at ``http://localhost:11434/v1``),
* start ``llama-server`` manually, or
* drop ``llama-server(.exe)`` + a ``.gguf`` model into the ``ai-pack`` folder
  next to the application (or configure paths in Settings).

This module checks whether a local service is already reachable and, when it
is not, starts ``llama-server`` from the configured/bundled paths.
"""

from __future__ import annotations

import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .ai import AIError
from .logging_setup import get_logger
from .storage import ai_pack_dir

logger = get_logger(__name__)


def is_service_up(base_url: str, timeout: float = 1.0) -> bool:
    """Return True when ``GET <base_url>/models`` answers with HTTP 2xx."""

    url = (base_url or "").strip().rstrip("/") + "/models"
    if not url.startswith(("http://", "https://")):
        return False
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "lazyquiz/0.6"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200 <= getattr(response, "status", 200) < 300
    except Exception as exc:
        logger.debug("本地 AI 服务探测失败（%s）：%s", url, exc)
        return False


def _server_names() -> tuple[str, ...]:
    return ("llama-server.exe", "llama-server") if sys.platform == "win32" else ("llama-server",)


def find_bundled_server(pack_dir: str | Path | None = None) -> Path | None:
    base = Path(pack_dir) if pack_dir is not None else ai_pack_dir()
    if base is None or not base.exists():
        return None
    for name in _server_names():
        for candidate in (base / name, base / "bin" / name):
            if candidate.is_file():
                return candidate
    return None


def find_bundled_model(pack_dir: str | Path | None = None) -> Path | None:
    base = Path(pack_dir) if pack_dir is not None else ai_pack_dir()
    if base is None or not base.exists():
        return None
    candidates: list[Path] = []
    for folder in (base / "models", base):
        if folder.is_dir():
            candidates.extend(folder.glob("*.gguf"))
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_size)


def _parse_host_port(base_url: str) -> tuple[str, int]:
    parsed = urllib.parse.urlparse(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 18080)
    return host, port


def build_server_command(server: Path, model: Path, base_url: str) -> list[str]:
    host, port = _parse_host_port(base_url)
    return [
        str(server),
        "-m",
        str(model),
        "--host",
        host,
        "--port",
        str(port),
        "-c",
        "8192",
        "-ngl",
        "99",
    ]


def ensure_local_server(
    settings,  # noqa: ANN001 - AppSettings, avoided import cycle at call time
    *,
    pack_dir: str | Path | None = None,
    startup_timeout: float = 60.0,
) -> subprocess.Popen | None:
    """Make sure the configured local AI service is reachable.

    Returns the started ``Popen`` handle when this call spawned a server, or
    ``None`` when a service was already running (or the active backend is not
    local).  Raises :class:`AIError` with actionable guidance on failure.
    """

    active = settings.active_ai()
    if active["backend"] != "local":
        return None
    base_url = active["base_url"]
    if is_service_up(base_url):
        return None

    configured_server = (getattr(settings, "local_server_path", "") or "").strip()
    server = (
        Path(configured_server).expanduser()
        if configured_server
        else find_bundled_server(pack_dir)
    )
    if server is None or not server.exists():
        raise AIError(
            "本地 AI 服务未运行，也没有找到 llama-server 可执行文件。\n\n"
            "可以：\n"
            "· 在“设置”中填写 llama-server 路径（或在应用旁放置 ai-pack 增强包）；\n"
            "· 或先手动启动本地模型服务（如 Ollama：ollama serve）；\n"
            "· 或在“设置”中改用在线 API。"
        )

    configured_model = (getattr(settings, "local_model_path", "") or "").strip()
    model = (
        Path(configured_model).expanduser()
        if configured_model
        else find_bundled_model(pack_dir)
    )
    if model is None or not model.exists():
        raise AIError(
            "没有找到本地 GGUF 模型文件。\n请在“设置”中填写模型路径，"
            "或把 .gguf 模型放入 ai-pack/models/ 文件夹。"
        )

    command = build_server_command(server, model, base_url)
    logger.info("启动本地 AI 服务：%s（模型 %s，地址 %s）", server.name, model.name, base_url)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    except OSError as exc:
        logger.warning("启动 llama-server 失败：%s", exc)
        raise AIError(f"无法启动 llama-server：{exc}") from exc

    deadline = time.time() + max(5.0, float(startup_timeout))
    while time.time() < deadline:
        if process.poll() is not None:
            _, port = _parse_host_port(base_url)
            logger.warning("llama-server 启动后立即退出，退出码 %s（端口 %s）", process.returncode, port)
            raise AIError(
                f"本地 AI 服务启动失败（退出码 {process.returncode}）。\n"
                f"可能原因：接口端口 {port} 被其它程序占用、显存不足、模型 / 运行库不匹配或显卡驱动过旧。\n"
                "可以换一个端口（例如把接口地址改成 http://127.0.0.1:18081/v1），或先手动启动 llama-server 查看报错。"
            )
        if is_service_up(base_url, timeout=0.8):
            return process
        time.sleep(0.4)

    try:
        process.terminate()
    except Exception as exc:
        logger.warning("终止超时的 llama-server 失败：%s", exc)
    logger.warning("等待 llama-server 启动超时：%s", base_url)
    raise AIError(
        "等待本地 AI 服务启动超时。请检查显存是否足够（8B 4-bit 约需 6GB 显存），"
        "或先手动启动服务后重试。"
    )
