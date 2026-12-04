"""Indicadores (KPIs) de entrega con meta, semáforo y tendencia.

Cada indicador es una definición declarativa: cómo se calcula, por qué importa, si conviene
que suba o que baje y su meta por defecto (sobrescribible en `targets` del YAML). Así
agregar o ajustar un KPI no toca la interfaz.

Inspiración: DORA (velocidad y estabilidad) y SPACE (no medir personas con un solo número),
adaptados a lo que GitHub deja ver hoy en este equipo.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum

import pandas as pd

from goes_rd_dashboard.analytics.dataset import Dataset
from goes_rd_dashboard.analytics.period import Period
from goes_rd_dashboard.analytics.portfolio import bus_factor
from goes_rd_dashboard.domain import ChangeType, Environment
from goes_rd_dashboard.settings import DashboardConfig, KpiTarget

TREND_POINTS = 8
TREND_WINDOW_DAYS = 28


class Dimension(StrEnum):
    SPEED = "Velocidad"
    QUALITY = "Calidad"
    RISK = "Riesgo"
    DELIVERY = "Entrega"


class Unit(StrEnum):
    DAYS = "días"
    HOURS = "horas"
    PERCENT = "%"
    PER_WEEK = "por semana"
    COUNT = ""


class Direction(StrEnum):
    HIGHER = "higher"
    LOWER = "lower"


class Status(StrEnum):
    GOOD = "good"
    WARNING = "warning"
    CRITICAL = "critical"
    INFO = "info"
    NO_DATA = "no_data"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]


_STATUS_LABELS = {
    Status.GOOD: "En meta",
    Status.WARNING: "Atención",
    Status.CRITICAL: "Crítico",
    Status.INFO: "Informativo",
    Status.NO_DATA: "Sin datos",
}


@dataclass(frozen=True, slots=True)
class Assumptions:
    """Parámetros de cálculo que vienen de la configuración."""

    stale_after_days: int
    large_pr_lines: int
    roster: tuple[str, ...]


Compute = Callable[[Dataset, Period, Assumptions], float | None]


@dataclass(frozen=True, slots=True)
class Indicator:
    key: str
    name: str
    dimension: Dimension
    unit: Unit
    direction: Direction | None
    target: KpiTarget | None
    definition: str
    rationale: str
    compute: Compute
    headline: bool = False


@dataclass(frozen=True, slots=True)
class IndicatorResult:
    indicator: Indicator
    value: float | None
    previous: float | None
    trend: tuple[float | None, ...]
    target: KpiTarget | None
    status: Status

    @property
    def delta(self) -> float | None:
        if self.value is None or self.previous is None:
            return None
        return self.value - self.previous


# --------------------------------------------------------------------------- cálculos


def _share(mask: pd.Series) -> float | None:
    return float(mask.mean()) * 100 if len(mask) else None


def _quantile(values: pd.Series, q: float) -> float | None:
    clean = values.dropna()
    return float(clean.quantile(q)) if not clean.empty else None


def _throughput(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    return len(ds.merged_work(window)) / window.weeks


def _cycle_quantile(q: float) -> Compute:
    def compute(ds: Dataset, window: Period, _: Assumptions) -> float | None:
        hours = _quantile(ds.merged_work(window)["cycle_hours"], q)
        return None if hours is None else hours / 24

    return compute


def _first_review(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    work = ds.human_work
    return _quantile(work[window.mask(work["created_at"])]["first_review_hours"], 0.5)


def _peer_review(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    return _share(ds.merged_work(window)["first_review_at"].notna())


def _large_prs(ds: Dataset, window: Period, assumptions: Assumptions) -> float | None:
    return _share(ds.merged_work(window)["size"].gt(assumptions.large_pr_lines))


def _ci_success(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    runs = ds.workflow_runs
    return _share(runs[window.mask(runs["created_at"])]["is_success"])


def _fix_share(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    types = ds.merged_work(window)["change_type"]
    functional = types[types.isin([ChangeType.FEATURE, ChangeType.FIX])]
    return _share(functional.eq(ChangeType.FIX))


def _aged_wip(ds: Dataset, window: Period, assumptions: Assumptions) -> float | None:
    """PRs abiertos al cierre de la ventana con más de N días: se reconstruye la historia."""
    work = ds.human_work
    as_of = pd.Timestamp(window.end)
    threshold = as_of - timedelta(days=assumptions.stale_after_days)
    still_open = work["closed_at"].isna() | work["closed_at"].ge(as_of)
    return float((work["created_at"].lt(threshold) & still_open).sum())


def _review_concentration(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    reviews = ds.reviews[window.mask(ds.reviews["submitted_at"])].drop_duplicates(
        ["key", "reviewer"]
    )
    if len(reviews) < 5:
        return None
    return float(reviews["reviewer"].value_counts(normalize=True).iloc[0]) * 100


def _single_owner_repositories(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    """Repos con ≥3 PRs en 90 días donde una sola persona hizo ≥80 % del trabajo."""
    history = ds.merged_work(Period(window.end - timedelta(days=90), window.end))
    per_repo = history.groupby("repository")["person"]
    sizes = per_repo.size()
    factors = per_repo.agg(bus_factor)
    return float(factors[sizes.ge(3)].eq(1).sum())


def _main_merges(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    prs = ds.pull_requests
    merged = prs[~prs["is_bot"] & window.mask(prs["merged_at"])]
    return float(merged["environment"].eq(Environment.PRODUCTION).sum())


def _tags(ds: Dataset, window: Period, _: Assumptions) -> float | None:
    return float(window.mask(ds.tags["date"]).sum())


def _team_coverage(ds: Dataset, window: Period, assumptions: Assumptions) -> float | None:
    if not assumptions.roster:
        return None
    prs = ds.pull_requests
    reviews = ds.reviews
    active = set(prs[window.mask(prs["created_at"]) | window.mask(prs["merged_at"])]["person"])
    active |= set(reviews[window.mask(reviews["submitted_at"])]["reviewer"])
    return sum(name in active for name in assumptions.roster) / len(assumptions.roster) * 100


# --------------------------------------------------------------------------- catálogo

INDICATORS: tuple[Indicator, ...] = (
    Indicator(
        key="throughput",
        name="Ritmo de integración",
        dimension=Dimension.SPEED,
        unit=Unit.PER_WEEK,
        direction=None,
        target=None,
        definition="PRs de trabajo integrados por semana (sin bots ni promociones).",
        rationale="Muestra si el equipo mantiene el paso. Informativo: más PRs no es más valor.",
        compute=_throughput,
        headline=True,
    ),
    Indicator(
        key="cycle_p50",
        name="Tiempo de ciclo",
        dimension=Dimension.SPEED,
        unit=Unit.DAYS,
        direction=Direction.LOWER,
        target=KpiTarget(good=2, warning=5),
        definition="Mediana de días entre abrir un PR e integrarlo.",
        rationale="Ciclos cortos = feedback rápido y menos conflictos. Si es muy bajo y "
        "la revisión por pares también, probablemente nadie revisa.",
        compute=_cycle_quantile(0.5),
        headline=True,
    ),
    Indicator(
        key="cycle_p85",
        name="Tiempo de ciclo (p85)",
        dimension=Dimension.SPEED,
        unit=Unit.DAYS,
        direction=Direction.LOWER,
        target=KpiTarget(good=5, warning=10),
        definition="El 85 % de los PRs se integra en menos de este tiempo.",
        rationale="La mediana esconde la cola: aquí aparecen los PRs que se atascan.",
        compute=_cycle_quantile(0.85),
    ),
    Indicator(
        key="first_review",
        name="Espera de primera revisión",
        dimension=Dimension.SPEED,
        unit=Unit.HOURS,
        direction=Direction.LOWER,
        target=KpiTarget(good=24, warning=48),
        definition="Mediana de horas hasta la primera revisión de otra persona "
        "(solo PRs que la recibieron).",
        rationale="Es el cuello de botella más común: el trabajo terminado esperando ojos.",
        compute=_first_review,
    ),
    Indicator(
        key="peer_review",
        name="Revisión por pares",
        dimension=Dimension.QUALITY,
        unit=Unit.PERCENT,
        direction=Direction.HIGHER,
        target=KpiTarget(good=80, warning=50),
        definition="% de PRs integrados que alguien distinto al autor revisó.",
        rationale="Control mínimo de calidad y de conocimiento compartido. En un servicio "
        "público, código sin revisar es un riesgo operativo.",
        compute=_peer_review,
        headline=True,
    ),
    Indicator(
        key="ci_success",
        name="Éxito de CI",
        dimension=Dimension.QUALITY,
        unit=Unit.PERCENT,
        direction=Direction.HIGHER,
        target=KpiTarget(good=90, warning=75),
        definition="% de ejecuciones de GitHub Actions terminadas con éxito.",
        rationale="CI en rojo = nadie confía en las pruebas. Sin CI no hay dato (y eso "
        "también es un hallazgo).",
        compute=_ci_success,
        headline=True,
    ),
    Indicator(
        key="large_prs",
        name="PRs grandes",
        dimension=Dimension.QUALITY,
        unit=Unit.PERCENT,
        direction=Direction.LOWER,
        target=KpiTarget(good=20, warning=35),
        definition="% de PRs integrados con más líneas cambiadas que el umbral configurado.",
        rationale="Los PRs grandes se revisan peor y se integran más tarde.",
        compute=_large_prs,
    ),
    Indicator(
        key="fix_share",
        name="Proporción de correcciones",
        dimension=Dimension.QUALITY,
        unit=Unit.PERCENT,
        direction=Direction.LOWER,
        target=KpiTarget(good=35, warning=55),
        definition="Correcciones sobre (funcionalidades + correcciones) integradas.",
        rationale="Aproxima cuánto esfuerzo va a arreglar en vez de construir. Alto y "
        "sostenido sugiere deuda técnica o requisitos inestables.",
        compute=_fix_share,
    ),
    Indicator(
        key="aged_wip",
        name="PRs envejecidos",
        dimension=Dimension.RISK,
        unit=Unit.COUNT,
        direction=Direction.LOWER,
        target=KpiTarget(good=3, warning=8),
        definition="PRs abiertos al cierre del periodo con más días que el umbral de estancado.",
        rationale="Trabajo hecho que no aporta valor; suele indicar bloqueos o prioridades "
        "cambiantes.",
        compute=_aged_wip,
        headline=True,
    ),
    Indicator(
        key="review_concentration",
        name="Concentración de revisiones",
        dimension=Dimension.RISK,
        unit=Unit.PERCENT,
        direction=Direction.LOWER,
        target=KpiTarget(good=50, warning=70),
        definition="% de las revisiones que hace la persona que más revisa.",
        rationale="Si una persona revisa casi todo, es un cuello de botella y un punto único "
        "de falla.",
        compute=_review_concentration,
    ),
    Indicator(
        key="single_owner_repos",
        name="Repos de una sola persona",
        dimension=Dimension.RISK,
        unit=Unit.COUNT,
        direction=Direction.LOWER,
        target=KpiTarget(good=0, warning=2),
        definition="Repos con ≥3 PRs en 90 días donde una persona hizo ≥80 % del trabajo.",
        rationale="Factor bus: si esa persona falta, nadie más conoce el código.",
        compute=_single_owner_repositories,
    ),
    Indicator(
        key="team_coverage",
        name="Cobertura del equipo",
        dimension=Dimension.RISK,
        unit=Unit.PERCENT,
        direction=Direction.HIGHER,
        target=KpiTarget(good=90, warning=70),
        definition="% de miembros del roster con PRs o revisiones en el periodo.",
        rationale="Quien no aparece no está necesariamente inactivo: puede trabajar fuera de "
        "PRs o en repos que el tablero no ve. Es un punto ciego que hay que explicar.",
        compute=_team_coverage,
        headline=True,
    ),
    Indicator(
        key="main_merges",
        name="Integraciones a rama principal",
        dimension=Dimension.DELIVERY,
        unit=Unit.COUNT,
        direction=None,
        target=None,
        definition="PRs integrados en main/master (ramas de producción configuradas).",
        rationale="Aproximación a 'llegó a producción'. Solo es confiable si el equipo "
        "despliega desde main; hoy no siempre es así.",
        compute=_main_merges,
    ),
    Indicator(
        key="tags",
        name="Versiones etiquetadas",
        dimension=Dimension.DELIVERY,
        unit=Unit.COUNT,
        direction=None,
        target=None,
        definition="Tags con forma de versión (v1.2, lenguaje-v2.0…) creados en el periodo; "
        "los de respaldo no cuentan.",
        rationale="Si el equipo etiqueta cada liberación, esto es la frecuencia de despliegue.",
        compute=_tags,
    ),
)


# --------------------------------------------------------------------------- evaluación


def status_for(
    value: float | None, direction: Direction | None, target: KpiTarget | None
) -> Status:
    if value is None:
        return Status.NO_DATA
    if direction is None or target is None:
        return Status.INFO
    if direction is Direction.HIGHER:
        if value >= target.good:
            return Status.GOOD
        return Status.WARNING if value >= target.warning else Status.CRITICAL
    if value <= target.good:
        return Status.GOOD
    return Status.WARNING if value <= target.warning else Status.CRITICAL


def evaluate(
    dataset: Dataset,
    period: Period,
    config: DashboardConfig,
    *,
    indicators: Sequence[Indicator] = INDICATORS,
) -> list[IndicatorResult]:
    assumptions = Assumptions(
        stale_after_days=config.stale_after_days,
        large_pr_lines=config.large_pr_lines,
        roster=tuple(member.name for member in config.team),
    )
    windows = period.trailing_windows(points=TREND_POINTS, length_days=TREND_WINDOW_DAYS)
    results = []
    for indicator in indicators:
        target = config.targets.get(indicator.key, indicator.target)
        value = indicator.compute(dataset, period, assumptions)
        results.append(
            IndicatorResult(
                indicator=indicator,
                value=value,
                previous=indicator.compute(dataset, period.previous(), assumptions),
                trend=tuple(indicator.compute(dataset, w, assumptions) for w in windows),
                target=target,
                status=status_for(value, indicator.direction, target),
            )
        )
    return results


def format_value(value: float | None, unit: Unit) -> str:
    """Cifra legible en español (coma decimal) según la unidad del indicador."""
    if value is None or pd.isna(value):
        return "—"

    def decimal(number: float, places: int = 1) -> str:
        return f"{number:.{places}f}".replace(".", ",")

    match unit:
        case Unit.DAYS:
            return f"{value * 24:.0f} h" if value < 2 else f"{decimal(value)} d"
        case Unit.HOURS:
            return f"{value:.0f} h" if value < 48 else f"{decimal(value / 24)} d"
        case Unit.PERCENT:
            return f"{value:.0f} %"
        case Unit.PER_WEEK:
            return f"{decimal(value)} / sem" if value < 10 else f"{value:.0f} / sem"
        case Unit.COUNT:
            return f"{value:.0f}"
