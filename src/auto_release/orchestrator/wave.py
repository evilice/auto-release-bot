"""Симуляция волны (M2): лог шагов без исполнения во внешних системах.

Реальное исполнение — M3 (контур A) и M4 (контур B).
"""

import logging

from auto_release.core.models import Manifest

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


def simulate_wave(manifest: Manifest) -> list[dict]:
    """Возвращает лог шагов волны; ничего не исполняет во внешних системах."""
    trace: list[dict] = []
    changed = manifest.with_changes
    apps = [i for i in changed if i.role == "app"]
    shells = [i for i in changed if i.role == "shell"]
    standalone = [i for i in changed if i.role == "standalone"]

    for item in standalone:
        for step in steps_for(item.role):
            trace.append({"repo": item.repo, "step": step, "mode": "simulation"})
    for item in apps:
        for step in steps_for(item.role):
            trace.append({"repo": item.repo, "step": step, "mode": "simulation"})
    if apps:
        trace.append({
            "repo": "*", "step": "ожидание success deploy-prod всех app-ов (правило волны)",
            "mode": "simulation",
        })
    for item in shells:
        for step in steps_for(item.role):
            trace.append({"repo": item.repo, "step": step, "mode": "simulation"})
    log.info("симуляция волны: %d шагов по %d репо", len(trace), len(changed))
    return trace
