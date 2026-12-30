from auto_release.bot.render import composition_card, history_text, released_text
from auto_release.core.models import CommitInfo, Manifest, RepoItem


def _manifest() -> Manifest:
    return Manifest(created_at="2026-12-29T12:00:00+00:00", items=[
        RepoItem(repo="fe/app-documents", role="app", contour="B",
                 working_branch="development", has_changes=True,
                 version_current="1.11.29", version_candidate="1.11.30",
                 commits=[CommitInfo(sha="a" * 40, title="feat: x (#77938641)")],
                 card_ids=["77938641"], gate_status="success"),
        RepoItem(repo="fe/app-reports", role="app", contour="B",
                 working_branch="development", has_changes=False),
    ])


def test_composition_card():
    text = composition_card(7, _manifest())
    assert "Релиз #7" in text
    assert "fe/app-documents: 1.11.29 → 1.11.30" in text
    assert "Без изменений: fe/app-reports" in text
    assert "Рекомендация:" in text
    assert len(text) <= 4000


def test_released_simulation_label():
    text = released_text(7, _manifest(), simulation=True, steps=14)
    assert "СИМУЛЯЦИЯ" in text
    assert "1.11.30" in text


def test_history():
    text = history_text([{"id": 7, "status": "released", "simulation": True,
                          "created_at": "2026-12-29T12:00:00+00:00"}])
    assert "#7 — released (симуляция)" in text
    assert history_text([]) == "История релизов пуста."
