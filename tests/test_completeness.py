"""Ф3: полнота — покрытие карточек, CHANGELOG↔коммиты, доставка версий библиотек."""

from auto_release.core.models import CommitInfo, Manifest, RepoItem
from auto_release.orchestrator.completeness import build_completeness, card_completeness


def _item(repo, cards=None, changelog=None, commits=None, has_changes=True):
    return RepoItem(repo=repo, role="app", contour="B", working_branch="development",
                    head_sha="sha", has_changes=has_changes, card_ids=cards or [],
                    changelog_entries=changelog or [], commits=commits or [])


def test_multi_repo_card():
    m = Manifest(created_at="t", items=[
        _item("fe/app-counterparties", cards=["70000111"]),
        _item("fe/app-documents", cards=["70000111"]),
    ])
    c = build_completeness(m)
    assert c["cards"]["70000111"]["multi_repo"] is True
    assert c["cards"]["70000111"]["repos"] == ["fe/app-counterparties", "fe/app-documents"]


def test_changelog_without_commits_gap():
    m = Manifest(created_at="t", items=[_item("fe/app-documents",
        changelog=["- фикс #70000222"], commits=[])])
    c = build_completeness(m)
    assert {"repo": "fe/app-documents", "card": "70000222"} in c["changelog_gaps"]
    assert c["verdict"] == "есть пробелы"


def test_commit_without_changelog_gap():
    m = Manifest(created_at="t", items=[_item("fe/app-documents",
        changelog=[], commits=[CommitInfo(sha="s", title="fix #70000333",
                                          card_ids=["70000333"])])])
    c = build_completeness(m)
    assert {"repo": "fe/app-documents", "card": "70000333"} in c["commit_gaps"]


def test_version_delivery_lagging():
    m = Manifest(created_at="t", items=[_item("fe/app-counterparties")])
    m.dependencies = {
        "fe/app-counterparties": {"@fe/stores": "^2.67.47"},
        "fe/app-documents": {"@fe/stores": "^2.66.0"},
    }
    c = build_completeness(m)
    vd = c["version_delivery"][0]
    assert vd["lib"] == "@fe/stores"
    assert vd["lagging"] == ["fe/app-documents"]


def test_full_completeness():
    m = Manifest(created_at="t", items=[_item("fe/app-documents",
        changelog=["- фикс #70000444"],
        commits=[CommitInfo(sha="s", title="fix #70000444", card_ids=["70000444"])])])
    c = build_completeness(m)
    assert c["verdict"] == "полный"
    assert c["gaps"] == 0


def test_card_completeness_notes():
    m = Manifest(created_at="t", items=[_item("fe/app-documents",
        changelog=["- фикс #70000555"], commits=[])])
    lines = card_completeness(build_completeness(m))
    assert lines[0] == "Полнота: есть пробелы"
    assert any("#70000555" in line for line in lines)
