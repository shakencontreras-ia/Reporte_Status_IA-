"""Equipo: cómo fluye el trabajo de cada persona. Contexto para 1:1, no un ranking."""

from __future__ import annotations

import streamlit as st

from goes_rd_dashboard.analytics import open_pull_requests
from goes_rd_dashboard.analytics.team import activity_matrix, roster_coverage, team_scorecard
from goes_rd_dashboard.domain import PRState
from goes_rd_dashboard.ui import charts
from goes_rd_dashboard.ui.components import (
    chart,
    empty_state,
    format_duration,
    note,
    page_header,
    section,
)
from goes_rd_dashboard.ui.context import DashboardContext
from goes_rd_dashboard.ui.tables import pull_request_table

_READING_GUIDE = (
    "Estas cifras describen <b>flujo</b>, no rendimiento. Un PR de arquitectura y uno de una "
    "línea cuentan igual, y quien revisa, diseña o desbloquea a otros aparece poco aquí. "
    "Úsalas para abrir conversaciones (¿hay algo bloqueado? ¿la carga está concentrada?), "
    "no para comparar personas."
)


def _coverage(ctx: DashboardContext) -> None:
    coverage = roster_coverage(ctx.dataset, ctx.period, ctx.config.team)
    hidden = coverage[~coverage["is_visible"]]
    section(
        "Cobertura del equipo",
        f"{int(coverage['is_visible'].sum())} de {len(coverage)} personas del roster con "
        "actividad visible en GitHub en el periodo.",
    )
    if hidden.empty:
        return
    reasons = [
        f"<b>{row.person}</b> — "
        + (
            "sin login de GitHub en la configuración"
            if not row.has_login
            else "sin PRs ni revisiones en los repos visibles"
        )
        for row in hidden.itertuples()
    ]
    note(
        "No aparecen: " + "; ".join(reasons) + ". Puede ser trabajo fuera de PRs, en repos "
        "que el token no ve o en otra herramienta. Es un punto ciego a aclarar, no un juicio."
    )


def render(ctx: DashboardContext) -> None:
    page_header("Equipo", ctx.period_label)
    note(_READING_GUIDE)

    if ctx.config.team:
        _coverage(ctx)

    card = team_scorecard(ctx.dataset, ctx.period, now=ctx.now)
    if card.empty:
        empty_state("Nadie integró trabajo en el periodo seleccionado.")
        return

    section("Panorama")
    st.dataframe(
        card.assign(
            median_cycle_days=card["median_cycle_hours"] / 24,
            fix_share=card["fix_share"] * 100,
            ai_share=card["ai_share"] * 100,
            reviewed_share=card["reviewed_share"] * 100,
        ),
        column_order=[
            "person",
            "over_time",
            "merged",
            "repositories",
            "reviews_given",
            "reviewed_share",
            "open_wip",
            "median_cycle_days",
            "median_size",
            "fix_share",
            "ai_share",
        ],
        column_config={
            "person": st.column_config.TextColumn("Persona", pinned=True),
            "merged": st.column_config.NumberColumn("Integrados", help="PRs propios integrados."),
            "over_time": st.column_config.BarChartColumn(f"Por {ctx.period.granularity.label}"),
            "repositories": st.column_config.NumberColumn("Repos"),
            "reviewed_share": st.column_config.NumberColumn(
                "Sus PRs revisados", format="%.0f%%", help="% de sus PRs que otra persona revisó."
            ),
            "reviews_given": st.column_config.NumberColumn(
                "Revisiones dadas", help="PRs de otras personas que revisó."
            ),
            "open_wip": st.column_config.NumberColumn("En curso", help="PRs abiertos hoy."),
            "median_cycle_days": st.column_config.NumberColumn("Ciclo (días)", format="%.1f"),
            "median_size": st.column_config.NumberColumn(
                "Tamaño típico", format="%.0f lín.", help="Mediana de líneas cambiadas por PR."
            ),
            "fix_share": st.column_config.NumberColumn("% correcciones", format="%.0f%%"),
            "ai_share": st.column_config.NumberColumn(
                "% con agente IA", format="%.0f%%", help="Ramas creadas por agentes (cursor/…)."
            ),
        },
        hide_index=True,
        width="stretch",
    )

    unit = ctx.period.granularity.label
    section(
        "Actividad diaria" if unit == "día" else "Actividad semanal",
        f"PRs integrados por persona y {unit}.",
    )
    matrix = activity_matrix(ctx.dataset, ctx.period)
    chart(charts.activity_heatmap(matrix, ctx.period.granularity), key="team-heatmap")

    section("Detalle por persona")
    person = st.selectbox("Persona", options=card["person"].tolist(), label_visibility="collapsed")
    row = card.set_index("person").loc[person]
    tiles = st.columns(4)
    tiles[0].metric("Integrados", f"{row['merged']}", border=True)
    tiles[1].metric("Revisiones dadas", f"{row['reviews_given']}", border=True)
    tiles[2].metric("Tiempo de ciclo", format_duration(row["median_cycle_hours"]), border=True)
    tiles[3].metric("En curso", f"{row['open_wip']}", border=True)

    activity = matrix.loc[person] if person in matrix.index else matrix.sum() * 0
    chart(
        charts.person_activity_chart(activity, ctx.period.granularity),
        key="team-person-activity",
    )

    open_prs = open_pull_requests(ctx.dataset, now=ctx.now)
    mine = open_prs[open_prs["person"].eq(person) & open_prs["state"].eq(PRState.OPEN)]
    if not mine.empty:
        st.caption("Abiertos")
        pull_request_table(mine, mode="open", key="team-person-open")
