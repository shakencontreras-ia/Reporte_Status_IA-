from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import PRState, PullRequest, Review
from goes_rd_dashboard.settings import EXAMPLE_CONFIG, DashboardConfig

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)


@pytest.fixture(scope="session")
def config() -> DashboardConfig:
    return DashboardConfig.from_yaml(EXAMPLE_CONFIG)


@pytest.fixture(scope="session")
def classifier(config: DashboardConfig) -> PullRequestClassifier:
    return PullRequestClassifier(config)


_BASE = PullRequest(
    repository="org/repo",
    number=1,
    title="feat: algo",
    url="https://github.com/org/repo/pull/1",
    author="ana",
    author_name="Ana",
    author_is_bot=False,
    state=PRState.MERGED,
    is_draft=False,
    base_ref="dev",
    head_ref="feat/algo",
    created_at=NOW - timedelta(days=3),
    merged_at=NOW - timedelta(days=2),
    closed_at=NOW - timedelta(days=2),
    additions=10,
    deletions=5,
    changed_files=2,
)


def make_pr(**changes: object) -> PullRequest:
    """PR de prueba: valores razonables, se sobreescribe solo lo relevante."""
    return replace(_BASE, **changes)  # type: ignore[arg-type]


def review(reviewer: str, hours_after_creation: float, pr: PullRequest = _BASE) -> Review:
    return Review(reviewer, "APPROVED", pr.created_at + timedelta(hours=hours_after_creation))
