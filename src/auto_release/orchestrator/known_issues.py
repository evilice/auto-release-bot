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
