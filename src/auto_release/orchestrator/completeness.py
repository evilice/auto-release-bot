"""Полнота решения задач (Ф3, M5-качество).

Структурные проверки полноты состава релиза, детерминированно (без LLM, Q14):
- покрытие карточек: в каких репо встречается карточка (мультирепо-части);
- согласованность CHANGELOG ↔ коммиты: запись без коммитов в диффе /
  коммит без записи в CHANGELOG;
- доставка версий общих библиотек: разнобой версий @fe/essentials/@fe/stores
  по потребителям (package.json) — потребитель мог не подхватить бамп.
Это предупреждения для человека на Ф8; сами по себе волну не блокируют.
Нечёткая проверка «diff решает intent карточки» (LLM) отложена.
"""

import re

from auto_release.core.changelog import card_ids_from_text
from auto_release.core.models import Manifest

SHARED_LIBS = ("@fe/essentials", "@fe/stores")
_VER_RE = re.compile(r"\d+(?:\.\d+)*")


def _base_version(version_range: str) -> tuple[int, ...]:
    m = _VER_RE.search(version_range or "")
    if not m:
        return ()
    return tuple(int(x) for x in m.group(0).split("."))


def build_completeness(manifest: Manifest) -> dict:
    card_repos: dict[str, list[str]] = {}
    for item in manifest.items:
        for card_id in item.card_ids:
            card_repos.setdefault(card_id, []).append(item.repo)
    cards = {
        cid: {"repos": sorted(rs), "multi_repo": len(rs) > 1}
        for cid, rs in card_repos.items()
    }

    changelog_gaps: list[dict] = []
    commit_gaps: list[dict] = []
    for item in manifest.with_changes:
        cl_cards = set(card_ids_from_text("\n".join(item.changelog_entries)))
        cm_cards: set[str] = set()
        for commit in item.commits:
            cm_cards.update(commit.card_ids)
        for card_id in sorted(cl_cards - cm_cards):
            changelog_gaps.append({"repo": item.repo, "card": card_id})
        for card_id in sorted(cm_cards - cl_cards):
            commit_gaps.append({"repo": item.repo, "card": card_id})

    version_delivery: list[dict] = []
    for lib in SHARED_LIBS:
        pins = {
            repo: deps[lib] for repo, deps in manifest.dependencies.items()
            if lib in deps and repo.startswith("fe/app-")
        }
        if len(pins) < 2:
            continue
        bases = {repo: _base_version(v) for repo, v in pins.items()}
        max_base = max(bases.values())
        lagging = sorted(repo for repo, b in bases.items() if b < max_base)
        if lagging:
            version_delivery.append({
                "lib": lib, "max": ".".join(map(str, max_base)),
                "lagging": lagging, "pins": pins,
            })

    gaps = len(changelog_gaps) + len(commit_gaps) + len(version_delivery)
    return {"cards": cards, "changelog_gaps": changelog_gaps,
            "commit_gaps": commit_gaps, "version_delivery": version_delivery,
            "verdict": "полный" if gaps == 0 else "есть пробелы", "gaps": gaps}


def render_completeness(completeness: dict) -> list[str]:
    """Строки для отчёта compose (markdown)."""
    if not completeness:
        return []
    lines = ["## Полнота решения задач (Ф3)", ""]
    lines.append(f"- Вердикт полноты: **{completeness['verdict']}** "
                 f"(пробелов: {completeness.get('gaps', 0)})")
    multi = [cid for cid, c in completeness.get("cards", {}).items() if c["multi_repo"]]
    if multi:
        for cid in multi:
            repos = ", ".join(completeness["cards"][cid]["repos"])
            lines.append(f"- Мультирепо-карточка #{cid}: {repos}")
    for gap in completeness.get("changelog_gaps", []):
        lines.append(f"- Запись CHANGELOG без коммитов в диффе: {gap['repo']} #{gap['card']}")
    for gap in completeness.get("commit_gaps", []):
        lines.append(f"- Коммит без записи в CHANGELOG: {gap['repo']} #{gap['card']}")
    for vd in completeness.get("version_delivery", []):
        lag = ", ".join(vd["lagging"])
        lines.append(f"- Доставка версий: {vd['lib']} max {vd['max']}, отстают: {lag}")
    lines.append("")
    return lines


def card_completeness(completeness: dict) -> list[str]:
    """Компактный блок для карточки подтверждения в Telegram.

    Карточки дедуплицируются (одна карточка может встречаться в нескольких репо),
    нотис-пробелы отделены от доставки версий — чтобы блок читался, а не пестрил
    повторами.
    """
    if not completeness:
        return []
    lines = [f"Полнота: {completeness['verdict']}"]
    cm_cards = sorted({g["card"] for g in completeness.get("commit_gaps", [])})
    cl_cards = sorted({g["card"] for g in completeness.get("changelog_gaps", [])})
    notice = []
    if cm_cards:
        notice.append("коммиты без записи в CHANGELOG: "
                      + ", ".join(f"#{c}" for c in cm_cards))
    if cl_cards:
        notice.append("записи CHANGELOG без коммитов: "
                      + ", ".join(f"#{c}" for c in cl_cards))
    if notice:
        lines.append("Нотис-пробелы: " + "; ".join(notice))
    for vd in completeness.get("version_delivery", []):
        lag = ", ".join(a.replace("fe/app-", "") for a in vd["lagging"])
        lines.append(f"Доставка версий: {vd['lib']} max {vd['max']}, отстают: {lag}")
    return lines


def recommendation(completeness: dict, gate_ok: bool = True) -> str:
    """Дефолт-рекомендация Ф8 по неполным задачам (Q16, D-022), детерминированно.

    Решение принимает человек кнопкой; это лишь опора. «Отложить» — только при
    красном gate. Отставание доставки версий общих библиотек и нотис-пробелы
    (CHANGELOG↔коммиты) — «выпустить с предупреждением»: это долг сопровождения,
    а не риск выпуска (выпускается протестированное состояние development).
    Пробелов нет — «выпустить».
    """
    if not gate_ok:
        return "Рекомендация: отложить — gate не success"
    if completeness.get("version_delivery"):
        return ("Рекомендация: выпустить с предупреждением — бамп общих библиотек не доехал "
                "до части потребителей (долг, не риск выпуска)")
    if completeness.get("gaps", 0):
        return ("Рекомендация: выпустить с предупреждением — пробелы только в CHANGELOG, "
                "на код выпуска не влияют (нотис будет неполным)")
    return "Рекомендация: выпустить — полнота подтверждена"
