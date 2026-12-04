"""Portafolio de repositorios: estado, ritmo, calidad y riesgo de cada uno."""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from goes_rd_dashboard.analytics.dataset import Dataset, open_pull_requests
from goes_rd_dashboard.analytics.period import Period, bucket_start

ACTIVE = "Activo"
PUSH_WITHOUT_PR = "Cambios sin PR"
DORMANT = "Sin actividad"


def bus_factor(people: pd.Series, *, coverage: float = 0.8) -> int:
    """Mínimo de personas que suman el `coverage` del trabajo integrado (1 = riesgo alto)."""
    if people.empty:
        return 0
    shares = people.value_counts(normalize=True).cumsum()
    return int(shares.lt(coverage).sum()) + 1


def repository_portfolio(dataset: Dataset, period: Period, *, now: datetime) -> pd.DataFrame:
    """Una fila por repo descubierto, tenga o no actividad en el periodo."""
    prs = dataset.pull_requests
    merged = dataset.merged_work(period)
    opened = prs[period.mask(prs["created_at"]) & ~prs["is_bot"]]
    open_prs = open_pull_requests(dataset, now=now)
    runs = dataset.workflow_runs[period.mask(dataset.workflow_runs["created_at"])]
    tags = dataset.tags[period.mask(dataset.tags["date"])]
    history = dataset.merged_work(Period(now - timedelta(days=90), now))

    by_repo = merged.groupby("repository")
    portfolio = dataset.repositories.set_index("repository")[
        ["owner", "name", "url", "description", "language", "is_private", "pushed_at"]
    ].join(
        pd.DataFrame(
            {
                "merged": by_repo.size(),
                "opened": opened.groupby("repository").size(),
                "open": open_prs.groupby("repository").size(),
                "median_cycle_hours": by_repo["cycle_hours"].median(),
                "reviewed_share": by_repo["first_review_at"].agg(lambda s: float(s.notna().mean())),
                "contributors": by_repo["person"].nunique(),
                "bus_factor": history.groupby("repository")["person"].agg(bus_factor),
                "ci_runs": runs.groupby("repository").size(),
                "ci_success": runs.groupby("repository")["is_success"].mean(),
                "tags": tags.groupby("repository").size(),
                "last_merge": prs.groupby("repository")["merged_at"].max(),
            }
        ),
        how="left",
    )
    counts = ["merged", "opened", "open", "contributors", "bus_factor", "ci_runs", "tags"]
    portfolio[counts] = portfolio[counts].fillna(0).astype(int)

    pushed_recently = period.mask(portfolio["pushed_at"])
    has_pr_activity = portfolio["merged"].gt(0) | portfolio["opened"].gt(0)
    portfolio["status"] = DORMANT
    portfolio.loc[pushed_recently, "status"] = PUSH_WITHOUT_PR
    portfolio.loc[has_pr_activity, "status"] = ACTIVE

    buckets = period.buckets()
    over_time = (
        merged.assign(bucket=bucket_start(merged["merged_at"], period.granularity))
        .pivot_table(
            index="repository", columns="bucket", values="key", aggfunc="count", fill_value=0
        )
        .reindex(columns=buckets, fill_value=0)
    )
    portfolio["over_time"] = [
        over_time.loc[repo].tolist() if repo in over_time.index else [0] * len(buckets)
        for repo in portfolio.index
    ]
    order = {ACTIVE: 0, PUSH_WITHOUT_PR: 1, DORMANT: 2}
    return (
        portfolio.assign(_order=portfolio["status"].map(order))
        .sort_values(["_order", "merged", "pushed_at"], ascending=[True, False, False])
        .drop(columns="_order")
        .rename_axis("repository")
        .reset_index()
    )
