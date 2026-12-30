"""Ф7: реестр известных дефектов — матч, срок действия, влияние на вердикт."""

from datetime import date

from auto_release.orchestrator.known_issues import match_known_issue
from auto_release.orchestrator.triage import KNOWN, triage


def _account_defect(section="smoke"):
    return {"section": section,
            "classname": "tudocs/subscriptions/billing/account-tabs.spec.ts",
            "name": "tudocs · Аккаунт › @smoke /account открывает вкладку «Мои подписки»",
            "message": "account-account-view-tabs not found"}


def test_account_tabs_matches_known_issue():
    issue = match_known_issue(_account_defect(), today=date(2026, 12, 30))
    assert issue is not None
    assert issue["card"] == "73577689"


def test_known_issue_does_not_block():
    report = triage([_account_defect()], ["smoke"], set(), today=date(2026, 12, 30))
    assert report["verdict"] == "go"
    assert report["known"] == 1
    assert report["blockers"] == 0
    assert report["defects"][0]["class"] == KNOWN
    assert "73577689" in report["defects"][0]["reason"]


def test_expired_known_issue_is_blocker_again():
    report = triage([_account_defect()], ["smoke"], set(), today=date(2027, 2, 1))
    assert report["verdict"] == "no-go"
    assert report["blockers"] == 1
    assert report["known"] == 0


def test_non_matching_defect_not_known():
    d = {"section": "smoke", "classname": "tudocs/other.spec.ts", "name": "другой тест"}
    assert match_known_issue(d, today=date(2026, 12, 30)) is None


def test_known_plus_real_blocker_is_no_go():
    real = {"section": "egais", "classname": "tudocs/kegs.spec.ts", "name": "кеги"}
    report = triage([_account_defect(), real], ["smoke", "egais"], set(),
                    today=date(2026, 12, 30))
    assert report["verdict"] == "no-go"
    assert report["known"] == 1
    assert report["blockers"] == 1


# Реальные 7 блокеров smoke fe/qa-e2e #88888 (classname/name из test_report).
_SMOKE_88888 = [
    ("tudocs/egais-mapping/filters.spec.ts",
     "ЕГАИС · Сопоставление: фильтры › @smoke TC_TUDOCS_051: вкладки статуса"),
    ("tudocs/counterparties/registry.spec.ts",
     "tudocs · Контрагенты — реестр (TC_TUDOCS_651, 652) › @smoke колонки реестра"),
    ("tudocs/counterparties/provider-rebase.spec.ts",
     "tudocs · Контрагенты — режим REBASE (TC_TUDOCS_667) › @smoke справочник из Toka"),
    ("tudocs/settings/structure-drawers.spec.ts",
     "tudocs · Настройки › @smoke кнопка «Торговая точка» открывает пустую карточку"),
    ("tudocs/home/redesign-home-smoke.spec.ts",
     "tudocs · redesign-2 · главная › @smoke главная монтируется: aurora, плитки"),
    ("tudocs/home/home-page.spec.ts",
     "tudocs · Главная страница › @smoke быстрые переходы: плитки ТУ ДОКС в порядке"),
    ("tudocs/integrations/redesign-cards-smoke.spec.ts",
     "tudocs · redesign-2 · integrations › @smoke карточки: статус у названия"),
]


def test_all_seven_smoke_blockers_are_known():
    for classname, name in _SMOKE_88888:
        defect = {"section": "smoke", "classname": classname, "name": name}
        issue = match_known_issue(defect, today=date(2026, 12, 30))
        assert issue is not None, f"не зарегистрирован: {classname}"


def test_seven_smoke_blockers_triage_go():
    defects = [{"section": "smoke", "classname": c, "name": n}
               for c, n in _SMOKE_88888]
    report = triage(defects, ["smoke"], set(), today=date(2026, 12, 30))
    assert report["verdict"] == "go"
    assert report["known"] == 7
    assert report["blockers"] == 0
