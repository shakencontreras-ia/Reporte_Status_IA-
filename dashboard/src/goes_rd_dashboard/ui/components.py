"""Piezas de interfaz reutilizables y formato de cifras en español."""

from __future__ import annotations

from typing import Literal

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from goes_rd_dashboard.analytics.indicators import (
    Direction,
    IndicatorResult,
    Status,
    Unit,
    format_value,
)

_CHART_CONFIG = {"displayModeBar": False, "responsive": True}


def format_duration(hours: float | None) -> str:
    if hours is None or pd.isna(hours):
        return "—"
    if hours < 48:
        return f"{hours:.0f} h"
    return f"{hours / 24:.1f} d".replace(".", ",")


BadgeColor = Literal["green", "orange", "red", "gray"]
_STATUS_BADGE: dict[Status, tuple[BadgeColor, str]] = {
    Status.GOOD: ("green", ":material/check_circle:"),
    Status.WARNING: ("orange", ":material/warning:"),
    Status.CRITICAL: ("red", ":material/error:"),
    Status.INFO: ("gray", ":material/info:"),
    Status.NO_DATA: ("gray", ":material/remove:"),
}


def status_badge(status: Status) -> None:
    """El estado siempre va con ícono y texto: el color nunca es la única señal."""
    color, icon = _STATUS_BADGE[status]
    st.badge(status.label, icon=icon, color=color)


def target_text(result: IndicatorResult) -> str:
    indicator, target = result.indicator, result.target
    if indicator.direction is None or target is None:
        return "Sin meta · informativo"
    symbol = "≥" if indicator.direction is Direction.HIGHER else "≤"
    return f"Meta {symbol} {format_value(target.good, indicator.unit)}"


def _delta_text(result: IndicatorResult) -> str | None:
    delta = result.delta
    if delta is None or round(delta, 1) == 0:
        return None
    if result.indicator.unit is Unit.PERCENT:
        return f"{delta:+.0f} pts"
    # Signo ASCII: Streamlit decide flecha y color por el "-" inicial.
    sign = "+" if delta > 0 else "-"
    return f"{sign}{format_value(abs(delta), result.indicator.unit)}"


def _delta_color(result: IndicatorResult) -> Literal["normal", "inverse", "off"]:
    match result.indicator.direction:
        case Direction.HIGHER:
            return "normal"
        case Direction.LOWER:
            return "inverse"
        case _:
            return "off"


def indicator_card(result: IndicatorResult) -> None:
    """Tarjeta de KPI: estado, valor, cambio vs periodo anterior, tendencia y meta."""
    indicator = result.indicator
    with st.container(border=True):
        status_badge(result.status)
        st.metric(
            indicator.name,
            format_value(result.value, indicator.unit),
            _delta_text(result),
            delta_color=_delta_color(result),
            help=f"{indicator.definition}\n\n**Por qué importa.** {indicator.rationale}",
            chart_data=pd.Series(result.trend, dtype="float64"),
            chart_type="line",
        )
        st.caption(target_text(result))


def indicator_grid(results: list[IndicatorResult], *, columns: int = 3) -> None:
    for start in range(0, len(results), columns):
        row = st.columns(columns)
        for column, result in zip(row, results[start : start + columns], strict=False):
            with column:
                indicator_card(result)


def page_header(title: str, subtitle: str) -> None:
    st.title(title, anchor=False)
    st.caption(subtitle)


def section(title: str, note: str | None = None) -> None:
    st.subheader(title, anchor=False)
    if note:
        st.caption(note)


def note(text: str) -> None:
    st.markdown(f'<div class="rd-note">{text}</div>', unsafe_allow_html=True)


def chart(figure: go.Figure, *, data: pd.DataFrame | None = None, key: str) -> None:
    """Gráfico con su tabla al alcance: el tooltip nunca es la única forma de leer un valor."""
    st.plotly_chart(figure, config=_CHART_CONFIG, key=key, width="stretch")
    if data is not None and not data.empty:
        with st.expander("Ver datos", expanded=False):
            st.dataframe(data, hide_index=True, width="stretch")


def empty_state(message: str) -> None:
    st.info(message, icon=":material/info:")
