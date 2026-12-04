"""Identidad visual: paleta validada, plantilla Plotly y estilos mínimos.

Paleta categórica (primeros tres slots) validada para daltonismo en todos los pares.
Cada ambiente tiene un color fijo: el color sigue a la entidad, no a su posición.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

from goes_rd_dashboard.domain import Environment

INK = "#191919"
INK_MUTED = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
NEUTRAL = "#b4b4b4"

ACCENT = "#257de0"
SEQUENTIAL = ("#f3f7fd", "#cce3fd", "#84b9f3", "#338ced", "#2370cd", "#0f4a96")

STATUS_GOOD = "#0aac23"
STATUS_WARNING = "#fbb315"
STATUS_CRITICAL = "#dc3c3d"

ENVIRONMENT_COLORS = {
    Environment.PRODUCTION: "#257de0",
    Environment.QA: "#f47230",
    Environment.DEVELOPMENT: "#00b894",
    Environment.WORK_BRANCH: NEUTRAL,
}

FONT_FAMILY = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'

TEMPLATE_NAME = "goes_minimal"


def register_plotly_template() -> None:
    axis = {
        "showgrid": True,
        "gridcolor": GRID,
        "gridwidth": 1,
        "zeroline": False,
        "linecolor": AXIS,
        "ticks": "",
        "tickfont": {"color": INK_MUTED, "size": 12},
        "title": {"font": {"color": INK_MUTED, "size": 12}},
    }
    pio.templates[TEMPLATE_NAME] = go.layout.Template(
        layout={
            "font": {"family": FONT_FAMILY, "color": INK, "size": 13},
            "paper_bgcolor": SURFACE,
            "plot_bgcolor": SURFACE,
            "colorway": [ACCENT, "#f47230", "#00b894"],
            "margin": {"l": 8, "r": 8, "t": 8, "b": 8},
            "xaxis": {**axis, "showgrid": False, "showline": True},
            "yaxis": axis,
            "legend": {
                "orientation": "h",
                "yanchor": "bottom",
                "y": 1.02,
                "xanchor": "left",
                "x": 0,
                "font": {"color": INK_MUTED, "size": 12},
                "title": {"text": ""},
            },
            "hoverlabel": {
                "bgcolor": SURFACE,
                "bordercolor": GRID,
                "font": {"family": FONT_FAMILY, "color": INK, "size": 12},
            },
            "bargap": 0.35,
            "bargroupgap": 0.08,
        }
    )
    pio.templates.default = TEMPLATE_NAME


CSS = f"""
<style>
  .stMainBlockContainer {{ padding: 2rem 2.5rem 3rem; max-width: 1360px; }}
  .stApp h1, .stApp h2, .stApp h3 {{ font-family: {FONT_FAMILY}; letter-spacing: -0.01em;
                                     color: {INK}; }}
  .stApp h1 {{ font-weight: 600; font-size: 1.7rem; padding-bottom: 0.1rem; }}
  .stApp h3 {{ font-weight: 600; font-size: 1.05rem; padding: 0.9rem 0 0.1rem; }}
  [data-testid="stMetric"] {{ background: {SURFACE}; }}
  [data-testid="stMetricLabel"] p {{ color: {INK_MUTED}; font-size: 0.82rem; }}
  [data-testid="stMetricValue"] {{ font-weight: 600; }}
  [data-testid="stCaptionContainer"] {{ color: {INK_MUTED}; }}
  .rd-eyebrow {{ color: {INK_MUTED}; font-size: 0.8rem; text-transform: uppercase;
                 letter-spacing: 0.06em; margin-bottom: -0.6rem; }}
  .rd-note {{ color: {INK_MUTED}; font-size: 0.85rem; border-left: 2px solid {GRID};
              padding-left: 0.75rem; margin: 0.25rem 0 1rem; }}
</style>
"""
