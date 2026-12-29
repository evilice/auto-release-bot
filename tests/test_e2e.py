"""Ф6: прогон e2e в CI fe/qa-e2e — триггер, ожидание, вердикты, стоп волны."""

import pytest

from auto_release.core.models import Manifest, RepoItem
from auto_release.orchestrator.e2e import E2E_REPO, E2E_STEP, E2eError, E2eRunner
from auto_release.orchestrator.runner import WaveRunner
from auto_release.orchestrator.wave import plan_wave


class FakeE2eClient:
    def __init__(self, statuses=None, summaries=None):
        self.created = []
        self.statuses = statuses or {}
        self.summaries = summaries or {}

    def create_pipeline(self, fp, ref, variables=None):
        pid = 100 + len(self.created)
        self.created.append((fp, ref, variables))
        return {"id": pid}

    def pipeline(self, fp, pid):
        return {"status": self.statuses.get(pid, "success")}

    def test_report_summary(self, fp, pid):
        return self.summaries.get(
            pid, {"total": 5, "success": 5, "failed": 0, "skipped": 0, "error": 0})


def _manifest(plan):
    m = Manifest(created_at="t", items=[RepoItem(
        repo="fe/app-documents", role="app", contour="B", working_branch="development",
        head_sha="sha", has_changes=True, changed_files=["src/features/kegs/X.tsx"],
        version_candidate="1.11.30")])
    m.impact = {"plan": plan} if plan else {}
    return m


def test_plan_wave_prepends_e2e_step():
    steps = plan_wave(_manifest(["egais", "smoke"]), contour="B")
    assert steps[0] == {"repo": "*", "step": E2E_STEP}
    assert steps[1]["step"] == "релизный коммит"


def test_plan_wave_legacy_without_impact():
    steps = plan_wave(_manifest([]), contour="B")
    assert all(s["step"] != E2E_STEP for s in steps)


def test_trigger_dry_run_no_writes():
    client = FakeE2eClient()
    runner = E2eRunner(client, dry_run=True)
    runner.run(["egais", "smoke"])
    assert client.created == []
    assert runner.results == {}


def test_trigger_real_one_pipeline_per_section():
    client = FakeE2eClient()
    runner = E2eRunner(client, dry_run=False, poll_seconds=0)
    runner.run(["egais", "smoke"])
    assert len(client.created) == 2
    fp, ref, variables = client.created[0]
    assert fp == E2E_REPO
    assert ref == "development"
    assert variables["RUN_E2E"] == "true"
    assert variables["E2E_PRODUCTS"] == "tudocs"
    assert variables["E2E_TEST_SECTION"] == "egais"
    assert variables["E2E_ENVIRONMENT"] == "develop"
    assert runner.results["egais"]["verdict"] == "passed"
    assert runner.results["smoke"]["verdict"] == "passed"


def test_red_section_stops_wave():
    client = FakeE2eClient(summaries={
        100: {"total": 8, "success": 6, "failed": 2, "skipped": 0, "error": 0}})
    runner = WaveRunner(client, None, dry_run=False)
    runner.impact = {"plan": ["egais"]}
    with pytest.raises(E2eError, match="egais"):
        runner.run_step("*", E2E_STEP)


def test_zero_tests_is_red():
    client = FakeE2eClient(summaries={
        100: {"total": 0, "success": 0, "failed": 0, "skipped": 0, "error": 0}})
    runner = E2eRunner(client, dry_run=False, poll_seconds=0)
    with pytest.raises(E2eError):
        runner.run(["egais"])


def test_budget_timeout():
    client = FakeE2eClient(statuses={100: "running"})
    runner = E2eRunner(client, dry_run=False, poll_seconds=0, budget_seconds=0)
    with pytest.raises(E2eError, match="бюджет"):
        runner.run(["egais"])


def test_heartbeat_called_while_waiting():
    client = FakeE2eClient()
    beats = []
    runner = E2eRunner(client, dry_run=False, poll_seconds=0,
                       heartbeat=lambda: beats.append(1))
    runner.run(["egais"])
    assert beats


def test_runner_dry_run_e2e_step_no_writes():
    client = FakeE2eClient()
    runner = WaveRunner(client, None, dry_run=True)
    runner.impact = {"plan": ["egais", "smoke"]}
    runner.run_step("*", E2E_STEP)
    assert client.created == []
    assert runner.e2e_results == {}


def test_runner_empty_plan_skips_e2e():
    client = FakeE2eClient()
    runner = WaveRunner(client, None, dry_run=False)
    runner.impact = {}
    runner.run_step("*", E2E_STEP)
    assert client.created == []
