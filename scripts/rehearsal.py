"""Предполётная репетиция волны (read-only, без записей в БД/прод/чат).

Повторяет дневной service.compose для выбранного контура, но НЕ сохраняет
манифест, не меняет статусы и не шлёт карточку в Telegram. С одного манифеста
снимает три артефакта в var/: отчёт состава, карточку подтверждения Ф8 и
dry-run исполнителя. Реальное исполнение не запускается (REAL_EXECUTION_ENABLED
не трогаем). Использование: .venv/bin/python scripts/rehearsal.py --contour B
"""

import argparse
import logging
from datetime import UTC, datetime
from pathlib import Path

from auto_release.bot.render import composition_card
from auto_release.core import Settings
from auto_release.core.models import Manifest
from auto_release.core.registry import REGISTRY
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import sync
from auto_release.orchestrator.blast import build_blast
from auto_release.orchestrator.completeness import build_completeness
from auto_release.orchestrator.compose import (
    collect_dependencies,
    compose_item,
    render_report,
)
from auto_release.orchestrator.executor import dry_run_wave, render_dry_run
from auto_release.orchestrator.impact import build_impact
from auto_release.orchestrator.service import evaluate_gate

log = logging.getLogger("rehearsal")


def main() -> None:
    parser = argparse.ArgumentParser(description="Предполётная репетиция (без записей)")
    parser.add_argument("--contour", choices=["A", "B"], default="B")
    parser.add_argument("--skip-sync", action="store_true", help="пропустить fetch клонов")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    settings = Settings()
    if not settings.gitlab_token:
        raise SystemExit("GITLAB_TOKEN не задан")
    if settings.real_execution_enabled:
        log.warning("REAL_EXECUTION_ENABLED=true — репетиция всё равно ничего не исполняет")

    specs = [s for s in REGISTRY if s.contour == args.contour]
    heads = ({} if args.skip_sync
             else {s.full_path: sync.sync_repo(s, settings.clones_dir) for s in specs})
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
    gate_ok, snap = (True, [])
    if changed:
        gate_ok, snap = evaluate_gate(settings, manifest)
        by_repo = {s["repo"]: s for s in snap}
        for item in changed:
            item.gate_status = by_repo[item.repo]["gate"]
            item.gate_web_url = by_repo[item.repo]["web_url"]

    manifest.impact = build_impact(manifest)
    manifest.dependencies = collect_dependencies(manifest, settings.clones_dir)
    manifest.blast = build_blast(manifest)
    manifest.completeness = build_completeness(manifest)

    var_dir = Path("var")
    var_dir.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    (var_dir / f"rehearsal-compose-{args.contour}-{stamp}.md").write_text(
        render_report(manifest, {}), encoding="utf-8")
    card = composition_card(0, manifest)
    (var_dir / f"rehearsal-card-{args.contour}-{stamp}.md").write_text(card, encoding="utf-8")

    result = dry_run_wave(settings, manifest, args.contour)
    (var_dir / f"rehearsal-dryrun-{args.contour}-{stamp}.md").write_text(
        render_dry_run(result), encoding="utf-8")

    print("\n=== РЕПЕТИЦИЯ контура", args.contour, "(ничего не исполнено) ===")
    print(f"Изменённых репо: {len(changed)}, карточек: {len(manifest.all_card_ids)}")
    print(f"Gate (D-016): {'OK' if gate_ok else 'BLOCKED'}")
    for s in snap:
        stale = "" if s["head_sha"] == s["manifest_sha"] else " (голова ушла!)"
        print(f"  {s['repo']}: {s['gate']}{stale}")
    comp = manifest.completeness
    print(f"Ф3 полнота: {comp.get('verdict')}, пробелов: {comp.get('gaps', 0)}")
    blast = manifest.blast
    print(f"Ф4 оболочки к пересборке: {blast.get('shells_rebuilt')}")
    print(f"Ф4 общие библиотеки: {blast.get('shared_libs')}")
    print(f"Dry-run волны: {'GO' if result['go'] else 'STOP'}, "
          f"шагов: {len(result['wave_order'])}, блокеров: {len(result['blockers'])}")
    for b in result["blockers"]:
        print(f"  STOP {b}")
    print(f"Артефакты: var/rehearsal-*-{args.contour}-{stamp}.md")
    print("Карточка Ф8:\n" + card)


if __name__ == "__main__":
    main()
