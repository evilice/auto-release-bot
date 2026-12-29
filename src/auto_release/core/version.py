"""Semver-кандидаты и детект уже подготовленного релизного коммита."""

import re

RELEASE_COMMIT_RE = re.compile(r"^chore:\s*release\s+v?(\d+\.\d+\.\d+)\s*$", re.IGNORECASE)
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def next_patch(version: str) -> str:
    m = SEMVER_RE.match(version.strip())
    if not m:
        raise ValueError(f"не semver: {version!r}")
    major, minor, patch = (int(x) for x in m.groups())
    return f"{major}.{minor}.{patch + 1}"


def prepared_release_version(commit_title: str) -> str | None:
    """Если голова рабочей ветки — уже подготовленный `chore: release vX.Y.Z`,
    повторный bump не делается (правило скилла release-prod)."""
    m = RELEASE_COMMIT_RE.match(commit_title.strip())
    return m.group(1) if m else None
