"""Сервис-дирижёр (M2): планировщик 09:00 + обработка команд бота.

Запуск: python -m auto_release.orchestrator.service
Качественные фазы Ф3–Ф7 — упрощённый режим (gate из CI); исполнение волны —
симуляция. Реальные деплои — M3/M4.
"""

import logging
import time
from datetime import UTC, datetime
from pathlib import Path

from auto_release.core import Settings
from auto_release.core.models import Manifest
from auto_release.core.registry import REGISTRY
from auto_release.core.state import ReleaseState
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import db, sync, wave
from auto_release.orchestrator.compose import compose_item, render_report

log = logging.getLogger("orchestrator")

POLL_SECONDS = 5


def run_compose_cycle(settings: Settings, trigger: str) -> int | None:
    active = db.active_release(settings.database_url)
    if active:
        log.info("активный релиз %s (%s) — новый цикл не запускается", active["id"], active["status"])
        db.emit_event(settings.database_url, "compose_skipped", active["id"],
                      {"reason": "active_release", "trigger": trigger})
        return None

    heads = sync.sync_all(settings.clones_dir)
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    manifest = Manifest(created_at=datetime.now(UTC).isoformat(timespec="seconds"))
    try:
        for spec in REGISTRY:
            head_sha = heads.get(spec.full_path) or client.branch_head(
                spec.full_path, spec.working_branch)["commit"]["id"]
            manifest.items.append(compose_item(client, spec, settings.clones_dir, head_sha))
    finally:
        client.close()

    release_id = db.save_manifest(
        settings.database_url, manifest.model_dump_json(),
        [i.model_dump() for i in manifest.items],
    )
    report = render_report(manifest, {})
    var_dir = Path("var")
    var_dir.mkdir(exist_ok=True)
    report_path = var_dir / f"compose-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"
    report_path.write_text(report, encoding="utf-8")

    changed = manifest.with_changes
    if not changed:
        db.set_status(settings.database_url, release_id, ReleaseState.CANCELLED)
        db.emit_event(settings.database_url, "no_changes", release_id, {"trigger": trigger})
        log.info("релиз %s: изменений нет", release_id)
        return release_id

    db.set_status(settings.database_url, release_id, ReleaseState.AWAITING_APPROVAL)
    db.emit_event(settings.database_url, "composition_ready", release_id, {
        "trigger": trigger,
        "changed": len(changed),
        "total": len(manifest.items),
        "cards": len(manifest.all_card_ids),
        "report_path": str(report_path),
    })
    log.info("релиз %s: состав готов (%d репо, %d карточек), ждёт подтверждения",
             release_id, len(changed), len(manifest.all_card_ids))
    return release_id


def handle_command(settings: Settings, cmd: dict) -> None:
    kind = cmd["kind"]
    release_id = cmd["release_id"]
    author = f"{cmd['author_name']} ({cmd['author_id']})"

    if kind == "compose":
        db.add_audit(settings.database_url, "compose", author_id=cmd["author_id"],
                     author_name=cmd["author_name"], details="ручной запуск")
        run_compose_cycle(settings, trigger="manual")
        db.finish_command(settings.database_url, cmd["id"])
        return

    if release_id is None:
        db.finish_command(settings.database_url, cmd["id"], "rejected")
        return
    release = db.get_release(settings.database_url, release_id)
    if release is None:
        db.finish_command(settings.database_url, cmd["id"], "rejected")
        return

    if kind in ("approve", "postpone", "cancel") and release["status"] != "awaiting_approval":
        log.warning("команда %s к релизу %s в статусе %s — отклонена",
                    kind, release_id, release["status"])
        db.finish_command(settings.database_url, cmd["id"], "rejected")
        db.emit_event(settings.database_url, "command_rejected", release_id,
                      {"kind": kind, "status": release["status"]})
        return

    db.add_audit(settings.database_url, kind, release_id, cmd["author_id"], cmd["author_name"])

    if kind == "approve":
        db.set_status(settings.database_url, release_id, ReleaseState.APPROVED)
        db.mark_simulation(settings.database_url, release_id)
        db.set_status(settings.database_url, release_id, ReleaseState.EXECUTING)
        manifest = Manifest.model_validate(release["manifest"])
        trace = wave.simulate_wave(manifest)
        db.emit_event(settings.database_url, "wave_progress", release_id,
                      {"mode": "simulation", "steps": len(trace),
                       "repos": [i.repo for i in manifest.with_changes]})
        db.set_status(settings.database_url, release_id, ReleaseState.VERIFYING)
        db.set_status(settings.database_url, release_id, ReleaseState.RELEASED)
        db.emit_event(settings.database_url, "released", release_id,
                      {"simulation": True, "steps": len(trace), "author": author})
        log.info("релиз %s: симуляция волны завершена (%d шагов)", release_id, len(trace))
    elif kind == "postpone":
        db.set_status(settings.database_url, release_id, ReleaseState.POSTPONED)
        db.emit_event(settings.database_url, "postponed", release_id, {"author": author})
    elif kind == "cancel":
        db.set_status(settings.database_url, release_id, ReleaseState.CANCELLED)
        db.emit_event(settings.database_url, "cancelled", release_id, {"author": author})
    else:
        db.finish_command(settings.database_url, cmd["id"], "rejected")
        return

    db.finish_command(settings.database_url, cmd["id"])


def already_composed_today(settings: Settings) -> bool:
    latest = db.latest_release(settings.database_url)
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
                handle_command(settings, cmd)
            now = datetime.now()
            if (now.hour, now.minute) >= (hour, minute) and not already_composed_today(settings):
                run_compose_cycle(settings, trigger="schedule")
        except Exception:
            log.exception("ошибка цикла дирижёра")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
