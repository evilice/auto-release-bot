"""Рендер сообщений бота из манифеста (без сетевых вызовов)."""

from auto_release.core.models import Manifest
from auto_release.orchestrator.blast import card_blast
from auto_release.orchestrator.completeness import card_completeness, recommendation
from auto_release.orchestrator.impact import card_impact

TG_LIMIT = 4000


def composition_card(release_id: int, manifest: Manifest) -> str:
    changed = manifest.with_changes
    lines = [
        f"Релиз #{release_id} — состав готов ({len(changed)} репо, {len(manifest.all_card_ids)} карточек)",
        "",
    ]
    for item in changed:
        version = (
            f"{item.version_current} → {item.version_candidate}"
            if item.version_candidate else "версия?"
        )
        if item.prepared_release:
            version += " (подготовлен)"
        gate = item.gate_status or "?"
        lines.append(f"• {item.repo}: {version}, коммитов {len(item.commits)}, gate {gate}")
    unchanged = [i.repo for i in manifest.items if not i.has_changes and not i.error]
    if unchanged:
        lines.append("")
        lines.append("Без изменений: " + ", ".join(unchanged))
    errors = [i for i in manifest.items if i.error]
    if errors:
        lines.append("")
        lines.append("Ошибки сбора: " + ", ".join(i.repo for i in errors))
    lines += card_impact(manifest.impact)
    lines += card_blast(manifest.blast)
    lines += card_completeness(manifest.completeness)
    gate_ok = all(i.gate_status == "success" for i in changed)
    lines += ["", recommendation(manifest.completeness, gate_ok)]
    lines += ["", "Подтвердите выпуск кнопкой ниже."]
    text = "\n".join(lines)
    return text[:TG_LIMIT]


def released_text(release_id: int, manifest: Manifest, simulation: bool, steps: int) -> str:
    label = "СИМУЛЯЦИЯ (без реального деплоя)" if simulation else "выпущен"
    lines = [f"Релиз #{release_id} — {label}", ""]
    for item in manifest.with_changes:
        lines.append(f"• {item.repo} {item.version_candidate}")
    lines += ["", f"Шагов волны: {steps}."]
    if simulation:
        lines.append("Реальное исполнение волны появится в M3/M4.")
    return "\n".join(lines)[:TG_LIMIT]


def history_text(rows: list[dict]) -> str:
    if not rows:
        return "История релизов пуста."
    lines = ["Последние релизы:"]
    for r in rows:
        sim = " (симуляция)" if r["simulation"] else ""
        lines.append(f"#{r['id']} — {r['status']}{sim}, {r['created_at'][:16]}")
    return "\n".join(lines)
