"""Ф2: сбор состава релиза (read-only) и отчёт.

Запуск: python -m auto_release.orchestrator.compose [--skip-db] [--skip-sync]
Никаких записей в GitLab/Kaiten; в БД сохраняется только манифест.
"""

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

from auto_release.core import Settings
from auto_release.core.changelog import card_ids_from_text, parse_unreleased
from auto_release.core.models import CommitInfo, Manifest, RepoItem
from auto_release.core.registry import REGISTRY, RepoSpec
from auto_release.core.version import next_patch, prepared_release_version
from auto_release.gitlab import GitlabClient
from auto_release.kaiten import KaitenClient
from auto_release.orchestrator import db, sync
from auto_release.orchestrator.blast import build_blast, render_blast
from auto_release.orchestrator.completeness import build_completeness, render_completeness
from auto_release.orchestrator.impact import build_impact, render_impact

log = logging.getLogger("compose")

MAX_CHANGED_FILES = 500


def _latest_prod_tag(client: GitlabClient, spec: RepoSpec) -> str:
    for tag in client.tags(spec.full_path):
        name = tag["name"]
        if not name.startswith("v"):
            continue
        refs = client.commit_refs(spec.full_path, tag["commit"]["id"])
        if any(r["name"] == spec.working_branch for r in refs):
            return name
    raise RuntimeError(f"{spec.full_path}: прод-тег на {spec.working_branch} не найден")


def select_gate(pipelines: list[dict], ref: str) -> dict | None:
    """Gate = свежайший push-пайплайн рабочей ветки (не ночной e2e, D-016).

    Список пайплайнов GitLab отсортирован новыми первыми.
    """
    for p in pipelines:
        if p.get("source") == "push" and p.get("ref") == ref:
            return p
    return None


def _prod_version(client: GitlabClient, spec: RepoSpec, clones_dir: str, prod_ref: str) -> str:
    if spec.contour == "B":
        raw = sync.read_file_at_ref(spec, clones_dir, f"origin/{prod_ref}", "package.json")
    else:
        raw = client.file_at_ref(spec.full_path, "package.json", prod_ref)
    if raw is None:
        return ""
    return json.loads(raw).get("version", "")


def compose_item(
    client: GitlabClient, spec: RepoSpec, clones_dir: str, head_sha: str
) -> RepoItem:
    item = RepoItem(
        repo=spec.full_path,
        role=spec.role,
        contour=spec.contour,
        working_branch=spec.working_branch,
        head_sha=head_sha,
    )
    try:
        if spec.contour == "B":
            prod_ref = spec.prod_branch
        else:
            prod_ref = _latest_prod_tag(client, spec)
        item.prod_ref = prod_ref

        comparison = client.compare(spec.full_path, prod_ref, spec.working_branch)
        commits = comparison.get("commits") or []
        item.commits = [
            CommitInfo(
                sha=c["id"],
                title=c["title"],
                author=c.get("author_name", ""),
                card_ids=card_ids_from_text(c["title"]),
            )
            for c in commits
        ]
        item.changed_files = [
            d.get("new_path") or d.get("old_path", "")
            for d in (comparison.get("diffs") or [])
        ][:MAX_CHANGED_FILES]
        item.has_changes = bool(commits)

        changelog = sync.read_file_at_ref(
            spec, clones_dir, f"origin/{spec.working_branch}", "CHANGELOG.md"
        )
        if changelog:
            section = parse_unreleased(changelog)
            item.changelog_entries = [e.text for e in section.entries]

        cards: dict[str, None] = {}
        for card_id in card_ids_from_text("\n".join(item.changelog_entries)):
            cards.setdefault(card_id)
        for commit in item.commits:
            for card_id in commit.card_ids:
                cards.setdefault(card_id)
        item.card_ids = list(cards)

        item.version_current = _prod_version(client, spec, clones_dir, prod_ref)
        head_title = commits[-1]["title"] if commits else ""
        prepared = prepared_release_version(head_title)
        if prepared:
            item.version_candidate = prepared
            item.prepared_release = True
        elif item.version_current:
            item.version_candidate = next_patch(item.version_current)

        gate = select_gate(client.pipelines_for_sha(spec.full_path, head_sha), spec.working_branch)
        if gate:
            item.gate_status = gate["status"]
            item.gate_web_url = gate.get("web_url", "")
        else:
            item.gate_status = "none"
    except Exception as exc:  # noqa: BLE001 — сбой одного репо не валит весь сбор состава
        item.error = str(exc)
        log.error("%s: %s", spec.full_path, exc)
    return item


def enrich_kaiten(manifest: Manifest, settings: Settings) -> dict[str, dict]:
    """Опционально: заголовки карточек. Без токена — пропуск."""
    if not settings.kaiten_token or not manifest.all_card_ids:
        return {}
    client = KaitenClient(settings.kaiten_url, settings.kaiten_token)
    cards: dict[str, dict] = {}
    try:
        for card_id in manifest.all_card_ids:
            try:
                card = client.card(card_id)
                cards[card_id] = {"title": card.get("title", ""), "archived": card.get("archived")}
            except Exception as exc:  # noqa: BLE001 — недоступная карточка не валит обогащение
                cards[card_id] = {"error": str(exc)}
    finally:
        client.close()
    return cards


def collect_dependencies(manifest: Manifest, clones_dir: str) -> dict[str, dict]:
    """@fe/* зависимости app-ов/оболочек из package.json (данные для Ф3/Ф4)."""
    specs = {s.full_path: s for s in REGISTRY}
    deps: dict[str, dict] = {}
    for item in manifest.items:
        spec = specs.get(item.repo)
        if spec is None or item.role == "standalone":
            continue
        raw = sync.read_file_at_ref(
            spec, clones_dir, f"origin/{item.working_branch}", "package.json"
        )
        if not raw:
            continue
        try:
            pkg = json.loads(raw)
        except json.JSONDecodeError:
            continue
        merged = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        deps[item.repo] = {k: v for k, v in merged.items() if k.startswith("@fe/")}
    return deps


def render_report(manifest: Manifest, cards: dict[str, dict]) -> str:
    lines = [f"# Состав релиза — {manifest.created_at}", ""]
    for contour, title in (("A", "Контур A — tusoft/goods-manager"),
                           ("B", "Контур B — волна app-* + оболочки")):
        lines += [f"## {title}", ""]
        items = [i for i in manifest.items if i.contour == contour]
        changed = [i for i in items if i.has_changes]
        if not changed:
            lines += ["Изменений нет — релиз не требуется.", ""]
        for item in items:
            if item.error:
                lines.append(f"### {item.repo} — ОШИБКА: {item.error}")
                lines.append("")
                continue
            if not item.has_changes:
                lines.append(f"- {item.repo}: без изменений")
                continue
            version = (
                f"{item.version_current} → {item.version_candidate}"
                if item.version_candidate else "версия не определена"
            )
            if item.prepared_release:
                version += " (релизный коммит уже подготовлен)"
            lines.append(
                f"### {item.repo} ({item.role}): {version}, "
                f"коммитов: {len(item.commits)}, gate: {item.gate_status}"
            )
            for entry in item.changelog_entries:
                lines.append(f"- {entry}")
            if item.card_ids:
                lines.append(f"- карточки: {', '.join('#' + c for c in item.card_ids)}")
            lines.append("")
    lines += render_impact(manifest.impact)
    lines += render_blast(manifest.blast)
    lines += render_completeness(manifest.completeness)
    if cards:
        lines += ["## Карточки Kaiten", ""]
        for card_id, info in cards.items():
            title = info.get("title") or info.get("error", "?")
            lines.append(f"- #{card_id}: {title}")
        lines.append("")
    lines += ["## Черновик нотиса", ""]
    for item in manifest.with_changes:
        lines.append(f"**{item.repo} {item.version_candidate}**")
        for entry in item.changelog_entries:
            lines.append(f"- {entry}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Сбор состава релиза (read-only)")
    parser.add_argument("--skip-db", action="store_true", help="не сохранять манифест в БД")
    parser.add_argument("--skip-sync", action="store_true", help="пропустить fetch клонов (Ф1)")
    parser.add_argument("--contour", choices=["A", "B"], default=None,
                        help="только контур A или B (M3: контуры независимы)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    if not settings.gitlab_token:
        raise SystemExit("GITLAB_TOKEN не задан")

    specs = [s for s in REGISTRY if args.contour is None or s.contour == args.contour]

    if not args.skip_db:
        db.ensure_schema(settings.database_url)
        active = db.active_release(settings.database_url, contour=args.contour)
        if active:
            raise SystemExit(
                f"активный релиз #{active['id']} ({active['status']}) — сбор состава заблокирован"
            )

    if args.skip_sync:
        heads = {}
    else:
        heads = {s.full_path: sync.sync_repo(s, settings.clones_dir) for s in specs}

    client = GitlabClient(settings.gitlab_url, settings.gitlab_token)
    manifest = Manifest(created_at=datetime.now(UTC).isoformat(timespec="seconds"))
    try:
        for spec in specs:
            head_sha = heads.get(spec.full_path) or client.branch_head(
                spec.full_path, spec.working_branch
            )["commit"]["id"]
            manifest.items.append(compose_item(client, spec, settings.clones_dir, head_sha))
    finally:
        client.close()

    cards = enrich_kaiten(manifest, settings)
    manifest.impact = build_impact(manifest)
    manifest.dependencies = collect_dependencies(manifest, settings.clones_dir)
    manifest.blast = build_blast(manifest)
    manifest.completeness = build_completeness(manifest)
    report = render_report(manifest, cards)

    release_id = None
    if not args.skip_db:
        release_id = db.save_manifest(
            settings.database_url,
            manifest.model_dump_json(),
            [i.model_dump() for i in manifest.items],
            contour=args.contour or "",
        )

    var_dir = Path("var")
    var_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report_path = var_dir / f"compose-{stamp}.md"
    report_path.write_text(report, encoding="utf-8")

    changed = manifest.with_changes
    log.info(
        "готово: репо с изменениями %d/%d, карточек %d, манифест %s, отчёт %s",
        len(changed), len(manifest.items), len(manifest.all_card_ids),
        release_id if release_id is not None else "не сохранялся", report_path,
    )
    print(report)


if __name__ == "__main__":
    main()
