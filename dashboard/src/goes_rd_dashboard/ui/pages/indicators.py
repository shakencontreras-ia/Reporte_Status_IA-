"""Indicadores: los 14 KPIs por dimensión, con meta, semáforo, tendencia y metodología."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from goes_rd_dashboard.analytics import Dimension, IndicatorResult
from goes_rd_dashboard.analytics.indicators import TREND_WINDOW_DAYS, format_value
from goes_rd_dashboard.ui.components import indicator_grid, note, page_header, section, target_text
from goes_rd_dashboard.ui.context import DashboardContext

_DIMENSION_NOTES = {
    Dimension.SPEED: "¿Qué tan rápido fluye el trabajo desde que se abre hasta que se integra?",
    Dimension.QUALITY: "¿Lo que se integra pasa por controles: revisión, CI y tamaño razonable?",
    Dimension.RISK: "¿Dónde puede romperse la entrega: trabajo atascado, dependencia de personas?",
    Dimension.DELIVERY: "¿Cuánto llega a las ramas de producción o se libera como versión?",
}


def _methodology(results: tuple[IndicatorResult, ...]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Indicador": result.indicator.name,
                "Dimensión": result.indicator.dimension.value,
                "Valor": format_value(result.value, result.indicator.unit),
                "Anterior": format_value(result.previous, result.indicator.unit),
                "Meta": target_text(result),
                "Estado": result.status.label,
                "Cómo se calcula": result.indicator.definition,
                "Por qué importa": result.indicator.rationale,
            }
            for result in results
        ]
    )


def render(ctx: DashboardContext) -> None:
    page_header(
        "Indicadores",
        f"Últimos {ctx.period.days} días · tendencias en ventanas móviles "
        f"de {TREND_WINDOW_DAYS} días",
    )
    note(
        "Cada indicador muestra su estado frente a la meta, el cambio contra el periodo anterior "
        "y la tendencia de las últimas 8 semanas. Las metas se ajustan en `targets` de la "
        "configuración; los informativos no tienen meta a propósito."
    )
    for dimension in Dimension:
        results = [r for r in ctx.indicators if r.indicator.dimension is dimension]
        if not results:
            continue
        section(dimension.value, _DIMENSION_NOTES[dimension])
        indicator_grid(results)

    with st.expander("Metodología y tabla completa"):
        st.dataframe(_methodology(ctx.indicators), hide_index=True, width="stretch")
