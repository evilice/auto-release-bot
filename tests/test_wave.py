from auto_release.core.models import Manifest, RepoItem
from auto_release.orchestrator.wave import plan_wave, simulate_wave, steps_for


def _item(repo: str, role: str, contour: str) -> RepoItem:
    return RepoItem(repo=repo, role=role, contour=contour,
                    working_branch="development", has_changes=True)


def _manifest() -> Manifest:
    return Manifest(created_at="2026-12-29T00:00:00+00:00", items=[
        _item("fe/core-tudocs", "shell", "B"),
        _item("fe/app-edo", "app", "B"),
        _item("tusoft/goods-manager", "standalone", "A"),
        _item("fe/app-documents", "app", "B"),
    ])


def test_plan_order_standalone_apps_wait_shells():
    repos = [s["repo"] for s in plan_wave(_manifest())]
    assert repos[0] == "tusoft/goods-manager"
    last_app = max(i for i, r in enumerate(repos) if r.startswith("fe/app-"))
    assert repos.index("*") > last_app
    assert repos.index("fe/core-tudocs") > repos.index("*")


def test_plan_contour_filter_a():
    steps = plan_wave(_manifest(), contour="A")
    assert {s["repo"] for s in steps} == {"tusoft/goods-manager"}
    assert len(steps) == len(steps_for("standalone"))


def test_simulate_marks_mode():
    trace = simulate_wave(_manifest())
    assert all(s["mode"] == "simulation" for s in trace)
    assert len(trace) == len(plan_wave(_manifest()))
