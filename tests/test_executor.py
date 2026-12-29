from auto_release.core.models import RepoItem
from auto_release.core.registry import RepoSpec
from auto_release.orchestrator.executor import (
    _concrete_steps,
    preconditions,
    render_dry_run,
)

SPEC = RepoSpec("fe/app-edo", "app-edo", "app", "development", "B", "prod/v1")


class FakeClient:
    def __init__(self, tags=None, head="abc123", method="ff"):
        self._tags = tags or []
        self._head = head
        self._method = method

    def tags(self, full_path, per_page=30):
        return self._tags

    def branch_head(self, full_path, branch):
        return {"commit": {"id": self._head}}

    def project(self, full_path):
        return {"merge_method": self._method}


def _item(**kw) -> RepoItem:
    base = {"repo": "fe/app-edo", "role": "app", "contour": "B",
            "working_branch": "development", "head_sha": "abc123",
            "gate_status": "success", "version_candidate": "1.2.3"}
    base.update(kw)
    return RepoItem(**base)


def _checks_map(checks):
    return {c["check"]: c["ok"] for c in checks}


def test_preconditions_all_ok(tmp_path):
    checks = preconditions(SPEC, _item(), FakeClient(), str(tmp_path))
    assert all(c["ok"] for c in checks)


def test_preconditions_tag_collision(tmp_path):
    client = FakeClient(tags=[{"name": "v1.2.3", "commit": {"id": "deadbeef"}}])
    checks = _checks_map(preconditions(SPEC, _item(), client, str(tmp_path)))
    assert checks["тег не занят (коллизия)"] is False


def test_preconditions_stale_head(tmp_path):
    client = FakeClient(head="different")
    checks = _checks_map(preconditions(SPEC, _item(), client, str(tmp_path)))
    assert checks["голова не устарела (re-валидация)"] is False


def test_preconditions_gate_not_success(tmp_path):
    checks = _checks_map(preconditions(SPEC, _item(gate_status="failed"),
                                       FakeClient(), str(tmp_path)))
    assert checks["gate success (D-016)"] is False


def test_preconditions_prerelease(tmp_path):
    checks = _checks_map(preconditions(SPEC, _item(version_candidate="1.2.3-rc.1"),
                                       FakeClient(), str(tmp_path)))
    assert checks["не prerelease (-rc и т.п.)"] is False


def test_concrete_steps_app():
    ops = [s["op"] for s in _concrete_steps(SPEC, _item())]
    assert ops == ["commit", "push", "mr", "merge", "tag", "wait", "verify"]


def test_concrete_steps_shell():
    spec = RepoSpec("fe/core-tudocs", "core-tudocs", "shell", "development", "B", "prod/v1")
    steps = _concrete_steps(spec, _item(repo="fe/core-tudocs", role="shell"))
    assert any("smoke-test" in s["detail"] for s in steps)
    assert any("живой бандл" in s["detail"] for s in steps)


def test_concrete_steps_standalone():
    spec = RepoSpec("tusoft/goods-manager", "goods-manager", "standalone", "develop", "A")
    ops = [s["op"] for s in _concrete_steps(spec, _item(repo="tusoft/goods-manager",
                                                        role="standalone", contour="A"))]
    assert "play" in ops  # manual deploy:prod


def test_render_dry_run_go_and_stop():
    go = render_dry_run({"contour": "B", "repos": [], "blockers": [],
                         "wave_order": [], "go": True})
    assert "GO" in go
    stop = render_dry_run({"contour": "B", "repos": [], "blockers": ["x: тег занят"],
                           "wave_order": [], "go": False})
    assert "STOP" in stop and "тег занят" in stop