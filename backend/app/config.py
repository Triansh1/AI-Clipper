from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent


class RuntimeSecrets(BaseModel):
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    whisper_model: str = "base"
    preferred_ai_provider: str = "auto"  # auto | gemini | openai | local


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    whisper_model: str = "base"
    data_dir: str = str(BACKEND_ROOT / "data")

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = (BACKEND_ROOT / p).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def jobs_dir(self) -> Path:
        p = self.data_path / "jobs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def settings_file(self) -> Path:
        return self.data_path / "runtime_settings.json"


settings = Settings()


def _is_valid_key(key: str, prefix: Optional[str] = None) -> bool:
    k = (key or "").strip()
    if not k or k.lower().startswith(("your", "placeholder", "sk-your", "demo", "test")):
        return False
    if len(k) < 12:
        return False
    if prefix and not k.startswith(prefix):
        return False
    return True


def load_runtime_secrets() -> RuntimeSecrets:
    """Merge env vars with persisted UI runtime settings (UI settings override placeholders)."""
    env_gemini = settings.gemini_api_key or os.environ.get("GEMINI_API_KEY", "") or os.environ.get("GOOGLE_API_KEY", "")
    env_openai = settings.openai_api_key or os.environ.get("OPENAI_API_KEY", "")

    base = RuntimeSecrets(
        gemini_api_key=env_gemini if _is_valid_key(env_gemini) else "",
        gemini_model=settings.gemini_model,
        openai_api_key=env_openai if _is_valid_key(env_openai, "sk-") else "",
        openai_model=settings.openai_model,
        whisper_model=settings.whisper_model,
        preferred_ai_provider="auto",
    )

    if settings.settings_file.exists():
        try:
            stored = json.loads(settings.settings_file.read_text(encoding="utf-8"))
            for field in RuntimeSecrets.model_fields:
                if field in stored and stored[field] not in (None, ""):
                    setattr(base, field, stored[field])
        except Exception:
            pass
    return base


def save_runtime_secrets(update: RuntimeSecrets) -> RuntimeSecrets:
    current = load_runtime_secrets()
    data = current.model_dump()
    incoming = update.model_dump()
    for k, v in incoming.items():
        if k in ("gemini_api_key", "openai_api_key"):
            # Only overwrite if explicitly provided (including empty string when clearing)
            if v is not None:
                data[k] = v.strip()
        elif v:
            data[k] = v
    merged = RuntimeSecrets(**data)
    settings.settings_file.write_text(merged.model_dump_json(indent=2), encoding="utf-8")
    return merged
