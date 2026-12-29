"""Ф5: карта влияния и план тестов — правила маппинга, fallback, непокрытые зоны."""

from auto_release.bot.render import composition_card
from auto_release.core.models import Manifest, RepoItem
from auto_release.orchestrator.compose import render_report
from auto_release.orchestrator.impact import build_impact, impact_gm


def _item(repo, role="app", contour="B", files=None, changelog=None):
    return RepoItem(repo=repo, role=role, contour=contour, working_branch="development",
                    head_sha="sha", has_changes=True, changed_files=files or [],
                    changelog_entries=changelog or [], version_candidate="1.0.1")


def test_gm_docs_only_skip():
    res = impact_gm(["README.md", "tests/test-cases/x.md", "tests/coverage-detail/y.md"])
    assert res["verdict"] == "SKIP"


def test_gm_mapped_sections():
    res = impact_gm(["erp/static/js/apps/full/pages/PageHome/a.tsx",
                     "erp/static/js/stores/goods/b.ts"])
    assert res["verdict"] == "sections + smoke"
    assert res["sections"] == ["goods", "home"]


def test_gm_shared_code_full_smoke():
    res = impact_gm(["erp/static/js/apps/full/pages/PageHome/a.tsx",
                     "erp/static/js/api/api-graphql-shopfront-orders.ts"])
    assert res["verdict"] == "full @smoke"
    assert res["unmapped"] == 1


def test_b_kegs_map_to_egais_suites():
    m = Manifest(created_at="t", items=[_item("fe/app-documents", files=[
        "src/features/kegs/KegSelectionCheckbox.tsx", "src/views/KegsTapsPage/TapsTab.tsx"])])
    impact = build_impact(m)
    assert impact["repos"]["fe/app-documents"]["suites"] == ["egais", "egais-alco-registers"]


def test_b_tech_cards_zone():
    m = Manifest(created_at="t", items=[_item("fe/app-documents", files=[
        "src/features/iiko-tech-cards/model.ts", "src/views/IikoTechCardsPage/X.tsx"])])
    impact = build_impact(m)
    info = impact["repos"]["fe/app-documents"]
    assert "iiko" in info["suites"]
    assert any("Технологические карты" in z for z in impact["zones"])


def test_b_counterparties_version_only_shared_libs():
    m = Manifest(created_at="t", items=[_item("fe/app-counterparties",
        files=["CHANGELOG.md", "package.json"],
        changelog=["`@fe/essentials` 3.0.19, `@fe/stores` ^2.67.47: общие сторы"])])
    impact = build_impact(m)
    info = impact["repos"]["fe/app-counterparties"]
    assert info["shared_libs"] is True
    assert info["suites"] == []
    assert "mercury" in impact["cross_app"]
    assert "etrn" in impact["cross_app"]
    assert "mercury" in impact["plan"]


def test_b_unmapped_src_fallback_smoke():
    m = Manifest(created_at="t", items=[_item("fe/app-documents", files=[
        "src/features/unknown-new-module/X.tsx"])])
    impact = build_impact(m)
    info = impact["repos"]["fe/app-documents"]
    assert "smoke" in info["suites"]
    assert info["unmapped"] == 1


def test_b_shell_configs():
    m = Manifest(created_at="t", items=[_item("fe/core-tudocs", role="shell",
                                              files=["src/configs.ts", "src/variables.ts"])])
    impact = build_impact(m)
    assert impact["repos"]["fe/core-tudocs"]["suites"] == ["shell", "smoke"]


def test_gm_verdict_in_build_impact():
    m = Manifest(created_at="t", items=[_item("tusoft/goods-manager", role="standalone",
        contour="A", files=["erp/static/js/api/x.ts"])])
    impact = build_impact(m)
    assert impact["verdict_a"] == "full @smoke"


def test_card_shows_plan_and_zones():
    m = Manifest(created_at="t", items=[
        _item("fe/app-documents", files=["src/features/iiko-tech-cards/model.ts"]),
        _item("fe/app-counterparties", files=["package.json"],
              changelog=["`@fe/stores` ^2.67.47: общие сторы"]),
    ])
    m.impact = build_impact(m)
    text = composition_card(1, m)
    assert "План тестов:" in text
    assert "Непокрыто:" in text
    assert "Технологические карты" in text


def test_report_contains_impact_section():
    m = Manifest(created_at="t", items=[_item("fe/app-documents",
                                            files=["src/features/kegs/X.tsx"])])
    m.impact = build_impact(m)
    report = render_report(m, {})
    assert "## Карта влияния и план тестов (Ф5)" in report
    assert "egais-alco-registers" in report


def test_card_a_verdict():
    m = Manifest(created_at="t", items=[_item("tusoft/goods-manager", role="standalone",
        contour="A", files=["erp/static/js/api/x.ts"])])
    m.impact = build_impact(m)
    text = composition_card(1, m)
    assert "Тесты goods-manager: full @smoke" in text


def test_legacy_manifest_without_impact():
    m = Manifest.model_validate({"created_at": "t", "items": []})
    assert m.impact == {}
    assert composition_card(1, m)  # без блока плана, не падает