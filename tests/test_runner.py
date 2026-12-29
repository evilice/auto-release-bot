"""Учебные сценарии волны (M3): стоп-правила release-prod на фейках, без прод-репо.

Сценарии: need_rebase, push отклонён, коллизия тега, идемпотентность тега,
dry-run без записей, полная волна с фейками. Красный gate — в test_executor.
"""

import pytest
from fakes import FakeHttp

from auto_release.core.models import Manifest, RepoItem
from auto_release.orchestrator.gitops import FakeGitOps
from auto_release.orchestrator.release import ReleaseStop
from auto_release.orchestrator.runner import WaveRunner


class FakeClient:
    def __init__(self):
        self.writes = []
        self.mr_state = "merged"
        self.merge_status = "mergeable"
        self.merge_commit_sha = None
        self.head = "relsha"
        self.method = "ff"
        self.tag = None
        self.job_status = "success"

    def open_merge_requests(self, *a):
        return []

    def create_merge_request(self, *a):
        self.writes.append("create_mr")
        return {"iid": 1}

    def update_merge_request(self, *a, **k):
        self.writes.append("update_mr")
        return {}

    def get_merge_request(self, *a):
        return {"state": self.mr_state, "diff_refs": {"head_sha": self.head},
                "merge_commit_sha": self.merge_commit_sha,
                "detailed_merge_status": self.merge_status}

    def accept_merge_request(self, *a):
        self.writes.append("accept")
        return {}

    def branch_head(self, fp, branch):
        return {"commit": {"id": self.head}}

    def project(self, fp):
        return {"merge_method": self.method}

    def get_tag(self, fp, tag):
        return self.tag

    def pipelines_for_ref(self, fp, ref):
        return [{"id": 10, "sha": self.head, "status": "success"}]

    def pipeline_jobs(self, fp, pid):
        return [{"name": n, "status": self.job_status}
                for n in ("deploy-prod", "tag-build", "build-prod", "smoke-test")]


class StrictClient(FakeClient):
    """Любая write-операция — ошибка (dry-run не должен их вызывать)."""

    def create_merge_request(self, *a):
        raise AssertionError("dry-run создал MR")

    def accept_merge_request(self, *a):
        raise AssertionError("dry-run сделал merge")

    def update_merge_request(self, *a, **k):
        raise AssertionError("dry-run обновил MR")


def _manifest():
    return Manifest(created_at="2026-12-29T00:00:00+00:00", items=[
        RepoItem(repo="fe/app-edo", role="app", contour="B", working_branch="development",
                 head_sha="relsha", version_candidate="0.7.46", has_changes=True),
        RepoItem(repo="fe/core-tudocs", role="shell", contour="B", working_branch="development",
                 head_sha="relsha", version_candidate="0.7.12", has_changes=True),
    ])


def _runner(client, git, dry_run=False, http=None):
    r = WaveRunner(client, git, dry_run=dry_run, poll_seconds=0, budget_seconds=5,
                   http_factory=(lambda: http) if http else FakeHttp)
    r.items = {i.repo: i for i in _manifest().with_changes}
    return r


def test_need_rebase_stops_without_merge():
    client = FakeClient()
    client.merge_status = "need_rebase"
    git = FakeGitOps()
    r = _runner(client, git)
    r.run_step("fe/app-edo", "MR")
    with pytest.raises(ReleaseStop, match="need_rebase"):
        r.run_step("fe/app-edo", "merge")
    assert "accept" not in client.writes
    assert not any(c.startswith("tag:") for c in git.calls)


def test_push_rejected_stops():
    git = FakeGitOps(fail={"fe/app-edo": {"push"}})
    r = _runner(FakeClient(), git)
    with pytest.raises(ReleaseStop, match="non-ff"):
        r.run_step("fe/app-edo", "push")


def test_tag_collision_stops():
    client = FakeClient()
    client.tag = {"commit": {"id": "othersha"}}
    git = FakeGitOps()
    r = _runner(client, git)
    r.ctx["fe/app-edo"] = {"merge_sha": "relsha"}
    with pytest.raises(ReleaseStop, match="другом SHA"):
        r.run_step("fe/app-edo", "тег")
    assert not any(c.startswith("tag:") for c in git.calls)


def test_tag_same_sha_idempotent():
    client = FakeClient()
    client.tag = {"commit": {"id": "relsha"}}
    r = _runner(client, FakeGitOps())
    r.ctx["fe/app-edo"] = {"merge_sha": "relsha"}
    r.run_step("fe/app-edo", "тег")  # не должно поднять стоп


def test_dry_run_makes_no_writes():
    r = _runner(StrictClient(), FakeGitOps(), dry_run=True)
    result = r.run(_manifest(), "B")
    assert result["dry_run"] is True
    assert result["steps"] > 0


def test_full_wave_real_with_fakes():
    client = FakeClient()
    git = FakeGitOps()
    r = _runner(client, git, dry_run=False)
    result = r.run(_manifest(), "B")
    assert result["steps"] > 0
    assert "commit:fe/app-edo" in git.calls
    assert "tag:fe/app-edo" in git.calls
    assert "commit:fe/core-tudocs" in git.calls
    assert "create_mr" in client.writes
    # app-и раньше оболочки
    assert git.calls.index("tag:fe/app-edo") < git.calls.index("commit:fe/core-tudocs")


def test_failed_build_stops():
    client = FakeClient()
    client.job_status = "failed"
    r = _runner(client, FakeGitOps())
    with pytest.raises(ReleaseStop, match="failed"):
        r.run_step("fe/app-edo", "deploy-prod")


def test_module_verify_unavailable_stops():
    r = _runner(FakeClient(), FakeGitOps(), http=FakeHttp(module_status=404))
    with pytest.raises(ReleaseStop, match="недоступен"):
        r.run_step("fe/app-edo", "verify")


def test_live_bundle_ok():
    r = _runner(FakeClient(), FakeGitOps())
    r.run_step("fe/core-tudocs", "проверка живого бандла")


def test_live_bundle_mismatch_stops():
    http = FakeHttp(links={"APP_LINK_EDO": "/apps/app-edo/v0.7.45/module.js"})
    r = _runner(FakeClient(), FakeGitOps(), http=http)
    with pytest.raises(ReleaseStop, match="живой бандл не подтверждает"):
        r.run_step("fe/core-tudocs", "проверка живого бандла")
    # кеш: перечитал бандл хотя бы дважды
    assert sum(u.endswith("index-abc.js") for u in http.requests) >= 2