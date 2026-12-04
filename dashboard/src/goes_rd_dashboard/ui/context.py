"""Carga de datos (con caché) y filtros globales del tablero."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import streamlit as st

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.demo import DEMO_REPOSITORIES, generate_demo_pull_requests
from goes_rd_dashboard.github_client import GitHubClient
from goes_rd_dashboard.metrics import Dataset, Period, build_dataset
from goes_rd_dashboard.settings import DashboardConfig, Settings

PERIOD_OPTIONS = {"14 días": 14, "30 días": 30, "90 días": 90}
_CACHE_TTL_SECONDS = 15 * 60


@dataclass(frozen=True, slots=True)
class LoadedData:
    dataset: Dataset
    fetched_at: datetime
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


@st.cache_data(ttl=_CACHE_TTL_SECONDS, show_spinner="Leyendo pull requests de GitHub…")
def _load(config_json: str, demo: bool, _token: str | None) -> LoadedData:
    # `config_json` es la llave de caché; `_token` (con guion bajo) no se hashea.
    config = DashboardConfig.model_validate_json(config_json)
    classifier = PullRequestClassifier(config)
    now = datetime.now(UTC)
    if demo or _token is None:
        prs = generate_demo_pull_requests(now=now, days=config.lookback_days)
        return LoadedData(build_dataset(prs, classifier), now, is_demo=True)

    with GitHubClient(_token) as client:
        result = client.fetch_many(
            config.repositories, since=now - timedelta(days=config.lookback_days)
        )
    return LoadedData(build_dataset(result.pull_requests, classifier), now, False, result.failures)


def load_data(settings: Settings, config: DashboardConfig) -> LoadedData:
    token = settings.github_token.get_secret_value() if settings.github_token else None
    return _load(config.model_dump_json(), settings.uses_demo_data, token)


def refresh_data() -> None:
    _load.clear()


def _short_name(repository: str) -> str:
    return repository.split("/", 1)[1]


def sidebar_filters(settings: Settings, config: DashboardConfig) -> DashboardContext:
    data = load_data(settings, config)
    repositories = DEMO_REPOSITORIES if data.is_demo else config.repositories

    with st.sidebar:
        period_label = (
            st.segmented_control(
                "Periodo", options=list(PERIOD_OPTIONS), default="30 días", key="period"
            )
            or "30 días"
        )
        with st.expander(f"Repositorios ({len(repositories)})"):
            selected = st.multiselect(
                "Repositorios",
                options=repositories,
                default=list(repositories),
                format_func=_short_name,
                placeholder="Todos",
                label_visibility="collapsed",
                key="repositories",
            ) or list(repositories)

        st.divider()
        if data.is_demo:
            st.caption(":material/science: Datos de demostración (sin GITHUB_TOKEN).")
        st.caption(f"Actualizado {data.fetched_at.astimezone():%d %b %H:%M}")
        if st.button("Actualizar", icon=":material/refresh:", type="tertiary"):
            refresh_data()
            st.rerun()
        for repository, error in data.failures.items():
            st.warning(f"No se pudo leer **{_short_name(repository)}**: {error}")

    period = Period.last_days(PERIOD_OPTIONS[period_label], now=data.fetched_at)
    return DashboardContext(
        settings=settings,
        config=config,
        dataset=data.dataset.for_repositories(selected),
        period=period,
        now=data.fetched_at,
        is_demo=data.is_demo,
    )
