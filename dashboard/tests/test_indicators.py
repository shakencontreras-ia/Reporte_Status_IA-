from __future__ import annotations

from datetime import timedelta

import pytest

from goes_rd_dashboard.analytics import INDICATORS, IndicatorResult, Period, Status, Unit, evaluate
from goes_rd_dashboard.analytics.indicators import Direction, format_value, status_for
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import PRState
from goes_rd_dashboard.settings import DashboardConfig, KpiTarget

from .conftest import NOW, make_dataset, make_pr, make_run, review

PERIOD = Period.last_days(30, now=NOW)


@pytest.mark.parametrize(
    ("value", "direction", "expected"),
    [
        (90, Direction.HIGHER, Status.GOOD),
        (60, Direction.HIGHER, Status.WARNING),
        (10, Direction.HIGHER, Status.CRITICAL),
        (1, Direction.LOWER, Status.GOOD),
        (4, Direction.LOWER, Status.WARNING),
        (9, Direction.LOWER, Status.CRITICAL),
        (None, Direction.LOWER, Status.NO_DATA),
        (5, None, Status.INFO),
    ],
)
def test_status_for(value: float | None, direction: Direction | None, expected: Status) -> None:
    targets = {Direction.HIGHER: KpiTarget(good=80, warning=50), None: None}
    target = targets.get(direction, KpiTarget(good=2, warning=5))
    assert status_for(value, direction, target) is expected


def test_catalog_keys_are_unique() -> None:
    keys = [indicator.key for indicator in INDICATORS]
    assert len(keys) == len(set(keys))


def _results(
    classifier: PullRequestClassifier, config: DashboardConfig
) -> dict[str, IndicatorResult]:
    reviewed = make_pr(number=1, reviews=(review("beto-dev", 2),))
    dataset = make_dataset(
        classifier,
        [
            reviewed,
            make_pr(number=2, additions=900, head_ref="fix/x"),
            make_pr(  # abierto y viejo: envejecido
                number=3,
                state=PRState.OPEN,
                merged_at=None,
                closed_at=None,
                created_at=NOW - timedelta(days=20),
            ),
            make_pr(  # cerrado hace poco: estaba envejecido hace 3 semanas, ya no
                number=4,
                state=PRState.CLOSED,
                merged_at=None,
                closed_at=NOW - timedelta(days=1),
                created_at=NOW - timedelta(days=40),
            ),
        ],
        runs=[make_run(1, "success"), make_run(2, "success"), make_run(3, "failure")],
    )
    return {r.indicator.key: r for r in evaluate(dataset, PERIOD, config)}


def test_evaluate_values(classifier: PullRequestClassifier, config: DashboardConfig) -> None:
    results = _results(classifier, config)
    assert results["peer_review"].value == pytest.approx(50)
    assert results["large_prs"].value == pytest.approx(50)
    assert results["ci_success"].value == pytest.approx(200 / 3)
    assert results["fix_share"].value == pytest.approx(50)
    # Hoy solo el PR 3; hace una semana el PR 4 también seguía abierto (historia reconstruida).
    assert results["aged_wip"].value == 1
    assert results["aged_wip"].trend[-2] == 2
    assert results["single_owner_repos"].value == 0  # menos de 3 PRs
    # 1 de 6 miembros del roster con actividad (Ana); Beto revisó: 2 de 6
    assert results["team_coverage"].value == pytest.approx(200 / 6)


def test_trend_has_eight_points(classifier: PullRequestClassifier, config: DashboardConfig) -> None:
    result = _results(classifier, config)["throughput"]
    assert len(result.trend) == 8


def test_targets_from_config_override_defaults(
    classifier: PullRequestClassifier, config: DashboardConfig
) -> None:
    strict = config.model_copy(update={"targets": {"peer_review": KpiTarget(good=99, warning=98)}})
    results = _results(classifier, strict)
    assert results["peer_review"].status is Status.CRITICAL


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        (None, Unit.DAYS, "—"),
        (0.5, Unit.DAYS, "12 h"),
        (3.25, Unit.DAYS, "3,2 d"),
        (30, Unit.HOURS, "30 h"),
        (72, Unit.HOURS, "3,0 d"),
        (36.4, Unit.PERCENT, "36 %"),
        (4.5, Unit.PER_WEEK, "4,5 / sem"),
        (42.0, Unit.PER_WEEK, "42 / sem"),
        (4, Unit.COUNT, "4"),
    ],
)
def test_format_value(value: float | None, unit: Unit, expected: str) -> None:
    assert format_value(value, unit) == expected
