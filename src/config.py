"""Settings, read from environment variables.

Secrets (webhook URL, API key) come from a Kubernetes Secret in the cluster,
or from a .env file when running locally. Nothing secret lives in the code
or the image.
"""

import os
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    discord_webhook_url: str
    anthropic_api_key: str
    anthropic_model: str
    default_image_url: str
    persona_file: str
    timezone: str
    dry_run: bool


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load() -> Config:
    cfg = Config(
        discord_webhook_url=_get("DISCORD_WEBHOOK_URL"),
        anthropic_api_key=_get("ANTHROPIC_API_KEY"),
        anthropic_model=_get("ANTHROPIC_MODEL", "claude-haiku-5-5"),
        default_image_url=_get("DEFAULT_IMAGE_URL"),
        persona_file=_get("PERSONA_FILE", "/etc/may-queen-nyan-nyan/persona.txt"),
        timezone=_get("TIMEZONE", "America/Toronto"),
        dry_run=_get("DRY_RUN").lower() in ("1", "true", "yes"),
    )
    return cfg


def missing(cfg: Config) -> list[str]:
    """Names of required settings that are empty."""
    names = []
    if not cfg.discord_webhook_url and not cfg.dry_run:
        names.append("DISCORD_WEBHOOK_URL")
    if not cfg.anthropic_api_key:
        names.append("ANTHROPIC_API_KEY")
    return names
