"""Ф1: синхронизация клонов проекта и зависимостей (только fetch, без pull/checkout)."""

import logging
import subprocess
from pathlib import Path

from auto_release.core.registry import REGISTRY, RepoSpec

log = logging.getLogger("sync")


def sync_repo(spec: RepoSpec, clones_dir: str) -> str:
    """Fetch рабочей ветки; возвращает SHA origin/<branch>. Рабочее дерево не трогаем."""
    repo_dir = Path(clones_dir) / spec.local_dir
    if not (repo_dir / ".git").exists():
        raise FileNotFoundError(f"нет клона: {repo_dir}")
    subprocess.run(
        ["git", "fetch", "origin", spec.working_branch],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if spec.prod_branch:
        subprocess.run(
            ["git", "fetch", "origin", spec.prod_branch],
            cwd=repo_dir,
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        )
    result = subprocess.run(
        ["git", "rev-parse", f"origin/{spec.working_branch}"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    sha = result.stdout.strip()
    log.info("%s: %s @ %s", spec.full_path, spec.working_branch, sha[:10])
    return sha


def sync_all(clones_dir: str) -> dict[str, str]:
    heads: dict[str, str] = {}
    for spec in REGISTRY:
        heads[spec.full_path] = sync_repo(spec, clones_dir)
    return heads


def read_file_at_ref(spec: RepoSpec, clones_dir: str, ref: str, path: str) -> str | None:
    repo_dir = Path(clones_dir) / spec.local_dir
    result = subprocess.run(
        ["git", "show", f"{ref}:{path}"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout if result.returncode == 0 else None
