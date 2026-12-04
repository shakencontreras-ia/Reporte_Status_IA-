"""Datos sintéticos y deterministas para usar el tablero sin token (personas ficticias)."""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from goes_rd_dashboard.domain import (
    PRState,
    PullRequest,
    ReleaseTag,
    Repository,
    Review,
    WorkflowRun,
)
from goes_rd_dashboard.sync import Snapshot

DEMO_REPOSITORIES = ("demo-org/plataforma-asistentes", "demo-org/grafo-conocimiento")
_DORMANT_REPOSITORY = "demo-org/prototipo-archivado"
_PEOPLE = {
    "ana-dev": "Ana Rivas",
    "beto-dev": "Beto Mejía",
    "carla-dev": "Carla Duarte",
    "diego-dev": "Diego Funes",
    "elena-dev": "Elena Portillo",
}
_PREFIXES = ("feat", "feat", "feat", "fix", "fix", "refactor", "docs", "chore", "test")
_TOPICS = ("búsqueda", "ingesta", "evaluación", "autenticación", "reportes", "caché", "API")


def generate_demo_snapshot(*, now: datetime, days: int = 180, seed: int = 7) -> Snapshot:
    """Snapshot completo: repos (uno sin actividad), PRs, ejecuciones de CI y tags."""
    rng = random.Random(seed)
    prs = generate_demo_pull_requests(now=now, days=days, seed=seed)
    runs = [
        WorkflowRun(
            repository=pr.repository,
            run_id=index,
            workflow="CI",
            branch=pr.head_ref,
            event="pull_request",
            conclusion="success" if rng.random() > 0.12 else "failure",
            created_at=pr.created_at + timedelta(minutes=5),
            url=f"{pr.url}/checks",
        )
        for index, pr in enumerate(prs)
        if pr.created_at > now - timedelta(days=90)
    ]
    tags = [
        ReleaseTag(repository, f"v1.{index}.0", now - timedelta(days=days_ago))
        for repository in DEMO_REPOSITORIES
        for index, days_ago in enumerate(range(days, 0, -21))
    ]
    repositories = [
        Repository(
            name_with_owner=name,
            owner="demo-org",
            name=name.split("/")[1],
            url=f"https://github.com/{name}",
            description="Repositorio de demostración",
            is_private=True,
            is_archived=False,
            is_fork=False,
            pushed_at=now - timedelta(days=200 if name == _DORMANT_REPOSITORY else 1),
            default_branch="main",
            language="Python",
        )
        for name in (*DEMO_REPOSITORIES, _DORMANT_REPOSITORY)
    ]
    return Snapshot(
        synced_at=now,
        repositories={repo.name_with_owner: repo for repo in repositories},
        pull_requests={pr.key: pr for pr in prs},
        workflow_runs={run.key: run for run in runs},
        tags={tag.key: tag for tag in tags},
    )


def generate_demo_pull_requests(
    *, now: datetime, days: int = 180, seed: int = 7
) -> list[PullRequest]:
    rng = random.Random(seed)
    prs: list[PullRequest] = []
    for repository in DEMO_REPOSITORIES:
        number = 1
        day = now - timedelta(days=days)
        while day < now:
            for login in _PEOPLE:
                if rng.random() > 0.35:
                    continue
                prs.append(_work_pr(rng, repository, number, login, created=day, now=now))
                number += 1
            if day.weekday() == 3:  # jueves: promociones dev -> qa -> main
                for head, base in (("dev", "qa"), ("qa", "main")):
                    prs.append(
                        _promotion_pr(rng, repository, number, head, base, created=day, now=now)
                    )
                    number += 1
            day += timedelta(days=1)
    return prs


def _work_pr(
    rng: random.Random,
    repository: str,
    number: int,
    login: str,
    *,
    created: datetime,
    now: datetime,
) -> PullRequest:
    prefix = rng.choice(_PREFIXES)
    topic = rng.choice(_TOPICS)
    cycle = timedelta(hours=rng.lognormvariate(3.2, 0.9))
    merged_at = created + cycle if created + cycle < now and rng.random() > 0.05 else None
    reviewer = rng.choice([person for person in _PEOPLE if person != login])
    first_review = created + cycle * rng.uniform(0.1, 0.6)
    reviews = (Review(reviewer, "APPROVED", first_review),) if first_review < now else ()
    size = int(rng.lognormvariate(5, 1))
    return PullRequest(
        repository=repository,
        number=number,
        title=f"{prefix}: {topic} #{number}",
        url=f"https://github.com/{repository}/pull/{number}",
        author=login,
        author_name=_PEOPLE[login],
        author_is_bot=False,
        state=PRState.MERGED if merged_at else PRState.OPEN,
        is_draft=False,
        base_ref="dev",
        head_ref=f"{prefix}/{topic.lower()}-{number}",
        created_at=created,
        merged_at=merged_at,
        closed_at=merged_at,
        additions=int(size * 0.7),
        deletions=int(size * 0.3),
        changed_files=max(1, size // 40),
        reviews=reviews,
    )


def _promotion_pr(
    rng: random.Random,
    repository: str,
    number: int,
    head: str,
    base: str,
    *,
    created: datetime,
    now: datetime,
) -> PullRequest:
    candidate = created + timedelta(hours=rng.uniform(2, 30))
    merged_at = candidate if candidate < now else None
    return PullRequest(
        repository=repository,
        number=number,
        title=f"Promoción {head} → {base}",
        url=f"https://github.com/{repository}/pull/{number}",
        author="ana-dev",
        author_name=_PEOPLE["ana-dev"],
        author_is_bot=False,
        state=PRState.MERGED if merged_at else PRState.OPEN,
        is_draft=False,
        base_ref=base,
        head_ref=head,
        created_at=created,
        merged_at=merged_at,
        closed_at=merged_at,
        additions=0,
        deletions=0,
        changed_files=0,
    )
