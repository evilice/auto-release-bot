from enum import StrEnum


class ReleaseState(StrEnum):
    """Состояния релиза (docs/architecture.md, цикл Ф0–Ф11)."""

    DRAFT = "draft"
    SYNCING = "syncing"
    COMPOSING = "composing"
    COMPLETENESS = "completeness"
    IMPACT = "impact"
    TEST_PLAN = "test_plan"
    TESTING = "testing"
    TRIAGE = "triage"
    BLOCKED = "blocked"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    NOTIFYING = "notifying"
    ARCHIVING = "archiving"
    RELEASED = "released"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"
    INCIDENT = "incident"
    ABORTED = "aborted"


TERMINAL = {
    ReleaseState.RELEASED,
    ReleaseState.POSTPONED,
    ReleaseState.CANCELLED,
    ReleaseState.ABORTED,
    ReleaseState.BLOCKED,
}

TRANSITIONS: dict[ReleaseState, set[ReleaseState]] = {
    ReleaseState.DRAFT: {ReleaseState.SYNCING, ReleaseState.CANCELLED},
    ReleaseState.SYNCING: {ReleaseState.COMPOSING, ReleaseState.INCIDENT},
    ReleaseState.COMPOSING: {
        ReleaseState.COMPLETENESS,
        ReleaseState.AWAITING_APPROVAL,  # упрощённый режим M2: gate из CI
        ReleaseState.BLOCKED,  # строгий gate (D-016): красный/отсутствует
        ReleaseState.INCIDENT,
        ReleaseState.ABORTED,
    },
    ReleaseState.COMPLETENESS: {ReleaseState.IMPACT, ReleaseState.INCIDENT},
    ReleaseState.IMPACT: {ReleaseState.TEST_PLAN, ReleaseState.INCIDENT},
    ReleaseState.TEST_PLAN: {ReleaseState.TESTING, ReleaseState.INCIDENT},
    ReleaseState.TESTING: {ReleaseState.TRIAGE, ReleaseState.INCIDENT},
    ReleaseState.TRIAGE: {
        ReleaseState.AWAITING_APPROVAL,
        ReleaseState.BLOCKED,
        ReleaseState.INCIDENT,
    },
    ReleaseState.AWAITING_APPROVAL: {
        ReleaseState.APPROVED,
        ReleaseState.POSTPONED,
        ReleaseState.CANCELLED,
        ReleaseState.BLOCKED,  # ре-валидация на approve: головы ушли / gate покраснел
        ReleaseState.ABORTED,
    },
    ReleaseState.APPROVED: {ReleaseState.EXECUTING, ReleaseState.INCIDENT, ReleaseState.ABORTED},
    ReleaseState.EXECUTING: {ReleaseState.VERIFYING, ReleaseState.INCIDENT, ReleaseState.ABORTED},
    ReleaseState.VERIFYING: {
        ReleaseState.NOTIFYING,
        ReleaseState.RELEASED,  # упрощённый режим M2: симуляция
        ReleaseState.INCIDENT,
        ReleaseState.ABORTED,
    },
    ReleaseState.NOTIFYING: {ReleaseState.ARCHIVING, ReleaseState.INCIDENT, ReleaseState.ABORTED},
    ReleaseState.ARCHIVING: {ReleaseState.RELEASED, ReleaseState.INCIDENT, ReleaseState.ABORTED},
    ReleaseState.INCIDENT: {
        ReleaseState.EXECUTING,  # retry
        ReleaseState.ABORTED,
        ReleaseState.RELEASED,  # rollback завершён
    },
}


def can_transition(current: ReleaseState, target: ReleaseState) -> bool:
    return target in TRANSITIONS.get(current, set())
