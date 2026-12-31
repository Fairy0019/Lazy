"""Tests for system credential storage of the online API key."""

from __future__ import annotations

import json
import logging
import sys
import uuid
from pathlib import Path

import pytest

from lazyquiz.credentials import (
    DEFAULT_CREDENTIAL_TARGET,
    CredentialStore,
    WindowsCredentialBackend,
)
from lazyquiz.settings import AppSettings


class FakeCredentialBackend:
    name = "fake-memory"

    def __init__(
        self,
        *,
        available: bool = True,
        fail_write: bool = False,
        fail_delete: bool = False,
    ) -> None:
        self._available = available
        self._fail_write = fail_write
        self._fail_delete = fail_delete
        self.values: dict[str, str] = {}
        self.usernames: dict[str, str] = {}

    def available(self) -> bool:
        return self._available

    def read(self, target: str) -> str | None:
        return self.values.get(target)

    def write(self, target: str, username: str, secret: str) -> bool:
        if self._fail_write:
            return False
        self.values[target] = secret
        self.usernames[target] = username
        return True

    def delete(self, target: str) -> bool:
        if self._fail_delete:
            return False
        self.values.pop(target, None)
        self.usernames.pop(target, None)
        return True


def test_credential_store_roundtrip_with_injected_backend():
    backend = FakeCredentialBackend()
    store = CredentialStore(backend, target="LazyQuiz:test")
    assert store.uses_system_store is True
    assert store.load_api_key() == ""

    assert store.save_api_key("  sk-secret  ") is True
    assert backend.values == {"LazyQuiz:test": "sk-secret"}
    assert backend.usernames == {"LazyQuiz:test": "LazyQuiz"}
    assert store.load_api_key() == "sk-secret"

    assert store.delete_api_key() is True
    assert backend.values == {}
    assert store.load_api_key() == ""
    assert store.delete_api_key() is True


def test_credential_store_unavailable_and_failure_paths():
    unavailable = CredentialStore(FakeCredentialBackend(available=False))
    assert unavailable.uses_system_store is False
    assert unavailable.load_api_key() == ""
    assert unavailable.save_api_key("sk-x") is False
    assert unavailable.delete_api_key() is True

    failing = CredentialStore(FakeCredentialBackend(fail_write=True, fail_delete=True))
    assert failing.save_api_key("sk-x") is False
    assert failing.delete_api_key() is False


def test_settings_saves_key_to_system_store_not_json(tmp_path: Path):
    path = tmp_path / "settings.json"
    backend = FakeCredentialBackend()
    store = CredentialStore(backend)
    settings = AppSettings(
        ai_backend="online",
        online_base_url="https://api.example.com/v1",
        online_model="m1",
        online_api_key="  sk-online-secret  ",
        theme_mode="dark",
    )

    settings.save(path, credential_store=store)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["online_api_key"] == ""
    assert data["theme_mode"] == "dark"
    assert backend.values == {DEFAULT_CREDENTIAL_TARGET: "sk-online-secret"}
    raw_text = path.read_text(encoding="utf-8")
    assert "sk-online-secret" not in raw_text

    loaded = AppSettings.load(path, credential_store=store)
    assert loaded.online_api_key == "sk-online-secret"
    assert loaded.theme_mode == "dark"
    assert loaded.active_ai()["api_key"] == "sk-online-secret"


def test_settings_load_migrates_legacy_plaintext_key(tmp_path: Path, caplog):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "ai_backend": "online",
                "online_api_key": "sk-legacy-key",
                "theme_mode": "dark",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    backend = FakeCredentialBackend()
    store = CredentialStore(backend)

    with caplog.at_level(logging.INFO, logger="lazyquiz"):
        loaded = AppSettings.load(path, credential_store=store)
    assert loaded.online_api_key == "sk-legacy-key"
    assert loaded.theme_mode == "dark"
    assert backend.values == {DEFAULT_CREDENTIAL_TARGET: "sk-legacy-key"}
    migrated = json.loads(path.read_text(encoding="utf-8"))
    assert migrated["online_api_key"] == ""
    assert migrated["theme_mode"] == "dark"
    assert "sk-legacy-key" not in path.read_text(encoding="utf-8")
    assert any("迁移" in record.message for record in caplog.records)


def test_settings_clearing_key_deletes_system_credential(tmp_path: Path):
    path = tmp_path / "settings.json"
    backend = FakeCredentialBackend()
    backend.values[DEFAULT_CREDENTIAL_TARGET] = "sk-old"
    store = CredentialStore(backend)

    settings = AppSettings.load(path, credential_store=store)
    assert settings.online_api_key == "sk-old"
    settings.online_api_key = ""
    settings.save(path, credential_store=store)

    assert backend.values == {}
    assert json.loads(path.read_text(encoding="utf-8"))["online_api_key"] == ""
    assert AppSettings.load(path, credential_store=store).online_api_key == ""


def test_settings_falls_back_to_json_when_system_store_unavailable_or_fails(tmp_path: Path):
    path = tmp_path / "settings.json"
    unavailable_backend = FakeCredentialBackend(available=False)
    unavailable = CredentialStore(unavailable_backend)
    settings = AppSettings(online_api_key="sk-plain-fallback")
    settings.save(path, credential_store=unavailable)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["online_api_key"] == "sk-plain-fallback"
    assert AppSettings.load(path, credential_store=unavailable).online_api_key == "sk-plain-fallback"

    failing_backend = FakeCredentialBackend(fail_write=True)
    failing = CredentialStore(failing_backend)
    failing_settings = AppSettings(online_api_key="sk-write-fails")
    failing_settings.save(path, credential_store=failing)
    assert json.loads(path.read_text(encoding="utf-8"))["online_api_key"] == "sk-write-fails"
    assert AppSettings.load(path, credential_store=failing).online_api_key == "sk-write-fails"


def test_settings_load_prefers_system_store_and_cleans_leftover_plaintext(tmp_path: Path):
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps({"online_api_key": "sk-stale-plaintext"}, ensure_ascii=False),
        encoding="utf-8",
    )
    backend = FakeCredentialBackend()
    backend.values[DEFAULT_CREDENTIAL_TARGET] = "sk-system-wins"
    store = CredentialStore(backend)

    loaded = AppSettings.load(path, credential_store=store)
    assert loaded.online_api_key == "sk-system-wins"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["online_api_key"] == ""
    assert "sk-stale-plaintext" not in path.read_text(encoding="utf-8")


def test_secret_never_appears_in_logs_when_credential_write_fails(tmp_path: Path, caplog):
    path = tmp_path / "settings.json"
    store = CredentialStore(FakeCredentialBackend(fail_write=True))
    secret = "sk-do-not-log-this-123"
    with caplog.at_level(logging.DEBUG, logger="lazyquiz"):
        AppSettings(online_api_key=secret).save(path, credential_store=store)
        # Also exercise migration failure logging.
        path.write_text(
            json.dumps({"online_api_key": secret}, ensure_ascii=False),
            encoding="utf-8",
        )
        AppSettings.load(path, credential_store=store)
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert secret not in messages


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager is Windows-only")
def test_windows_credential_backend_roundtrip():
    backend = WindowsCredentialBackend()
    if not backend.available():
        pytest.skip("Windows Credential Manager is unavailable in this session")
    target = f"LazyQuiz:test:{uuid.uuid4().hex}"
    secret = "sk-windows-test-凭证"
    try:
        assert backend.write(target, "LazyQuizTest", secret) is True
        assert backend.read(target) == secret
    finally:
        assert backend.delete(target) is True
    assert backend.read(target) is None
    assert backend.delete(target) is True
