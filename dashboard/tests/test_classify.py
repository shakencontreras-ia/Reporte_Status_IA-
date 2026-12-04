from __future__ import annotations

import pytest

from goes_rd_dashboard.classify import PullRequestClassifier
from goes_rd_dashboard.domain import ChangeType, Environment

from .conftest import make_pr


@pytest.mark.parametrize(
    ("base_ref", "expected"),
    [
        ("main", Environment.PRODUCTION),
        ("master", Environment.PRODUCTION),
        ("qa", Environment.QA),
        ("release/2026-12", Environment.QA),
        ("dev", Environment.DEVELOPMENT),
        ("feat/compras-publicas", Environment.WORK_BRANCH),
    ],
)
def test_environment_from_base_branch(
    classifier: PullRequestClassifier, base_ref: str, expected: Environment
) -> None:
    assert classifier.environment(base_ref) == expected


@pytest.mark.parametrize(
    ("head_ref", "base_ref", "title", "labels", "expected"),
    [
        ("dev", "qa", "Release", (), ChangeType.PROMOTION),
        ("qa", "main", "Paso a prod", (), ChangeType.PROMOTION),
        ("fix/sas", "dev", "Arregla SAS", (), ChangeType.FIX),
        ("devops/pipeline", "dev", "CI", (), ChangeType.INFRA),
        ("cursor/agentes-6dbb", "dev", "refactor(agentes): mover", (), ChangeType.REFACTOR),
        ("mi-rama", "dev", "docs: guía", (), ChangeType.DOCS),
        ("mi-rama", "dev", "Cambio sin convención", (), ChangeType.OTHER),
        ("feat/x", "dev", "feat: x", ("bug",), ChangeType.FIX),
        ("dependabot/uv/httpx", "dev", "Bump httpx", ("dependencies",), ChangeType.DEPENDENCIES),
    ],
)
def test_change_type_rules(
    classifier: PullRequestClassifier,
    head_ref: str,
    base_ref: str,
    title: str,
    labels: tuple[str, ...],
    expected: ChangeType,
) -> None:
    pr = make_pr(head_ref=head_ref, base_ref=base_ref, title=title, labels=labels)
    assert classifier.change_type(pr) == expected


def test_bots_detected_by_type_or_login(classifier: PullRequestClassifier) -> None:
    assert classifier.is_bot(make_pr(author="app/dependabot"))
    assert classifier.is_bot(make_pr(author="renovate[bot]"))
    assert classifier.is_bot(make_pr(author="x", author_is_bot=True))
    assert not classifier.is_bot(make_pr(author="ana"))
    assert classifier.is_bot_login("wiz-1a2b3c4d5e")


def test_person_prefers_configured_name(classifier: PullRequestClassifier) -> None:
    assert classifier.person(make_pr(author="octocat")) == "Mona Octocat"
    assert classifier.person(make_pr(author="ana", author_name="Ana R.")) == "Ana R."
    assert classifier.person(make_pr(author="ana", author_name=None)) == "ana"


def test_roster_names_and_membership(classifier: PullRequestClassifier) -> None:
    assert classifier.person(make_pr(author="beto-dev", author_name="otro")) == "Beto Mejía"
    assert classifier.is_team_member("BETO-DEV")
    assert not classifier.is_team_member("externo")


@pytest.mark.parametrize(
    ("tag", "expected"),
    [
        ("v1.0.0", True),
        ("lenguaje-v2.1", True),
        ("ruta-op-v1.7.3-congelada", True),
        ("backup/pre-reconciliacion", False),
        ("respaldo/2026-11-21/rama", False),
        ("v3-entrega-handoff", False),
    ],
)
def test_release_tags(classifier: PullRequestClassifier, tag: str, expected: bool) -> None:
    assert classifier.is_release_tag(tag) is expected


def test_ai_assisted_branch(classifier: PullRequestClassifier) -> None:
    assert classifier.classify(make_pr(head_ref="cursor/fix-1")).is_ai_assisted
    assert not classifier.classify(make_pr(head_ref="feat/fix-1")).is_ai_assisted
