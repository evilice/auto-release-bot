"""Ф4: сайд-эффекты и границы — топология оболочка→app, сквозной эффект библиотек."""

from auto_release.core.models import Manifest, RepoItem
from auto_release.orchestrator.blast import build_blast, card_blast


def _item(repo, role="app", changelog=None, has_changes=True):
    return RepoItem(repo=repo, role=role, contour="B", working_branch="development",
                    head_sha="sha", has_changes=has_changes, changelog_entries=changelog or [])


def test_app_counterparties_rebuilds_both_shells():
    m = Manifest(created_at="t", items=[_item("fe/app-counterparties")])
    blast = build_blast(m)
    assert blast["repos"]["fe/app-counterparties"]["downstream"] == [
        "fe/core-tudocs", "fe/core-goods-manager-external"]
    assert blast["shells_rebuilt"] == ["fe/core-goods-manager-external", "fe/core-tudocs"]


def test_app_products_rebuilds_only_gme():
    m = Manifest(created_at="t", items=[_item("fe/app-products")])
    blast = build_blast(m)
    assert blast["repos"]["fe/app-products"]["downstream"] == ["fe/core-goods-manager-external"]


def test_shared_lib_cross_app():
    m = Manifest(created_at="t", items=[_item("fe/app-counterparties",
        changelog=["`@fe/stores` ^2.67.47: общие сторы"])])
    m.dependencies = {
        "fe/app-counterparties": {"@fe/stores": "^2.67.47"},
        "fe/app-documents": {"@fe/stores": "^2.67.47"},
        "fe/app-edo": {"@fe/stores": "^2.67.47"},
    }
    blast = build_blast(m)
    assert blast["shared_libs"] == ["@fe/stores"]
    assert blast["cross_app"] == ["fe/app-documents", "fe/app-edo"]
    assert "fe/core-tudocs" in blast["shells_rebuilt"]


def test_shell_change_no_downstream():
    m = Manifest(created_at="t", items=[_item("fe/core-tudocs", role="shell")])
    blast = build_blast(m)
    assert blast["repos"]["fe/core-tudocs"]["downstream"] == []
    assert blast["shells_rebuilt"] == ["fe/core-tudocs"]


def test_products_separation():
    m = Manifest(created_at="t", items=[_item("fe/app-products"), _item("fe/app-edo")])
    blast = build_blast(m)
    assert blast["products"]["gme"] == ["fe/app-edo", "fe/app-products"]
    assert blast["products"]["tudocs"] == ["fe/app-edo"]


def test_card_blast_compact():
    m = Manifest(created_at="t", items=[_item("fe/app-counterparties")])
    lines = card_blast(build_blast(m))
    assert any("Пересборка оболочек" in line for line in lines)
