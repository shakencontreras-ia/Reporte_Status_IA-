from __future__ import annotations

from datetime import date, timedelta, timezone

import pandas as pd
import pytest

from goes_rd_dashboard.analytics import Dataset, Period
from goes_rd_dashboard.analytics.delivery import (
    ci_by_workflow,
    flow_by_environment,
    merges_over_time,
)
from goes_rd_dashboard.analytics.period import Granularity
from goes_rd_dashboard.analytics.portfolio import (
    ACTIVE,
    DORMANT,
    PUSH_WITHOUT_PR,
    bus_factor,
    repository_portfolio,
)
from goes_rd_dashboard.analytics.team import activity_matrix, roster_coverage, team_scorecard
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import Environment, PRState
from goes_rd_dashboard.settings import DashboardConfig

from .conftest import NOW, make_dataset, make_pr, make_repository, make_run, review

PERIOD = Period.last_days(30, now=NOW)


@pytest.fixture
def dataset(classifier: PullRequestClassifier) -> Dataset:
    first = make_pr(
        number=1,
        reviews=(review("beto-dev", 4), review("ana-dev", 1), review("wiz-1a2b3c4d5e", 0.5)),
    )
    return make_dataset(
        classifier,
        [
            first,
            make_pr(number=2, author="beto-dev", author_name="Beto", head_ref="fix/x"),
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
            make_pr(  # integrado en el periodo anterior
                number=7, created_at=NOW - timedelta(days=45), merged_at=NOW - timedelta(days=40)
            ),
            make_pr(number=8, author="externo", author_name="Externo"),
        ],
        runs=[make_run(1, "success"), make_run(2, "failure")],
    )


def test_bots_and_self_reviews_are_not_peer_reviews(dataset: Dataset) -> None:
    first = dataset.pull_requests.set_index("number").loc[1]
    assert first["first_review_hours"] == pytest.approx(4)
    assert set(dataset.reviews["reviewer"]) == {"Beto Mejía"}  # login resuelto vía roster


def test_human_work_excludes_bots_and_promotions(dataset: Dataset) -> None:
    assert sorted(dataset.merged_work(PERIOD)["number"]) == [1, 2, 8]


def test_team_only_keeps_roster(dataset: Dataset) -> None:
    assert "Externo" not in set(dataset.team_only().pull_requests["person"])


def test_flow_counts_promotions_as_flow(dataset: Dataset) -> None:
    flow = flow_by_environment(dataset, PERIOD).set_index("environment")
    assert flow.loc[Environment.QA, "merged"] == 1
    assert flow.loc[Environment.PRODUCTION, "merged"] == 1
    assert flow.loc[Environment.DEVELOPMENT, "open"] == 1


def test_team_scorecard(dataset: Dataset) -> None:
    card = team_scorecard(dataset, PERIOD, now=NOW).set_index("person")
    assert card.loc["Ana Rivas", "merged"] == 1  # las promociones no son trabajo de nadie
    assert card.loc["Ana Rivas", "open_wip"] == 1
    assert card.loc["Beto Mejía", "reviews_given"] == 1
    assert card.loc["Beto Mejía", "fix_share"] == 1.0
    assert sum(card.loc["Ana Rivas", "over_time"]) == 1
    assert "dependabot" not in card.index


def test_activity_matrix_covers_every_week(dataset: Dataset) -> None:
    matrix = activity_matrix(dataset, PERIOD)
    assert matrix.to_numpy().sum() == 3
    assert matrix.shape[1] >= 4


def test_roster_coverage_flags_people_without_activity(
    dataset: Dataset, config: DashboardConfig
) -> None:
    coverage = roster_coverage(dataset, PERIOD, config.team).set_index("person")
    assert coverage.loc["Ana Rivas", "is_visible"]
    assert not coverage.loc["Carla Duarte", "is_visible"]
    assert not coverage.loc["Fabio Rosales", "has_login"]


def test_ci_by_workflow(dataset: Dataset) -> None:
    ci = ci_by_workflow(dataset, PERIOD)
    assert ci.iloc[0]["runs"] == 2
    assert ci.iloc[0]["success_rate"] == pytest.approx(0.5)


@pytest.mark.parametrize(
    ("people", "expected"),
    [([], 0), (["a"] * 9 + ["b"], 1), (["a"] * 5 + ["b"] * 5, 2), (["a", "b", "c", "d"], 4)],
)
def test_bus_factor(people: list[str], expected: int) -> None:
    assert bus_factor(pd.Series(people, dtype="object")) == expected


def test_portfolio_statuses(classifier: PullRequestClassifier) -> None:
    dataset = make_dataset(
        classifier,
        [make_pr(repository="org/activo")],
        repositories=[
            make_repository("org/activo"),
            make_repository("org/push-directo", pushed_days_ago=2),
            make_repository("org/dormido", pushed_days_ago=120),
        ],
    )
    portfolio = repository_portfolio(dataset, PERIOD, now=NOW).set_index("repository")
    assert portfolio.loc["org/activo", "status"] == ACTIVE
    assert portfolio.loc["org/push-directo", "status"] == PUSH_WITHOUT_PR
    assert portfolio.loc["org/dormido", "status"] == DORMANT
    assert portfolio.index[0] == "org/activo"


def test_previous_period_is_contiguous() -> None:
    previous = PERIOD.previous()
    assert previous.end == PERIOD.start
    assert previous.days == PERIOD.days


def test_trailing_windows_end_weekly() -> None:
    windows = PERIOD.trailing_windows(points=3, length_days=28)
    assert windows[-1].end == PERIOD.end
    assert windows[0].end == PERIOD.end - timedelta(weeks=2)
    assert all(window.days == 28 for window in windows)


def test_from_dates_uses_whole_local_days_and_stops_at_now() -> None:
    el_salvador = timezone(timedelta(hours=-6))
    period = Period.from_dates(date(2026, 11, 1), date(2026, 11, 15), now=NOW, tz=el_salvador)
    assert period.start.isoformat() == "2026-11-01T06:00:00+00:00"
    assert period.end.isoformat() == "2026-11-16T06:00:00+00:00"
    assert period.days == 15

    today = Period.from_dates(date(2026, 12, 4), date(2026, 12, 4), now=NOW, tz=el_salvador)
    assert today.end == NOW  # no se extiende al futuro
    assert today.days == 1


@pytest.mark.parametrize(
    ("days", "granularity", "buckets"),
    [(1, Granularity.DAY, 2), (15, Granularity.DAY, 16), (30, Granularity.WEEK, 5)],
)
def test_granularity_and_buckets(days: int, granularity: Granularity, buckets: int) -> None:
    period = Period.last_days(days, now=NOW)
    assert period.granularity is granularity
    assert len(period.buckets()) == buckets


def test_merges_over_time_by_day(dataset: Dataset) -> None:
    week = Period.last_days(7, now=NOW)
    merges = merges_over_time(dataset, week)
    assert merges["bucket"].dt.normalize().eq(merges["bucket"]).all()  # cubetas diarias
    assert merges["merged"].sum() == 5  # 3 de trabajo + 2 promociones (bots fuera)
