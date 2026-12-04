from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path

from goes_rd_dashboard.domain import PRState, PullRequest, ReleaseTag, Repository, WorkflowRun
from goes_rd_dashboard.github_client import GitHubError
from goes_rd_dashboard.settings import DashboardConfig
from goes_rd_dashboard.sync import Snapshot, SnapshotStore, synchronize

from .conftest import NOW, make_pr, make_repository, make_run, review


@dataclass
class FakeClient:
    """Doble de `GitHubClient` que registra desde cuándo se pidió cada repo."""

    repositories: list[Repository]
    prs: dict[str, list[PullRequest]] = field(default_factory=dict)
    failing: set[str] = field(default_factory=set)
    requested_since: dict[str, datetime] = field(default_factory=dict)

    def iter_owner_repositories(
        self, owner: str, *, pushed_since: datetime
    ) -> Iterator[Repository]:
        yield from (r for r in self.repositories if r.owner == owner)

    def get_repository(self, name: str) -> Repository:
        raise GitHubError(f"{name}: no existe")

    def iter_pull_requests(self, repository: str, *, since: datetime) -> Iterator[PullRequest]:
        if repository in self.failing:
            raise GitHubError("caído")
        self.requested_since[repository] = since
        yield from self.prs.get(repository, [])

    def iter_workflow_runs(self, repository: str, *, since: datetime) -> Iterator[WorkflowRun]:
        yield make_run(1, "success", repo=repository)

    def list_tags(self, repository: str) -> list[ReleaseTag]:
        return [ReleaseTag(repository, "v1.0.0", NOW - timedelta(days=3))]


def _config(**changes: object) -> DashboardConfig:
    return DashboardConfig.model_validate({"owners": ["org"], **changes})


def test_first_sync_reads_full_window_then_incremental() -> None:
    client = FakeClient([make_repository("org/a")], prs={"org/a": [make_pr(repository="org/a")]})
    first = synchronize(client, _config(), Snapshot(), now=NOW)  # type: ignore[arg-type]
    assert client.requested_since["org/a"] == NOW - timedelta(days=180)
    assert len(first.pull_requests) == 1
    assert len(first.workflow_runs) == 1
    assert len(first.tags) == 1

    later = NOW + timedelta(hours=6)
    synchronize(client, _config(), first, now=later)  # type: ignore[arg-type]
    assert client.requested_since["org/a"] == NOW - timedelta(hours=2)  # solape de 2 h


def test_failed_repo_keeps_previous_data_and_is_retried() -> None:
    previous = Snapshot(
        pull_requests={(pr := make_pr(repository="org/a")).key: pr},
        repository_synced_at={"org/a": NOW - timedelta(days=1)},
    )
    client = FakeClient([make_repository("org/a")], failing={"org/a"})
    result = synchronize(client, _config(), previous, now=NOW)  # type: ignore[arg-type]
    assert pr.key in result.pull_requests
    assert "org/a" in result.failures
    assert result.repository_synced_at["org/a"] == NOW - timedelta(days=1)  # sin avanzar


def test_excluded_archived_and_old_items_are_dropped() -> None:
    archived = replace(make_repository("org/viejo"), is_archived=True)
    old_pr = make_pr(
        repository="org/a",
        number=9,
        created_at=NOW - timedelta(days=400),
        merged_at=NOW - timedelta(days=399),
        closed_at=NOW - timedelta(days=399),
    )
    still_open = make_pr(
        repository="org/a",
        number=10,
        state=PRState.OPEN,
        merged_at=None,
        closed_at=None,
        created_at=NOW - timedelta(days=400),
    )
    client = FakeClient(
        [make_repository("org/a"), make_repository("org/plantilla-x"), archived],
        prs={"org/a": [old_pr, still_open]},
    )
    result = synchronize(client, _config(exclude=["*/plantilla-*"]), Snapshot(), now=NOW)  # type: ignore[arg-type]
    assert set(result.repositories) == {"org/a"}
    assert set(result.pull_requests) == {still_open.key}  # los abiertos nunca caducan


def test_store_round_trip(tmp_path: Path) -> None:
    pr = make_pr(labels=("bug",), reviews=(review("beto-dev", 3),))
    snapshot = Snapshot(
        synced_at=NOW,
        repositories={"org/repo": make_repository()},
        pull_requests={pr.key: pr},
        workflow_runs={(run := make_run(7, "failure")).key: run},
        tags={(tag := ReleaseTag("org/repo", "v2", NOW)).key: tag},
        repository_synced_at={"org/repo": NOW},
    )
    store = SnapshotStore(tmp_path / "cache" / "snapshot.json.gz")
    store.save(snapshot)
    loaded = store.load()
    assert loaded.pull_requests == snapshot.pull_requests
    assert loaded.repositories == snapshot.repositories
    assert loaded.workflow_runs == snapshot.workflow_runs
    assert loaded.tags == snapshot.tags
    assert loaded.repository_synced_at == snapshot.repository_synced_at


def test_corrupt_store_falls_back_to_empty(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.json.gz"
    path.write_bytes(b"no es gzip")
    assert SnapshotStore(path).load() == Snapshot()
