import pytest

from auto_release.core.version import next_patch, prepared_release_version


def test_next_patch():
    assert next_patch("2.18.3") == "2.18.4"
    assert next_patch("v0.7.12") == "0.7.13"


def test_next_patch_invalid():
    with pytest.raises(ValueError):
        next_patch("не-версия")


def test_prepared_release_detected():
    assert prepared_release_version("chore: release v2.18.4") == "2.18.4"
    assert prepared_release_version("chore: release 0.7.13") == "0.7.13"


def test_regular_commit_not_prepared():
    assert prepared_release_version("feat: новый функционал (#76624288)") is None
    assert prepared_release_version("chore: release v2.18.4 — что-то ещё") is None
