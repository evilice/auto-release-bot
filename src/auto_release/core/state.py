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
