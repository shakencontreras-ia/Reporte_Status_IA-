"""Configuración: secretos desde el entorno y reglas del tablero desde YAML.

Los secretos (tokens) nunca van en el YAML versionado; el YAML describe *qué* se mide.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from goes_rd_dashboard.domain import ChangeType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXAMPLE_CONFIG = PROJECT_ROOT / "config" / "dashboard.example.yml"
_REPOSITORY_PATTERN = re.compile(r"^[\w.-]+/[\w.-]+$")


class EnvironmentRules(BaseModel):
    """Patrones (estilo glob) de rama destino que definen cada ambiente."""

    model_config = ConfigDict(frozen=True)

    production: tuple[str, ...] = ("main", "master")
    qa: tuple[str, ...] = ("qa",)
    development: tuple[str, ...] = ("dev", "develop")

    @property
    def all_patterns(self) -> tuple[str, ...]:
        return self.production + self.qa + self.development


class DashboardConfig(BaseModel):
    """Qué repos se observan y cómo se interpretan sus ramas, etiquetas y autores."""

    model_config = ConfigDict(frozen=True)

    repositories: tuple[str, ...] = Field(min_length=1)
    lookback_days: int = Field(default=180, ge=14, le=730)
    stale_after_days: int = Field(default=7, ge=1)
    environments: EnvironmentRules = EnvironmentRules()
    change_type_prefixes: dict[ChangeType, tuple[str, ...]] = Field(default_factory=dict)
    change_type_labels: dict[ChangeType, tuple[str, ...]] = Field(default_factory=dict)
    ai_branch_prefixes: tuple[str, ...] = ()
    bot_logins: tuple[str, ...] = ()
    people: dict[str, str] = Field(default_factory=dict)

    @field_validator("repositories")
    @classmethod
    def _check_repository_names(cls, repositories: tuple[str, ...]) -> tuple[str, ...]:
        invalid = [name for name in repositories if not _REPOSITORY_PATTERN.match(name)]
        if invalid:
            raise ValueError(f"Usa el formato 'organización/repo': {invalid}")
        return repositories

    @classmethod
    def from_yaml(cls, path: Path) -> Self:
        with path.open(encoding="utf-8") as handle:
            return cls.model_validate(yaml.safe_load(handle))


class Settings(BaseSettings):
    """Variables de entorno (o `.env`). Sin token de GitHub el tablero usa datos de demostración."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    github_token: SecretStr | None = None
    xai_api_key: SecretStr | None = None
    grok_model: str = "grok-4.3"
    grok_base_url: str = "https://api.x.ai/v1"
    dashboard_config: Path = PROJECT_ROOT / "config" / "dashboard.yml"
    demo_mode: bool = False

    @property
    def uses_demo_data(self) -> bool:
        return self.demo_mode or self.github_token is None

    @property
    def grok_enabled(self) -> bool:
        return self.xai_api_key is not None

    def load_dashboard_config(self) -> DashboardConfig:
        """`config/dashboard.yml` es local (no se versiona); si falta se usa el ejemplo."""
        path = self.dashboard_config
        if not path.exists():
            path = EXAMPLE_CONFIG
        return DashboardConfig.from_yaml(path)
