"""Equipo: cómo fluye el trabajo de cada persona. Contexto para conversar, no un ranking."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import pandas as pd

from goes_rd_dashboard.analytics.dataset import Dataset, open_pull_requests
from goes_rd_dashboard.analytics.period import Period, bucket_start
from goes_rd_dashboard.domain import ChangeType
from goes_rd_dashboard.settings import TeamMember


def activity_matrix(dataset: Dataset, period: Period) -> pd.DataFrame:
    """Persona por día o semana con PRs integrados (sin promociones ni bots)."""
    merged = dataset.merged_work(period)
    matrix = merged.assign(
        bucket=bucket_start(merged["merged_at"], period.granularity)
    ).pivot_table(index="person", columns="bucket", values="key", aggfunc="count", fill_value=0)
    matrix = matrix.reindex(columns=period.buckets(), fill_value=0)
    return matrix.loc[matrix.sum(axis=1).sort_values(ascending=False).index]


def team_scorecard(dataset: Dataset, period: Period, *, now: datetime) -> pd.DataFrame:
    """Una fila por persona con trabajo o revisiones en el periodo."""
    merged = dataset.merged_work(period)
    by_person = merged.groupby("person")
    reviews = dataset.reviews[period.mask(dataset.reviews["submitted_at"])]
    open_prs = open_pull_requests(dataset, now=now)
    open_prs = open_prs[open_prs["change_type"].ne(ChangeType.PROMOTION)]

    card = pd.DataFrame(
        {
            "merged": by_person.size(),
            "repositories": by_person["repository"].nunique(),
            "reviews_given": reviews.drop_duplicates(["key", "reviewer"])
            .groupby("reviewer")
            .size(),
            "open_wip": open_prs.groupby("person").size(),
            "median_cycle_hours": by_person["cycle_hours"].median(),
            "median_size": by_person["size"].median(),
            "reviewed_share": by_person["first_review_at"].agg(lambda s: float(s.notna().mean())),
            "fix_share": by_person["change_type"].agg(lambda t: float(t.eq(ChangeType.FIX).mean())),
            "ai_share": by_person["is_ai_assisted"].mean(),
        }
    )
    counts = ["merged", "repositories", "reviews_given", "open_wip"]
    card[counts] = card[counts].fillna(0).astype(int)

    activity = activity_matrix(dataset, period)
    card["over_time"] = [
        activity.loc[person].tolist() if person in activity.index else [0] * activity.shape[1]
        for person in card.index
    ]
    return card.sort_values("merged", ascending=False).rename_axis("person").reset_index()


def roster_coverage(dataset: Dataset, period: Period, roster: Sequence[TeamMember]) -> pd.DataFrame:
    """¿Cada miembro del equipo tiene actividad visible en GitHub? Detecta puntos ciegos."""
    merged = dataset.merged_work(period)
    prs = dataset.pull_requests
    opened = prs[period.mask(prs["created_at"])]
    reviews = dataset.reviews[period.mask(dataset.reviews["submitted_at"])]
    rows = [
        {
            "person": member.name,
            "role": member.role,
            "has_login": bool(member.logins),
            "merged": int(merged["person"].eq(member.name).sum()),
            "opened": int(opened["person"].eq(member.name).sum()),
            "reviews_given": int(reviews["reviewer"].eq(member.name).sum()),
        }
        for member in roster
    ]
    coverage = pd.DataFrame(
        rows, columns=["person", "role", "has_login", "merged", "opened", "reviews_given"]
    )
    coverage["is_visible"] = coverage[["merged", "opened", "reviews_given"]].sum(axis=1).gt(0)
    return coverage
