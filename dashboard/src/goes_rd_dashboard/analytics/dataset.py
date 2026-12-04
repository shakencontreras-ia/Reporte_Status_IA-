"""Del snapshot de GitHub a tablas listas para analizar (una fila por PR, revisión, etc.)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from datetime import datetime

import pandas as pd

from goes_rd_dashboard.analytics.period import Period, hours_between
from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import ChangeType, PRState
from goes_rd_dashboard.sync import Snapshot

_PR_COLUMNS = [
    "key",
    "repository",
    "owner",
    "number",
    "title",
    "url",
    "author",
    "person",
    "is_bot",
    "is_team_member",
    "is_ai_assisted",
    "state",
    "is_draft",
    "base_ref",
    "head_ref",
    "environment",
    "change_type",
    "created_at",
    "merged_at",
    "closed_at",
    "first_review_at",
    "size",
    "changed_files",
]
_REVIEW_COLUMNS = ["key", "repository", "reviewer", "is_team_member", "state", "submitted_at"]
_REPOSITORY_COLUMNS = [
    "repository",
    "owner",
    "name",
    "url",
    "description",
    "is_private",
    "pushed_at",
    "language",
]
_RUN_COLUMNS = ["repository", "workflow", "branch", "event", "conclusion", "created_at", "url"]
_TAG_COLUMNS = ["repository", "name", "date"]
_DATE_COLUMNS = (
    "created_at",
    "merged_at",
    "closed_at",
    "first_review_at",
    "submitted_at",
    "pushed_at",
    "date",
)


@dataclass(frozen=True, slots=True)
class Dataset:
    pull_requests: pd.DataFrame
    reviews: pd.DataFrame
    repositories: pd.DataFrame
    workflow_runs: pd.DataFrame
    tags: pd.DataFrame
    team_size: int = 0  # miembros del roster; 0 si no hay roster

    @property
    def is_empty(self) -> bool:
        return self.pull_requests.empty

    @property
    def human_work(self) -> pd.DataFrame:
        """PRs que representan trabajo de una persona: sin bots ni promociones."""
        prs = self.pull_requests
        return prs[~prs["is_bot"] & prs["change_type"].ne(ChangeType.PROMOTION)]

    def merged_work(self, period: Period) -> pd.DataFrame:
        work = self.human_work
        return work[period.mask(work["merged_at"])]

    def for_repositories(self, repositories: Iterable[str]) -> Dataset:
        selected = set(repositories)

        def keep(frame: pd.DataFrame) -> pd.DataFrame:
            return frame[frame["repository"].isin(selected)]

        return replace(
            self,
            pull_requests=keep(self.pull_requests),
            reviews=keep(self.reviews),
            repositories=keep(self.repositories),
            workflow_runs=keep(self.workflow_runs),
            tags=keep(self.tags),
        )

    def team_only(self) -> Dataset:
        """Solo autores y revisores del roster (los repos, CI y tags no cambian)."""
        return replace(
            self,
            pull_requests=self.pull_requests[self.pull_requests["is_team_member"]],
            reviews=self.reviews[self.reviews["is_team_member"]],
        )


def _frame(rows: list[dict[str, object]], columns: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows, columns=columns)
    for column in set(_DATE_COLUMNS) & set(columns):
        frame[column] = pd.to_datetime(frame[column], utc=True)
    return frame


def build_dataset(snapshot: Snapshot, classifier: PullRequestClassifier) -> Dataset:
    prs = list(snapshot.pull_requests.values())
    # El revisor solo trae login; se usa el nombre que ya conocemos por sus PRs.
    names = {pr.author: classifier.person(pr) for pr in prs}
    pr_rows: list[dict[str, object]] = []
    review_rows: list[dict[str, object]] = []
    for pr in prs:
        meta = classifier.classify(pr)
        # Solo cuenta la revisión de otra persona: ni el autor ni un bot.
        peer_reviews = [
            review
            for review in pr.reviews
            if review.reviewer != pr.author and not classifier.is_bot_login(review.reviewer)
        ]
        pr_rows.append(
            {
                "key": pr.key,
                "repository": pr.repository,
                "owner": pr.repository.split("/", 1)[0],
                "number": pr.number,
                "title": pr.title,
                "url": pr.url,
                "author": pr.author,
                "person": meta.person,
                "is_bot": meta.is_bot,
                "is_team_member": meta.is_team_member and not meta.is_bot,
                "is_ai_assisted": meta.is_ai_assisted,
                "state": pr.state,
                "is_draft": pr.is_draft,
                "base_ref": pr.base_ref,
                "head_ref": pr.head_ref,
                "environment": meta.environment,
                "change_type": meta.change_type,
                "created_at": pr.created_at,
                "merged_at": pr.merged_at,
                "closed_at": pr.closed_at,
                "first_review_at": min((r.submitted_at for r in peer_reviews), default=None),
                "size": pr.additions + pr.deletions,
                "changed_files": pr.changed_files,
            }
        )
        review_rows.extend(
            {
                "key": pr.key,
                "repository": pr.repository,
                "reviewer": names.get(review.reviewer)
                or classifier.person_for_login(review.reviewer),
                "is_team_member": classifier.is_team_member(review.reviewer),
                "state": review.state,
                "submitted_at": review.submitted_at,
            }
            for review in peer_reviews
        )

    pull_requests = _frame(pr_rows, _PR_COLUMNS)
    pull_requests["cycle_hours"] = hours_between(
        pull_requests["created_at"], pull_requests["merged_at"]
    )
    pull_requests["first_review_hours"] = hours_between(
        pull_requests["created_at"], pull_requests["first_review_at"]
    )
    repositories = _frame(
        [
            {**asdict(repo), "repository": repo.name_with_owner}
            for repo in snapshot.repositories.values()
        ],
        _REPOSITORY_COLUMNS,
    )
    runs = _frame([asdict(run) for run in snapshot.workflow_runs.values()], _RUN_COLUMNS)
    runs["is_success"] = runs["conclusion"].eq("success")
    return Dataset(
        pull_requests=pull_requests,
        reviews=_frame(review_rows, _REVIEW_COLUMNS),
        repositories=repositories,
        workflow_runs=runs,
        tags=_frame(
            [asdict(tag) for tag in snapshot.tags.values() if classifier.is_release_tag(tag.name)],
            _TAG_COLUMNS,
        ),
        team_size=classifier.team_size,
    )


def open_pull_requests(dataset: Dataset, *, now: datetime) -> pd.DataFrame:
    """PRs abiertos de personas, del más antiguo al más reciente."""
    prs = dataset.pull_requests
    open_prs = prs[prs["state"].eq(PRState.OPEN) & ~prs["is_bot"]].copy()
    open_prs["age_days"] = hours_between(open_prs["created_at"], pd.Timestamp(now)) / 24
    open_prs["has_review"] = open_prs["first_review_at"].notna()
    return open_prs.sort_values("age_days", ascending=False)
