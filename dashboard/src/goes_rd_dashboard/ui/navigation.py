"""Registro de páginas para enlazar entre ellas sin importaciones circulares."""

from __future__ import annotations

from streamlit.navigation.page import StreamlitPage

_PAGES: dict[str, StreamlitPage] = {}


def register(key: str, page: StreamlitPage) -> None:
    _PAGES[key] = page


def page(key: str) -> StreamlitPage:
    return _PAGES[key]
