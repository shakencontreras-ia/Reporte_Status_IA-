from __future__ import annotations

from goes_rd_dashboard.domain import PRState
from goes_rd_dashboard.github_client import (
    parse_pull_request,
    parse_repository,
    parse_tag,
    parse_workflow_run,
)

NODE = {
    "number": 42,
    "title": "feat: grafo",
    "url": "https://github.com/org/repo/pull/42",
    "state": "MERGED",
    "isDraft": False,
    "createdAt": "2026-11-01T10:00:00Z",
    "updatedAt": "2026-11-02T10:00:00Z",
    "mergedAt": "2026-11-02T10:00:00Z",
    "closedAt": "2026-11-02T10:00:00Z",
    "baseRefName": "dev",
    "headRefName": "feat/grafo",
    "additions": 120,
    "deletions": 30,
    "changedFiles": 4,
    "author": {"__typename": "User", "login": "ana", "name": "Ana Rivas"},
    "labels": {"nodes": [{"name": "enhancement"}]},
    "reviews": {
        "nodes": [
            {"state": "APPROVED", "submittedAt": "2026-11-01T12:00:00Z", "author": {"login": "b"}},
            {"state": "PENDING", "submittedAt": None, "author": {"login": "c"}},
            {"state": "COMMENTED", "submittedAt": "2026-11-01T13:00:00Z", "author": None},
        ]
    },
}


def test_parse_pull_request() -> None:
    pr = parse_pull_request("org/repo", NODE)
    assert pr.key == "org/repo#42"
    assert pr.state is PRState.MERGED
    assert pr.author_name == "Ana Rivas"
    assert pr.labels == ("enhancement",)
    assert [r.reviewer for r in pr.reviews] == ["b"]  # sin pendientes ni cuentas borradas
    assert pr.merged_at is not None
    assert pr.merged_at.tzinfo is not None


def test_deleted_author_becomes_ghost() -> None:
    pr = parse_pull_request("org/repo", {**NODE, "author": None})
    assert pr.author == "ghost"


def test_bot_author() -> None:
    node = {**NODE, "author": {"__typename": "Bot", "login": "dependabot"}}
    assert parse_pull_request("org/repo", node).author_is_bot


def test_parse_repository_without_optional_fields() -> None:
    repo = parse_repository(
        {
            "nameWithOwner": "org/repo",
            "name": "repo",
            "url": "https://github.com/org/repo",
            "description": "",
            "isPrivate": True,
            "isArchived": False,
            "isFork": False,
            "pushedAt": "2026-12-01T00:00:00Z",
            "owner": {"login": "org"},
            "defaultBranchRef": None,
            "primaryLanguage": None,
        }
    )
    assert repo.description is None
    assert repo.default_branch is None
    assert repo.language is None


def test_parse_tag_lightweight_and_annotated() -> None:
    light = parse_tag(
        "org/repo", {"name": "v1", "target": {"committedDate": "2026-11-01T00:00:00Z"}}
    )
    annotated = parse_tag(
        "org/repo", {"name": "v2", "target": {"tagger": {"date": "2026-11-02T00:00:00Z"}}}
    )
    assert light is not None
    assert annotated is not None
    assert annotated.date > light.date
    assert parse_tag("org/repo", {"name": "v3", "target": {}}) is None


def test_parse_workflow_run_skips_unfinished_and_cancelled() -> None:
    base = {
        "id": 1,
        "name": "CI",
        "head_branch": "dev",
        "event": "push",
        "created_at": "2026-11-01T00:00:00Z",
        "html_url": "https://github.com/org/repo/actions/runs/1",
    }
    assert parse_workflow_run("org/repo", {**base, "conclusion": "failure"}) is not None
    assert parse_workflow_run("org/repo", {**base, "conclusion": None}) is None
    assert parse_workflow_run("org/repo", {**base, "conclusion": "cancelled"}) is None
