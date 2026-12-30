"""Ф7: реестр известных дефектов e2e (known-issues).

Курируемый список: тесты, красные по известной причине (например, продукт
ушёл вперёд редизайном, а тесты ещё не обновлены). Такой дефект триаж
помечает «известный» — он не блокирует волну, но виден как предупреждение
с обоснованием и карточкой Kaiten. Запись действует до expires (после —
дефект снова блокер, чтобы не замаскировать регрессию после фикса теста).
Добавляется только вручную, с карточкой и обоснованием (ревью в git).
"""

from datetime import date

KNOWN_ISSUES = [
    {
        "match": "account-tabs.spec.ts",
        "section": None,
        "reason": ("редизайн аккаунта #73577689 (fe/app-account-toolset 00c5bb4, "
                   "2026-12-23): вкладки /account заменены единой страницей; "
                   "тест обновлён на ветке qa-e2e test/tudocs-redesign-4qa, "
                   "не смёржен в development"),
        "card": "73577689",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "TC_TUDOCS_051",
        "section": None,
        "reason": ("ЕГАИС сопоставление: дефолтная вкладка теперь «Все» (#71156337), "
                   "тест ждёт прежний порядок вкладок; адаптирован на ветке qa-e2e "
                   "test/tudocs-redesign-4qa, не смёржен в development"),
        "card": "71156337",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "TC_TUDOCS_651",
        "section": None,
        "reason": ("Контрагенты реестр: «Вид» (counterpartyRoles) в ТУ ДОКС ведётся "
                   "только в extu — колонка и фильтр скрыты намеренно "
                   "(getUnsupportedCounterpartyFields, #75259979); тест зря ждёт «Вид»; "
                   "адаптирован на test/tudocs-redesign-4qa"),
        "card": "75259979",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "TC_TUDOCS_667",
        "section": None,
        "reason": ("REBASE/Toka: справочник переведён на integrations-v3 + tudocs-gateway "
                   "(fe/stores 5fb64562/dfd7a181, REBASE v3 #77169601) — ключ Rebase на "
                   "сервере, нужен settings.credentialsConfigured; тест мокает прямой "
                   "backoffice.toka.rest и v2-интеграцию без credentialsConfigured → 0 "
                   "строк; нужна адаптация мока под шлюз (QA), не регрессия продукта"),
        "card": "77169601",
        "added": "2026-12-30",
        "expires": "2027-01-31",
    },
    {
        "match": "structure-drawers.spec.ts",
        "section": None,
        "reason": ("Настройки организации: drawer торговой точки redesign-2 (#73577689, "
                   "fe/app-organizations 9f46f41), набор вкладок изменился; адаптирован "
                   "на test/tudocs-redesign-4qa, не смёржен в development"),
        "card": "73577689",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "redesign-home-smoke.spec.ts",
        "section": None,
        "reason": ("Главная redesign-2 (#73577689): плитка «Реестр док-ов ЕГАИС» → "
                   "«Документы ЕГАИС», пейволл-текст на плитке (DisabledReason #73815858, "
                   "тариф тест-аккаунта без ЕГАИС); адаптирован на test/tudocs-redesign-4qa"),
        "card": "73577689",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "быстрые переходы: плитки ТУ ДОКС",
        "section": None,
        "reason": ("Главная быстрые переходы (#73577689): имена/порядок плиток изменились "
                   "(«Документы ЕГАИС»), пейволл-текст на плитке (DisabledReason #73815858); "
                   "адаптирован на test/tudocs-redesign-4qa"),
        "card": "73577689",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
    {
        "match": "redesign-cards-smoke.spec.ts",
        "section": None,
        "reason": ("integrations карточки: test.fail по #77126190 устарел — подпись кнопки "
                   "исправлена, тест проходит → «Expected to fail, but passed»; маркер снят "
                   "на test/tudocs-redesign-4qa, не смёржен в development"),
        "card": "77126190",
        "added": "2026-12-30",
        "expires": "2027-01-15",
    },
]


def match_known_issue(defect: dict, today: date | None = None) -> dict | None:
    today = today or date.today()
    haystack = f"{defect.get('classname', '')} {defect.get('name', '')}"
    for issue in KNOWN_ISSUES:
        if issue.get("expires") and date.fromisoformat(issue["expires"]) < today:
            continue
        if issue.get("section") and defect.get("section") != issue["section"]:
            continue
        if issue["match"] in haystack:
            return issue
    return None
