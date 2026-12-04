"""Punto de entrada de Streamlit: configuración de página, filtros y navegación."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

from goes_rd_dashboard.settings import Settings
from goes_rd_dashboard.ui import navigation
from goes_rd_dashboard.ui.context import DashboardContext, sidebar_filters
from goes_rd_dashboard.ui.pages import (
    assistant,
    delivery,
    indicators,
    overview,
    repositories,
    roadmap,
    status_ia,
    team,
)
from goes_rd_dashboard.ui.theme import CSS, register_plotly_template

_PAGES: tuple[tuple[str, str, str, Callable[[DashboardContext], None]], ...] = (
    ("Resumen", "resumen", ":material/dashboard:", overview.render),
    ("Indicadores", "indicadores", ":material/monitoring:", indicators.render),
    ("Entregas", "entregas", ":material/rocket_launch:", delivery.render),
    ("Repositorios", "repositorios", ":material/folder_code:", repositories.render),
    ("Equipo", "equipo", ":material/groups:", team.render),
    ("Status IA", "status-ia", ":material/fact_check:", status_ia.render),
    ("Roadmap", "roadmap", ":material/view_timeline:", roadmap.render),
    ("Asistente", "asistente", ":material/forum:", assistant.render),
)


def _page(render: Callable[[DashboardContext], None], ctx: DashboardContext) -> Callable[[], None]:
    def page() -> None:
        render(ctx)

    return page


def main() -> None:
    st.set_page_config(
        page_title="I+D · Avance de entrega",
        page_icon=":material/insights:",
        layout="wide",
    )
    register_plotly_template()
    st.markdown(CSS, unsafe_allow_html=True)

    settings = Settings()
    ctx = sidebar_filters(settings, settings.load_dashboard_config())
    pages = {
        path: st.Page(
            _page(render, ctx),
            title=title,
            icon=icon,
            # La página por defecto vive en "/"; las demás tienen ruta propia.
            url_path=None if index == 0 else path,
            default=index == 0,
        )
        for index, (title, path, icon, render) in enumerate(_PAGES)
    }
    for key, page in pages.items():
        navigation.register(key, page)
    st.navigation(list(pages.values())).run()
