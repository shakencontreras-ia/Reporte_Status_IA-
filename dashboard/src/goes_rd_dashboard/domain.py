"""Modelo de dominio: pull requests y las categorías con las que el tablero los lee."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Environment(StrEnum):
    """Ambiente al que apunta un PR, deducido de su rama destino."""

    PRODUCTION = "production"
    QA = "qa"
    DEVELOPMENT = "development"
    WORK_BRANCH = "work_branch"

    @property
    def label(self) -> str:
        return _ENVIRONMENT_LABELS[self]


_ENVIRONMENT_LABELS = {
    Environment.PRODUCTION: "Producción",
    Environment.QA: "QA",
    Environment.DEVELOPMENT: "Desarrollo",
    Environment.WORK_BRANCH: "Rama de trabajo",
}

#: Orden del flujo de entrega, de lo más lejano a lo más cercano al usuario.
PIPELINE_ORDER: tuple[Environment, ...] = (
    Environment.WORK_BRANCH,
    Environment.DEVELOPMENT,
    Environment.QA,
    Environment.PRODUCTION,
)


class ChangeType(StrEnum):
    """Naturaleza del cambio. El valor es la clave usada en `config/dashboard.yml`."""

    FEATURE = "feature"
    FIX = "fix"
    REFACTOR = "refactor"
    DOCS = "docs"
    TEST = "test"
    CHORE = "chore"
    INFRA = "infra"
    DEPENDENCIES = "dependencies"
    PROMOTION = "promotion"
    OTHER = "other"

    @property
    def label(self) -> str:
        return _CHANGE_TYPE_LABELS[self]


_CHANGE_TYPE_LABELS = {
    ChangeType.FEATURE: "Funcionalidad",
    ChangeType.FIX: "Corrección",
    ChangeType.REFACTOR: "Refactor",
    ChangeType.DOCS: "Documentación",
    ChangeType.TEST: "Pruebas",
    ChangeType.CHORE: "Mantenimiento",
    ChangeType.INFRA: "Infra / CI",
    ChangeType.DEPENDENCIES: "Dependencias",
    ChangeType.PROMOTION: "Promoción entre ambientes",
    ChangeType.OTHER: "Sin clasificar",
}


class PRState(StrEnum):
    OPEN = "open"
    MERGED = "merged"
    CLOSED = "closed"

    @property
    def label(self) -> str:
        return {"open": "Abierto", "merged": "Integrado", "closed": "Cerrado"}[self.value]


@dataclass(frozen=True, slots=True)
class Review:
    reviewer: str
    state: str
    submitted_at: datetime


@dataclass(frozen=True, slots=True)
class PullRequest:
    """Un PR tal como lo entrega GitHub, sin interpretación."""

    repository: str
    number: int
    title: str
    url: str
    author: str
    author_name: str | None
    author_is_bot: bool
    state: PRState
    is_draft: bool
    base_ref: str
    head_ref: str
    created_at: datetime
    merged_at: datetime | None
    closed_at: datetime | None
    additions: int
    deletions: int
    changed_files: int
    labels: tuple[str, ...] = ()
    reviews: tuple[Review, ...] = ()

    @property
    def key(self) -> str:
        return f"{self.repository}#{self.number}"


@dataclass(frozen=True, slots=True)
class Repository:
    name_with_owner: str
    owner: str
    name: str
    url: str
    description: str | None
    is_private: bool
    is_archived: bool
    is_fork: bool
    pushed_at: datetime | None
    default_branch: str | None
    language: str | None


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    """Una ejecución de GitHub Actions ya terminada."""

    repository: str
    run_id: int
    workflow: str
    branch: str | None
    event: str
    conclusion: str
    created_at: datetime
    url: str

    @property
    def key(self) -> str:
        return f"{self.repository}#{self.run_id}"


@dataclass(frozen=True, slots=True)
class ReleaseTag:
    repository: str
    name: str
    date: datetime

    @property
    def key(self) -> str:
        return f"{self.repository}@{self.name}"
