"""Asistente Grok (xAI) para preguntas del Product Manager sobre el tablero.

xAI expone una API compatible con el SDK de OpenAI en `https://api.x.ai/v1`.
A Grok solo se envía un resumen agregado (KPIs, tablas y títulos de PR), nunca código.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import pandas as pd
from openai import OpenAI
from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionMessageParam,
    ChatCompletionUserMessageParam,
)

from goes_rd_dashboard.analytics.dataset import Dataset, open_pull_requests
from goes_rd_dashboard.analytics.delivery import change_mix, flow_by_environment
from goes_rd_dashboard.analytics.indicators import IndicatorResult, format_value
from goes_rd_dashboard.analytics.period import Period
from goes_rd_dashboard.analytics.portfolio import repository_portfolio
from goes_rd_dashboard.analytics.team import team_scorecard
from goes_rd_dashboard.domain import ChangeType, Environment, PRState

SYSTEM_PROMPT = """\
Eres el analista de entrega del equipo de Investigación y Desarrollo del Gobierno de
El Salvador. Respondes a un Product Manager, en español, de forma breve y ejecutiva.

Reglas:
- Usa solo los datos del CONTEXTO. Si algo no está ahí, dilo; no inventes cifras.
- Cita números concretos y el periodo al que corresponden.
- Las métricas individuales describen flujo de trabajo, no desempeño: no hagas rankings
  de personas ni juicios sobre su rendimiento. Señala riesgos (PRs estancados, falta de
  revisión, carga concentrada) y sugiere la siguiente conversación a tener.
- Formato: viñetas cortas; como máximo una tabla si aporta.
"""

EXECUTIVE_SUMMARY_PROMPT = (
    "Escribe el resumen ejecutivo del periodo en 5 viñetas: qué se entregó a producción, "
    "cómo va el ritmo frente al periodo anterior, dónde hay riesgo y qué decisión "
    "o conversación recomiendas esta semana."
)

Role = Literal["user", "assistant"]


@dataclass(frozen=True, slots=True)
class ChatTurn:
    role: Role
    content: str

    def as_message(self) -> ChatCompletionMessageParam:
        if self.role == "user":
            return ChatCompletionUserMessageParam(role="user", content=self.content)
        return ChatCompletionAssistantMessageParam(role="assistant", content=self.content)


class GrokAssistant:
    def __init__(self, *, api_key: str, model: str, base_url: str) -> None:
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=90.0, max_retries=2)
        self.model = model

    def stream(
        self, question: str, *, context: str, history: Sequence[ChatTurn] = ()
    ) -> Iterator[str]:
        """Respuesta en fragmentos de texto, lista para `st.write_stream`."""
        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": f"CONTEXTO\n\n{context}"},
            *(turn.as_message() for turn in history),
            {"role": "user", "content": question},
        ]
        response = self._client.chat.completions.create(
            model=self.model,
            messages=messages,
            temperature=0.2,
            stream=True,
        )
        for chunk in response:
            if chunk.choices and (text := chunk.choices[0].delta.content):
                yield text


# --------------------------------------------------------------------------- contexto


_ENUM_COLUMNS: dict[str, type[Environment | ChangeType | PRState]] = {
    "environment": Environment,
    "change_type": ChangeType,
    "state": PRState,
}
_HEADERS = {
    "environment": "ambiente",
    "change_type": "tipo",
    "state": "estado",
    "repository": "repositorio",
    "number": "PR",
    "title": "título",
    "person": "persona",
    "merged": "integrados",
    "open": "abiertos",
    "status": "estado_repo",
    "median_cycle_hours": "ciclo_mediano_h",
    "contributors": "personas",
    "reviewed_share": "fracción_revisada",
    "bus_factor": "factor_bus",
    "ci_success": "éxito_ci",
    "tags": "versiones",
    "repositories": "repos",
    "reviews_given": "revisiones_dadas",
    "open_wip": "en_curso",
    "median_size": "líneas_mediana",
    "fix_share": "fracción_correcciones",
    "ai_share": "fracción_con_agente_IA",
    "age_days": "días_abierto",
    "has_review": "revisado",
}


def _table(frame: pd.DataFrame, *, limit: int = 25) -> str:
    """Tabla Markdown con etiquetas legibles (pandas guarda los enums como texto plano)."""
    if frame.empty:
        return "_(sin datos)_"
    readable = frame.head(limit).copy()
    for column, enum in _ENUM_COLUMNS.items():
        if column in readable.columns:
            readable[column] = [enum(value).label for value in readable[column]]
    return readable.rename(columns=_HEADERS).to_markdown(index=False, floatfmt=".2f")


def _indicator_table(results: Sequence[IndicatorResult]) -> str:
    rows = [
        {
            "indicador": result.indicator.name,
            "dimensión": result.indicator.dimension.value,
            "valor": format_value(result.value, result.indicator.unit),
            "periodo_anterior": format_value(result.previous, result.indicator.unit),
            "semáforo": result.status.label,
            "definición": result.indicator.definition,
        }
        for result in results
    ]
    return pd.DataFrame(rows).to_markdown(index=False)


def build_context(
    dataset: Dataset,
    indicators: Sequence[IndicatorResult],
    period: Period,
    *,
    now: datetime,
    max_titles: int = 30,
) -> str:
    """Resumen en Markdown con todo lo que el asistente puede usar para responder."""
    open_prs = open_pull_requests(dataset, now=now)
    portfolio = repository_portfolio(dataset, period, now=now)
    team = team_scorecard(dataset, period, now=now)
    merged = dataset.merged_work(period).sort_values("merged_at", ascending=False)
    sections = [
        f"Periodo: {period.start:%Y-%m-%d %H:%M} a {period.end:%Y-%m-%d %H:%M} UTC "
        f"({period.days} días), comparado con el periodo inmediatamente anterior de igual "
        f"duración. Fecha de corte: {now:%Y-%m-%d}.",
        "## Indicadores (con meta y semáforo)",
        _indicator_table(indicators),
        "## Flujo por ambiente destino",
        _table(flow_by_environment(dataset, period)),
        "## Tipo de cambio integrado",
        _table(change_mix(dataset, period)),
        "## Repositorios",
        _table(
            portfolio[
                [
                    "repository",
                    "status",
                    "merged",
                    "open",
                    "median_cycle_hours",
                    "reviewed_share",
                    "contributors",
                    "bus_factor",
                    "ci_success",
                    "tags",
                ]
            ],
            limit=40,
        ),
        "## Equipo (contexto de flujo, no evaluación)",
        _table(team.drop(columns="over_time")),
        "## Integrado recientemente",
        _table(
            merged[["repository", "number", "title", "person", "environment"]], limit=max_titles
        ),
        "## PRs abiertos más antiguos",
        _table(
            open_prs[["repository", "number", "title", "person", "age_days", "has_review"]],
            limit=max_titles,
        ),
    ]
    return "\n\n".join(sections)
