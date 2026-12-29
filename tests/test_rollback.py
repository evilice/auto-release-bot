"""Учебные сценарии отката модуля (M3): фейки, без прод-репо и без сети.

Сценарии: dry-run без записей, валидация версии/тега/оболочки, play с
APP_NAME + ROLLBACK_VERSION (vX.Y.Z), бэкап index.html, сбой джобы,
расхождение живого бандла после отката.
"""

import json

import pytest
from fakes import FakeHttp

from auto_release.orchestrator.release import ReleaseStop
from auto_release.orchestrator.rollback import RollbackRunner


class FakeClient:
    def __init__(self):
        self.writes = []
        self.tag = {"commit": {"id": "oldsha"}}
        self.job_status = "manual"
        self.fail_after_play = False
        self.manual_job = True

    def get_tag(self, fp, tag):
        return self.tag

    def pipelines(self, fp):
        return [{"id": 100}]

    def pipeline_jobs(self, fp, pid):
        if not self.manual_job:
            return []
        return [{"id": 7, "name": "rollback-module", "status": self.job_status}]

    def pipelines_for_ref(self, fp, ref):
        return [{"id": 101, "status": "success"}]

    def play_job(self, fp, job_id, variables=None):
        self.writes.append(("play", job_id, variables))
        self.job_status = "failed" if self.fail_after_play else "success"
        return {}


def _runner(client, tmp_path, dry_run=False, http=None):
    return RollbackRunner(client, dry_run=dry_run, poll_seconds=0, budget_seconds=5,
                          backups_dir=str(tmp_path / "backups"),
                          http_factory=(lambda: http) if http else FakeHttp)


def test_dry_run_makes_no_writes(tmp_path):
    client = FakeClient()
    r = _runner(client, tmp_path, dry_run=True)
    res = r.execute("fe/core-tudocs", "app-edo", "v0.7.45")
    assert res["dry_run"] is True
    assert client.writes == []


def test_version_without_v_stops(tmp_path):
    r = _runner(FakeClient(), tmp_path)
    with pytest.raises(ReleaseStop, match="vX.Y.Z"):
        r.execute("fe/core-tudocs", "app-edo", "0.7.45")


def test_prerelease_version_stops(tmp_path):
    r = _runner(FakeClient(), tmp_path)
    with pytest.raises(ReleaseStop, match="vX.Y.Z"):
        r.execute("fe/core-tudocs", "app-edo", "v0.7.46-rc.1")


def test_missing_tag_stops(tmp_path):
    client = FakeClient()
    client.tag = None
    r = _runner(client, tmp_path)
    with pytest.raises(ReleaseStop, match="не существует"):
        r.execute("fe/core-tudocs", "app-edo", "v0.7.45")
    assert client.writes == []


def test_unknown_shell_stops(tmp_path):
    r = _runner(FakeClient(), tmp_path)
    with pytest.raises(ReleaseStop, match="не оболочка"):
        r.execute("fe/app-edo", "app-edo", "v0.7.45")


def test_unknown_app_stops(tmp_path):
    r = _runner(FakeClient(), tmp_path)
    with pytest.raises(ReleaseStop, match="не app"):
        r.execute("fe/core-tudocs", "app-unknown", "v0.7.45")


def test_no_manual_job_stops(tmp_path):
    client = FakeClient()
    client.manual_job = False
    r = _runner(client, tmp_path)
    with pytest.raises(ReleaseStop, match="не найдена"):
        r.execute("fe/core-tudocs", "app-edo", "v0.7.45")
    assert client.writes == []


def test_real_rollback_plays_with_vars_and_backs_up(tmp_path):
    client = FakeClient()
    http = FakeHttp(links={"APP_LINK_EDO": "/apps/app-edo/v0.7.45/module.js"})
    r = _runner(client, tmp_path, http=http)
    res = r.execute("fe/core-tudocs", "app-edo", "v0.7.45")
    assert client.writes == [("play", 7, {"APP_NAME": "app-edo",
                                          "ROLLBACK_VERSION": "v0.7.45"})]
    backup = res["backup"]
    assert backup["previous_link"] == "/apps/app-edo/v0.7.45/module.js"
    d = tmp_path / "backups" / "core-tudocs" / backup["taken_at"]
    assert (d / "index.html").exists()
    meta = json.loads((d / "meta.json").read_text())
    assert meta["app"] == "app-edo"
    assert meta["shell"] == "fe/core-tudocs"


def test_failed_rollback_job_stops(tmp_path):
    client = FakeClient()
    client.fail_after_play = True
    r = _runner(client, tmp_path)
    with pytest.raises(ReleaseStop, match="rollback-module=failed"):
        r.execute("fe/core-tudocs", "app-edo", "v0.7.45")


def test_live_bundle_mismatch_after_rollback_stops(tmp_path):
    client = FakeClient()
    http = FakeHttp(links={"APP_LINK_EDO": "/apps/app-edo/v0.7.46/module.js"})
    r = _runner(client, tmp_path, http=http)
    with pytest.raises(ReleaseStop, match="живой бандл после отката"):
        r.execute("fe/core-tudocs", "app-edo", "v0.7.45")