"""Offline conversion of legacy ``.doc`` files to ``.docx``.

Three backends are tried in order: LibreOffice headless, Microsoft Word via
pywin32 (if installed), and Microsoft Word via PowerShell COM automation
(available on every Windows machine with Office, no extra dependency).
Everything runs locally.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from ..logging_setup import get_logger

logger = get_logger(__name__)


class DocConversionError(RuntimeError):
    """Raised when a ``.doc`` file cannot be converted to ``.docx``."""


def _find_soffice() -> str | None:
    candidates = [shutil.which("soffice"), shutil.which("libreoffice")]
    if sys.platform == "win32":
        candidates += [
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ]
    elif sys.platform == "darwin":
        candidates.append("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _via_soffice(source: Path, target: Path, workdir: Path) -> Path:
    soffice = _find_soffice()
    if not soffice:
        raise RuntimeError("未找到 LibreOffice")
    profile = (workdir / "lo_profile").resolve().as_uri()
    completed = subprocess.run(
        [
            soffice,
            "--headless",
            "--norestore",
            f"-env:UserInstallation={profile}",
            "--convert-to",
            "docx",
            "--outdir",
            str(target.parent),
            str(source),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    if not target.exists() or target.stat().st_size == 0:
        detail = (completed.stderr or completed.stdout or "").strip()[:200]
        raise RuntimeError(f"LibreOffice 转换失败：{detail or '未生成文件'}")
    return target


def _via_word_com(source: Path, target: Path, workdir: Path) -> Path:
    try:
        import pythoncom  # type: ignore[import-not-found]
        import win32com.client  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("未安装 pywin32") from exc

    pythoncom.CoInitialize()
    word = None
    document = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        try:
            word.AutomationSecurity = 3  # msoAutomationSecurityForceDisable
        except Exception as exc:
            logger.debug("设置 Word AutomationSecurity 失败（继续只读转换）：%s", exc)
        document = word.Documents.Open(str(source.resolve()), ReadOnly=True)
        document.SaveAs2(str(target.resolve()), FileFormat=16)  # wdFormatDocumentDefault
    finally:
        try:
            if document is not None:
                document.Close(False)
        finally:
            if word is not None:
                word.Quit()
            pythoncom.CoUninitialize()
    if not target.exists() or target.stat().st_size == 0:
        raise RuntimeError("Word COM 未生成文件")
    return target


_POWERSHELL_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$src = $env:LAZYQUIZ_DOC_SRC
$dst = $env:LAZYQUIZ_DOC_DST
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    try { $word.AutomationSecurity = 3 } catch {}
    $doc = $word.Documents.Open($src, $false, $true)
    $doc.SaveAs2($dst, 16)
    $doc.Close($false)
    $doc = $null
} finally {
    if ($doc -ne $null) { try { $doc.Close($false) } catch {} }
    if ($word -ne $null) { try { $word.Quit() } catch {} }
}
"""


def _run_powershell(script: str, env: dict[str, str], timeout: int = 180) -> subprocess.CompletedProcess:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=env,
        creationflags=flags,
    )


def _via_powershell(source: Path, target: Path, workdir: Path) -> Path:
    if sys.platform != "win32":
        raise RuntimeError("PowerShell Word COM 仅支持 Windows")
    env = dict(os.environ)
    env["LAZYQUIZ_DOC_SRC"] = str(source.resolve())
    env["LAZYQUIZ_DOC_DST"] = str(target.resolve())
    completed = _run_powershell(_POWERSHELL_SCRIPT, env)
    if not target.exists() or target.stat().st_size == 0:
        detail = (completed.stderr or completed.stdout or "").strip().replace("\r", " ")[:200]
        raise RuntimeError(f"Word COM 转换失败：{detail or '未生成文件'}")
    return target


_BACKENDS: list[Callable[[Path, Path, Path], Path]] = [
    _via_soffice,
    _via_word_com,
    _via_powershell,
]


def convert_doc_to_docx(source: str | Path, out_dir: str | Path) -> Path:
    """Convert ``source.doc`` to ``out_dir/<stem>.docx`` and return the path."""

    source = Path(source).resolve()
    workdir = Path(out_dir).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    target = workdir / f"{source.stem}.docx"

    errors: list[str] = []
    for backend in _BACKENDS:
        try:
            result = backend(source, target, workdir)
            if result.exists() and result.stat().st_size > 0:
                return result
        except Exception as exc:
            logger.warning(".doc 转换后端 %s 失败：%s", backend.__name__, exc)
            errors.append(f"{backend.__name__}: {exc}")
            if target.exists():
                try:
                    target.unlink()
                except OSError as cleanup_exc:
                    logger.debug("清理 .doc 转换残留文件失败：%s", cleanup_exc)
    raise DocConversionError(
        "无法把 .doc 转换为 .docx。请安装 Microsoft Word 或 LibreOffice 后重试。"
        f"（尝试详情：{'；'.join(errors)}）"
    )
