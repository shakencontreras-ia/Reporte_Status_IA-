"""Lectura de pull requests vía la API GraphQL de GitHub (solo lectura)."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Self

import httpx

from goes_rd_dashboard.domain import PRState, PullRequest, Review

logger = logging.getLogger(__name__)

GRAPHQL_URL = "https://api.github.com/graphql"
_PAGE_SIZE = 50
_RETRYABLE_STATUS = frozenset({502, 503, 504})
_MAX_ATTEMPTS = 3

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


class GitHubError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class FetchResult:
    pull_requests: tuple[PullRequest, ...]
    failures: dict[str, str] = field(default_factory=dict)


def _parse_datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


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


class GitHubClient:
    """Cliente mínimo y seguro para hilos: un `httpx.Client` compartido."""

    def __init__(self, token: str, *, timeout: float = 30.0) -> None:
        self._http = httpx.Client(
            headers={"Authorization": f"Bearer {token}", "User-Agent": "goes-rd-dashboard"},
            timeout=timeout,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._http.close()

    def fetch_many(
        self, repositories: Sequence[str], *, since: datetime, max_workers: int = 6
    ) -> FetchResult:
        """Descarga varios repos en paralelo. Un repo que falla no tumba el tablero."""

        def fetch_one(repository: str) -> tuple[str, list[PullRequest] | str]:
            try:
                return repository, list(self.iter_pull_requests(repository, since=since))
            except (GitHubError, httpx.HTTPError) as error:
                logger.warning("No se pudo leer %s: %s", repository, error)
                return repository, str(error)

        pull_requests: list[PullRequest] = []
        failures: dict[str, str] = {}
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            for repository, outcome in pool.map(fetch_one, repositories):
                if isinstance(outcome, str):
                    failures[repository] = outcome
                else:
                    pull_requests.extend(outcome)
        return FetchResult(tuple(pull_requests), failures)

    def iter_pull_requests(self, repository: str, *, since: datetime) -> Iterator[PullRequest]:
        """PRs actualizados desde `since`, del más reciente al más antiguo."""
        owner, name = repository.split("/", 1)
        cursor: str | None = None
        while True:
            variables = {"owner": owner, "name": name, "cursor": cursor, "pageSize": _PAGE_SIZE}
            data = self._query(_PULL_REQUESTS_QUERY, variables)
            if data.get("repository") is None:
                raise GitHubError(f"{repository}: no existe o el token no tiene acceso")
            connection = data["repository"]["pullRequests"]
            for node in connection["nodes"]:
                updated_at = _parse_datetime(node["updatedAt"])
                if updated_at is not None and updated_at < since:
                    return  # orden descendente: lo que sigue es aún más viejo
                yield parse_pull_request(repository, node)
            if not connection["pageInfo"]["hasNextPage"]:
                return
            cursor = connection["pageInfo"]["endCursor"]

    def _query(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            response = self._http.post(GRAPHQL_URL, json={"query": query, "variables": variables})
            if response.status_code in _RETRYABLE_STATUS and attempt < _MAX_ATTEMPTS:
                time.sleep(2**attempt)
                continue
            if response.status_code == 401:
                raise GitHubError("Token de GitHub inválido o expirado")
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            data: dict[str, Any] = payload.get("data") or {}
            if errors := payload.get("errors"):
                messages = "; ".join(error.get("message", "?") for error in errors)
                if data.get("repository") is None:
                    raise GitHubError(messages)
                logger.warning("Respuesta parcial de GitHub: %s", messages)
            return data
        raise GitHubError("GitHub no respondió tras varios intentos")
