"""Карта влияния и план тестов (Ф5, M5-качество).

По changed_files манифеста строит план тестирования релиза: какие сюиты
qa-e2e гонять для контура B, какой вердикт по правилам select-e2e-scope для
goods-manager, какие зоны явно не покрыты. Чистые функции, без I/O.

Правила контура B — по образцу goods-manager/tests/e2e/select-e2e-scope.mjs:
консервативный маппинг «префикс пути → сюиты»; изменение вне карты → fallback
на smoke. Бампы общих библиотек @fe/essentials/@fe/stores дают сквозные сюиты
во всех приложениях (сайд-эффекты общих сторов). Правила пополняются по мере
появления новых разделов; непокрытые зоны фиксируются явно.
"""

import re

from auto_release.core.models import Manifest

# --- Контур A: порт правил select-e2e-scope.mjs (goods-manager) -------------

GM_SECTIONS = {
    "home": ["tests/e2e/tests/home/", "erp/static/js/apps/full/pages/PageHome/"],
    "goods": ["tests/e2e/tests/goods/", "erp/static/js/apps/full/pages/PageGoods/",
              "erp/static/js/stores/goods/"],
    "documents": ["tests/e2e/tests/documents/"],
    "analytics": ["tests/e2e/tests/analytics/", "erp/static/js/pages/AbcXyzPage/",
                  "erp/static/js/pages/RemainingGoodsPage/", "erp/static/js/apps/app8view/",
                  "erp/static/js/apps/full/pages/PageRemainingGoods/"],
    "egais": ["tests/e2e/tests/egais/", "erp/static/js/egais/"],
    "layout": ["tests/e2e/tests/layout/", "erp/static/js/shared/components/AppPageArea/",
               "erp/static/js/shared/components/AppsHeader/",
               "erp/static/js/shared/components/LayoutWrapper/"],
}
GM_IGNORE = [
    re.compile(r"\.md$", re.IGNORECASE),
    re.compile(r"^docs/", re.IGNORECASE),
    re.compile(r"^tests/test-cases/", re.IGNORECASE),
    re.compile(r"^tests/coverage-detail/", re.IGNORECASE),
    re.compile(r"^tests/cypress/", re.IGNORECASE),
    re.compile(r"^agents/", re.IGNORECASE),
]


def impact_gm(changed_files: list[str]) -> dict:
    relevant = [f for f in changed_files if not any(p.search(f) for p in GM_IGNORE)]
    if not relevant:
        return {"verdict": "SKIP", "sections": [], "unmapped": 0}
    matched: set[str] = set()
    unmapped = 0
    for f in relevant:
        section = next((name for name, prefs in GM_SECTIONS.items()
                        if any(f.startswith(p) for p in prefs)), None)
        if section:
            matched.add(section)
        else:
            unmapped += 1
    if unmapped:
        return {"verdict": "full @smoke", "sections": sorted(matched), "unmapped": unmapped}
    return {"verdict": "sections + smoke", "sections": sorted(matched), "unmapped": 0}


# --- Контур B: префикс пути → сюиты qa-e2e (tests/tudocs/<сюит>) -------------

B_RULES: dict[str, list[tuple[str, list[str]]]] = {
    "fe/app-documents": [
        ("src/features/egais-mapping", ["egais-mapping"]),
        ("src/features/iiko-tech-cards", ["iiko"]),
        ("src/views/IikoTechCardsPage", ["iiko"]),
        ("src/features/kegs", ["egais", "egais-alco-registers"]),
        ("src/views/Kegs", ["egais", "egais-alco-registers"]),
        ("src/shared/utils/mercury", ["mercury"]),
        ("src/views/MercuryStocksPage", ["mercury"]),
    ],
    "fe/app-edo": [
        ("src/components/Iiko", ["iiko"]),
        ("src/stores/Iiko", ["iiko"]),
        ("src/components/IntegrationDrawer", ["integrations"]),
        ("src/helpers/integrations", ["integrations"]),
        ("src/helpers/kegs", ["egais"]),
        ("src/stores/DrawerUIStore", ["egais"]),
    ],
    "fe/app-account-toolset": [
        ("src/views/HomeView", ["home"]),
        ("src/components/UsefulInformation", ["home"]),
    ],
    "fe/app-counterparties": [
        ("src/", ["counterparties"]),
    ],
    "fe/core-tudocs": [
        ("src/configs", ["shell", "smoke"]),
        ("src/variables", ["shell", "smoke"]),
    ],
    "fe/core-goods-manager-external": [
        ("src/", ["shell", "smoke"]),
    ],
}

# Явно непокрытые зоны: (репо, префиксы, описание). Пополняется по результатам Ф5.
B_ZONES: list[tuple[str, tuple[str, ...], str]] = [
    ("fe/app-documents", ("src/features/iiko-tech-cards", "src/views/IikoTechCardsPage"),
     "Технологические карты iiko — нет e2e/ТК"),
    ("fe/app-documents", ("src/views/VADsPage",), "ВАДы — нет e2e/ТК"),
    ("fe/app-edo", ("src/components/TudocsMobileForm", "src/stores/TudocsMobile"),
     "Активация мобильных устройств — нет e2e/ТК"),
    ("fe/app-account-toolset", ("src/components/MobileAppBlock", "src/utils/getConnectLink"),
     "Мобильный блок на главной — нет e2e/ТК"),
]

SHARED_LIB_RE = re.compile(r"@fe/(essentials|stores)")
SHARED_SUITES = ["mercury", "supplies", "egais-mapping", "egais-mark-queue", "etrn"]
SOURCE_IGNORE = ("CHANGELOG.md", "package.json", "package-lock.json")


def _is_source(path: str) -> bool:
    return path.startswith("src/") and not path.endswith(SOURCE_IGNORE)


def impact_b_repo(repo: str, role: str, changed_files: list[str]) -> dict:
    rules = B_RULES.get(repo, [])
    suites: set[str] = set()
    zones: list[str] = []
    unmapped = 0
    for f in changed_files:
        if not _is_source(f):
            continue
        matched = False
        for prefix, ss in rules:
            if f.startswith(prefix):
                suites.update(ss)
                matched = True
        for z_repo, prefixes, label in B_ZONES:
            if z_repo == repo and any(f.startswith(p) for p in prefixes) and label not in zones:
                zones.append(label)
        if not matched:
            unmapped += 1
    if unmapped:
        suites.add("smoke")  # консервативный fallback: изменение вне карты
    if not suites and role == "shell":
        suites.update(("shell", "smoke"))
    return {"suites": sorted(suites), "zones": zones, "unmapped": unmapped}


def build_impact(manifest: Manifest) -> dict:
    """Карта влияния по всему манифесту (оба контура)."""
    repos: dict[str, dict] = {}
    plan: set[str] = set()
    zones: list[str] = []
    cross_app: list[str] = []
    verdict_a = None
    for item in manifest.with_changes:
        if item.contour == "A":
            gm = impact_gm(item.changed_files)
            repos[item.repo] = gm
            verdict_a = gm["verdict"]
            continue
        info = impact_b_repo(item.repo, item.role, item.changed_files)
        if any(SHARED_LIB_RE.search(e) for e in item.changelog_entries):
            info["shared_libs"] = True
            for s in SHARED_SUITES:
                if s not in cross_app:
                    cross_app.append(s)
        repos[item.repo] = info
        plan.update(info["suites"])
        for z in info["zones"]:
            if z not in zones:
                zones.append(z)
    plan.update(cross_app)
    return {"repos": repos, "plan": sorted(plan), "zones": zones,
            "cross_app": cross_app, "verdict_a": verdict_a}


def render_impact(impact: dict) -> list[str]:
    """Строки для отчёта compose (markdown)."""
    if not impact:
        return []
    lines = ["## Карта влияния и план тестов (Ф5)", ""]
    if impact.get("verdict_a"):
        gm = impact["repos"].get("tusoft/goods-manager", {})
        sections = ", ".join(gm.get("sections", [])) or "—"
        lines.append(f"- Контур A (goods-manager): вердикт **{impact['verdict_a']}** "
                     f"(разделы: {sections}; вне карты: {gm.get('unmapped', 0)} файлов)")
    for repo, info in impact.get("repos", {}).items():
        if "suites" not in info:
            continue
        suites = ", ".join(info["suites"]) or "—"
        extra = " + общие библиотеки (сквозной эффект)" if info.get("shared_libs") else ""
        lines.append(f"- {repo}: сюиты {suites}{extra}")
        if info.get("unmapped"):
            lines.append(f"  - вне карты: {info['unmapped']} файлов → fallback smoke")
    if impact.get("cross_app"):
        lines.append(f"- Сквозные сюиты (общие сторы @fe/essentials/@fe/stores): "
                     f"{', '.join(impact['cross_app'])}")
    if impact.get("plan"):
        lines.append(f"- План прогона B: {', '.join(impact['plan'])}")
    if impact.get("zones"):
        lines.append("- Непокрытые зоны:")
        lines += [f"  - {z}" for z in impact["zones"]]
    lines.append("")
    return lines


def card_impact(impact: dict) -> list[str]:
    """Компактный блок для карточки подтверждения в Telegram."""
    if not impact:
        return []
    lines = []
    if impact.get("verdict_a"):
        lines.append(f"Тесты goods-manager: {impact['verdict_a']}")
    if impact.get("plan"):
        lines.append(f"План тестов: {', '.join(impact['plan'])}")
    if impact.get("zones"):
        lines.append("Непокрыто: " + "; ".join(impact["zones"]))
    return [""] + lines if lines else []