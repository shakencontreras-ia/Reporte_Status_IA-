"""Métricas de entrega sobre DataFrames.

Principio: las métricas de flujo (tiempo de ciclo, revisión, envejecimiento) se leen a
nivel equipo; las individuales son contexto para conversar, no un ranking. Por eso aquí
no existe "líneas de código por persona" y las promociones entre ambientes y los bots
no cuentan como trabajo de nadie.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import ChangeType, Environment, PRState, PullRequest


def _hours_between(start: pd.Series, end: pd.Series | pd.Timestamp) -> pd.Series:
    return (end - start).dt.total_seconds() / 3600


# --------------------------------------------------------------------------- periodos


@dataclass(frozen=True, slots=True)
class Period:
    """Intervalo semiabierto [start, end) en UTC."""

    start: datetime
    end: datetime

    @classmethod
    def last_days(cls, days: int, *, now: datetime) -> Period:
        return cls(start=now - timedelta(days=days), end=now)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    def previous(self) -> Period:
        return Period(start=self.start - (self.end - self.start), end=self.start)

    def mask(self, column: pd.Series) -> pd.Series:
        return column.ge(self.start) & column.lt(self.end)


# --------------------------------------------------------------------------- dataset


@dataclass(frozen=True, slots=True)
class Dataset:
    """Dos tablas: una fila por PR y una fila por revisión."""

    pull_requests: pd.DataFrame
    reviews: pd.DataFrame

    @property
    def is_empty(self) -> bool:
        return self.pull_requests.empty

    def for_repositories(self, repositories: Iterable[str]) -> Dataset:
        selected = set(repositories)
        return Dataset(
            self.pull_requests[self.pull_requests["repository"].isin(selected)],
            self.reviews[self.reviews["repository"].isin(selected)],
        )

    @property
    def human_work(self) -> pd.DataFrame:
        """PRs que representan trabajo de una persona: sin bots ni promociones."""
        prs = self.pull_requests
        return prs[~prs["is_bot"] & prs["change_type"].ne(ChangeType.PROMOTION)]


_RAW_PR_COLUMNS = [
    "key",
    "repository",
    "number",
    "title",
    "url",
    "author",
    "person",
    "is_bot",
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
_REVIEW_COLUMNS = ["key", "repository", "reviewer", "state", "submitted_at"]


def build_dataset(prs: Iterable[PullRequest], classifier: PullRequestClassifier) -> Dataset:
    prs = list(prs)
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
                "number": pr.number,
                "title": pr.title,
                "url": pr.url,
                "author": pr.author,
                "person": meta.person,
                "is_bot": meta.is_bot,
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
                "state": review.state,
                "submitted_at": review.submitted_at,
            }
            for review in peer_reviews
        )

    frame = pd.DataFrame(pr_rows, columns=_RAW_PR_COLUMNS)
    for column in ("created_at", "merged_at", "closed_at", "first_review_at"):
        frame[column] = pd.to_datetime(frame[column], utc=True)
    frame["cycle_hours"] = _hours_between(frame["created_at"], frame["merged_at"])
    frame["first_review_hours"] = _hours_between(frame["created_at"], frame["first_review_at"])

    reviews = pd.DataFrame(review_rows, columns=_REVIEW_COLUMNS)
    reviews["submitted_at"] = pd.to_datetime(reviews["submitted_at"], utc=True)
    return Dataset(frame, reviews)


# --------------------------------------------------------------------------- KPIs


@dataclass(frozen=True, slots=True)
class Comparison:
    current: float | None
    previous: float | None

    @property
    def delta(self) -> float | None:
        if self.current is None or self.previous is None:
            return None
        return self.current - self.previous


@dataclass(frozen=True, slots=True)
class DeliveryKpis:
    merged: Comparison
    production_merges: Comparison
    median_cycle_hours: Comparison
    median_first_review_hours: Comparison
    peer_review_share: Comparison
    open_now: int
    stale_now: int
    contributors: int


def _median(series: pd.Series) -> float | None:
    clean = series.dropna()
    return float(clean.median()) if not clean.empty else None


def _merged_in(prs: pd.DataFrame, period: Period) -> pd.DataFrame:
    return prs[period.mask(prs["merged_at"])]


def open_pull_requests(dataset: Dataset, *, now: datetime) -> pd.DataFrame:
    prs = dataset.pull_requests
    open_prs = prs[prs["state"].eq(PRState.OPEN) & ~prs["is_bot"]].copy()
    open_prs["age_days"] = _hours_between(open_prs["created_at"], pd.Timestamp(now)) / 24
    open_prs["has_review"] = open_prs["first_review_at"].notna()
    return open_prs.sort_values("age_days", ascending=False)


def delivery_kpis(
    dataset: Dataset, period: Period, *, now: datetime, stale_after_days: int
) -> DeliveryKpis:
    prs = dataset.pull_requests
    work = dataset.human_work

    def compare(metric: str) -> Comparison:
        return Comparison(
            _period_metric(metric, prs, work, period),
            _period_metric(metric, prs, work, period.previous()),
        )

    open_prs = open_pull_requests(dataset, now=now)
    return DeliveryKpis(
        merged=compare("merged"),
        production_merges=compare("production"),
        median_cycle_hours=compare("cycle"),
        median_first_review_hours=compare("first_review"),
        peer_review_share=compare("peer_review"),
        open_now=len(open_prs),
        stale_now=int(open_prs["age_days"].gt(stale_after_days).sum()),
        contributors=_merged_in(work, period)["person"].nunique(),
    )


def _period_metric(
    metric: str, prs: pd.DataFrame, work: pd.DataFrame, period: Period
) -> float | None:
    match metric:
        case "merged":
            return float(len(_merged_in(work, period)))
        case "production":
            merged = _merged_in(prs[~prs["is_bot"]], period)
            return float(merged["environment"].eq(Environment.PRODUCTION).sum())
        case "cycle":
            return _median(_merged_in(work, period)["cycle_hours"])
        case "first_review":
            created = work[period.mask(work["created_at"])]
            return _median(created["first_review_hours"])
        case "peer_review":
            merged = _merged_in(work, period)
            return float(merged["first_review_at"].notna().mean()) if len(merged) else None
    raise ValueError(f"Métrica desconocida: {metric}")


# --------------------------------------------------------------------------- series


def weekly_merges(dataset: Dataset, period: Period) -> pd.DataFrame:
    """PRs integrados por semana y ambiente destino (incluye promociones: es flujo)."""
    prs = dataset.pull_requests
    merged = _merged_in(prs[~prs["is_bot"]], period)
    weeks = merged["merged_at"].dt.tz_localize(None).dt.to_period("W-SUN").dt.start_time
    return (
        merged.assign(week=weeks)
        .groupby(["week", "environment"], observed=True)
        .size()
        .rename("merged")
        .reset_index()
    )


def flow_by_environment(dataset: Dataset, period: Period) -> pd.DataFrame:
    """Integrados en el periodo y abiertos hoy, por ambiente destino."""
    prs = dataset.pull_requests[~dataset.pull_requests["is_bot"]]
    merged = _merged_in(prs, period).groupby("environment").size()
    open_ = prs[prs["state"].eq(PRState.OPEN)].groupby("environment").size()
    table = pd.DataFrame({"merged": merged, "open": open_}).fillna(0).astype(int)
    order = [env for env in Environment if env in table.index]
    return table.loc[order].rename_axis("environment").reset_index()


def change_mix(dataset: Dataset, period: Period) -> pd.DataFrame:
    merged = _merged_in(dataset.human_work, period)
    return (
        merged.groupby("change_type")
        .size()
        .rename("merged")
        .sort_values(ascending=False)
        .reset_index()
    )


def repository_summary(dataset: Dataset, period: Period, *, now: datetime) -> pd.DataFrame:
    work = dataset.human_work
    merged = _merged_in(work, period)
    open_prs = open_pull_requests(dataset, now=now)
    production = _merged_in(dataset.pull_requests, period)
    production = production[production["environment"].eq(Environment.PRODUCTION)]
    summary = pd.DataFrame(
        {
            "merged": merged.groupby("repository").size(),
            "production": production.groupby("repository").size(),
            "open": open_prs.groupby("repository").size(),
            "median_cycle_hours": merged.groupby("repository")["cycle_hours"].median(),
            "contributors": merged.groupby("repository")["person"].nunique(),
            "last_merge": merged.groupby("repository")["merged_at"].max(),
        }
    )
    counts = ["merged", "production", "open", "contributors"]
    summary[counts] = summary[counts].fillna(0).astype(int)
    return summary.sort_values("merged", ascending=False).rename_axis("repository").reset_index()


# --------------------------------------------------------------------------- equipo


def team_scorecard(dataset: Dataset, period: Period, *, now: datetime) -> pd.DataFrame:
    """Una fila por persona con trabajo o revisiones en el periodo."""
    work = dataset.human_work
    merged = _merged_in(work, period)
    by_person = merged.groupby("person")
    reviews = dataset.reviews[period.mask(dataset.reviews["submitted_at"])]
    open_prs = open_pull_requests(dataset, now=now)
    open_prs = open_prs[open_prs["change_type"].ne(ChangeType.PROMOTION)]

    card = pd.DataFrame(
        {
            "merged": by_person.size(),
            "production": by_person["environment"].agg(
                lambda envs: int(envs.eq(Environment.PRODUCTION).sum())
            ),
            "reviews_given": reviews.drop_duplicates(["key", "reviewer"])
            .groupby("reviewer")
            .size(),
            "open_wip": open_prs.groupby("person").size(),
            "median_cycle_hours": by_person["cycle_hours"].median(),
            "median_size": by_person["size"].median(),
            "fix_share": by_person["change_type"].agg(lambda t: float(t.eq(ChangeType.FIX).mean())),
            "ai_share": by_person["is_ai_assisted"].mean(),
            "active_weeks": by_person["merged_at"].agg(
                lambda ts: ts.dt.tz_localize(None).dt.to_period("W-SUN").nunique()
            ),
        }
    )
    counts = ["merged", "production", "reviews_given", "open_wip", "active_weeks"]
    card[counts] = card[counts].fillna(0).astype(int)
    card["weeks_in_period"] = max(1, round(period.days / 7))
    return card.sort_values("merged", ascending=False).rename_axis("person").reset_index()


def activity_matrix(dataset: Dataset, period: Period) -> pd.DataFrame:
    """Persona por semana con PRs integrados (sin promociones ni bots)."""
    merged = _merged_in(dataset.human_work, period)
    weeks = merged["merged_at"].dt.tz_localize(None).dt.to_period("W-SUN").dt.start_time
    matrix = merged.assign(week=weeks).pivot_table(
        index="person", columns="week", values="key", aggfunc="count", fill_value=0
    )
    all_weeks = pd.period_range(
        period.start.replace(tzinfo=None), period.end.replace(tzinfo=None), freq="W-SUN"
    ).start_time
    matrix = matrix.reindex(columns=all_weeks, fill_value=0)
    return matrix.loc[matrix.sum(axis=1).sort_values(ascending=False).index]
