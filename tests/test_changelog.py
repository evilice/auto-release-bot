from auto_release.core.changelog import card_ids_from_text, parse_unreleased

SAMPLE = """# Changelog

## [Unreleased]

### Добавлено

- Новый функционал (#76624288)
- Поддержка чего-то ещё (#76283259, #76624288)

### Исправлено

- Фикс без карточки

## [2.18.3] - 2026-12-20

- Старая запись (#11111111)
"""


def test_unreleased_entries():
    section = parse_unreleased(SAMPLE)
    assert len(section.entries) == 3
    assert section.entries[0].text == "Новый функционал (#76624288)"
    assert not section.is_empty


def test_card_ids_dedup_and_order():
    section = parse_unreleased(SAMPLE)
    assert section.card_ids == ["76624288", "76283259"]


def test_old_section_not_included():
    section = parse_unreleased(SAMPLE)
    assert "11111111" not in section.card_ids


def test_no_unreleased():
    section = parse_unreleased("# Changelog\n\n## [1.0.0]\n\n- x (#12345678)\n")
    assert section.is_empty
    assert section.card_ids == []


def test_card_ids_from_commit_titles():
    assert card_ids_from_text("feat: что-то #76624288 и #76283259") == ["76624288", "76283259"]
    assert card_ids_from_text("chore: release v2.18.4") == []
