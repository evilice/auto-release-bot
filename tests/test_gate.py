from auto_release.orchestrator.compose import select_gate


def _p(source: str, ref: str, status: str, pid: int) -> dict:
    return {"id": pid, "source": source, "ref": ref, "status": status, "web_url": f"u{pid}"}


def test_gate_skips_nightly_schedule():
    pipelines = [
        _p("schedule", "develop", "failed", 3),
        _p("push", "develop", "success", 2),
        _p("push", "develop", "failed", 1),
    ]
    assert select_gate(pipelines, "develop")["id"] == 2


def test_gate_none_when_no_push():
    assert select_gate([_p("schedule", "develop", "success", 3)], "develop") is None
    assert select_gate([], "develop") is None


def test_gate_respects_ref():
    pipelines = [_p("push", "feature-x", "success", 5), _p("push", "develop", "failed", 4)]
    assert select_gate(pipelines, "develop")["id"] == 4
