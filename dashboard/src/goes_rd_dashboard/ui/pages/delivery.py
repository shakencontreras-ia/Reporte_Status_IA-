"""Entregas: qué se integró, hacia qué ambiente y de qué tipo."""

from __future__ import annotations

import streamlit as st

from goes_rd_dashboard.domain import PIPELINE_ORDER, Environment, PRState
from goes_rd_dashboard.metrics import change_mix, repository_summary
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
        section("Por repositorio")
        summary = repository_summary(ctx.dataset, ctx.period, now=ctx.now)
        st.dataframe(
            summary.assign(
                repository=summary["repository"].str.split("/").str[-1],
                median_cycle_days=summary["median_cycle_hours"] / 24,
            ),
            column_order=[
                "repository",
                "merged",
                "production",
                "open",
                "median_cycle_days",
                "contributors",
                "last_merge",
            ],
            column_config={
                "repository": "Repositorio",
                "merged": st.column_config.ProgressColumn(
                    "Integrados", format="%d", max_value=int(summary["merged"].max() or 1)
                ),
                "production": st.column_config.NumberColumn("A producción"),
                "open": st.column_config.NumberColumn("Abiertos"),
                "median_cycle_days": st.column_config.NumberColumn("Ciclo (días)", format="%.1f"),
                "contributors": st.column_config.NumberColumn("Personas"),
                "last_merge": st.column_config.DatetimeColumn("Última integración", format="D MMM"),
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
