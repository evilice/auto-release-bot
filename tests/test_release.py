import pytest

from auto_release.orchestrator.release import (
    ReleaseStop,
    bump_package_json,
    bump_package_lock,
    close_changelog,
    is_prerelease,
)

CHANGELOG = """# Changelog

## [Unreleased]
- feat: something #123456
- fix: other #654321

## [1.0.0] - 2026-01-01
- old
"""


def test_close_changelog_moves_entries():
    out = close_changelog(CHANGELOG, "1.0.1", "2026-12-29")
    assert "## [1.0.1] - 2026-12-29" in out
    assert "- feat: something #123456" in out
    assert "## [Unreleased]" in out
    assert out.index("## [Unreleased]") < out.index("## [1.0.1]")
    assert out.index("## [1.0.1]") < out.index("## [1.0.0]")
    # [Unreleased] остался пустым (между ним и новой версией нет записей)
    between = out.split("## [Unreleased]")[1].split("## [1.0.1]")[0]
    assert "- " not in between


def test_close_changelog_empty_unreleased_stops():
    text = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n- old\n"
    with pytest.raises(ReleaseStop):
        close_changelog(text, "1.0.1")


def test_close_changelog_no_unreleased_stops():
    with pytest.raises(ReleaseStop):
        close_changelog("# Changelog\n\n## [1.0.0] - 2026-01-01\n- old\n", "1.0.1")


def test_bump_package_json_preserves_format():
    text = '{\n  "name": "app-x",\n  "version": "1.0.0",\n  "private": true\n}\n'
    out = bump_package_json(text, "1.0.1")
    assert '"version": "1.0.1"' in out
    assert '"name": "app-x"' in out
    assert out.count('"version"') == 1


def test_bump_package_lock_root_and_packages():
    text = ('{\n  "name": "app-x",\n  "version": "1.0.0",\n  "packages": '
            '{"": {"version": "1.0.0"}, "node_modules/x": {"version": "9.9.9"}}\n}\n')
    out = bump_package_lock(text, "1.0.1")
    import json
    data = json.loads(out)
    assert data["version"] == "1.0.1"
    assert data["packages"][""]["version"] == "1.0.1"
    assert data["packages"]["node_modules/x"]["version"] == "9.9.9"


def test_is_prerelease():
    assert is_prerelease("1.0.0-rc.1")
    assert not is_prerelease("1.0.0")