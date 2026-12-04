"""Resumen ejecutivo: salud general, KPIs principales, ritmo y lo que requiere atención."""

from __future__ import annotations

from collections import Counter

import streamlit as st

from goes_rd_dashboard.analytics import Status, open_pull_requests
from goes_rd_dashboard.analytics.delivery import flow_by_environment, merges_over_time
from goes_rd_dashboard.ui import charts, navigation
from goes_rd_dashboard.ui.components import (
    chart,
    empty_state,
    indicator_grid,
    page_header,
    section,
)
from goes_rd_dashboard.ui.context import DashboardContext
from goes_rd_dashboard.ui.pages.assistant import executive_summary
from goes_rd_dashboard.ui.tables import pull_request_table

_SEVERITY = (Status.CRITICAL, Status.WARNING, Status.GOOD)


def _health_line(ctx: DashboardContext) -> None:
    counts = Counter(result.status for result in ctx.indicators)
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        for status in _SEVERITY:
            if counts[status]:
                icon = {
                    Status.CRITICAL: ":red[:material/error:]",
                    Status.WARNING: ":orange[:material/warning:]",
                    Status.GOOD: ":green[:material/check_circle:]",
                }[status]
                st.markdown(f"{icon} **{counts[status]}** {status.label.lower()}")
        st.page_link(
            navigation.page("indicadores"),
            label=f"Ver los {len(ctx.indicators)} indicadores",
            icon=":material/arrow_forward:",
        )


def render(ctx: DashboardContext) -> None:
    page_header(
        "Resumen de entrega",
        f"{ctx.period_subtitle} · {ctx.dataset.repositories.shape[0]} repositorios",
    )
    if ctx.dataset.is_empty:
        empty_state("No hay pull requests en los repositorios seleccionados.")
        return

    _health_line(ctx)
    indicator_grid([result for result in ctx.indicators if result.indicator.headline])

    trend, flow = st.columns([3, 2], gap="large")
    with trend:
        unit = ctx.period.granularity.label
        section(
            "Ritmo diario" if unit == "día" else "Ritmo semanal",
            f"PRs integrados por {unit}, según el ambiente destino.",
        )
        merges = merges_over_time(ctx.dataset, ctx.period)
        chart(
            charts.merges_chart(merges, ctx.period.granularity),
            data=merges,
            key="overview-merges",
        )
    with flow:
        section("Flujo por ambiente", "PRs integrados en el periodo, por destino.")
        chart(charts.flow_chart(flow_by_environment(ctx.dataset, ctx.period)), key="overview-flow")

    stale_days = ctx.config.stale_after_days
    section(
        "Requiere atención",
        f"PRs abiertos hace más de {stale_days} días o que nadie ha revisado.",
    )
    open_prs = open_pull_requests(ctx.dataset, now=ctx.now)
    attention = open_prs[open_prs["age_days"].gt(stale_days) | ~open_prs["has_review"]]
    if attention.empty:
        st.success("Nada pendiente fuera de lo normal.", icon=":material/check_circle:")
    else:
        pull_request_table(attention.head(10), mode="open", key="overview-attention")

    if ctx.settings.grok_enabled:
        executive_summary(ctx)
