"""Релизный коммит (порт prepare-release/release-prod): закрытие [Unreleased],
bump package.json + package-lock.json. Чистые функции — тестируются без git.

Правила (release-prod «1. Закрыть версию»):
- закрыть [Unreleased] в `## [NEW] - YYYY-MM-DD`, пустой [Unreleased] сверху;
- bump version в package.json и package-lock.json (корень и packages[""]);
- `npm install --package-lock-only` не запускать (тянет git-зависимости);
- если голова уже `chore: release vX.Y.Z` — повторный bump не делать.
"""

import json
import re
from datetime import date

VERSION_LINE_RE = re.compile(r'("version"\s*:\s*")([^"]+)(")')
UNRELEASED_RE = re.compile(r"^##\s+\[?Unreleased\]?", re.IGNORECASE)
NEXT_SECTION_RE = re.compile(r"^##\s+")


class ReleaseStop(Exception):
    """Стоп-правило релизного коммита: без force, без побочных эффектов."""


def close_changelog(text: str, new_version: str, today: str | None = None) -> str:
    """[Unreleased] → пустой [Unreleased] + `## [new_version] - date` с записями."""
    today = today or date.today().isoformat()
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if UNRELEASED_RE.match(line.strip()):
            start = i
            break
    if start is None:
        raise ReleaseStop("в CHANGELOG нет секции [Unreleased]")

    end = len(lines)
    entries: list[str] = []
    for j in range(start + 1, len(lines)):
        if NEXT_SECTION_RE.match(lines[j].strip()):
            end = j
            break
        if lines[j].strip().startswith(("- ", "* ")):
            entries.append(lines[j])

    if not entries:
        raise ReleaseStop("[Unreleased] пуст — закрывать нечего")

    header = lines[start]
    prelude = lines[:start]
    rest = lines[end:]
    closed = [header, "", f"## [{new_version}] - {today}", *entries, ""]
    result = prelude + closed + rest
    return "\n".join(result) + ("\n" if text.endswith("\n") else "")


def bump_package_json(text: str, new_version: str) -> str:
    """Заменить первое поле version (формат файла сохраняется)."""
    if not VERSION_LINE_RE.search(text):
        raise ReleaseStop("в package.json нет поля version")
    return VERSION_LINE_RE.sub(rf"\g<1>{new_version}\g<3>", text, count=1)


def bump_package_lock(text: str, new_version: str) -> str:
    """version в корне и packages[""] (машинный файл, indent=2)."""
    data = json.loads(text)
    data["version"] = new_version
    if "" in data.get("packages", {}):
        data["packages"][""]["version"] = new_version
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def is_prerelease(version: str) -> bool:
    return "-" in version