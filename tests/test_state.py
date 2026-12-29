from itertools import pairwise

from auto_release.core.state import ReleaseState, can_transition


def test_happy_path_m2():
    path = [
        ReleaseState.DRAFT, ReleaseState.SYNCING, ReleaseState.COMPOSING,
        ReleaseState.AWAITING_APPROVAL, ReleaseState.APPROVED, ReleaseState.EXECUTING,
        ReleaseState.VERIFYING, ReleaseState.RELEASED,
    ]
    for a, b in pairwise(path):
        assert can_transition(a, b), f"{a} → {b}"


def test_approval_branches():
    assert can_transition(ReleaseState.AWAITING_APPROVAL, ReleaseState.POSTPONED)
    assert can_transition(ReleaseState.AWAITING_APPROVAL, ReleaseState.CANCELLED)
    assert not can_transition(ReleaseState.RELEASED, ReleaseState.APPROVED)
    assert not can_transition(ReleaseState.CANCELLED, ReleaseState.EXECUTING)


def test_incident_recovery():
    assert can_transition(ReleaseState.EXECUTING, ReleaseState.INCIDENT)
    assert can_transition(ReleaseState.INCIDENT, ReleaseState.EXECUTING)
    assert can_transition(ReleaseState.INCIDENT, ReleaseState.ABORTED)


def test_gate_block_and_abort():
    assert can_transition(ReleaseState.COMPOSING, ReleaseState.BLOCKED)
    assert can_transition(ReleaseState.AWAITING_APPROVAL, ReleaseState.BLOCKED)
    for s in (ReleaseState.AWAITING_APPROVAL, ReleaseState.APPROVED,
              ReleaseState.EXECUTING, ReleaseState.VERIFYING):
        assert can_transition(s, ReleaseState.ABORTED), s
    assert not can_transition(ReleaseState.BLOCKED, ReleaseState.EXECUTING)


def test_full_cycle_path():
    path = [
        ReleaseState.COMPOSING, ReleaseState.COMPLETENESS, ReleaseState.IMPACT,
        ReleaseState.TEST_PLAN, ReleaseState.TESTING, ReleaseState.TRIAGE,
        ReleaseState.AWAITING_APPROVAL,
    ]
    for a, b in pairwise(path):
        assert can_transition(a, b), f"{a} → {b}"
    assert can_transition(ReleaseState.TRIAGE, ReleaseState.BLOCKED)
