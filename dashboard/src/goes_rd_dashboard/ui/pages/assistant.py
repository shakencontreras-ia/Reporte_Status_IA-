"""Asistente Grok: preguntas en lenguaje natural sobre lo que muestra el tablero."""

from __future__ import annotations

import openai
import streamlit as st

from goes_rd_dashboard import status_ia
from goes_rd_dashboard.grok import EXECUTIVE_SUMMARY_PROMPT, ChatTurn, GrokAssistant, build_context
from goes_rd_dashboard.ui.components import note, page_header
from goes_rd_dashboard.ui.context import DashboardContext

_HISTORY_KEY = "grok_history"
_SUGGESTIONS = (
    "¿Qué indicadores están en rojo y qué propones?",
    "¿Dónde se está atascando el flujo?",
    "¿Qué PRs debería destrabar esta semana?",
    "¿Cómo va el ritmo frente al periodo anterior?",
    "Según el Status IA, ¿qué está bloqueado y quién tiene capacidad?",
)


def _assistant(ctx: DashboardContext) -> GrokAssistant:
    assert ctx.settings.xai_api_key is not None
    return GrokAssistant(
        api_key=ctx.settings.xai_api_key.get_secret_value(),
        model=ctx.settings.grok_model,
        base_url=ctx.settings.grok_base_url,
    )


def _context(ctx: DashboardContext) -> str:
    context = build_context(ctx.dataset, ctx.indicators, ctx.period, now=ctx.now)
    status = status_ia.cargar()
    if status:  # status.md del portafolio (página Status IA)
        context += "\n\n# Status IA — equipo Producto IA (status.md del portafolio)\n\n" + status
    return context


def _stream_safely(assistant: GrokAssistant, question: str, **kwargs: object) -> str | None:
    """Escribe la respuesta en streaming; si la API falla lo informa sin romper la página."""
    try:
        return str(st.write_stream(assistant.stream(question, **kwargs)))  # type: ignore[arg-type]
    except openai.APIError as error:
        st.error(f"Grok no respondió: {error}", icon=":material/error:")
        return None


def executive_summary(ctx: DashboardContext) -> None:
    """Botón del Resumen: un párrafo ejecutivo generado bajo demanda (cuesta tokens)."""
    if st.button("Resumen ejecutivo con Grok", icon=":material/auto_awesome:", type="secondary"):
        with st.container(border=True):
            _stream_safely(_assistant(ctx), EXECUTIVE_SUMMARY_PROMPT, context=_context(ctx))


def render(ctx: DashboardContext) -> None:
    page_header(
        "Asistente",
        f"Grok · {ctx.settings.grok_model} · {ctx.period_label}",
    )
    if not ctx.settings.grok_enabled:
        st.info(
            "Para activarlo, define `XAI_API_KEY` en `.env` y reinicia el tablero.",
            icon=":material/key:",
        )
        return

    context = _context(ctx)
    note(
        "Grok recibe solo un resumen agregado del tablero (cifras, nombres de repositorios y "
        "personas, títulos de PR) y, si está cargado, el status.md de Status IA. No recibe código."
    )
    with st.expander("Ver exactamente lo que se envía"):
        st.markdown(context)

    history: list[ChatTurn] = st.session_state.setdefault(_HISTORY_KEY, [])
    for turn in history:
        with st.chat_message(turn.role):
            st.markdown(turn.content)

    suggestion = None
    if not history:
        suggestion = st.pills("Sugerencias", _SUGGESTIONS, label_visibility="collapsed")
    question = st.chat_input("Pregunta sobre el avance del equipo…") or suggestion
    if not question:
        return

    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant"):
        answer = _stream_safely(_assistant(ctx), question, context=context, history=history)
    if answer:
        history.extend([ChatTurn("user", question), ChatTurn("assistant", answer)])

    if history and st.button("Nueva conversación", type="tertiary", icon=":material/restart_alt:"):
        st.session_state[_HISTORY_KEY] = []
        st.rerun()
