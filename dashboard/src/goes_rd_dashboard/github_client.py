"""Lectura de GitHub (solo lectura): repos, pull requests, tags y ejecuciones de Actions."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from datetime import datetime
from typing import Any, Self

import httpx

from goes_rd_dashboard.domain import (
    PRState,
    PullRequest,
    ReleaseTag,
    Repository,
    Review,
    WorkflowRun,
)

logger = logging.getLogger(__name__)

API_URL = "https://api.github.com"
_PAGE_SIZE = 50
_RETRYABLE_STATUS = frozenset({502, 503, 504})
_MAX_ATTEMPTS = 3
_MAX_RUN_PAGES = 10  # 1 000 ejecuciones por repo y sincronización es más que suficiente
_COUNTED_CONCLUSIONS = frozenset({"success", "failure", "timed_out", "startup_failure"})

_REPOSITORY_FIELDS = """
  nameWithOwner name url description isPrivate isArchived isFork pushedAt
  owner { login }
  defaultBranchRef { name }
  primaryLanguage { name }
"""

_OWNER_REPOSITORIES_QUERY = f"""
query OwnerRepositories($login: String!, $cursor: String) {{
  repositoryOwner(login: $login) {{
    repositories(first: 50, after: $cursor, orderBy: {{field: PUSHED_AT, direction: DESC}}) {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{ {_REPOSITORY_FIELDS} }}
    }}
  }}
}}
"""

_REPOSITORY_QUERY = f"""
query Repository($owner: String!, $name: String!) {{
  repository(owner: $owner, name: $name) {{ {_REPOSITORY_FIELDS} }}
}}
"""

_PULL_REQUESTS_QUERY = """
query PullRequests($owner: String!, $name: String!, $cursor: String, $pageSize: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: $pageSize, after: $cursor,
                 orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number title url state isDraft
        createdAt updatedAt mergedAt closedAt
        baseRefName headRefName additions deletions changedFiles
        author { __typename login ... on User { name } }
        labels(first: 10) { nodes { name } }
        reviews(first: 30) { nodes { state submittedAt author { login } } }
      }
    }
  }
}
"""

_TAGS_QUERY = """
query Tags($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    refs(refPrefix: "refs/tags/", first: 50,
         orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
      nodes {
        name
        target {
          ... on Commit { committedDate }
          ... on Tag { tagger { date } target { ... on Commit { committedDate } } }
        }
      }
    }
  }
}
"""


class GitHubError(RuntimeError):
    pass


def _parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


# --------------------------------------------------------------------------- parsers


def parse_repository(node: dict[str, Any]) -> Repository:
    return Repository(
        name_with_owner=node["nameWithOwner"],
        owner=node["owner"]["login"],
        name=node["name"],
        url=node["url"],
        description=node.get("description") or None,
        is_private=node["isPrivate"],
        is_archived=node["isArchived"],
        is_fork=node["isFork"],
        pushed_at=_parse_datetime(node.get("pushedAt")),
        default_branch=(node.get("defaultBranchRef") or {}).get("name"),
        language=(node.get("primaryLanguage") or {}).get("name"),
    )


def parse_pull_request(repository: str, node: dict[str, Any]) -> PullRequest:
    """Convierte un nodo GraphQL en `PullRequest`. Público para poder probarlo con JSON fijo."""
    author = node.get("author") or {"login": "ghost", "__typename": "User"}
    reviews = tuple(
        Review(
            reviewer=review["author"]["login"],
            state=review["state"],
            submitted_at=submitted,
        )
        for review in node["reviews"]["nodes"]
        if review.get("author") and (submitted := _parse_datetime(review.get("submittedAt")))
    )
    created_at = _parse_datetime(node["createdAt"])
    assert created_at is not None, "GitHub siempre informa createdAt"
    return PullRequest(
        repository=repository,
        number=node["number"],
        title=node["title"],
        url=node["url"],
        author=author["login"],
        author_name=author.get("name") or None,
        author_is_bot=author.get("__typename") == "Bot",
        state=PRState(node["state"].lower()),
        is_draft=node["isDraft"],
        base_ref=node["baseRefName"],
        head_ref=node["headRefName"],
        created_at=created_at,
        merged_at=_parse_datetime(node.get("mergedAt")),
        closed_at=_parse_datetime(node.get("closedAt")),
        additions=node["additions"],
        deletions=node["deletions"],
        changed_files=node["changedFiles"],
        labels=tuple(label["name"] for label in node["labels"]["nodes"]),
        reviews=reviews,
    )


def parse_tag(repository: str, node: dict[str, Any]) -> ReleaseTag | None:
    """Fecha del tag anotado (tagger) o, si es ligero, la del commit al que apunta."""
    target = node.get("target") or {}
    raw_date = (
        target.get("committedDate")
        or (target.get("tagger") or {}).get("date")
        or (target.get("target") or {}).get("committedDate")
    )
    date = _parse_datetime(raw_date)
    return ReleaseTag(repository, node["name"], date) if date else None


def parse_workflow_run(repository: str, item: dict[str, Any]) -> WorkflowRun | None:
    if item.get("conclusion") not in _COUNTED_CONCLUSIONS:
        return None  # en curso, cancelada u omitida: no dice nada de la salud del código
    created_at = _parse_datetime(item["created_at"])
    assert created_at is not None
    return WorkflowRun(
        repository=repository,
        run_id=item["id"],
        workflow=item.get("name") or "?",
        branch=item.get("head_branch"),
        event=item.get("event") or "?",
        conclusion=item["conclusion"],
        created_at=created_at,
        url=item["html_url"],
    )


# --------------------------------------------------------------------------- cliente


class GitHubClient:
    """Cliente mínimo y seguro para hilos: un `httpx.Client` compartido."""

    def __init__(self, token: str, *, timeout: float = 30.0) -> None:
        self._http = httpx.Client(
            base_url=API_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "goes-rd-dashboard",
            },
            timeout=timeout,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    # -- repositorios --------------------------------------------------------------

    def iter_owner_repositories(
        self, owner: str, *, pushed_since: datetime
    ) -> Iterator[Repository]:
        """Repos de una organización o cuenta con push desde `pushed_since`."""
        cursor: str | None = None
        while True:
            data = self._graphql(_OWNER_REPOSITORIES_QUERY, {"login": owner, "cursor": cursor})
            if data.get("repositoryOwner") is None:
                raise GitHubError(f"{owner}: no existe o el token no lo ve")
            connection = data["repositoryOwner"]["repositories"]
            for node in connection["nodes"]:
                repository = parse_repository(node)
                if repository.pushed_at is not None and repository.pushed_at < pushed_since:
                    return  # orden descendente por último push
                yield repository
            if not connection["pageInfo"]["hasNextPage"]:
                return
            cursor = connection["pageInfo"]["endCursor"]

    def get_repository(self, name_with_owner: str) -> Repository:
        owner, name = name_with_owner.split("/", 1)
        data = self._graphql(_REPOSITORY_QUERY, {"owner": owner, "name": name})
        if data.get("repository") is None:
            raise GitHubError(f"{name_with_owner}: no existe o el token no tiene acceso")
        return parse_repository(data["repository"])

    # -- actividad -------------------------------------------------------------------

    def iter_pull_requests(self, repository: str, *, since: datetime) -> Iterator[PullRequest]:
        """PRs actualizados desde `since`, del más reciente al más antiguo."""
        owner, name = repository.split("/", 1)
        cursor: str | None = None
        while True:
            variables = {"owner": owner, "name": name, "cursor": cursor, "pageSize": _PAGE_SIZE}
            data = self._graphql(_PULL_REQUESTS_QUERY, variables)
            if data.get("repository") is None:
                raise GitHubError(f"{repository}: no existe o el token no tiene acceso")
            connection = data["repository"]["pullRequests"]
            for node in connection["nodes"]:
                updated_at = _parse_datetime(node["updatedAt"])
                if updated_at is not None and updated_at < since:
                    return
                yield parse_pull_request(repository, node)
            if not connection["pageInfo"]["hasNextPage"]:
                return
            cursor = connection["pageInfo"]["endCursor"]

    def list_tags(self, repository: str) -> list[ReleaseTag]:
        owner, name = repository.split("/", 1)
        data = self._graphql(_TAGS_QUERY, {"owner": owner, "name": name})
        nodes = ((data.get("repository") or {}).get("refs") or {}).get("nodes") or []
        return [tag for node in nodes if (tag := parse_tag(repository, node))]

    def iter_workflow_runs(self, repository: str, *, since: datetime) -> Iterator[WorkflowRun]:
        """Ejecuciones de Actions creadas desde `since` (REST; GraphQL no las expone)."""
        params: dict[str, str | int] = {"created": f">={since:%Y-%m-%d}", "per_page": 100}
        for page in range(1, _MAX_RUN_PAGES + 1):
            response = self._request(
                "GET", f"/repos/{repository}/actions/runs", params={**params, "page": page}
            )
            if response.status_code in {403, 404}:
                return  # Actions desactivado o sin permiso: no es un error del tablero
            response.raise_for_status()
            items = response.json().get("workflow_runs", [])
            yield from (run for item in items if (run := parse_workflow_run(repository, item)))
            if len(items) < 100:
                return

    # -- transporte ------------------------------------------------------------------

    def _graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        response = self._request("POST", "/graphql", json={"query": query, "variables": variables})
        if response.status_code == 401:
            raise GitHubError("Token de GitHub inválido o expirado")
        response.raise_for_status()
        payload: dict[str, Any] = response.json()
        data: dict[str, Any] = payload.get("data") or {}
        if errors := payload.get("errors"):
            messages = "; ".join(error.get("message", "?") for error in errors)
            if not any(value is not None for value in data.values()):
                raise GitHubError(messages)
            logger.warning("Respuesta parcial de GitHub: %s", messages)
        return data

    def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            response = self._http.request(method, url, **kwargs)
            if response.status_code in _RETRYABLE_STATUS and attempt < _MAX_ATTEMPTS:
                time.sleep(2**attempt)
                continue
            return response
        raise GitHubError("GitHub no respondió tras varios intentos")  # pragma: no cover
