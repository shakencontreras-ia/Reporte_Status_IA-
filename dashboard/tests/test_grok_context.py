from __future__ import annotations

from datetime import timedelta

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.demo import generate_demo_pull_requests
from goes_rd_dashboard.grok import ChatTurn, build_context
from goes_rd_dashboard.metrics import Period, build_dataset, delivery_kpis

from .conftest import NOW


def test_context_is_aggregated_and_complete(classifier: PullRequestClassifier) -> None:
    dataset = build_dataset(generate_demo_pull_requests(now=NOW, days=90), classifier)
    period = Period(NOW - timedelta(days=30), NOW)
    kpis = delivery_kpis(dataset, period, now=NOW, stale_after_days=7)

    context = build_context(dataset, kpis, period, now=NOW)

    for heading in ("## KPIs", "## Flujo por ambiente", "## Equipo", "## PRs abiertos"):
        assert heading in context
    assert "| Producción" in context  # etiquetas legibles, no valores internos
    assert "| production" not in context
    assert len(context) < 40_000  # cabe holgado en la ventana del modelo


def test_chat_turn_as_message() -> None:
    assert ChatTurn("assistant", "hola").as_message() == {"role": "assistant", "content": "hola"}
