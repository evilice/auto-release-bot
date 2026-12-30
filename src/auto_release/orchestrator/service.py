"""Сервис-дирижёр (M2+): планировщик 09:00 + обработка команд бота.

Запуск: python -m auto_release.orchestrator.service
Качественные фазы Ф3–Ф7 — упрощённый режим (строгий gate из CI, D-016);
исполнение волны — симуляция с персистентными шагами (resume после рестарта).
Реальные деплои — M3 (контур A) / M4 (контур B).
"""

import logging
import time
from datetime import UTC, datetime
from pathlib import Path

from auto_release.core import Settings
from auto_release.core.models import Manifest
from auto_release.core.registry import REGISTRY
from auto_release.core.state import TERMINAL, ReleaseState
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import db, sync, wave
from auto_release.orchestrator.blast import build_blast
from auto_release.orchestrator.completeness import build_completeness
from auto_release.orchestrator.compose import (
    collect_dependencies,
    compose_item,
    render_report,
    select_gate,
)
from auto_release.orchestrator.impact import build_impact

log = logging.getLogger("orchestrator")

POLL_SECONDS = 5
GATE_POLL_SECONDS = 30
GATE_WAIT_SECONDS = 600
WAVE_STALL_MINUTES = 30
GATE_RUNNING = {"created", "pending", "running", "waiting_for_resource"}

SPECS = {s.full_path: s for s in REGISTRY}


def gate_snapshot(client: GitlabClient, manifest: Manifest) -> list[dict]:
    """Актуальные головы и push-gate changed-репо (ре-валидация манифеста)."""
    snap = []
    for item in manifest.with_changes:
        spec = SPECS[item.repo]
        head = client.branch_head(item.repo, spec.working_branch)["commit"]["id"]
        gate = select_gate(client.pipelines_for_sha(item.repo, head), spec.working_branch)
        snap.append({
            "repo": item.repo,
            "head_sha": head,
            "manifest_sha": item.head_sha,
            "gate": gate["status"] if gate else "none",
            "web_url": gate.get("web_url", "") if gate else "",
        })
    return snap


def evaluate_gate(settings: Settings, manifest: Manifest) -> tuple[bool, list[dict]]:
    """Строгий gate (D-016): только success push-пайплайна; идущий — ждём до 10 мин."""
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    try:
        deadline = time.monotonic() + GATE_WAIT_SECONDS
        while True:
            snap = gate_snapshot(client, manifest)
            running = [s["repo"] for s in snap if s["gate"] in GATE_RUNNING]
            if not running or time.monotonic() >= deadline:
                break
            log.info("gate идёт (%s) — ждём %dс", ", ".join(running), GATE_POLL_SECONDS)
            time.sleep(GATE_POLL_SECONDS)
        ok = all(
            s["gate"] == "success" and s["head_sha"] == s["manifest_sha"] for s in snap
        )
        return ok, snap
    finally:
        client.close()


def run_compose_cycle(settings: Settings, trigger: str, contour: str | None = None) -> int | None:
    url = settings.database_url
    active = db.active_release(url, contour=contour)
    if active:
        log.info("активный релиз %s (%s) — новый цикл не запускается", active["id"], active["status"])
        db.emit_event(url, "compose_skipped", active["id"],
                      {"reason": "active_release", "trigger": trigger, "contour": contour})
        return None

    specs = [s for s in REGISTRY if contour is None or s.contour == contour]
    heads = {s.full_path: sync.sync_repo(s, settings.clones_dir) for s in specs}
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    manifest = Manifest(created_at=datetime.now(UTC).isoformat(timespec="seconds"))
    try:
        for spec in specs:
            head_sha = heads.get(spec.full_path) or client.branch_head(
                spec.full_path, spec.working_branch)["commit"]["id"]
            manifest.items.append(compose_item(client, spec, settings.clones_dir, head_sha))
    finally:
        client.close()

    changed = manifest.with_changes
    ok, snap = True, []
    if changed:
        ok, snap = evaluate_gate(settings, manifest)
        by_repo = {s["repo"]: s for s in snap}
        for item in changed:
            item.gate_status = by_repo[item.repo]["gate"]
            item.gate_web_url = by_repo[item.repo]["web_url"]

    manifest.impact = build_impact(manifest)
    manifest.dependencies = collect_dependencies(manifest, settings.clones_dir)
    manifest.blast = build_blast(manifest)
    manifest.completeness = build_completeness(manifest)
    release_id = db.save_manifest(
        url, manifest.model_dump_json(), [i.model_dump() for i in manifest.items],
        contour=contour or "",
    )
    report = render_report(manifest, {})
    var_dir = Path("var")
    var_dir.mkdir(exist_ok=True)
    report_path = var_dir / f"compose-{datetime.now():%Y%m%d-%H%M%S}.md"
    report_path.write_text(report, encoding="utf-8")

    if not changed:
        db.set_status(url, release_id, ReleaseState.CANCELLED)
        db.emit_event(url, "no_changes", release_id, {"trigger": trigger})
        log.info("релиз %s: изменений нет", release_id)
        return release_id

    if not ok:
        db.set_status(url, release_id, ReleaseState.BLOCKED)
        db.emit_event(url, "gate_blocked", release_id, {"gates": snap, "trigger": trigger})
        bad = ", ".join(f"{s['repo']}={s['gate']}" for s in snap if s["gate"] != "success")
        log.warning("релиз %s: заблокирован gate (%s)", release_id, bad)
        return release_id

    db.set_status(url, release_id, ReleaseState.AWAITING_APPROVAL)
    db.emit_event(url, "composition_ready", release_id, {
        "trigger": trigger,
        "changed": len(changed),
        "total": len(manifest.items),
        "cards": len(manifest.all_card_ids),
        "report_path": str(report_path),
    })
    log.info("релиз %s: состав готов (%d репо, %d карточек), ждёт подтверждения",
             release_id, len(changed), len(manifest.all_card_ids))
    return release_id


def _real_runner(settings: Settings, manifest: Manifest, contour: str):
    """Реальный исполнитель контура B (D-017: только при real_execution_enabled)."""
    from auto_release.orchestrator.gitops import GitOps
    from auto_release.orchestrator.runner import WaveRunner

    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    runner = WaveRunner(client, GitOps(dry_run=False), dry_run=False,
                        clones_dir=settings.clones_dir)
    runner.items = {i.repo: i for i in manifest.with_changes if i.contour == contour}
    runner.impact = manifest.impact
    for repo in runner.items:
        spec = SPECS[repo]
        ctx = runner.ctx.setdefault(repo, {})
        if spec.prod_branch:
            ctx["merge_sha"] = client.branch_head(repo, spec.prod_branch)["commit"]["id"]
        opened = client.open_merge_requests(repo, spec.working_branch, spec.prod_branch)
        if opened:
            ctx["iid"] = opened[0]["iid"]
    return runner, client


def execute_wave(settings: Settings, release_id: int, manifest: Manifest, author: str = "") -> None:
    """Исполняет шаги волны персистентно; resume с первого незавершённого.

    По умолчанию — симуляция (D-017: запуски заморожены). Реальный write-путь
    контура B — только при settings.real_execution_enabled; сбой шага → INCIDENT.
    """
    url = settings.database_url
    contours = {i.contour for i in manifest.with_changes}
    contour = contours.pop() if len(contours) == 1 else None
    if not db.wave_steps(url, release_id):
        db.save_wave_steps(url, release_id, wave.plan_wave(manifest, contour=contour))
    steps = db.wave_steps(url, release_id)

    real = settings.real_execution_enabled and contour == "B"
    runner = client = None
    if real:
        runner, client = _real_runner(settings, manifest, contour)
    mode = "real" if real else "simulation"

    try:
        for step in steps:
            if step["status"] in ("done", "skipped"):
                continue
            db.set_step_status(url, step["id"], "running")
            try:
                if real:
                    runner.heartbeat = lambda sid=step["id"]: db.touch_step(url, sid)
                    runner.run_step(step["repo"], step["step"])
                db.set_step_status(url, step["id"], "done", mode)
            except Exception as exc:  # noqa: BLE001 — сбой шага не валит дирижёр
                db.set_step_status(url, step["id"], "failed", str(exc))
                db.set_status(url, release_id, ReleaseState.INCIDENT)
                db.emit_event(url, "wave_failed", release_id,
                              {"repo": step["repo"], "step": step["step"], "error": str(exc)})
                log.error("релиз %s: шаг '%s' (%s) упал: %s",
                          release_id, step["step"], step["repo"], exc)
                return
    finally:
        if client is not None:
            client.close()

    db.emit_event(url, "wave_progress", release_id,
                  {"mode": mode, "steps": len(steps),
                   "repos": [i.repo for i in manifest.with_changes],
                   "e2e": runner.e2e_results if real else {},
                   "e2e_verdict": runner.e2e_verdict if real else {}})
    db.set_status(url, release_id, ReleaseState.VERIFYING)
    db.set_status(url, release_id, ReleaseState.RELEASED)
    db.emit_event(url, "released", release_id,
                  {"simulation": not real, "steps": len(steps), "author": author})
    log.info("релиз %s: волна завершена (%d шагов, режим %s)", release_id, len(steps), mode)


def run_rollback(settings: Settings, payload: dict, author: str) -> None:
    """Откат модуля: команда уже подтверждена оператором в боте.

    По умолчанию — симуляция (D-017); реальный play rollback-module —
    только при settings.real_execution_enabled.
    """
    from auto_release.orchestrator.rollback import RollbackRunner

    url = settings.database_url
    shell = payload.get("shell", "fe/core-tudocs")
    app = payload.get("app", "")
    version = payload.get("version", "")
    real = settings.real_execution_enabled
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    runner = RollbackRunner(client, dry_run=not real)
    db.emit_event(url, "rollback_started", None,
                  {"app": app, "version": version, "shell": shell,
                   "simulation": not real, "author": author})
    try:
        res = runner.execute(shell, app, version)
        db.emit_event(url, "rollback_done", None,
                      {"app": app, "version": version, "shell": shell,
                       "simulation": not real, "author": author,
                       "backup": (res.get("backup") or {}).get("dir")})
    except Exception as exc:  # noqa: BLE001 — сбой отката не валит дирижёр
        db.emit_event(url, "rollback_failed", None,
                      {"app": app, "version": version, "shell": shell, "error": str(exc)})
        log.error("откат %s → %s (%s): %s", app, version, shell, exc)
    finally:
        client.close()


def handle_command(settings: Settings, cmd: dict) -> None:
    kind = cmd["kind"]
    release_id = cmd["release_id"]
    author = f"{cmd['author_name']} ({cmd['author_id']})"
    url = settings.database_url

    if kind == "compose":
        db.add_audit(url, "compose", author_id=cmd["author_id"],
                     author_name=cmd["author_name"], details="ручной запуск")
        contour = (cmd.get("payload") or {}).get("contour")
        contours = [contour] if contour in ("A", "B") else ["A", "B"]
        for c in contours:
            run_compose_cycle(settings, trigger="manual", contour=c)
        db.finish_command(url, cmd["id"])
        return

    if kind == "rollback":
        payload = cmd.get("payload") or {}
        db.add_audit(url, "rollback", author_id=cmd["author_id"],
                     author_name=cmd["author_name"],
                     details=f"{payload.get('app')} → {payload.get('version')} "
                             f"({payload.get('shell')})")
        run_rollback(settings, payload, author)
        db.finish_command(url, cmd["id"])
        return

    if release_id is None:
        db.finish_command(url, cmd["id"], "rejected")
        return
    release = db.get_release(url, release_id)
    if release is None:
        db.finish_command(url, cmd["id"], "rejected")
        return
    status = ReleaseState(release["status"])

    allowed = {
        "approve": status == ReleaseState.AWAITING_APPROVAL,
        "postpone": status == ReleaseState.AWAITING_APPROVAL,
        "cancel": status == ReleaseState.AWAITING_APPROVAL,
        "abort": status not in TERMINAL,
        "retry": status == ReleaseState.INCIDENT,
    }
    if kind not in allowed or not allowed[kind]:
        log.warning("команда %s к релизу %s в статусе %s — отклонена",
                    kind, release_id, release["status"])
        db.finish_command(url, cmd["id"], "rejected")
        db.emit_event(url, "command_rejected", release_id,
                      {"kind": kind, "status": release["status"]})
        return

    db.add_audit(url, kind, release_id, cmd["author_id"], cmd["author_name"])

    if kind == "approve":
        manifest = Manifest.model_validate(release["manifest"])
        ok, snap = evaluate_gate(settings, manifest)
        stale = [s["repo"] for s in snap if s["head_sha"] != s["manifest_sha"]]
        if stale or not ok:
            db.set_status(url, release_id, ReleaseState.BLOCKED)
            db.emit_event(url, "manifest_stale" if stale else "gate_blocked", release_id,
                          {"gates": snap, "stale": stale})
            db.finish_command(url, cmd["id"], "rejected")
            log.warning("релиз %s: approve отклонён (stale=%s, gate ok=%s)",
                        release_id, stale, ok)
            return
        db.set_status(url, release_id, ReleaseState.APPROVED)
        db.mark_simulation(url, release_id)
        db.set_status(url, release_id, ReleaseState.EXECUTING)
        execute_wave(settings, release_id, manifest, author)
    elif kind == "postpone":
        db.set_status(url, release_id, ReleaseState.POSTPONED)
        db.emit_event(url, "postponed", release_id, {"author": author})
    elif kind == "cancel":
        db.set_status(url, release_id, ReleaseState.CANCELLED)
        db.emit_event(url, "cancelled", release_id, {"author": author})
    elif kind == "abort":
        db.set_status(url, release_id, ReleaseState.ABORTED)
        db.emit_event(url, "aborted", release_id,
                      {"author": author, "from": release["status"]})
    elif kind == "retry":
        db.set_status(url, release_id, ReleaseState.EXECUTING)
        manifest = Manifest.model_validate(release["manifest"])
        execute_wave(settings, release_id, manifest, author)

    db.finish_command(url, cmd["id"])


def _resume_one(settings: Settings, active: dict) -> None:
    url = settings.database_url
    if active["status"] != ReleaseState.EXECUTING:
        return
    steps = db.wave_steps(url, active["id"])
    last = max((s["updated_at"] for s in steps), default=active["updated_at"])
    age_min = (datetime.now(UTC) - datetime.fromisoformat(last)).total_seconds() / 60
    if age_min > WAVE_STALL_MINUTES:
        db.set_status(url, active["id"], ReleaseState.INCIDENT)
        db.emit_event(url, "wave_stalled", active["id"], {"minutes": int(age_min)})
        log.warning("релиз %s: волна зависла (%d мин) — INCIDENT", active["id"], int(age_min))
        return
    log.info("релиз %s: продолжаю волну с незавершённого шага", active["id"])
    execute_wave(settings, active["id"], Manifest.model_validate(active["manifest"]))


def resume_and_watch(settings: Settings) -> None:
    """Resume EXECUTING после рестарта; watchdog зависшей волны → INCIDENT.

    M3: контуры независимы — проверяем активный релиз каждого контура.
    """
    url = settings.database_url
    for contour in ("A", "B"):
        active = db.active_release(url, contour=contour)
        if active:
            _resume_one(settings, active)


def already_composed_today(settings: Settings, contour: str | None = None) -> bool:
    latest = db.latest_release(settings.database_url, contour=contour)
    if not latest:
        return False
    created = datetime.fromisoformat(latest["created_at"])
    return created.astimezone().date() == datetime.now().date()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings = Settings()
    if not settings.gitlab_token:
        raise SystemExit("GITLAB_TOKEN не задан")
    db.ensure_schema(settings.database_url)
    hour, minute = (int(x) for x in settings.release_time.split(":"))
    log.info("дирижёр запущен: ежедневный сбор в %02d:%02d (локальное время), опрос команд %dс",
             hour, minute, POLL_SECONDS)

    while True:
        try:
            for cmd in db.pending_commands(settings.database_url):
                if db.claim_command(settings.database_url, cmd["id"]):
                    handle_command(settings, cmd)
            resume_and_watch(settings)
            now = datetime.now()
            if (now.hour, now.minute) >= (hour, minute):
                for contour in ("A", "B"):
                    if not already_composed_today(settings, contour=contour):
                        run_compose_cycle(settings, trigger="schedule", contour=contour)
        except Exception:
            log.exception("ошибка цикла дирижёра")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
