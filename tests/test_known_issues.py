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
