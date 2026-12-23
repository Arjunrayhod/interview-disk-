"""Local JSON configuration manager for StealthPilot."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def get_app_dir() -> Path:
    """Return the base directory for storing local config.json."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


@dataclass
class AppConfig:
    """Persisted user configuration for StealthPilot."""

    gemini_api_key: str = ""
    target_role: str = "Senior Software / Cloud Engineer"
    resume_summary: str = ""
    opacity: float = 0.92
    audio_source: str = "system"  # "system" (WASAPI loopback) | "mic"
    listen_mode: str = "manual"   # "manual" | "auto"
    silence_threshold_sec: float = 1.7
    stt_engine: str = "google"    # "google" | "faster-whisper"
    window_width: int = 620
    window_height: int = 640

    def clamped_opacity(self) -> float:
        return max(0.30, min(1.00, float(self.opacity)))


class ConfigManager:
    """Loads and saves AppConfig to a local JSON file."""

    def __init__(self, config_path: Path | None = None) -> None:
        self.config_path = config_path or (get_app_dir() / "config.json")
        self.config = self.load()

    def load(self) -> AppConfig:
        if not self.config_path.exists():
            cfg = AppConfig()
            self._check_env_fallback(cfg)
            return cfg
        try:
            raw: dict[str, Any] = json.loads(
                self.config_path.read_text(encoding="utf-8")
            )
            valid_fields = {f for f in AppConfig.__dataclass_fields__}
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            cfg = AppConfig(**filtered)
            cfg.opacity = cfg.clamped_opacity()
            self._check_env_fallback(cfg)
            return cfg
        except (OSError, json.JSONDecodeError, TypeError):
            cfg = AppConfig()
            self._check_env_fallback(cfg)
            return cfg

    @staticmethod
    def _check_env_fallback(cfg: AppConfig) -> None:
        if not cfg.gemini_api_key:
            env_key = os.environ.get("GEMINI_API_KEY", "").strip()
            if env_key:
                cfg.gemini_api_key = env_key

    def save(self, config: AppConfig | None = None) -> bool:
        if config is not None:
            self.config = config
        self.config.opacity = self.config.clamped_opacity()
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(
                json.dumps(asdict(self.config), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            return True
        except OSError:
            return False
