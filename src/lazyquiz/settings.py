"""Persistent application settings (data directory, AI endpoints, defaults)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .cards import DEFAULT_INTERVALS, normalize_intervals
from .logging_setup import get_logger
from .textnorm import clean_text

logger = get_logger(__name__)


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
    def load(cls, path: str | Path) -> AppSettings:
        target = Path(path)
        try:
            data = json.loads(target.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return cls()
        except Exception as exc:
            logger.warning("读取设置文件失败，将使用默认设置：%s（%s）", target, exc)
            return cls()
        return cls.from_dict(data)

    def save(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(target)
        return target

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
