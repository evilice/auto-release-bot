"""Откат модуля приложения (порт release-prod «rollback-module»), M3.

Механика fe/ci: manual-джоба rollback-module в tag-pipeline оболочки делает
PUT APP_LINK_<APP> = /apps/<app>/<vX.Y.Z>/module.js и триггерит pipeline
оболочки на prod/v1 (пересборка + деплой + smoke). Бот запускает её только
после явного подтверждения оператора и только при real_execution_enabled.

Перед откатом сохраняем бэкап живого index.html и текущего APP_LINK;
после — ждём trigger-цепочку и проверяем живой бандл. Стоп — ReleaseStop,
никаких force и повторных запусков без команды оператора.
"""

import json
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from auto_release.core.registry import REGISTRY
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import livebundle
from auto_release.orchestrator.livebundle import PROD_URLS
from auto_release.orchestrator.release import ReleaseStop
from auto_release.orchestrator.runner import RUNNING, TERMINAL_BAD

log = logging.getLogger("rollback")

ROLLBACK_VERSION_RE = re.compile(r"^v\d+\.\d+\.\d+$")
APP_REPOS = {s.full_path for s in REGISTRY if s.role == "app"}


class RollbackRunner:
    def __init__(self, client: GitlabClient, dry_run: bool = True,
                 poll_seconds: int = 25, budget_seconds: int = 2400,
                 backups_dir: str = "var/rollback-backups",
                 http_factory=httpx.Client) -> None:
        self.client = client
        self.dry_run = dry_run
        self.poll_seconds = poll_seconds
        self.budget_seconds = budget_seconds
        self.backups_dir = backups_dir
        self.http_factory = http_factory

    def plan(self, shell_repo: str, app_dir: str, version: str) -> dict:
        if shell_repo not in PROD_URLS:
            raise ReleaseStop(f"{shell_repo}: не оболочка контура B — откат недоступен")
        app_repo = f"fe/{app_dir}"
        if app_repo not in APP_REPOS:
            raise ReleaseStop(f"{app_repo}: не app контура B — откат недоступен")
        if not ROLLBACK_VERSION_RE.match(version):
            raise ReleaseStop(f"{version}: ROLLBACK_VERSION должен быть vX.Y.Z "
                              "(стабильный тег, с префиксом v)")
        if self.client.get_tag(app_repo, version) is None:
            raise ReleaseStop(f"{app_repo}: тег {version} не существует — откатывать некуда")
        pipeline_id, job_id = self._find_job(shell_repo)
        return {"shell": shell_repo, "app": app_dir, "version": version,
                "pipeline_id": pipeline_id, "job_id": job_id}

    def execute(self, shell_repo: str, app_dir: str, version: str) -> dict:
        plan = self.plan(shell_repo, app_dir, version)
        if self.dry_run:
            log.info("[dry-run] откат %s → %s в %s (job %s) — без записей",
                     app_dir, version, shell_repo, plan["job_id"])
            return {**plan, "dry_run": True}
        backup = self._backup(shell_repo, app_dir)
        self.client.play_job(shell_repo, plan["job_id"],
                             {"APP_NAME": app_dir, "ROLLBACK_VERSION": version})
        self._wait_job(shell_repo, plan["pipeline_id"], plan["job_id"])
        self._wait_chain(shell_repo)
        res = self._verify(shell_repo, app_dir, version)
        log.info("%s: откат %s → %s завершён (бандл %s)", shell_repo, app_dir, version,
                 res["bundle"])
        return {**plan, "dry_run": False, "backup": backup, "bundle": res["bundle"]}

    # --- поиск джобы ------------------------------------------------------

    def _find_job(self, shell_repo: str) -> tuple[int, int]:
        for p in self.client.pipelines(shell_repo):
            for j in self.client.pipeline_jobs(shell_repo, p["id"]):
                if j["name"] == "rollback-module" and j["status"] == "manual":
                    return p["id"], j["id"]
        raise ReleaseStop(f"{shell_repo}: manual-джоба rollback-module не найдена "
                          "в последних pipeline — откат вручную по runbook")

    # --- бэкап живого состояния -------------------------------------------

    def _backup(self, shell_repo: str, app_dir: str) -> dict:
        url = PROD_URLS[shell_repo]
        with self.http_factory() as http:
            path, js = livebundle.fetch_bundle(url, http)
            html = http.get(url + "/", timeout=30).text
        parsed = livebundle.parse_bundle(js)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        d = Path(self.backups_dir) / shell_repo.split("/", 1)[1] / stamp
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(html, encoding="utf-8")
        var = livebundle.app_link_var(app_dir)
        meta = {"shell": shell_repo, "bundle": path, "shell_version": parsed["version"],
                "app": app_dir, "previous_link": parsed["links"].get(var),
                "taken_at": stamp}
        (d / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        return {**meta, "dir": str(d)}

    # --- ожидание и проверка ----------------------------------------------

    def _wait_job(self, shell_repo: str, pipeline_id: int, job_id: int) -> None:
        deadline = time.monotonic() + self.budget_seconds
        while True:
            for j in self.client.pipeline_jobs(shell_repo, pipeline_id):
                if j["id"] != job_id:
                    continue
                if j["status"] == "success":
                    return
                if j["status"] in TERMINAL_BAD:
                    raise ReleaseStop(f"{shell_repo}: rollback-module={j['status']} — стоп")
            if time.monotonic() >= deadline:
                raise ReleaseStop(f"{shell_repo}: rollback-module не success за бюджет")
            time.sleep(self.poll_seconds)

    def _wait_chain(self, shell_repo: str) -> None:
        deadline = time.monotonic() + self.budget_seconds
        while True:
            pipes = self.client.pipelines_for_ref(shell_repo, "prod/v1")
            if not any(p["status"] in RUNNING for p in pipes):
                return
            if time.monotonic() >= deadline:
                raise ReleaseStop(f"{shell_repo}: trigger-цепочка не завершилась за бюджет")
            time.sleep(self.poll_seconds)

    def _verify(self, shell_repo: str, app_dir: str, version: str) -> dict:
        url = PROD_URLS[shell_repo]
        apps = {app_dir: version[1:]}
        with self.http_factory() as http:
            res = livebundle.verify_shell(url, None, apps, http)
            if not res["ok"]:
                time.sleep(self.poll_seconds)  # index.html может отдаваться из кеша
                res = livebundle.verify_shell(url, None, apps, http)
            if not res["ok"]:
                raise ReleaseStop(f"{shell_repo}: живой бандл после отката не подтверждает "
                                  f"{app_dir} {version}: {'; '.join(res['mismatches'])}")
        return res