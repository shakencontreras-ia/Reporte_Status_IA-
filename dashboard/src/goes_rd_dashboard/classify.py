"""Interpretación de un PR: a qué ambiente apunta, qué tipo de cambio es y quién lo hizo.

Todas las reglas salen de `DashboardConfig`, para que el equipo ajuste convenciones
de ramas sin tocar código.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase

from goes_rd_dashboard.domain import ChangeType, Environment, PullRequest
from goes_rd_dashboard.settings import DashboardConfig

# feat(api)!: descripción  ->  "feat"
_CONVENTIONAL_TITLE = re.compile(r"^\s*(?P<type>[a-z]+)(?:\([^)]*\))?!?:", re.IGNORECASE)


def _matches_any(value: str, patterns: tuple[str, ...]) -> bool:
    return any(fnmatchcase(value.lower(), pattern.lower()) for pattern in patterns)


def _branch_prefix(ref: str) -> str:
    return ref.split("/", 1)[0].lower() if "/" in ref else ""


@dataclass(frozen=True, slots=True)
class Classification:
    environment: Environment
    change_type: ChangeType
    person: str
    is_bot: bool
    is_ai_assisted: bool
    is_team_member: bool


class PullRequestClassifier:
    def __init__(self, config: DashboardConfig) -> None:
        self._config = config
        self._names = config.display_names
        self._release_tag = re.compile(config.release_tag_pattern)
        self._team = config.team_logins
        self._prefix_to_type = {
            prefix.lower(): change_type
            for change_type, prefixes in config.change_type_prefixes.items()
            for prefix in prefixes
        }
        self._label_to_type = {
            label.lower(): change_type
            for change_type, labels in config.change_type_labels.items()
            for label in labels
        }

    def classify(self, pr: PullRequest) -> Classification:
        return Classification(
            environment=self.environment(pr.base_ref, pr.repository),
            change_type=self.change_type(pr),
            person=self.person(pr),
            is_bot=self.is_bot(pr),
            is_ai_assisted=_branch_prefix(pr.head_ref) in self._config.ai_branch_prefixes,
            is_team_member=self.is_team_member(pr.author),
        )

    def environment(self, base_ref: str, repository: str = "") -> Environment:
        rules = self._config.environment_rules(repository)
        if _matches_any(base_ref, rules.production):
            return Environment.PRODUCTION
        if _matches_any(base_ref, rules.qa):
            return Environment.QA
        if _matches_any(base_ref, rules.development):
            return Environment.DEVELOPMENT
        return Environment.WORK_BRANCH

    def change_type(self, pr: PullRequest) -> ChangeType:
        """Primera regla que aplique: promoción, etiqueta, prefijo de rama, título convencional."""
        if self._is_promotion(pr):
            return ChangeType.PROMOTION
        for label in pr.labels:
            if found := self._label_to_type.get(label.lower()):
                return found
        if found := self._prefix_to_type.get(_branch_prefix(pr.head_ref)):
            return found
        if (match := _CONVENTIONAL_TITLE.match(pr.title)) and (
            found := self._prefix_to_type.get(match["type"].lower())
        ):
            return found
        return ChangeType.OTHER

    def person(self, pr: PullRequest) -> str:
        return self._names.get(pr.author) or pr.author_name or pr.author

    def person_for_login(self, login: str) -> str:
        """Para revisores, de quienes GitHub solo da el login."""
        return self._names.get(login, login)

    def is_release_tag(self, name: str) -> bool:
        return self._release_tag.search(name) is not None

    @property
    def team_size(self) -> int:
        return len(self._config.team)

    def is_team_member(self, login: str) -> bool:
        """Sin roster configurado, todos cuentan como equipo."""
        return not self._team or login.lower() in self._team

    def is_bot(self, pr: PullRequest) -> bool:
        return pr.author_is_bot or self.is_bot_login(pr.author)

    def is_bot_login(self, login: str) -> bool:
        """Para revisores (p. ej. escáneres de seguridad), de quienes no sabemos el tipo."""
        login = login.lower().removeprefix("app/")
        return login.endswith("[bot]") or _matches_any(login, self._config.bot_logins)

    def _is_promotion(self, pr: PullRequest) -> bool:
        """`dev -> qa` o `qa -> main`: mueve trabajo ya hecho, no es trabajo nuevo."""
        patterns = self._config.environment_rules(pr.repository).all_patterns
        return _matches_any(pr.head_ref, patterns) and _matches_any(pr.base_ref, patterns)
