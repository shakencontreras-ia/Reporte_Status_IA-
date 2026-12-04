from __future__ import annotations

from datetime import timedelta

import pytest

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import Environment, PRState
from goes_rd_dashboard.metrics import (
    Period,
    activity_matrix,
    build_dataset,
    delivery_kpis,
    flow_by_environment,
    team_scorecard,
)

from .conftest import NOW, make_pr, review

PERIOD = Period.last_days(30, now=NOW)


@pytest.fixture
def dataset(classifier: PullRequestClassifier):  # type: ignore[no-untyped-def]
    first = make_pr(
        number=1, reviews=(review("beto", 4), review("ana", 1), review("wiz-1a2b3c4d5e", 0.5))
    )
    return build_dataset(
        [
            first,
            make_pr(number=2, author="beto", author_name="Beto", head_ref="fix/x"),
            make_pr(number=3, head_ref="dev", base_ref="qa", title="Release"),
            make_pr(number=4, head_ref="qa", base_ref="main", title="Prod"),
            make_pr(number=5, author="app/dependabot", head_ref="dependabot/uv/x"),
            make_pr(
                number=6,
                state=PRState.OPEN,
                merged_at=None,
                closed_at=None,
                created_at=NOW - timedelta(days=10),
            ),
            # Integrado en el periodo anterior: solo cuenta para la comparación.
            make_pr(
                number=7,
                created_at=NOW - timedelta(days=45),
                merged_at=NOW - timedelta(days=40),
            ),
        ],
        classifier,
    )


def test_kpis_exclude_bots_and_promotions(dataset) -> None:  # type: ignore[no-untyped-def]
    kpis = delivery_kpis(dataset, PERIOD, now=NOW, stale_after_days=7)
    assert kpis.merged.current == 2  # PR 1 y 2
    assert kpis.merged.previous == 1  # PR 7
    assert kpis.production_merges.current == 1  # la promoción qa -> main sí es entrega
    assert kpis.median_cycle_hours.current == pytest.approx(24)
    assert kpis.open_now == 1
    assert kpis.stale_now == 1
    assert kpis.contributors == 2
    assert kpis.peer_review_share.current == pytest.approx(0.5)  # solo el PR 1 tuvo revisión


def test_self_review_does_not_count(dataset) -> None:  # type: ignore[no-untyped-def]
    first = dataset.pull_requests.set_index("number").loc[1]
    assert first["first_review_hours"] == pytest.approx(4)
    assert set(dataset.reviews["reviewer"]) == {"Beto"}  # login resuelto a nombre


def test_flow_counts_promotions_as_flow(dataset) -> None:  # type: ignore[no-untyped-def]
    flow = flow_by_environment(dataset, PERIOD).set_index("environment")
    assert flow.loc[Environment.QA, "merged"] == 1
    assert flow.loc[Environment.PRODUCTION, "merged"] == 1
    assert flow.loc[Environment.DEVELOPMENT, "open"] == 1


def test_team_scorecard(dataset) -> None:  # type: ignore[no-untyped-def]
    card = team_scorecard(dataset, PERIOD, now=NOW).set_index("person")
    assert card.loc["Ana", "merged"] == 1  # las promociones no son trabajo de Ana
    assert card.loc["Ana", "open_wip"] == 1
    assert card.loc["Beto", "reviews_given"] == 1
    assert card.loc["Beto", "fix_share"] == 1.0
    assert "dependabot" not in card.index


def test_activity_matrix_covers_every_week(dataset) -> None:  # type: ignore[no-untyped-def]
    matrix = activity_matrix(dataset, PERIOD)
    assert matrix.to_numpy().sum() == 2
    assert matrix.shape[1] >= 4


def test_previous_period_is_contiguous() -> None:
    previous = PERIOD.previous()
    assert previous.end == PERIOD.start
    assert previous.days == PERIOD.days
