"""Figuras Plotly. Marcas finas, una sola escala por gráfico, colores fijos por entidad."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from goes_rd_dashboard.analytics.period import Granularity
from goes_rd_dashboard.domain import PIPELINE_ORDER, ChangeType, Environment
from goes_rd_dashboard.ui.theme import ACCENT, ENVIRONMENT_COLORS, INK_MUTED, SEQUENTIAL, SURFACE

_GAP = {"color": SURFACE, "width": 1.5}


def _finish(figure: go.Figure, *, height: int) -> go.Figure:
    figure.update_layout(height=height)
    return figure


def _bucket_hover(granularity: Granularity) -> str:
    return "%{x|%d %b}" if granularity is Granularity.DAY else "Semana del %{x|%d %b}"


def merges_chart(merges: pd.DataFrame, granularity: Granularity) -> go.Figure:
    """Barras apiladas por día o semana: de abajo (rama de trabajo) a arriba (producción)."""
    figure = go.Figure()
    for environment in PIPELINE_ORDER:
        rows = merges[merges["environment"].eq(environment)]
        if rows.empty:
            continue
        figure.add_bar(
            x=rows["bucket"],
            y=rows["merged"],
            name=environment.label,
            marker={"color": ENVIRONMENT_COLORS[environment], "line": _GAP, "cornerradius": 3},
            hovertemplate=f"{_bucket_hover(granularity)}<br>%{{y}} PRs<extra>"
            + environment.label
            + "</extra>",
        )
    figure.update_layout(barmode="stack", legend={"traceorder": "reversed"}, hovermode="x")
    figure.update_xaxes(tickformat="%d %b")
    figure.update_yaxes(title_text="PRs integrados")
    return _finish(figure, height=320)


def flow_chart(flow: pd.DataFrame) -> go.Figure:
    """Un renglón por ambiente (producción arriba): integrados en el periodo y abiertos hoy."""
    ordered = flow.set_index("environment").reindex(list(PIPELINE_ORDER)).dropna().reset_index()
    environments = [Environment(env) for env in ordered["environment"]]
    labels = [
        f"{env.label}<br><span style='color:{INK_MUTED};font-size:11px'>{open_:.0f} abiertos</span>"
        for env, open_ in zip(environments, ordered["open"], strict=True)
    ]
    figure = go.Figure(
        go.Bar(
            x=ordered["merged"],
            y=labels,
            orientation="h",
            marker={
                "color": [ENVIRONMENT_COLORS[env] for env in environments],
                "line": _GAP,
                "cornerradius": 3,
            },
            text=[f"{merged:.0f}" for merged in ordered["merged"]],
            textposition="outside",
            textfont={"color": INK_MUTED, "size": 12},
            cliponaxis=False,
            customdata=ordered["open"],
            hovertemplate="%{x} integrados · %{customdata} abiertos<extra></extra>",
        )
    )
    figure.update_xaxes(visible=False, range=[0, max(1.0, ordered["merged"].max()) * 1.25])
    figure.update_yaxes(showgrid=False, automargin=True, ticksuffix="  ")
    return _finish(figure, height=320)


def ranked_bars(
    labels: list[str], values: list[float], *, unit: str, height: int = 280
) -> go.Figure:
    """Barras horizontales ordenadas de mayor a menor, un solo color."""
    figure = go.Figure(
        go.Bar(
            x=values,
            y=labels,
            orientation="h",
            marker={"color": ACCENT, "line": _GAP, "cornerradius": 3},
            text=[f"{value:.0f}" for value in values],
            textposition="outside",
            textfont={"color": INK_MUTED, "size": 12},
            cliponaxis=False,
            hovertemplate="%{y}: %{x} " + unit + "<extra></extra>",
        )
    )
    figure.update_yaxes(autorange="reversed", showgrid=False)
    figure.update_xaxes(visible=False, range=[0, max([1.0, *values]) * 1.3])
    return _finish(figure, height=height)


def change_mix_chart(mix: pd.DataFrame) -> go.Figure:
    labels = [ChangeType(value).label for value in mix["change_type"]]
    return ranked_bars(labels, mix["merged"].tolist(), unit="PRs", height=40 + 30 * len(mix))


def activity_heatmap(matrix: pd.DataFrame, granularity: Granularity) -> go.Figure:
    """Persona por día o semana, una sola tonalidad: más oscuro = más PRs integrados."""
    figure = go.Figure(
        go.Heatmap(
            z=matrix.to_numpy(),
            x=matrix.columns,
            y=matrix.index,
            colorscale=[[i / (len(SEQUENTIAL) - 1), c] for i, c in enumerate(SEQUENTIAL)],
            xgap=2,
            ygap=2,
            showscale=True,
            colorbar={"thickness": 8, "outlinewidth": 0, "tickfont": {"color": INK_MUTED}},
            hovertemplate=f"%{{y}}<br>{_bucket_hover(granularity)}: %{{z}} PRs<extra></extra>",
        )
    )
    figure.update_xaxes(showgrid=False, showline=False, tickformat="%d %b")
    figure.update_yaxes(showgrid=False, autorange="reversed")
    return _finish(figure, height=max(220, 34 * len(matrix) + 60))


def person_activity_chart(activity: pd.Series, granularity: Granularity) -> go.Figure:
    figure = go.Figure(
        go.Bar(
            x=activity.index,
            y=activity.to_numpy(),
            marker={"color": ACCENT, "line": _GAP, "cornerradius": 3},
            hovertemplate=f"{_bucket_hover(granularity)}: %{{y}} PRs<extra></extra>",
        )
    )
    figure.update_xaxes(tickformat="%d %b")
    figure.update_yaxes(title_text="PRs integrados", rangemode="tozero")
    return _finish(figure, height=240)
