"""Ф7: триаж дефектов — классификация, вердикт go/no-go, обоснования."""

from auto_release.orchestrator.triage import (
    BLOCKER,
    FLAKY,
    NEBLOCKER,
    classify_defect,
    render_triage,
    triage,
)


def _defect(section, name="тест", classname="tudocs/x.spec.ts"):
    return {"section": section, "name": name, "classname": classname, "message": "err"}


def test_smoke_failure_is_blocker():
    cls, reason = classify_defect(_defect("smoke"), ["smoke", "egais"], set())
    assert cls == BLOCKER
    assert "критичные" in reason


def test_in_plan_section_is_blocker():
    cls, _ = classify_defect(_defect("egais"), ["egais", "smoke"], set())
    assert cls == BLOCKER


def test_out_of_plan_section_is_neblocker():
    cls, _ = classify_defect(_defect("payments"), ["egais"], set())
    assert cls == NEBLOCKER


def test_retry_passed_is_flaky():
    d = _defect("egais", name="тест А")
    passed = {("tudocs/x.spec.ts", "тест А")}
    cls, reason = classify_defect(d, ["egais"], passed)
    assert cls == FLAKY
    assert "повторной" in reason


def test_verdict_no_go_on_blocker():
    report = triage([_defect("smoke"), _defect("payments")], ["egais"], set())
    assert report["verdict"] == "no-go"
    assert report["blockers"] == 1
    assert report["neblockers"] == 1


def test_verdict_go_without_blockers():
    report = triage([_defect("payments")], ["egais"], set())
    assert report["verdict"] == "go"
    assert report["neblockers"] == 1


def test_verdict_go_no_defects():
    report = triage([], ["egais"], set())
    assert report["verdict"] == "go"
    assert report["defects"] == []


def test_render_triage_lines():
    report = triage([_defect("smoke", name="вкладки аккаунта")], ["smoke"], set())
    lines = render_triage(report)
    assert "вердикт no-go" in lines[0]
    assert any("блокер" in ln and "вкладки аккаунта" in ln for ln in lines)


def test_render_empty():
    assert render_triage({}) == []
    assert render_triage(triage([], [], set())) == []
