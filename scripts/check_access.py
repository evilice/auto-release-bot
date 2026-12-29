"""M0-проверка доступов: GitLab (токен, права, protected branches) и Kaiten.

Запуск: .venv/bin/python scripts/check_access.py
Токены берутся из .env / окружения, не печатаются.
"""

import sys

from auto_release.core import Settings
from auto_release.gitlab import GitlabClient
from auto_release.kaiten import KaitenClient

TARGETS = [
    "tusoft/goods-manager",
    "fe/core-tudocs",
    "fe/core-goods-manager-external",
]


def check_gitlab(settings: Settings) -> bool:
    if not settings.gitlab_token:
        print("GitLab: GITLAB_TOKEN не задан — пропуск")
        return False
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    ok = True
    try:
        token = client.token_self()
        user = client.current_user()
        print(f"GitLab: user={user['username']} token={token.get('name')} "
              f"scopes={token.get('scopes')} expires={token.get('expires_at')}")
        if "api" not in (token.get("scopes") or []):
            print("GitLab: ВНИМАНИЕ — нет scope api (MR/merge/tags/play недоступны)")
            ok = False
        for path in TARGETS:
            project = client.project(path)
            perm = project.get("permissions") or {}
            level = ((perm.get("project_access") or {}).get("access_level")
                     or (perm.get("group_access") or {}).get("access_level"))
            branches = client.protected_branches(path)
            names = [b["name"] for b in branches]
            print(f"  {path}: access={level} merge_method={project.get('merge_method')} "
                  f"protected={names}")
            if level is None or level < 40:
                print(f"  {path}: ВНИМАНИЕ — нужен Maintainer (40) для волны")
                ok = False
    finally:
        client.close()
    return ok


def check_kaiten(settings: Settings) -> bool:
    if not settings.kaiten_token:
        print("Kaiten: KAITEN_TOKEN не задан — пропуск")
        return False
    client = KaitenClient(settings.kaiten_url, settings.kaiten_token)
    try:
        user = client.current_user()
        print(f"Kaiten: user={user.get('username')} id={user.get('id')}")
        return True
    except Exception as exc:  # noqa: BLE001 — диагностический скрипт репортит любой сбой
        print(f"Kaiten: ОШИБКА — {exc}")
        return False
    finally:
        client.close()


def main() -> int:
    settings = Settings()
    gitlab_ok = check_gitlab(settings)
    kaiten_ok = check_kaiten(settings)
    print(f"итог: gitlab={'ok' if gitlab_ok else 'fail/skip'} "
          f"kaiten={'ok' if kaiten_ok else 'fail/skip'}")
    return 0 if gitlab_ok else 1


if __name__ == "__main__":
    sys.exit(main())
