"""Configuración: secretos desde el entorno y reglas del tablero desde YAML.

Los secretos (tokens) nunca van en el YAML versionado; el YAML describe *qué* se mide.
"""

from __future__ import annotations

import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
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


class TeamMember(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    logins: tuple[str, ...] = ()
    role: str | None = None


class KpiTarget(BaseModel):
    """Umbrales del semáforo. Con `higher_is_better` el KPI lo define; aquí solo los cortes."""

    model_config = ConfigDict(frozen=True)

    good: float
    warning: float


class DashboardConfig(BaseModel):
    """Qué repos se observan y cómo se interpretan sus ramas, etiquetas y autores."""

    model_config = ConfigDict(frozen=True)

    # Fuentes: todos los repos (no archivados) de estos dueños -organizaciones o cuentas-
    # con actividad en la ventana, más los repos listados explícitamente.
    owners: tuple[str, ...] = ()
    repositories: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    include_forks: bool = False

    lookback_days: int = Field(default=180, ge=14, le=730)
    ci_lookback_days: int = Field(default=90, ge=7, le=400)
    stale_after_days: int = Field(default=7, ge=1)
    large_pr_lines: int = Field(default=400, ge=50)
    # Solo los tags con forma de versión cuentan como liberaciones (no los de respaldo).
    release_tag_pattern: str = r"(^|[-/_])v?\d+\.\d+(\.\d+)?"

    environments: EnvironmentRules = EnvironmentRules()
    environment_overrides: dict[str, EnvironmentRules] = Field(default_factory=dict)
    change_type_prefixes: dict[ChangeType, tuple[str, ...]] = Field(default_factory=dict)
    change_type_labels: dict[ChangeType, tuple[str, ...]] = Field(default_factory=dict)
    ai_branch_prefixes: tuple[str, ...] = ()
    bot_logins: tuple[str, ...] = ()
    people: dict[str, str] = Field(default_factory=dict)
    team: tuple[TeamMember, ...] = ()
    targets: dict[str, KpiTarget] = Field(default_factory=dict)

    @field_validator("repositories")
    @classmethod
    def _check_repository_names(cls, repositories: tuple[str, ...]) -> tuple[str, ...]:
        invalid = [name for name in repositories if not _REPOSITORY_PATTERN.match(name)]
        if invalid:
            raise ValueError(f"Usa el formato 'organización/repo': {invalid}")
        return repositories

    @model_validator(mode="after")
    def _require_a_source(self) -> Self:
        if not self.owners and not self.repositories:
            raise ValueError("Define al menos `owners` o `repositories`")
        return self

    @property
    def display_names(self) -> dict[str, str]:
        """login → nombre: primero el roster del equipo, luego `people`."""
        names = {login: member.name for member in self.team for login in member.logins}
        return {**names, **self.people}

    @property
    def team_logins(self) -> frozenset[str]:
        return frozenset(login.lower() for member in self.team for login in member.logins)

    def is_excluded(self, repository: str) -> bool:
        return any(fnmatchcase(repository.lower(), pattern.lower()) for pattern in self.exclude)

    def environment_rules(self, repository: str) -> EnvironmentRules:
        return self.environment_overrides.get(repository, self.environments)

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
    cache_dir: Path = PROJECT_ROOT / ".cache"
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
