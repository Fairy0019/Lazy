"""Persistent application settings (data directory, AI endpoints, defaults)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .cards import DEFAULT_INTERVALS, normalize_intervals
from .credentials import CredentialStore
from .logging_setup import get_logger
from .textnorm import clean_text

logger = get_logger(__name__)


def _write_settings_json(target: Path, data: dict) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temp.replace(target)
    return target


@dataclass
class AppSettings:
    ai_backend: str = "local"  # "local" or "online"
    local_base_url: str = "http://127.0.0.1:18080/v1"
    local_model: str = "qwen3-8b"
    local_api_key: str = ""
    local_server_path: str = ""
    local_model_path: str = ""
    online_base_url: str = "https://api.deepseek.com/v1"
    online_model: str = "deepseek-chat"
    online_api_key: str = ""
    practice_count: int = 20
    exam_count: int = 20
    exam_minutes: int = 0
    theme_mode: str = "light"  # "light" or "dark"
    # UI language: "zh-Hans" (简体中文) / "zh-Hant" (繁體中文) / "en" (English)
    language: str = "zh-Hans"
    # Global UI font: "system" (Microsoft YaHei UI) / "pixel" (Fusion Pixel) /
    # "opencode" (Inter, the OpenCode UI font).
    font_family: str = "system"
    # UI font scale: 0.9 (小) / 1.0 (标准) / 1.1 (大) / 1.2 (特大)
    font_scale: float = 1.0
    # Subjective / reference-card spaced revisit intervals (days).
    subjective_intervals: list[int] = field(default_factory=lambda: list(DEFAULT_INTERVALS))
    # Cram mode ignores due dates so every card can be practised any time.
    subjective_cram: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: object) -> AppSettings:
        settings = cls()
        if not isinstance(data, dict):
            return settings
        int_fields = {"practice_count", "exam_count", "exam_minutes"}
        valid_names = {f.name for f in fields(cls)}
        for name in valid_names:
            if name not in data:
                continue
            value = data[name]
            current = getattr(settings, name)
            if name == "subjective_intervals":
                settings.subjective_intervals = normalize_intervals(value)
            elif name == "subjective_cram":
                if isinstance(value, bool):
                    settings.subjective_cram = value
            elif name == "font_scale":
                if isinstance(value, bool):
                    continue
                try:
                    scale = round(float(value), 2)
                except (TypeError, ValueError):
                    continue
                if scale in (0.9, 1.0, 1.1, 1.2):
                    settings.font_scale = scale
            elif name in int_fields:
                if isinstance(value, bool):
                    continue
                try:
                    number = int(value)
                except (TypeError, ValueError):
                    continue
                if name == "practice_count":
                    number = max(0, min(number, 9999))
                elif name == "exam_count":
                    number = max(1, min(number, 9999))
                else:
                    number = max(0, min(number, 600))
                setattr(settings, name, number)
            elif isinstance(current, str):
                setattr(settings, name, str(value))
        if settings.ai_backend not in ("local", "online"):
            settings.ai_backend = "local"
        if settings.theme_mode not in ("light", "dark"):
            settings.theme_mode = "light"
        if settings.language not in ("zh-Hans", "zh-Hant", "en"):
            settings.language = "zh-Hans"
        if settings.font_family not in ("system", "pixel", "opencode"):
            settings.font_family = "system"
        return settings

    @classmethod
    def load(
        cls,
        path: str | Path,
        *,
        credential_store: CredentialStore | None = None,
    ) -> AppSettings:
        target = Path(path)
        data: object = None
        try:
            data = json.loads(target.read_text(encoding="utf-8-sig"))
            settings = cls.from_dict(data)
        except FileNotFoundError:
            settings = cls()
        except Exception as exc:
            logger.warning("读取设置文件失败，将使用默认设置：%s（%s）", target, exc)
            settings = cls()
        if credential_store is not None:
            cls._sync_credentials_on_load(settings, target, data, credential_store)
        return settings

    @classmethod
    def _sync_credentials_on_load(
        cls,
        settings: AppSettings,
        target: Path,
        data: object,
        credential_store: CredentialStore,
    ) -> None:
        """Load the API key from the system store and migrate legacy plaintext."""

        stored_key = credential_store.load_api_key().strip()
        legacy_key = settings.online_api_key.strip()
        data_is_dict = isinstance(data, dict)
        if stored_key:
            settings.online_api_key = stored_key
            if data_is_dict and str(data.get("online_api_key") or "").strip():
                # Remove a leftover plaintext copy after a previous partial save.
                try:
                    _write_settings_json(target, {**data, "online_api_key": ""})
                except OSError as exc:
                    logger.warning("清理 settings.json 中的旧 API Key 失败：%s", exc)
            return
        if not legacy_key:
            settings.online_api_key = ""
            return
        if credential_store.save_api_key(legacy_key):
            settings.online_api_key = legacy_key
            logger.info("已将在线 API Key 迁移到系统凭据存储")
            if data_is_dict:
                try:
                    _write_settings_json(target, {**data, "online_api_key": ""})
                except OSError as exc:
                    logger.warning("迁移 API Key 后清理 settings.json 失败：%s", exc)
        else:
            settings.online_api_key = legacy_key
            logger.warning(
                "无法把在线 API Key 写入系统凭据存储，继续保留 settings.json 中的明文密钥"
            )

    def save(
        self,
        path: str | Path,
        *,
        credential_store: CredentialStore | None = None,
    ) -> Path:
        target = Path(path)
        data = self.to_dict()
        if credential_store is not None:
            key = self.online_api_key.strip()
            self.online_api_key = key
            if credential_store.uses_system_store:
                if key:
                    if credential_store.save_api_key(key):
                        data["online_api_key"] = ""
                    else:
                        logger.warning(
                            "保存在线 API Key 到系统凭据存储失败，回退写入 settings.json"
                        )
                        data["online_api_key"] = key
                else:
                    if not credential_store.delete_api_key():
                        logger.warning("清除系统凭据存储中的在线 API Key 失败")
                    data["online_api_key"] = ""
            else:
                data["online_api_key"] = key
        return _write_settings_json(target, data)

    def active_ai(self) -> dict[str, str]:
        """Return the endpoint description of the selected AI backend."""

        if self.ai_backend == "online":
            return {
                "backend": "online",
                "base_url": clean_text(self.online_base_url),
                "model": clean_text(self.online_model),
                "api_key": self.online_api_key.strip(),
            }
        return {
            "backend": "local",
            "base_url": clean_text(self.local_base_url),
            "model": clean_text(self.local_model),
            "api_key": self.local_api_key.strip(),
        }
