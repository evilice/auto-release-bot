"""M3: dry-run исполнителя волны — лог всех write-операций БЕЗ исполнения.

Читает реальное состояние (манифест + GitLab + локальные клоны), проверяет
стоп-правила (порт release-prod) и показывает конкретный план: какие коммиты,
MR, теги и ожидания были бы выполнены. Никаких записей во внешние системы.

Запуск: python -m auto_release.orchestrator.executor --contour B
Реальное исполнение заморожено до явной команды (D-017); этот модуль — только
dry-run для ревью перед первым реальным прогоном.
"""

import argparse
import logging
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from auto_release.core import Settings
from auto_release.core.models import Manifest, RepoItem
from auto_release.core.registry import REGISTRY, RepoSpec
from auto_release.core.version import SEMVER_RE
from auto_release.gitlab import GitlabClient
from auto_release.orchestrator import sync, wave
from auto_release.orchestrator.blast import build_blast
from auto_release.orchestrator.completeness import build_completeness
from auto_release.orchestrator.compose import collect_dependencies, compose_item
from auto_release.orchestrator.impact import build_impact

log = logging.getLogger("executor")

SPECS = {s.full_path: s for s in REGISTRY}


def _git(repo_dir: Path, *args: str) -> str:
    if not (repo_dir / ".git").exists():
        return ""
    result = subprocess.run(
        ["git", *args], cwd=repo_dir, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def preconditions(
    spec: RepoSpec, item: RepoItem, client: GitlabClient, clones_dir: str
) -> list[dict]:
    """Стоп-правила release-prod, проверенные read-only. ok=False → стоп волны."""
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"check": name, "ok": ok, "detail": detail})

    add("gate success (D-016)", item.gate_status == "success",
        f"gate={item.gate_status or 'none'}")

    version = item.version_candidate
    add("версия-кандидат определена", bool(version), version or "не определена")
    if version:
        is_prerelease = not SEMVER_RE.match(version)
        add("не prerelease (-rc и т.п.)", not is_prerelease, version)

        tag_name = f"v{version}"
        existing = [t for t in client.tags(spec.full_path) if t["name"] == tag_name]
        if existing:
            sha = existing[0]["commit"]["id"][:10]
            add("тег не занят (коллизия)", False,
                f"{tag_name} уже существует на {sha} — стоп, разобрать вручную")
        else:
            add("тег не занят (коллизия)", True, f"{tag_name} свободен")

    head = client.branch_head(spec.full_path, spec.working_branch)["commit"]["id"]
    add("голова не устарела (re-валидация)", head == item.head_sha,
        f"origin={head[:10]} manifest={item.head_sha[:10]}")

    if spec.contour == "B":
        method = client.project(spec.full_path).get("merge_method", "merge")
        add("merge_method учтён", True, f"{method} (тег на голову prod/v1 после merge)")

    repo_dir = Path(clones_dir) / spec.local_dir
    dirty = _git(repo_dir, "status", "--porcelain")
    add("клон: рабочее дерево (инфо)", True,
        "чисто" if not dirty else f"{len(dirty.splitlines())} изменённых файлов "
        "(релизный коммит делается в отдельном worktree от origin, не затрагивает)")

    return checks


def _concrete_steps(spec: RepoSpec, item: RepoItem) -> list[dict]:
    """Конкретные write-операции шага (что было бы выполнено в реальном прогоне)."""
    version = item.version_candidate or "?"
    tag = f"v{version}"
    if spec.role == "standalone":
        return [
            {"op": "commit", "detail": f"закрыть [Unreleased], bump → {version}; "
             f"коммит 'chore: release {tag}' в {spec.working_branch}"},
            {"op": "push", "detail": f"push {spec.working_branch} без force"},
            {"op": "tag", "detail": f"annotated-тег {tag} на голову {spec.working_branch}"},
            {"op": "wait", "detail": "build по тегу → success"},
            {"op": "play", "detail": "manual deploy:prod через API → success"},
            {"op": "verify", "detail": "HTTP-доступность + маркер версии в HTML"},
        ]
    steps = [
        {"op": "commit", "detail": f"закрыть [Unreleased], bump package.json + "
         f"package-lock.json → {version}; коммит 'chore: release {tag}'"},
        {"op": "push", "detail": f"push {spec.working_branch} без force"},
        {"op": "mr", "detail": f"MR {spec.working_branch} → {spec.prod_branch} "
         f"(без сквоша, без удаления ветки), title 'chore: release {tag}'"},
        {"op": "merge", "detail": "merge (учёт merge_method; need_rebase → стоп); "
         "опрос state при 405/409"},
        {"op": "tag", "detail": f"annotated-тег {tag} на голову {spec.prod_branch}, "
         f"сверенную с релизным коммитом"},
    ]
    if spec.role == "app":
        steps += [
            {"op": "wait", "detail": f"tag-pipeline: build → deploy-prod success "
             f"(выкладка /apps/{spec.local_dir}/{tag}/module.js + APP_LINK в обе оболочки)"},
            {"op": "verify", "detail": "модуль доступен в S3 по тегу"},
        ]
    else:  # shell
        steps += [
            {"op": "wait", "detail": f"авто-конвейер {spec.prod_branch}: "
             "build-prod → deploy-prod → smoke-test"},
            {"op": "wait", "detail": "trigger-цепочка app-ов (waiting_for_resource — очередь); "
             "итог по последнему pipeline"},
            {"op": "verify", "detail": "живой бандл: APP_LINK_* в index.html актуальны; "
             "при гонке — retry build-prod ветки prod/v1"},
        ]
    return steps


def dry_run_wave(settings: Settings, manifest: Manifest, contour: str) -> dict:
    """План волны контура с проверкой стоп-правил. Ничего не исполняет."""
    manifest.impact = build_impact(manifest)
    manifest.dependencies = collect_dependencies(manifest, settings.clones_dir)
    manifest.blast = build_blast(manifest)
    manifest.completeness = build_completeness(manifest)
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    repos: list[dict] = []
    blockers: list[str] = []
    try:
        changed = [i for i in manifest.with_changes if i.contour == contour]
        for item in changed:
            spec = SPECS[item.repo]
            checks = preconditions(spec, item, client, settings.clones_dir)
            failed = [c for c in checks if not c["ok"]]
            for c in failed:
                blockers.append(f"{item.repo}: {c['check']} — {c['detail']}")
            repos.append({
                "repo": item.repo,
                "role": item.role,
                "version": f"{item.version_current} → {item.version_candidate}",
                "commits": len(item.commits),
                "prepared_release": item.prepared_release,
                "preconditions": checks,
                "steps": _concrete_steps(spec, item),
            })
    finally:
        client.close()
    return {
        "contour": contour,
        "repos": repos,
        "blockers": blockers,
        "wave_order": [s["repo"] + ": " + s["step"]
                       for s in wave.plan_wave(manifest, contour=contour)],
        "go": not blockers,
    }


def render_dry_run(result: dict) -> str:
    lines = [f"# DRY-RUN волны — контур {result['contour']} (ничего не исполнено)", ""]
    verdict = "GO — стоп-правил нет" if result["go"] else "STOP — есть блокеры"
    lines += [f"**Вердикт:** {verdict}", ""]
    if result["blockers"]:
        lines += ["## Блокеры", ""]
        lines += [f"- {b}" for b in result["blockers"]]
        lines += [""]
    for repo in result["repos"]:
        lines += [f"## {repo['repo']} ({repo['role']}): {repo['version']}, "
                  f"коммитов {repo['commits']}"
                  + (" [релизный коммит уже подготовлен]" if repo["prepared_release"] else ""), ""]
        lines += ["Стоп-правила:"]
        for c in repo["preconditions"]:
            mark = "OK " if c["ok"] else "STOP"
            lines += [f"- [{mark}] {c['check']}: {c['detail']}"]
        lines += ["", "Write-операции (были бы выполнены):"]
        for i, s in enumerate(repo["steps"], 1):
            lines += [f"{i}. [{s['op']}] {s['detail']}"]
        lines += [""]
    lines += ["## Порядок волны", ""]
    lines += [f"{i}. {s}" for i, s in enumerate(result["wave_order"], 1)]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Dry-run исполнителя волны (без исполнения)")
    parser.add_argument("--contour", choices=["A", "B"], required=True)
    parser.add_argument("--skip-sync", action="store_true", help="пропустить fetch клонов")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    if not settings.gitlab_token:
        raise SystemExit("GITLAB_TOKEN не задан")

    # Состав собираем в памяти (read-only), манифест в БД НЕ сохраняем —
    # dry-run не создаёт живой релиз и не шлёт карточку в чат.
    specs = [s for s in REGISTRY if s.contour == args.contour]
    heads = ({} if args.skip_sync
             else {s.full_path: sync.sync_repo(s, settings.clones_dir) for s in specs})
    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    manifest = Manifest(created_at=datetime.now(UTC).isoformat(timespec="seconds"))
    try:
        for spec in specs:
            head_sha = heads.get(spec.full_path) or client.branch_head(
                spec.full_path, spec.working_branch)["commit"]["id"]
            manifest.items.append(compose_item(client, spec, settings.clones_dir, head_sha))
    finally:
        client.close()

    result = dry_run_wave(settings, manifest, args.contour)
    report = render_dry_run(result)
    var_dir = Path("var")
    var_dir.mkdir(exist_ok=True)
    out = var_dir / f"dry-run-{args.contour}.md"
    out.write_text(report, encoding="utf-8")
    print(report)
    log.info("dry-run контура %s: %s (отчёт %s)", args.contour,
             "GO" if result["go"] else "STOP", out)


if __name__ == "__main__":
    main()