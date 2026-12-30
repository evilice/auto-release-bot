"""Сайд-эффекты и границы релиза (Ф4, M5-качество).

Карта blast-radius: какие репо/продукты задевает релиз помимо явно
изменённых. Чистые функции над манифестом, без I/O.

Топология оболочка → app проверена по src/variables.ts оболочек
(docs/as-is.md, «Состав волн»): core-tudocs содержит 5 app-ов,
core-goods-manager-external — все 8. Изменение app-а пересобирает каждую
оболочку, где он зарегистрирован (deploy-prod app-а триггерит prod/v1
оболочки, D-017). Бамп общей библиотеки @fe/essentials/@fe/stores задевает
всех её потребителей — включая app-ы без собственных изменений.
"""

import re

from auto_release.core.models import Manifest

# Оболочка → зарегистрированные MFE (docs/as-is.md, проверено по variables.ts).
SHELL_APPS: dict[str, list[str]] = {
    "fe/core-tudocs": [
        "fe/app-edo", "fe/app-documents", "fe/app-account-toolset",
        "fe/app-organizations", "fe/app-counterparties",
    ],
    "fe/core-goods-manager-external": [
        "fe/app-account-toolset", "fe/app-products", "fe/app-reports",
        "fe/app-counterparties", "fe/app-documents", "fe/app-online-trade",
        "fe/app-organizations", "fe/app-edo",
    ],
}

# app → оболочки, где он зарегистрирован (обратная топология).
APP_SHELLS: dict[str, list[str]] = {}
for _shell, _apps in SHELL_APPS.items():
    for _app in _apps:
        APP_SHELLS.setdefault(_app, []).append(_shell)

SHARED_LIB_RE = re.compile(r"@fe/(essentials|stores)")


def _consumers_of(manifest: Manifest, lib: str) -> list[str]:
    """App-ы, зависящие от библиотеки lib (из package.json, manifest.dependencies)."""
    return sorted(
        repo for repo, deps in manifest.dependencies.items()
        if lib in deps and repo.startswith("fe/app-")
    )


def build_blast(manifest: Manifest) -> dict:
    """Карта сайд-эффектов по всему манифесту."""
    repos: dict[str, dict] = {}
    shells: set[str] = set()
    shared_libs: set[str] = set()
    for item in manifest.with_changes:
        if item.role == "app":
            downstream = APP_SHELLS.get(item.repo, [])
            repos[item.repo] = {"role": "app", "downstream": downstream}
            shells.update(downstream)
        elif item.role == "shell":
            repos[item.repo] = {"role": "shell", "downstream": []}
            shells.add(item.repo)
        else:
            repos[item.repo] = {"role": "standalone", "downstream": []}
        for entry in item.changelog_entries:
            m = SHARED_LIB_RE.search(entry)
            if m:
                shared_libs.add(f"@fe/{m.group(1)}")

    changed_repos = {i.repo for i in manifest.with_changes}
    cross_app: list[str] = []
    lib_consumers: dict[str, list[str]] = {}
    for lib in sorted(shared_libs):
        consumers = _consumers_of(manifest, lib)
        lib_consumers[lib] = consumers
        for app in consumers:
            if app not in changed_repos and app not in cross_app:
                cross_app.append(app)
    for app in cross_app:
        shells.update(APP_SHELLS.get(app, []))

    products = {
        "tudocs": sorted(a for a in APP_SHELLS if "fe/core-tudocs" in APP_SHELLS[a]
                         and (a in changed_repos or a in cross_app)),
        "gme": sorted(a for a in APP_SHELLS if "fe/core-goods-manager-external" in APP_SHELLS[a]
                      and (a in changed_repos or a in cross_app)),
    }
    return {"repos": repos, "shells_rebuilt": sorted(shells),
            "shared_libs": sorted(shared_libs), "lib_consumers": lib_consumers,
            "cross_app": sorted(cross_app), "products": products}


def render_blast(blast: dict) -> list[str]:
    """Строки для отчёта compose (markdown)."""
    if not blast:
        return []
    lines = ["## Сайд-эффекты и границы (Ф4)", ""]
    for repo, info in blast.get("repos", {}).items():
        if info["role"] == "app" and info["downstream"]:
            lines.append(f"- {repo} → пересборка: {', '.join(info['downstream'])}")
    if blast.get("shared_libs"):
        lines.append(f"- Общие библиотеки в релизе: {', '.join(blast['shared_libs'])}")
        for lib, consumers in blast.get("lib_consumers", {}).items():
            lines.append(f"  - {lib} потребители: {', '.join(consumers) or '—'}")
    if blast.get("cross_app"):
        lines.append(f"- Сквозной эффект (app-ы без своих изменений): "
                     f"{', '.join(blast['cross_app'])}")
    if blast.get("shells_rebuilt"):
        lines.append(f"- Пересобираемые оболочки: {', '.join(blast['shells_rebuilt'])}")
    products = blast.get("products", {})
    if products.get("tudocs") or products.get("gme"):
        lines.append(f"- Затронуты продукты: ТУ ДОКС ({len(products.get('tudocs', []))} app), "
                     f"внешний GM ({len(products.get('gme', []))} app)")
    lines.append("")
    return lines


def card_blast(blast: dict) -> list[str]:
    """Компактный блок для карточки подтверждения в Telegram."""
    if not blast:
        return []
    lines = []
    if blast.get("shells_rebuilt"):
        shells = ", ".join(s.replace("fe/", "") for s in blast["shells_rebuilt"])
        lines.append(f"Пересборка оболочек: {shells}")
    if blast.get("cross_app"):
        lines.append("Сквозной эффект: " + ", ".join(
            a.replace("fe/app-", "") for a in blast["cross_app"]))
    return lines
