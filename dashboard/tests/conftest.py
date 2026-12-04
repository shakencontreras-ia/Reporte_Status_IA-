from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from goes_rd_dashboard.analytics import Dataset, build_dataset
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import (
    PRState,
    PullRequest,
    ReleaseTag,
    Repository,
    Review,
    WorkflowRun,
)
from goes_rd_dashboard.settings import EXAMPLE_CONFIG, DashboardConfig
from goes_rd_dashboard.sync import Snapshot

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
    author="ana-dev",
    author_name="Ana Rivas",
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


def make_repository(name: str = "org/repo", *, pushed_days_ago: float = 1) -> Repository:
    owner, short = name.split("/")
    return Repository(
        name_with_owner=name,
        owner=owner,
        name=short,
        url=f"https://github.com/{name}",
        description=None,
        is_private=True,
        is_archived=False,
        is_fork=False,
        pushed_at=NOW - timedelta(days=pushed_days_ago),
        default_branch="main",
        language="Python",
    )


def make_run(
    run_id: int, conclusion: str, *, days_ago: float = 1, repo: str = "org/repo"
) -> WorkflowRun:
    return WorkflowRun(
        repository=repo,
        run_id=run_id,
        workflow="CI",
        branch="dev",
        event="push",
        conclusion=conclusion,
        created_at=NOW - timedelta(days=days_ago),
        url="https://example.invalid",
    )


def make_snapshot(
    prs: Iterable[PullRequest],
    *,
    repositories: Iterable[Repository] | None = None,
    runs: Iterable[WorkflowRun] = (),
    tags: Iterable[ReleaseTag] = (),
) -> Snapshot:
    prs = list(prs)
    repositories = (
        list(repositories)
        if repositories is not None
        else [make_repository(name) for name in sorted({pr.repository for pr in prs})]
    )
    return Snapshot(
        synced_at=NOW,
        repositories={repo.name_with_owner: repo for repo in repositories},
        pull_requests={pr.key: pr for pr in prs},
        workflow_runs={run.key: run for run in runs},
        tags={tag.key: tag for tag in tags},
    )


def make_dataset(
    classifier: PullRequestClassifier, prs: Iterable[PullRequest], **kwargs: object
) -> Dataset:
    return build_dataset(make_snapshot(prs, **kwargs), classifier)  # type: ignore[arg-type]
