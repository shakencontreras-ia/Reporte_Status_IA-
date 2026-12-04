"""Tablas de PRs con enlaces y etiquetas legibles."""

from __future__ import annotations

from typing import Literal

import pandas as pd
import streamlit as st

from goes_rd_dashboard.domain import ChangeType, Environment, PRState


def _labelled(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.assign(
        environment=frame["environment"].map(lambda value: Environment(value).label),
        change_type=frame["change_type"].map(lambda value: ChangeType(value).label),
        state=frame["state"].map(lambda value: PRState(value).label),
        repository=frame["repository"].str.split("/").str[-1],
        cycle_days=frame["cycle_hours"] / 24,
    )


_COMMON = {
    "url": st.column_config.LinkColumn("PR", display_text=r"/pull/(\d+)$", width="small"),
    "title": st.column_config.TextColumn("Título", width="large"),
    "repository": st.column_config.TextColumn("Repositorio"),
    "person": st.column_config.TextColumn("Persona"),
    "environment": st.column_config.TextColumn("Destino"),
    "change_type": st.column_config.TextColumn("Tipo"),
    "state": st.column_config.TextColumn("Estado"),
}


def pull_request_table(frame: pd.DataFrame, *, mode: Literal["open", "all"], key: str) -> None:
    data = _labelled(frame)
    if mode == "open":
        columns = ["url", "title", "repository", "person", "environment", "age_days", "has_review"]
        extra = {
            "age_days": st.column_config.NumberColumn("Días abierto", format="%.0f"),
            "has_review": st.column_config.CheckboxColumn("Revisado"),
        }
    else:
        columns = [
            "url",
            "title",
            "repository",
            "person",
            "environment",
            "change_type",
            "state",
            "created_at",
            "merged_at",
            "cycle_days",
        ]
        extra = {
            "created_at": st.column_config.DatetimeColumn("Abierto", format="D MMM YYYY"),
            "merged_at": st.column_config.DatetimeColumn("Integrado", format="D MMM YYYY"),
            "cycle_days": st.column_config.NumberColumn("Ciclo (días)", format="%.1f"),
        }
    st.dataframe(
        data[columns],
        column_config={**_COMMON, **extra},
        column_order=columns,
        hide_index=True,
        width="stretch",
        key=key,
    )
