from __future__ import annotations

from goes_rd_dashboard.analytics import Period, build_dataset, evaluate
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.demo import generate_demo_snapshot
from goes_rd_dashboard.grok import ChatTurn, build_context
from goes_rd_dashboard.settings import DashboardConfig

from .conftest import NOW


def test_context_is_aggregated_and_complete(
    classifier: PullRequestClassifier, config: DashboardConfig
) -> None:
    dataset = build_dataset(generate_demo_snapshot(now=NOW, days=90), classifier)
    period = Period.last_days(30, now=NOW)

    context = build_context(dataset, evaluate(dataset, period, config), period, now=NOW)

    for heading in ("## Indicadores", "## Flujo por ambiente", "## Repositorios", "## Equipo"):
        assert heading in context
    assert "Revisión por pares" in context
    assert "| Producción" in context  # etiquetas legibles, no valores internos
    assert "| production" not in context
    assert len(context) < 60_000  # cabe holgado en la ventana del modelo


def test_chat_turn_as_message() -> None:
    assert ChatTurn("assistant", "hola").as_message() == {"role": "assistant", "content": "hola"}
