"""Проверка живого бандла оболочек (порт release-prod «Проверка живого бандла»).

Тег и success джоб не подтверждают, что версия доехала до пользователя. Читаем
живой прод: index.html → /shell/<release>/assets/index-*.js → в минифицированном
бандле version:"<NEW>" и APP_LINK_<APP>:"/apps/<app>/v<версия>/module.js".
Извлекаем regex'ом, не читаем строку целиком. Расхождение → перечитать (кеш).
"""

import re

import httpx

PROD_URLS = {
    "fe/core-tudocs": "https://app.tudocs.ru",
    "fe/core-goods-manager-external": "https://tu.tusoft.ru",
}

BUNDLE_PATH_RE = re.compile(r"/shell/[^\"\s]+/assets/index-[^\"\s]+\.js")
VERSION_RE = re.compile(r'version:"([0-9][^"]*)"')
APP_LINK_RE = re.compile(r'(APP_LINK_[A-Z_]+):"([^"]*)"')


class VerifyError(Exception):
    """Живой бандл не подтверждает выпущенные версии."""


def app_link_var(app_dir: str) -> str:
    """app-account-toolset → APP_LINK_ACCOUNT_TOOLSET (как в fe/ci)."""
    return "APP_LINK_" + app_dir.removeprefix("app-").upper().replace("-", "_")


def expected_link(app_dir: str, version: str) -> str:
    return f"/apps/{app_dir}/v{version}/module.js"


def fetch_bundle(prod_url: str, http: httpx.Client) -> tuple[str, str]:
    html = http.get(prod_url + "/", timeout=30).text
    m = BUNDLE_PATH_RE.search(html)
    if not m:
        raise VerifyError(f"{prod_url}: в index.html нет пути /shell/<release>/assets/index-*.js")
    path = m.group(0)
    js = http.get(prod_url + path, timeout=30).text
    return path, js


def parse_bundle(js: str) -> dict:
    version = VERSION_RE.search(js)
    links = dict(APP_LINK_RE.findall(js))
    return {"version": version.group(1) if version else None, "links": links}


def verify_shell(prod_url: str, expected_shell_version: str | None,
                 expected_apps: dict[str, str], http: httpx.Client) -> dict:
    """expected_apps: {app_dir: version}. expected_shell_version=None — не проверять."""
    path, js = fetch_bundle(prod_url, http)
    parsed = parse_bundle(js)
    mismatches: list[str] = []
    if expected_shell_version and parsed["version"] != expected_shell_version:
        mismatches.append(f"shell version: live={parsed['version']} "
                          f"expected={expected_shell_version}")
    for app_dir, ver in expected_apps.items():
        var = app_link_var(app_dir)
        want = expected_link(app_dir, ver)
        live = parsed["links"].get(var)
        if live != want:
            mismatches.append(f"{var}: live={live} expected={want}")
    return {"ok": not mismatches, "bundle": path, "version": parsed["version"],
            "mismatches": mismatches}


def verify_module(base_url: str, app_dir: str, version: str, http: httpx.Client) -> bool:
    """Модуль доступен в S3 по тегу (через домен оболочки)."""
    url = base_url + expected_link(app_dir, version)
    resp = http.get(url, timeout=30)
    return resp.status_code == 200