"""Sincronización incremental con GitHub y copia local en disco.

La primera vez se descarga toda la ventana (`lookback_days`); después, por cada repo, solo
lo actualizado desde su última sincronización correcta (con un margen de solape). Si un
repo falla, se conservan sus datos previos y se reintenta la próxima vez.
"""

from __future__ import annotations

import gzip
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, fields, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from goes_rd_dashboard.domain import (
    PRState,
    PullRequest,
    ReleaseTag,
    Repository,
    Review,
    WorkflowRun,
)
from goes_rd_dashboard.github_client import GitHubClient, GitHubError
from goes_rd_dashboard.settings import DashboardConfig

logger = logging.getLogger(__name__)

_SCHEMA_VERSION = 1
_OVERLAP = timedelta(hours=2)  # cubre relojes desfasados y PRs editados durante la lectura


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Todo lo leído de GitHub, indexado por llave estable."""

    synced_at: datetime | None = None
    repositories: dict[str, Repository] = field(default_factory=dict)
    pull_requests: dict[str, PullRequest] = field(default_factory=dict)
    workflow_runs: dict[str, WorkflowRun] = field(default_factory=dict)
    tags: dict[str, ReleaseTag] = field(default_factory=dict)
    repository_synced_at: dict[str, datetime] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _RepositoryActivity:
    repository: str
    pull_requests: list[PullRequest]
    workflow_runs: list[WorkflowRun]
    tags: list[ReleaseTag]


# --------------------------------------------------------------------------- sincronización


def discover_repositories(
    client: GitHubClient, config: DashboardConfig, *, now: datetime
) -> tuple[dict[str, Repository], dict[str, str]]:
    """Repos de los dueños configurados con actividad reciente, más los explícitos."""
    pushed_since = now - timedelta(days=config.lookback_days)
    found: dict[str, Repository] = {}
    failures: dict[str, str] = {}
    for owner in config.owners:
        try:
            for repository in client.iter_owner_repositories(owner, pushed_since=pushed_since):
                found[repository.name_with_owner] = repository
        except (GitHubError, httpx.HTTPError) as error:
            failures[owner] = str(error)
    for name in config.repositories:
        if name not in found:
            try:
                found[name] = client.get_repository(name)
            except (GitHubError, httpx.HTTPError) as error:
                failures[name] = str(error)

    selected = {
        name: repository
        for name, repository in found.items()
        if not repository.is_archived
        and (config.include_forks or not repository.is_fork)
        and not config.is_excluded(name)
    }
    return selected, failures


def synchronize(
    client: GitHubClient,
    config: DashboardConfig,
    previous: Snapshot,
    *,
    now: datetime,
    max_workers: int = 6,
) -> Snapshot:
    repositories, failures = discover_repositories(client, config, now=now)
    window_start = now - timedelta(days=config.lookback_days)
    ci_start = now - timedelta(days=config.ci_lookback_days)

    def fetch(name: str) -> _RepositoryActivity | tuple[str, str]:
        last = previous.repository_synced_at.get(name)
        since = max(window_start, last - _OVERLAP) if last else window_start
        try:
            return _RepositoryActivity(
                repository=name,
                pull_requests=list(client.iter_pull_requests(name, since=since)),
                workflow_runs=list(client.iter_workflow_runs(name, since=max(since, ci_start))),
                tags=client.list_tags(name),
            )
        except (GitHubError, httpx.HTTPError) as error:
            logger.warning("No se pudo leer %s: %s", name, error)
            return name, str(error)

    pull_requests = dict(previous.pull_requests)
    workflow_runs = dict(previous.workflow_runs)
    tags = dict(previous.tags)
    synced_at = dict(previous.repository_synced_at)
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        for outcome in pool.map(fetch, sorted(repositories)):
            if isinstance(outcome, tuple):
                failures[outcome[0]] = outcome[1]
                continue
            pull_requests.update((pr.key, pr) for pr in outcome.pull_requests)
            workflow_runs.update((run.key, run) for run in outcome.workflow_runs)
            tags.update((tag.key, tag) for tag in outcome.tags)
            synced_at[outcome.repository] = now

    def in_scope(repository: str) -> bool:
        return repository in repositories

    def last_activity(pr: PullRequest) -> datetime:
        return max(filter(None, (pr.created_at, pr.merged_at, pr.closed_at)))

    return Snapshot(
        synced_at=now,
        repositories=repositories,
        pull_requests={
            key: pr
            for key, pr in pull_requests.items()
            if in_scope(pr.repository)
            and (pr.state is PRState.OPEN or last_activity(pr) >= window_start)
        },
        workflow_runs={
            key: run
            for key, run in workflow_runs.items()
            if in_scope(run.repository) and run.created_at >= ci_start
        },
        tags={key: tag for key, tag in tags.items() if in_scope(tag.repository)},
        repository_synced_at={k: v for k, v in synced_at.items() if in_scope(k)},
        failures=failures,
    )


# --------------------------------------------------------------------------- persistencia


class SnapshotStore:
    """Snapshot en JSON comprimido. JSON (no pickle): legible y seguro de cargar."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Snapshot:
        if not self.path.exists():
            return Snapshot()
        try:
            with gzip.open(self.path, "rt", encoding="utf-8") as handle:
                raw = json.load(handle)
            if raw.get("schema") != _SCHEMA_VERSION:
                return Snapshot()
            return _snapshot_from_json(raw)
        except (OSError, ValueError, KeyError, TypeError) as error:
            logger.warning("Snapshot ilegible (%s); se hará una lectura completa", error)
            return Snapshot()

    def save(self, snapshot: Snapshot) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        with gzip.open(temporary, "wt", encoding="utf-8") as handle:
            json.dump({"schema": _SCHEMA_VERSION, **_snapshot_to_json(snapshot)}, handle)
        temporary.replace(self.path)  # escritura atómica


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, tuple | list):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    return value


def _snapshot_to_json(snapshot: Snapshot) -> dict[str, Any]:
    return {
        "synced_at": _encode(snapshot.synced_at),
        "repositories": [_encode(asdict(r)) for r in snapshot.repositories.values()],
        "pull_requests": [_encode(asdict(pr)) for pr in snapshot.pull_requests.values()],
        "workflow_runs": [_encode(asdict(run)) for run in snapshot.workflow_runs.values()],
        "tags": [_encode(asdict(tag)) for tag in snapshot.tags.values()],
        "repository_synced_at": _encode(snapshot.repository_synced_at),
    }


def _decode_dates[T](cls: type[T], raw: dict[str, Any]) -> T:
    """Reconstruye un dataclass convirtiendo a `datetime` los campos que terminan en _at/date."""
    values = {
        f.name: datetime.fromisoformat(raw[f.name])
        if (f.name.endswith("_at") or f.name == "date") and raw.get(f.name)
        else raw.get(f.name)
        for f in fields(cls)  # type: ignore[arg-type]
    }
    return cls(**values)


def _snapshot_from_json(raw: dict[str, Any]) -> Snapshot:
    def pull_request(item: dict[str, Any]) -> PullRequest:
        pr = _decode_dates(PullRequest, item)
        return replace(
            pr,
            state=PRState(pr.state),
            labels=tuple(pr.labels),
            reviews=tuple(_decode_dates(Review, review) for review in item["reviews"]),
        )

    repositories = [_decode_dates(Repository, item) for item in raw["repositories"]]
    pull_requests = [pull_request(item) for item in raw["pull_requests"]]
    runs = [_decode_dates(WorkflowRun, item) for item in raw["workflow_runs"]]
    tags = [_decode_dates(ReleaseTag, item) for item in raw["tags"]]
    return Snapshot(
        synced_at=datetime.fromisoformat(raw["synced_at"]) if raw.get("synced_at") else None,
        repositories={r.name_with_owner: r for r in repositories},
        pull_requests={pr.key: pr for pr in pull_requests},
        workflow_runs={run.key: run for run in runs},
        tags={tag.key: tag for tag in tags},
        repository_synced_at={
            name: datetime.fromisoformat(value)
            for name, value in raw["repository_synced_at"].items()
        },
    )
