"""Проверка живого бандла (M3): regex по минифицированному JS, без сети."""

import pytest
from fakes import FakeHttp

from auto_release.orchestrator.livebundle import (
    VerifyError,
    app_link_var,
    expected_link,
    fetch_bundle,
    parse_bundle,
    verify_module,
    verify_shell,
)


def test_app_link_var_matches_fe_ci():
    assert app_link_var("app-edo") == "APP_LINK_EDO"
    assert app_link_var("app-account-toolset") == "APP_LINK_ACCOUNT_TOOLSET"
    assert app_link_var("app-counterparties") == "APP_LINK_COUNTERPARTIES"


def test_parse_bundle_minified():
    js = 'const e={version:"0.7.12",APP_LINK_EDO:"/apps/app-edo/v0.7.45/module.js"};'
    parsed = parse_bundle(js)
    assert parsed["version"] == "0.7.12"
    assert parsed["links"]["APP_LINK_EDO"] == "/apps/app-edo/v0.7.45/module.js"


def test_parse_bundle_without_version():
    assert parse_bundle("const x=1;")["version"] is None


def test_verify_shell_ok():
    with FakeHttp() as http:
        res = verify_shell("https://app.tudocs.ru", "0.7.12", {"app-edo": "0.7.46"}, http)
    assert res["ok"]
    assert res["version"] == "0.7.12"
    assert res["bundle"] == "/shell/prod-v1-1/assets/index-abc.js"


def test_verify_shell_mismatches():
    with FakeHttp(shell_version="0.7.11",
                  links={"APP_LINK_EDO": "/apps/app-edo/v0.7.45/module.js"}) as http:
        res = verify_shell("https://app.tudocs.ru", "0.7.12", {"app-edo": "0.7.46"}, http)
    assert not res["ok"]
    assert len(res["mismatches"]) == 2


def test_verify_shell_skips_shell_version_when_none():
    with FakeHttp(shell_version="0.7.11") as http:
        res = verify_shell("https://tu.tusoft.ru", None, {"app-edo": "0.7.46"}, http)
    assert res["ok"]


def test_verify_module_404():
    with FakeHttp(module_status=404) as http:
        assert not verify_module("https://app.tudocs.ru", "app-edo", "0.7.46", http)
    with FakeHttp() as http:
        assert verify_module("https://app.tudocs.ru", "app-edo", "0.7.46", http)


def test_fetch_bundle_without_path_raises():
    class NoPath(FakeHttp):
        def get(self, url, timeout=None):
            return type("R", (), {"text": "<html>нет бандла</html>", "status_code": 200})()

    with NoPath() as http, pytest.raises(VerifyError, match="нет пути"):
        fetch_bundle("https://app.tudocs.ru", http)


def test_expected_link():
    assert expected_link("app-edo", "0.7.46") == "/apps/app-edo/v0.7.46/module.js"