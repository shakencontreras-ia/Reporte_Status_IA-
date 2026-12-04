"""Carga de datos (sincronización incremental con caché) y filtros globales del tablero."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

from goes_rd_dashboard.analytics import Dataset, IndicatorResult, Period, build_dataset, evaluate
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.demo import generate_demo_snapshot
from goes_rd_dashboard.github_client import GitHubClient
from goes_rd_dashboard.settings import DashboardConfig, Settings
from goes_rd_dashboard.sync import SnapshotStore, synchronize

PERIOD_OPTIONS = {"14 días": 14, "30 días": 30, "90 días": 90}
_DEFAULT_PERIOD = "30 días"
_CACHE_TTL_SECONDS = 15 * 60
_SNAPSHOT_FILE = "snapshot.json.gz"


@dataclass(frozen=True, slots=True)
class LoadedData:
    dataset: Dataset
    synced_at: datetime
    is_demo: bool
    failures: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DashboardContext:
    """Todo lo que una página necesita, ya filtrado."""

    settings: Settings
    config: DashboardConfig
    dataset: Dataset
    period: Period
    now: datetime
    is_demo: bool
    indicators: tuple[IndicatorResult, ...]

    def indicator(self, key: str) -> IndicatorResult:
        return next(result for result in self.indicators if result.indicator.key == key)


@st.cache_data(ttl=_CACHE_TTL_SECONDS, show_spinner="Sincronizando con GitHub…")
def _load(config_json: str, demo: bool, cache_dir: str, _token: str | None) -> LoadedData:
    # Llave de caché: configuración, modo y carpeta; `_token` (con guion bajo) no se hashea.
    config = DashboardConfig.model_validate_json(config_json)
    classifier = PullRequestClassifier(config)
    now = datetime.now(UTC)
    if demo or _token is None:
        snapshot = generate_demo_snapshot(now=now, days=config.lookback_days)
        return LoadedData(build_dataset(snapshot, classifier), now, is_demo=True)

    store = SnapshotStore(Path(cache_dir) / _SNAPSHOT_FILE)
    with GitHubClient(_token) as client:
        snapshot = synchronize(client, config, store.load(), now=now)
    store.save(snapshot)
    return LoadedData(build_dataset(snapshot, classifier), now, False, snapshot.failures)


def load_data(settings: Settings, config: DashboardConfig) -> LoadedData:
    token = settings.github_token.get_secret_value() if settings.github_token else None
    return _load(config.model_dump_json(), settings.uses_demo_data, str(settings.cache_dir), token)


def _short_name(repository: str) -> str:
    return repository.split("/", 1)[1]


def sidebar_filters(settings: Settings, config: DashboardConfig) -> DashboardContext:
    data = load_data(settings, config)
    repositories = sorted(data.dataset.repositories["repository"])
    owners = sorted({repo.split("/", 1)[0] for repo in repositories})

    with st.sidebar:
        period_label = (
            st.segmented_control(
                "Periodo", options=list(PERIOD_OPTIONS), default=_DEFAULT_PERIOD, key="period"
            )
            or _DEFAULT_PERIOD
        )
        team_only = bool(config.team) and st.toggle(
            "Solo equipo",
            help="Solo PRs y revisiones de las personas del roster (`team` en la configuración).",
            key="team_only",
        )
        with st.expander(f"Repositorios ({len(repositories)})"):
            selected_owners = (
                st.pills(
                    "Organizaciones",
                    owners,
                    selection_mode="multi",
                    default=owners,
                    key="owners",
                )
                or owners
            )
            candidates = [repo for repo in repositories if repo.split("/", 1)[0] in selected_owners]
            selected = (
                st.multiselect(
                    "Repositorios",
                    options=candidates,
                    format_func=_short_name,
                    placeholder="Todos",
                    key="repositories",
                )
                or candidates
            )

        st.divider()
        if data.is_demo:
            st.caption(":material/science: Datos de demostración (sin GITHUB_TOKEN).")
        st.caption(f"Sincronizado {data.synced_at.astimezone():%d %b %H:%M}")
        if st.button("Actualizar", icon=":material/refresh:", type="tertiary"):
            _load.clear()
            st.rerun()
        for source, error in data.failures.items():
            st.warning(f"No se pudo leer **{source}**: {error}", icon=":material/warning:")

    dataset = data.dataset.for_repositories(selected)
    if team_only:
        dataset = dataset.team_only()
    period = Period.last_days(PERIOD_OPTIONS[period_label], now=data.synced_at)
    return DashboardContext(
        settings=settings,
        config=config,
        dataset=dataset,
        period=period,
        now=data.synced_at,
        is_demo=data.is_demo,
        indicators=tuple(evaluate(dataset, period, config)),
    )
