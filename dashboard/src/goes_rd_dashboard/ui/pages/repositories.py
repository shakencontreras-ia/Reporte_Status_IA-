"""Repositorios: el portafolio completo, incluidos los repos sin actividad visible."""

from __future__ import annotations

import streamlit as st

from goes_rd_dashboard.analytics.delivery import ci_by_workflow
from goes_rd_dashboard.analytics.portfolio import (
    ACTIVE,
    DORMANT,
    PUSH_WITHOUT_PR,
    repository_portfolio,
)
from goes_rd_dashboard.ui.components import empty_state, note, page_header, section
from goes_rd_dashboard.ui.context import DashboardContext


def render(ctx: DashboardContext) -> None:
    page_header("Repositorios", f"Todos los repos con actividad en {ctx.config.lookback_days} días")
    portfolio = repository_portfolio(ctx.dataset, ctx.period, now=ctx.now)
    if portfolio.empty:
        empty_state("No se encontraron repositorios.")
        return

    status_counts = portfolio["status"].value_counts()
    without_ci = int((portfolio["status"].eq(ACTIVE) & portfolio["ci_runs"].eq(0)).sum())
    tiles = st.columns(4)
    tiles[0].metric(
        "Activos",
        int(status_counts.get(ACTIVE, 0)),
        border=True,
        help="Con PRs abiertos o integrados en el periodo.",
    )
    tiles[1].metric(
        "Cambios sin PR",
        int(status_counts.get(PUSH_WITHOUT_PR, 0)),
        border=True,
        help="Recibieron push en el periodo pero ningún PR: trabajo invisible "
        "para estas métricas (commits directos).",
    )
    tiles[2].metric(
        "Sin actividad",
        int(status_counts.get(DORMANT, 0)),
        border=True,
        help="Sin PRs ni push en el periodo.",
    )
    tiles[3].metric(
        "Activos sin CI",
        without_ci,
        border=True,
        help="Repos activos sin ejecuciones de GitHub Actions en el periodo.",
    )

    if status_counts.get(PUSH_WITHOUT_PR, 0):
        note(
            "Los repos con <b>cambios sin PR</b> reciben commits directos: su trabajo no se "
            "revisa ni aparece en los indicadores. Acordar trabajar siempre con PR es la mejora "
            "más barata para la visibilidad y la calidad."
        )

    section("Portafolio")
    st.dataframe(
        portfolio.assign(
            median_cycle_days=portfolio["median_cycle_hours"] / 24,
            reviewed_share=portfolio["reviewed_share"] * 100,
            ci_success=portfolio["ci_success"] * 100,
        ),
        column_order=[
            "url",
            "owner",
            "status",
            "over_time",
            "merged",
            "open",
            "median_cycle_days",
            "reviewed_share",
            "ci_success",
            "contributors",
            "bus_factor",
            "tags",
            "pushed_at",
        ],
        column_config={
            "url": st.column_config.LinkColumn(
                "Repositorio", display_text=r"github\.com/[^/]+/(.+)$", pinned=True
            ),
            "owner": st.column_config.TextColumn("Dueño"),
            "status": st.column_config.TextColumn("Estado"),
            "over_time": st.column_config.BarChartColumn(
                f"Integrados por {ctx.period.granularity.label}",
                help="PRs integrados en el periodo, por día (≤15 días) o por semana.",
            ),
            "merged": st.column_config.NumberColumn("Integrados"),
            "open": st.column_config.NumberColumn("Abiertos"),
            "median_cycle_days": st.column_config.NumberColumn("Ciclo (días)", format="%.1f"),
            "reviewed_share": st.column_config.NumberColumn("Revisados", format="%.0f%%"),
            "ci_success": st.column_config.NumberColumn("Éxito CI", format="%.0f%%"),
            "contributors": st.column_config.NumberColumn("Personas"),
            "bus_factor": st.column_config.NumberColumn(
                "Factor bus",
                help="Personas que suman el 80 % del trabajo en 90 días. 1 = una sola persona "
                "conoce el repo.",
            ),
            "tags": st.column_config.NumberColumn("Versiones"),
            "pushed_at": st.column_config.DatetimeColumn("Último push", format="D MMM"),
        },
        hide_index=True,
        width="stretch",
    )

    section("Integración continua", "Workflows ordenados de menor a mayor éxito en el periodo.")
    ci = ci_by_workflow(ctx.dataset, ctx.period)
    if ci.empty:
        empty_state("Ningún repo seleccionado ejecutó GitHub Actions en el periodo.")
    else:
        st.dataframe(
            ci.assign(
                repository=ci["repository"].str.split("/").str[-1],
                success_rate=ci["success_rate"] * 100,
            ),
            column_config={
                "repository": "Repositorio",
                "workflow": "Workflow",
                "runs": st.column_config.NumberColumn("Ejecuciones"),
                "success_rate": st.column_config.ProgressColumn(
                    "Éxito", format="%.0f%%", min_value=0, max_value=100
                ),
                "last_run": st.column_config.DatetimeColumn("Última", format="D MMM HH:mm"),
            },
            hide_index=True,
            width="stretch",
        )
