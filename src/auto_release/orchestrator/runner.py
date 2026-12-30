"""Реальный исполнитель волны контура B (порт release-prod), M3.

Гейт безопасности: dry_run=True (по умолчанию) — только лог, никаких записей
в GitLab/git. Реальное исполнение — dry_run=False ТОЛЬКО по явной команде
оператора (D-017: запуски заморожены). Стоп-правила release-prod поднимают
ReleaseStop без force и без побочных эффектов; идемпотентность — запросом
реального состояния (открытый MR, существующий тег) перед созданием.

Клиент и git-операции инъектируются: учебные сценарии подставляют фейки.
"""

import logging
import time

import httpx

from auto_release.core.models import Manifest
from auto_release.core.registry import REGISTRY
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import livebundle
from auto_release.orchestrator.e2e import E2E_STEP, E2eError, E2eRunner
from auto_release.orchestrator.gitops import GitOps
from auto_release.orchestrator.livebundle import PROD_URLS
from auto_release.orchestrator.release import ReleaseStop
from auto_release.orchestrator.triage import triage
from auto_release.orchestrator.wave import plan_wave

log = logging.getLogger("runner")

SPECS = {s.full_path: s for s in REGISTRY}
TERMINAL_BAD = {"failed", "canceled"}
RUNNING = {"created", "pending", "running", "waiting_for_resource"}


class WaveRunner:
    def __init__(self, client: GitlabClient, git: GitOps, dry_run: bool = True,
                 poll_seconds: int = 25, budget_seconds: int = 2400,
                 clones_dir: str = "/home/sp/projects/TU",
                 http_factory=httpx.Client) -> None:
        self.client = client
        self.git = git
        self.dry_run = dry_run
        self.poll_seconds = poll_seconds
        self.budget_seconds = budget_seconds
        self.clones_dir = clones_dir
        self.http_factory = http_factory
        self.ctx: dict[str, dict] = {}
        self.items: dict[str, object] = {}
        self.impact: dict = {}
        self.heartbeat = None
        self.e2e_results: dict = {}
        self.e2e_verdict: dict = {}
        self._e2e: E2eRunner | None = None

    def run(self, manifest: Manifest, contour: str) -> dict:
        self.items = {i.repo: i for i in manifest.with_changes if i.contour == contour}
        self.impact = manifest.impact
        steps = plan_wave(manifest, contour=contour)
        done = []
        for step in steps:
            self.run_step(step["repo"], step["step"])
            done.append(step)
        return {"steps": len(done), "repos": list(self.items), "dry_run": self.dry_run}

    def run_step(self, repo: str, action: str) -> None:
        if repo == "*":
            if action == E2E_STEP:
                self._run_e2e()
            else:
                self._wait_all_apps()
            return
        spec = SPECS[repo]
        item = self.items[repo]
        ctx = self.ctx.setdefault(repo, {})
        if action == "релизный коммит":
            ctx["sha"] = self.git.release_commit(spec, item, self._clones_dir())
        elif action == "push":
            self.git.push_branch(spec, self._clones_dir(), ctx.get("sha", item.head_sha))
        elif action == "MR":
            ctx["iid"] = self._ensure_mr(spec, item)
        elif action in ("merge", "merge prod/v1"):
            ctx["merge_sha"] = self._merge(spec, item, ctx["iid"])
        elif action == "тег":
            self._tag(spec, item, ctx["merge_sha"])
        elif action == "deploy-prod" and spec.role == "app":
            self._wait_app_deploy(spec, item)
        elif action in ("build-prod", "deploy-prod", "smoke-test") and spec.role == "shell":
            self._wait_shell(spec, item, ctx.get("merge_sha", item.head_sha))
        elif action == "verify":
            self._verify_module(spec, item)
        elif action == "проверка живого бандла":
            self._verify_live_bundle()
        else:
            log.info("%s: шаг '%s' — без операции (учтён)", repo, action)

    def _clones_dir(self) -> str:
        return self.clones_dir

    def _run_e2e(self) -> None:
        sections = list(self.impact.get("plan") or [])
        if not sections:
            log.info("e2e: план тестов пуст — прогон не нужен")
            return
        if self._e2e is None:
            self._e2e = E2eRunner(self.client, dry_run=self.dry_run,
                                  heartbeat=self.heartbeat)
        self._e2e.run(sections)
        self.e2e_results = self._e2e.results
        report = triage(self._e2e.defects, sections, self._e2e.passed_names)
        self.e2e_verdict = report
        if report["verdict"] == "no-go":
            blockers = [d for d in report["defects"] if d["class"] == "блокер"]
            detail = "; ".join(f"{d['section']}: {d['name']}" for d in blockers)
            raise E2eError(f"no-go — блокер(ы) e2e: {detail}")

    # --- MR / merge / tag -------------------------------------------------

    def _ensure_mr(self, spec, item) -> int:
        title = f"chore: release v{item.version_candidate}"
        if self.dry_run:
            log.info("[dry-run] %s: MR %s → %s '%s'", spec.full_path,
                     spec.working_branch, spec.prod_branch, title)
            return 0
        opened = self.client.open_merge_requests(spec.full_path, spec.working_branch, spec.prod_branch)
        if opened:
            mr = opened[0]
            self.client.update_merge_request(spec.full_path, mr["iid"],
                                             squash=False, remove_source_branch=False)
            return mr["iid"]
        mr = self.client.create_merge_request(spec.full_path, spec.working_branch,
                                              spec.prod_branch, title)
        return mr["iid"]

    def _merge(self, spec, item, iid: int) -> str:
        if self.dry_run:
            log.info("[dry-run] %s: merge MR !%s (учёт merge_method, need_rebase → стоп)",
                     spec.full_path, iid)
            return item.head_sha
        mr = self.client.get_merge_request(spec.full_path, iid)
        if mr.get("detailed_merge_status") == "need_rebase":
            raise ReleaseStop(f"{spec.full_path}: need_rebase — стоп без rebase, эскалация")
        head_sha = mr["diff_refs"]["head_sha"]
        deadline = time.monotonic() + self.budget_seconds
        while True:
            mr = self.client.get_merge_request(spec.full_path, iid)
            if mr["state"] == "merged":
                break
            try:
                self.client.accept_merge_request(spec.full_path, iid, head_sha)
            except Exception as exc:  # noqa: BLE001 — 405/409 пока идёт head-pipeline: не отказ
                log.info("%s: merge временно отклонён (%s) — опрос state", spec.full_path, exc)
            if time.monotonic() >= deadline:
                raise ReleaseStop(f"{spec.full_path}: merge не завершился за бюджет — инцидент")
            time.sleep(self.poll_seconds)
        if not self.client.branch_head(spec.full_path, spec.working_branch):
            raise ReleaseStop(f"{spec.full_path}: ветка {spec.working_branch} удалена — стоп")
        merge_sha = mr.get("merge_commit_sha")
        if not merge_sha:
            method = self.client.project(spec.full_path).get("merge_method")
            prod_head = self.client.branch_head(spec.full_path, spec.prod_branch)["commit"]["id"]
            if method == "ff" and prod_head == head_sha:
                merge_sha = prod_head
            else:
                raise ReleaseStop(f"{spec.full_path}: SHA merge не определён — тег не ставим")
        return merge_sha

    def _tag(self, spec, item, merge_sha: str) -> None:
        tag = f"v{item.version_candidate}"
        if self.dry_run:
            log.info("[dry-run] %s: тег %s на %s", spec.full_path, tag, merge_sha[:10])
            return
        existing = self.client.get_tag(spec.full_path, tag)
        if existing and existing["commit"]["id"] != merge_sha:
            raise ReleaseStop(f"{spec.full_path}: тег {tag} на другом SHA — не двигаем")
        self.git.push_tag(spec, self._clones_dir(), tag, merge_sha)

    # --- Ожидание пайплайнов ---------------------------------------------

    def _poll_job(self, full_path: str, ref: str, job_name: str, sha: str | None = None) -> dict:
        deadline = time.monotonic() + self.budget_seconds
        while True:
            for p in self.client.pipelines_for_ref(full_path, ref):
                if sha and p.get("sha") != sha:
                    continue
                for j in self.client.pipeline_jobs(full_path, p["id"]):
                    if j["name"] != job_name:
                        continue
                    if j["status"] == "success":
                        return j
                    if j["status"] in TERMINAL_BAD:
                        raise ReleaseStop(f"{full_path}: {job_name}={j['status']} "
                                          f"(pipeline {p['id']}) — стоп")
            if time.monotonic() >= deadline:
                raise ReleaseStop(f"{full_path}: {job_name} не success за бюджет — инцидент")
            time.sleep(self.poll_seconds)

    def _wait_app_deploy(self, spec, item) -> None:
        tag = f"v{item.version_candidate}"
        if self.dry_run:
            log.info("[dry-run] %s: ожидание deploy-prod по тегу %s", spec.full_path, tag)
            return
        self._poll_job(spec.full_path, tag, "deploy-prod")

    def _wait_shell(self, spec, item, merge_sha: str) -> None:
        tag = f"v{item.version_candidate}"
        if self.dry_run:
            log.info("[dry-run] %s: ожидание tag-build + build-prod/deploy-prod/smoke-test",
                     spec.full_path)
            return
        self._poll_job(spec.full_path, tag, "tag-build")
        self._poll_job(spec.full_path, spec.prod_branch, "build-prod", sha=merge_sha)
        self._poll_job(spec.full_path, spec.prod_branch, "deploy-prod", sha=merge_sha)
        self._poll_job(spec.full_path, spec.prod_branch, "smoke-test", sha=merge_sha)

    def _wait_all_apps(self) -> None:
        apps = [r for r, i in self.items.items() if i.role == "app"]
        if self.dry_run:
            log.info("[dry-run] ожидание success deploy-prod всех app-ов: %s", ", ".join(apps))
            return
        for repo in apps:
            self._wait_app_deploy(SPECS[repo], self.items[repo])

    def _verify_module(self, spec, item) -> None:
        app_dir = spec.local_dir
        version = item.version_candidate
        if self.dry_run:
            log.info("[dry-run] %s: модуль /apps/%s/v%s/module.js доступен", spec.full_path,
                     app_dir, version)
            return
        base = PROD_URLS["fe/core-tudocs"]
        with self.http_factory() as http:
            if not livebundle.verify_module(base, app_dir, version, http):
                raise ReleaseStop(f"{spec.full_path}: модуль v{version} недоступен в S3")

    def _wait_trigger_chain(self, shell_repo: str) -> None:
        spec = SPECS[shell_repo]
        deadline = time.monotonic() + self.budget_seconds
        while True:
            pipes = self.client.pipelines_for_ref(shell_repo, spec.prod_branch)
            if not any(p["status"] in RUNNING for p in pipes):
                return
            if time.monotonic() >= deadline:
                raise ReleaseStop(f"{shell_repo}: trigger-цепочка не завершилась за бюджет")
            time.sleep(self.poll_seconds)

    def _verify_live_bundle(self) -> None:
        apps = {i.repo.split("/", 1)[1]: i.version_candidate
                for i in self.items.values() if i.role == "app"}
        if self.dry_run:
            log.info("[dry-run] живой бандл обеих оболочек: version + APP_LINK_* для %s",
                     ", ".join(apps))
            return
        for shell in PROD_URLS:
            self._wait_trigger_chain(shell)
        with self.http_factory() as http:
            for shell, url in PROD_URLS.items():
                item = self.items.get(shell)
                expected_ver = item.version_candidate if item else None
                res = livebundle.verify_shell(url, expected_ver, apps, http)
                if not res["ok"]:
                    time.sleep(self.poll_seconds)  # index.html может отдаваться из кеша
                    res = livebundle.verify_shell(url, expected_ver, apps, http)
                if not res["ok"]:
                    raise ReleaseStop(f"{shell}: живой бандл не подтверждает версии: "
                                      f"{'; '.join(res['mismatches'])}")
                log.info("%s: живой бандл OK (%s, version=%s)", shell, res["bundle"],
                         res["version"])