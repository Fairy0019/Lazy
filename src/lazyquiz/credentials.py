"""System credential storage for sensitive settings (Windows Credential Manager).

The online API key must not be persisted as plain text in ``settings.json``
when the operating system offers a credential vault.  On Windows this module
uses ``advapi32!CredWriteW`` / ``CredReadW`` / ``CredDeleteW`` through
``ctypes`` (standard library only).  Other platforms report the system store
as unavailable and callers fall back to the local settings file.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Protocol

from .logging_setup import get_logger

logger = get_logger(__name__)

DEFAULT_CREDENTIAL_TARGET = "LazyQuiz:online_api_key"
DEFAULT_CREDENTIAL_USERNAME = "LazyQuiz"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
ERROR_NOT_FOUND = 1168


class CredentialBackend(Protocol):
    """Minimal backend interface used by :class:`CredentialStore`."""

    name: str

    def available(self) -> bool: ...

    def read(self, target: str) -> str | None: ...

    def write(self, target: str, username: str, secret: str) -> bool: ...

    def delete(self, target: str) -> bool: ...


if sys.platform == "win32":
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", _FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        ]

    _ADVAPI32: ctypes.WinDLL | None = None

    def _advapi32() -> ctypes.WinDLL:
        global _ADVAPI32
        if _ADVAPI32 is None:
            dll = ctypes.WinDLL("advapi32", use_last_error=True)
            dll.CredReadW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.POINTER(ctypes.POINTER(_CREDENTIALW)),
            ]
            dll.CredReadW.restype = wintypes.BOOL
            dll.CredWriteW.argtypes = [
                ctypes.POINTER(_CREDENTIALW),
                wintypes.DWORD,
            ]
            dll.CredWriteW.restype = wintypes.BOOL
            dll.CredDeleteW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
            ]
            dll.CredDeleteW.restype = wintypes.BOOL
            dll.CredFree.argtypes = [ctypes.c_void_p]
            dll.CredFree.restype = None
            _ADVAPI32 = dll
        return _ADVAPI32


class WindowsCredentialBackend:
    """Windows Credential Manager generic-credential backend."""

    name = "windows-credential-manager"

    def available(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            _advapi32()
        except Exception as exc:
            logger.debug("无法加载 Windows 凭据管理器 API：%s", exc)
            return False
        return True

    def read(self, target: str) -> str | None:
        if not self.available():
            return None
        dll = _advapi32()
        cred_ptr = ctypes.POINTER(_CREDENTIALW)()
        if not dll.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(cred_ptr)):
            code = ctypes.get_last_error()
            if code != ERROR_NOT_FOUND:
                logger.warning(
                    "读取 Windows 凭据失败（错误码 %s）：%s",
                    code,
                    ctypes.FormatError(code),
                )
            return None
        try:
            cred = cred_ptr.contents
            size = int(cred.CredentialBlobSize)
            if size <= 0:
                return ""
            raw = ctypes.string_at(cred.CredentialBlob, size)
            return raw.decode("utf-8", errors="replace").strip()
        finally:
            dll.CredFree(ctypes.cast(cred_ptr, ctypes.c_void_p))

    def write(self, target: str, username: str, secret: str) -> bool:
        if not self.available():
            return False
        try:
            blob = secret.encode("utf-8")
            buffer = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
            cred = _CREDENTIALW()
            cred.Flags = 0
            cred.Type = CRED_TYPE_GENERIC
            cred.TargetName = target
            cred.Comment = "LazyQuiz online API key"
            cred.CredentialBlobSize = len(blob)
            cred.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
            cred.Persist = CRED_PERSIST_LOCAL_MACHINE
            cred.UserName = username
            if not _advapi32().CredWriteW(ctypes.byref(cred), 0):
                code = ctypes.get_last_error()
                logger.warning(
                    "写入 Windows 凭据失败（错误码 %s）：%s",
                    code,
                    ctypes.FormatError(code),
                )
                return False
            return True
        except Exception as exc:
            logger.warning("写入 Windows 凭据失败：%s", exc)
            return False

    def delete(self, target: str) -> bool:
        if not self.available():
            return False
        dll = _advapi32()
        if not dll.CredDeleteW(target, CRED_TYPE_GENERIC, 0):
            code = ctypes.get_last_error()
            if code == ERROR_NOT_FOUND:
                return True
            logger.warning(
                "删除 Windows 凭据失败（错误码 %s）：%s",
                code,
                ctypes.FormatError(code),
            )
            return False
        return True


class CredentialStore:
    """High-level API-key storage with a system-store capability check."""

    def __init__(
        self,
        backend: CredentialBackend | None = None,
        *,
        target: str = DEFAULT_CREDENTIAL_TARGET,
    ) -> None:
        self.backend = backend if backend is not None else WindowsCredentialBackend()
        self.target = target

    @property
    def uses_system_store(self) -> bool:
        try:
            return bool(self.backend.available())
        except Exception as exc:
            logger.debug("检查系统凭据后端失败：%s", exc)
            return False

    def load_api_key(self) -> str:
        if not self.uses_system_store:
            return ""
        try:
            return (self.backend.read(self.target) or "").strip()
        except Exception as exc:
            logger.warning("读取系统凭据失败：%s", exc)
            return ""

    def save_api_key(self, api_key: str) -> bool:
        key = str(api_key or "").strip()
        if not self.uses_system_store:
            return False
        try:
            if not key:
                return bool(self.backend.delete(self.target))
            return bool(
                self.backend.write(self.target, DEFAULT_CREDENTIAL_USERNAME, key)
            )
        except Exception as exc:
            logger.warning("保存系统凭据失败：%s", exc)
            return False

    def delete_api_key(self) -> bool:
        if not self.uses_system_store:
            return True
        try:
            return bool(self.backend.delete(self.target))
        except Exception as exc:
            logger.warning("删除系统凭据失败：%s", exc)
            return False


__all__ = [
    "DEFAULT_CREDENTIAL_TARGET",
    "DEFAULT_CREDENTIAL_USERNAME",
    "CredentialBackend",
    "CredentialStore",
    "WindowsCredentialBackend",
]
