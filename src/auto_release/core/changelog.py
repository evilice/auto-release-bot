"""Парсер CHANGELOG: секция [Unreleased], записи, номера карточек Kaiten."""

import re
from dataclasses import dataclass, field

CARD_RE = re.compile(r"#(\d{6,})")
UNRELEASED_RE = re.compile(r"^##\s+\[?Unreleased\]?", re.IGNORECASE)
NEXT_SECTION_RE = re.compile(r"^##\s+")


@dataclass
class ChangelogEntry:
    text: str
    card_ids: list[str] = field(default_factory=list)


@dataclass
class UnreleasedSection:
    entries: list[ChangelogEntry] = field(default_factory=list)

    @property
    def card_ids(self) -> list[str]:
        seen: dict[str, None] = {}
        for entry in self.entries:
            for card_id in entry.card_ids:
                seen.setdefault(card_id)
        return list(seen)

    @property
    def is_empty(self) -> bool:
        return not self.entries


def parse_unreleased(changelog: str) -> UnreleasedSection:
    lines = changelog.splitlines()
    start = None
    for i, line in enumerate(lines):
        if UNRELEASED_RE.match(line.strip()):
            start = i + 1
            break
    if start is None:
        return UnreleasedSection()

    entries: list[ChangelogEntry] = []
    for line in lines[start:]:
        stripped = line.strip()
        if NEXT_SECTION_RE.match(stripped):
            break
        if stripped.startswith(("- ", "* ")):
            text = stripped[2:].strip()
            entries.append(ChangelogEntry(text=text, card_ids=CARD_RE.findall(text)))
    return UnreleasedSection(entries=entries)


def card_ids_from_text(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for card_id in CARD_RE.findall(text):
        seen.setdefault(card_id)
    return list(seen)
