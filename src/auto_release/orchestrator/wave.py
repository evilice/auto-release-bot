"""Симуляция волны (M2): лог шагов без исполнения во внешних системах.

Реальное исполнение — M3 (контур A) и M4 (контур B).
"""

import logging

from auto_release.core.models import Manifest
from auto_release.orchestrator.e2e import E2E_STEP

log = logging.getLogger("wave")

APP_STEPS = ["релизный коммит", "push", "MR", "merge", "тег", "deploy-prod", "verify"]
SHELL_STEPS = ["релизный коммит", "push", "MR", "merge prod/v1", "build-prod", "deploy-prod",
               "smoke-test", "проверка живого бандла"]
STANDALONE_STEPS = ["релизный коммит", "push", "тег", "build", "deploy:prod", "verify прода"]


def steps_for(role: str) -> list[str]:
    if role == "shell":
        return SHELL_STEPS
    if role == "standalone":
        return STANDALONE_STEPS
    return APP_STEPS


def plan_wave(manifest: Manifest, contour: str | None = None) -> list[dict]:
    """План шагов волны в порядке исполнения; contour — фильтр (M3: только A)."""
    changed = [
        i for i in manifest.with_changes if contour is None or i.contour == contour
    ]
    apps = [i for i in changed if i.role == "app"]
    shells = [i for i in changed if i.role == "shell"]
    standalone = [i for i in changed if i.role == "standalone"]

    steps: list[dict] = []
    if manifest.impact.get("plan"):
        steps.append({"repo": "*", "step": E2E_STEP})
    for item in standalone:
        for step in steps_for(item.role):
            steps.append({"repo": item.repo, "step": step})
    for item in apps:
        for step in steps_for(item.role):
            steps.append({"repo": item.repo, "step": step})
    if apps:
        steps.append({
            "repo": "*", "step": "ожидание success deploy-prod всех app-ов (правило волны)",
        })
    for item in shells:
        for step in steps_for(item.role):
            steps.append({"repo": item.repo, "step": step})
    return steps


def simulate_wave(manifest: Manifest) -> list[dict]:
    """Возвращает лог шагов волны; ничего не исполняет во внешних системах."""
    trace = [dict(s, mode="simulation") for s in plan_wave(manifest)]
    log.info("симуляция волны: %d шагов по %d репо",
             len(trace), len(manifest.with_changes))
    return trace
