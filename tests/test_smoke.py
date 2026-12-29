from auto_release import __version__
from auto_release.core import ReleaseState, Settings


def test_version():
    assert __version__ == "0.0.1"


def test_states_cover_cycle():
    for state in ("draft", "syncing", "composing", "triage", "awaiting_approval",
                  "executing", "released", "incident", "blocked"):
        assert ReleaseState(state)


def test_settings_defaults():
    settings = Settings(_env_file=None)
    assert settings.release_time == "09:00"
    assert "5434" in settings.database_url
    assert settings.approver_ids == set()
