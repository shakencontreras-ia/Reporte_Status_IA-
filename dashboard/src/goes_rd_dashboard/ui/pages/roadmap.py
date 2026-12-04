"""Roadmap del Status IA: Gantt por desarrollador a partir del status.md."""

from __future__ import annotations

from typing import cast

import altair as alt
import pandas as pd
import streamlit as st

from goes_rd_dashboard import status_ia
from goes_rd_dashboard.status_ia import ESTADO_COLOR
from goes_rd_dashboard.ui.components import page_header
from goes_rd_dashboard.ui.context import DashboardContext
from goes_rd_dashboard.ui.pages.status_ia import filtrar, filtros, status_actual

_VISTAS = {"3 meses": 3, "6 meses": 6, "Año": 12}
_MESES_ES = "['ene','feb','mar','abr','may','jun','jul','ago','sep','oct','nov','dic']"


def _grafico(rm: pd.DataFrame, dominio: list[str], hoy: str) -> alt.FacetChart:
    orden = list(ESTADO_COLOR)
    rm = rm.assign(
        Fila=[
            p if f == "Desarrollo" else f"{p} · QA"
            for p, f in zip(rm["Producto"], rm["Fase"], strict=True)
        ],
        Ini=rm["Inicio"].dt.strftime("%Y-%m-%d"),
        Fn=rm["Fin"].dt.strftime("%Y-%m-%d"),
        Hoy=hoy,
    )
    escala = alt.Scale(domain=dominio, clamp=True)
    eje = alt.Axis(
        labelAngle=0,
        grid=True,
        orient="top",
        tickCount={"interval": "month", "step": 1},
        labelExpr=f"{_MESES_ES}[month(datum.value)] + ' ' + timeFormat(datum.value, '%y')",
    )
    barras = (
        alt.Chart()
        .mark_bar(cornerRadius=4)
        .encode(
            y=alt.Y("Fila:N", title=None, sort=None, axis=alt.Axis(labelLimit=260)),
            x=alt.X("Ini:T", title=None, scale=escala, axis=eje),
            x2="Fn:T",
            color=alt.Color(
                "Estado:N",
                scale=alt.Scale(domain=orden, range=[ESTADO_COLOR[k] for k in orden]),
                legend=alt.Legend(orient="top", title=None, columns=9),
            ),
            opacity=alt.condition("datum.Estimado", alt.value(0.45), alt.value(1)),
            strokeDash=alt.condition(
                "datum.Fase == 'QA / Pruebas'", alt.value([4, 2]), alt.value([0])
            ),
            stroke=alt.condition(
                "datum.Fase == 'QA / Pruebas'", alt.value("#111827"), alt.value(None)
            ),
            tooltip=[
                "Producto",
                "Desarrollador",
                "Fase",
                "Estado",
                alt.Tooltip("Avance:Q", format="d", title="Avance %"),
                "Fechas",
            ],
        )
    )
    regla = (
        alt.Chart().mark_rule(color="#dc2626", strokeWidth=2).encode(x=alt.X("Hoy:T", scale=escala))
    )
    return cast(
        "alt.FacetChart",
        alt.layer(barras, regla, data=rm)
        .properties(width="container", height=alt.Step(24))
        .facet(
            row=alt.Row(
                "Desarrollador:N",
                sort=list(dict.fromkeys(rm["Desarrollador"])),
                title=None,
                header=alt.Header(
                    labelAngle=0,
                    labelAlign="left",
                    labelAnchor="start",
                    labelOrient="top",
                    labelFontWeight="bold",
                    labelFontSize=13,
                ),
            )
        )
        .resolve_scale(y="independent")
        .configure_view(stroke="#e5e7eb"),
    )


def render(ctx: DashboardContext) -> None:
    del ctx
    status = status_actual()
    page_header(
        "Roadmap — Equipo Producto IA",
        f"Generado: {status.generado}" if status else "Fechas de desarrollo y QA por producto",
    )
    if status is None:
        return
    devs, est, txt = filtros(status)
    rm, sin_fechas = status_ia.roadmap(status)
    rm = filtrar(rm, devs, est, txt)

    izq, der = st.columns([3, 1])
    vista = izq.segmented_control(
        "Vista", ["Todo", *_VISTAS], default="Todo", label_visibility="collapsed"
    )
    if not der.toggle("Mostrar QA / Pruebas", value=True) and not rm.empty:
        rm = rm[rm["Fase"] == "Desarrollo"]

    if rm.empty:
        st.info("No hay productos con fechas para los filtros seleccionados.")
    else:
        hoy = pd.Timestamp.today().normalize()
        meses = _VISTAS.get(vista or "Todo")
        if meses:
            dom = [hoy - pd.DateOffset(months=1), hoy + pd.DateOffset(months=meses)]
        else:
            dom = [
                min(rm["Inicio"].min(), hoy) - pd.Timedelta(days=7),
                max(rm["Fin"].max(), hoy) + pd.Timedelta(days=7),
            ]
        st.altair_chart(
            _grafico(rm, [d.strftime("%Y-%m-%d") for d in dom], hoy.strftime("%Y-%m-%d")),
            width="stretch",
        )
        st.caption(
            "Barras sólidas: desarrollo · borde punteado: QA / pruebas · semitransparentes: "
            "fin o inicio estimado (±3 meses) · línea roja: hoy."
        )

    sf = filtrar(sin_fechas, devs, est, txt)
    if not sf.empty:
        with st.expander(f"Productos sin fechas ({len(sf)})"):
            st.dataframe(
                sf,
                hide_index=True,
                width="stretch",
                column_config={
                    "Avance": st.column_config.ProgressColumn(
                        min_value=0, max_value=100, format="%d%%"
                    )
                },
            )
