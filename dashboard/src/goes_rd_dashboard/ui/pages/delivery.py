"""Entregas: qué se integró, hacia qué ambiente y de qué tipo."""

from __future__ import annotations

import streamlit as st

from goes_rd_dashboard.analytics.delivery import change_mix, recent_tags
from goes_rd_dashboard.domain import PIPELINE_ORDER, Environment, PRState
from goes_rd_dashboard.ui import charts
from goes_rd_dashboard.ui.components import chart, empty_state, page_header, section
from goes_rd_dashboard.ui.context import DashboardContext
from goes_rd_dashboard.ui.tables import pull_request_table


def render(ctx: DashboardContext) -> None:
    page_header("Entregas", f"PRs integrados o abiertos en los últimos {ctx.period.days} días")
    if ctx.dataset.is_empty:
        empty_state("No hay pull requests en los repositorios seleccionados.")
        return

    mix_column, repos_column = st.columns([2, 3], gap="large")
    with mix_column:
        section("Tipo de cambio", "Trabajo integrado, sin promociones ni bots.")
        mix = change_mix(ctx.dataset, ctx.period)
        if mix.empty:
            empty_state("Sin integraciones en el periodo.")
        else:
            chart(charts.change_mix_chart(mix), key="delivery-mix")
    with repos_column:
        section("Versiones etiquetadas", "Tags creados en el periodo.")
        tags = recent_tags(ctx.dataset, ctx.period)
        if tags.empty:
            empty_state(
                "Ningún repo creó tags en el periodo. Si el equipo etiquetara cada liberación, "
                "aquí se vería la frecuencia real de despliegue."
            )
        else:
            st.dataframe(
                tags.assign(repository=tags["repository"].str.split("/").str[-1]),
                column_config={
                    "repository": "Repositorio",
                    "name": "Versión",
                    "date": st.column_config.DatetimeColumn("Fecha", format="D MMM YYYY"),
                },
                hide_index=True,
                width="stretch",
            )

    section("Pull requests")
    environment_options = list(reversed(PIPELINE_ORDER))
    selected = st.pills(
        "Destino",
        options=environment_options,
        format_func=lambda env: Environment(env).label,
        selection_mode="multi",
        default=environment_options[:3],
        label_visibility="collapsed",
        key="delivery-environments",
    )
    prs = ctx.dataset.pull_requests
    in_scope = (ctx.period.mask(prs["merged_at"]) | prs["state"].eq(PRState.OPEN)) & ~prs["is_bot"]
    shown = prs[in_scope & prs["environment"].isin(selected or environment_options)]
    pull_request_table(
        shown.sort_values("created_at", ascending=False), mode="all", key="delivery-table"
    )
    st.caption(f"{len(shown)} PRs")
