"""Flujo de entrega: qué se integra, hacia dónde y de qué tipo."""

from __future__ import annotations

import pandas as pd

from goes_rd_dashboard.analytics.dataset import Dataset
from goes_rd_dashboard.analytics.period import Period, bucket_start
from goes_rd_dashboard.domain import Environment, PRState


def merges_over_time(dataset: Dataset, period: Period) -> pd.DataFrame:
    """PRs integrados por día o semana y ambiente destino (incluye promociones: es flujo)."""
    prs = dataset.pull_requests
    merged = prs[~prs["is_bot"] & period.mask(prs["merged_at"])]
    return (
        merged.assign(bucket=bucket_start(merged["merged_at"], period.granularity))
        .groupby(["bucket", "environment"], observed=True)
        .size()
        .rename("merged")
        .reset_index()
    )


def flow_by_environment(dataset: Dataset, period: Period) -> pd.DataFrame:
    """Integrados en el periodo y abiertos hoy, por ambiente destino."""
    prs = dataset.pull_requests[~dataset.pull_requests["is_bot"]]
    merged = prs[period.mask(prs["merged_at"])].groupby("environment").size()
    open_ = prs[prs["state"].eq(PRState.OPEN)].groupby("environment").size()
    table = pd.DataFrame({"merged": merged, "open": open_}).fillna(0).astype(int)
    order = [env for env in Environment if env in table.index]
    return table.loc[order].rename_axis("environment").reset_index()


def change_mix(dataset: Dataset, period: Period) -> pd.DataFrame:
    return (
        dataset.merged_work(period)
        .groupby("change_type")
        .size()
        .rename("merged")
        .sort_values(ascending=False)
        .reset_index()
    )


def recent_tags(dataset: Dataset, period: Period) -> pd.DataFrame:
    tags = dataset.tags
    return tags[period.mask(tags["date"])].sort_values("date", ascending=False)


def ci_by_workflow(dataset: Dataset, period: Period) -> pd.DataFrame:
    """Éxito de CI por repo y workflow: dónde se rompe el código."""
    runs = dataset.workflow_runs[period.mask(dataset.workflow_runs["created_at"])]
    if runs.empty:
        return pd.DataFrame(columns=["repository", "workflow", "runs", "success_rate", "last_run"])
    return (
        runs.groupby(["repository", "workflow"])
        .agg(
            runs=("is_success", "size"),
            success_rate=("is_success", "mean"),
            last_run=("created_at", "max"),
        )
        .reset_index()
        .sort_values(["success_rate", "runs"], ascending=[True, False])
    )
