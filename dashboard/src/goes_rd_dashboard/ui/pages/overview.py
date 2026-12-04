"""Resumen ejecutivo: cuatro cifras, el ritmo semanal y lo que requiere atención."""

from __future__ import annotations

import streamlit as st

from goes_rd_dashboard.metrics import (
    delivery_kpis,
    flow_by_environment,
    open_pull_requests,
    weekly_merges,
)
from goes_rd_dashboard.ui import charts
from goes_rd_dashboard.ui.components import (
    chart,
    empty_state,
    format_count_delta,
    format_duration,
    format_duration_delta,
    format_share,
    format_share_delta,
    page_header,
    section,
)
from goes_rd_dashboard.ui.context import DashboardContext
from goes_rd_dashboard.ui.pages.assistant import executive_summary
from goes_rd_dashboard.ui.tables import pull_request_table


def render(ctx: DashboardContext) -> None:
    page_header(
        "Resumen de entrega",
        f"Últimos {ctx.period.days} días · comparado con los {ctx.period.days} anteriores",
    )
    if ctx.dataset.is_empty:
        empty_state("No hay pull requests en los repositorios seleccionados.")
        return

    stale_days = ctx.config.stale_after_days
    kpis = delivery_kpis(ctx.dataset, ctx.period, now=ctx.now, stale_after_days=stale_days)

    volume = st.columns(3)
    volume[0].metric(
        "Integrados",
        f"{kpis.merged.current:.0f}",
        format_count_delta(kpis.merged),
        border=True,
        help="Trabajo integrado en cualquier rama. Excluye bots y promociones entre ambientes.",
    )
    volume[1].metric(
        "A producción",
        f"{kpis.production_merges.current:.0f}",
        format_count_delta(kpis.production_merges),
        border=True,
        help="PRs integrados en main/master (incluye promociones desde QA).",
    )
    volume[2].metric(
        "Abiertos",
        f"{kpis.open_now}",
        f"{kpis.stale_now} estancados" if kpis.stale_now else None,
        delta_color="off",
        border=True,
        help=f"PRs abiertos hoy; estancados: más de {stale_days} días sin integrarse.",
    )

    quality = st.columns(3)
    quality[0].metric(
        "Tiempo de ciclo",
        format_duration(kpis.median_cycle_hours.current),
        format_duration_delta(kpis.median_cycle_hours),
        delta_color="inverse",
        border=True,
        help="Mediana desde que se abre un PR hasta que se integra. Menos es mejor.",
    )
    quality[1].metric(
        "Primera revisión",
        format_duration(kpis.median_first_review_hours.current),
        format_duration_delta(kpis.median_first_review_hours),
        delta_color="inverse",
        border=True,
        help="Mediana hasta la primera revisión de otra persona, en PRs abiertos en el periodo.",
    )
    quality[2].metric(
        "Revisados por pares",
        format_share(kpis.peer_review_share.current),
        format_share_delta(kpis.peer_review_share),
        border=True,
        help="PRs integrados que alguien distinto al autor revisó antes. Más es mejor.",
    )

    trend, flow = st.columns([3, 2], gap="large")
    with trend:
        section("Ritmo semanal", "PRs integrados por semana, según el ambiente destino.")
        weekly = weekly_merges(ctx.dataset, ctx.period)
        chart(charts.weekly_merges_chart(weekly), data=weekly, key="overview-weekly")
    with flow:
        section("Flujo por ambiente", "PRs integrados en el periodo, por destino.")
        chart(charts.flow_chart(flow_by_environment(ctx.dataset, ctx.period)), key="overview-flow")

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
        executive_summary(ctx, kpis)
