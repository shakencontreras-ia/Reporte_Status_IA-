"""Piezas de interfaz reutilizables y formato de cifras en español."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from goes_rd_dashboard.metrics import Comparison

_CHART_CONFIG = {"displayModeBar": False, "responsive": True}


def format_duration(hours: float | None) -> str:
    if hours is None or pd.isna(hours):
        return "—"
    if hours < 48:
        return f"{hours:.0f} h"
    return f"{hours / 24:.1f} d".replace(".", ",")


def format_count_delta(comparison: Comparison) -> str | None:
    if comparison.delta is None:
        return None
    return f"{comparison.delta:+.0f}"


def format_duration_delta(comparison: Comparison) -> str | None:
    if comparison.delta is None:
        return None
    sign = "+" if comparison.delta > 0 else "−"
    return f"{sign}{format_duration(abs(comparison.delta))}"


def format_share(share: float | None) -> str:
    return "—" if share is None else f"{share:.0%}"


def format_share_delta(comparison: Comparison) -> str | None:
    if comparison.delta is None:
        return None
    return f"{comparison.delta * 100:+.0f} pts"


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
