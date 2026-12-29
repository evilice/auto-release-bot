"""Git-операции волны в отдельном worktree от origin/<branch>.

Рабочее дерево пользователя не трогаем: релизный коммит делается в временном
worktree, push HEAD:<branch> без force. Стоп-правила release-prod: diverged
(non-ff push), prerelease, коллизия тега. dry_run — только лог, без git.

Интерфейс инъектируется в раннер: учебные сценарии подставляют фейк.
"""

import logging
import subprocess
import tempfile
from pathlib import Path

from auto_release.core.models import RepoItem
from auto_release.core.registry import RepoSpec
from auto_release.orchestrator.release import (
    ReleaseStop,
    bump_package_json,
    bump_package_lock,
    close_changelog,
    is_prerelease,
)

log = logging.getLogger("gitops")


class GitOps:
    def __init__(self, dry_run: bool = True) -> None:
        self.dry_run = dry_run

    def _run(self, repo_dir: Path, *args: str, check: bool = True) -> str:
        result = subprocess.run(
            ["git", *args], cwd=repo_dir, capture_output=True, text=True, check=False
        )
        if check and result.returncode != 0:
            raise ReleaseStop(f"git {' '.join(args)}: {result.stderr.strip()}")
        return result.stdout.strip()

    def release_commit(self, spec: RepoSpec, item: RepoItem, clones_dir: str) -> str:
        """Релизный коммит в worktree от origin/<branch>; возвращает SHA.

        prepared_release (голова уже chore: release vX.Y.Z) — bump не делаем.
        """
        version = item.version_candidate
        if not version:
            raise ReleaseStop(f"{spec.full_path}: версия-кандидат не определён")
        if is_prerelease(version):
            raise ReleaseStop(f"{spec.full_path}: prerelease-версия {version}")

        repo_dir = Path(clones_dir) / spec.local_dir
        if self.dry_run:
            log.info("[dry-run] %s: релизный коммит chore: release v%s (worktree от origin/%s)",
                     spec.full_path, version, spec.working_branch)
            return item.head_sha or "dry-run-sha"

        self._run(repo_dir, "fetch", "origin", spec.working_branch)
        if item.prepared_release:
            sha = self._run(repo_dir, "rev-parse", f"origin/{spec.working_branch}")
            log.info("%s: релизный коммит уже подготовлен (%s), bump не делаем",
                     spec.full_path, sha[:10])
            return sha

        with tempfile.TemporaryDirectory(prefix="ar-release-") as tmp:
            self._run(repo_dir, "worktree", "add", "--detach", tmp,
                      f"origin/{spec.working_branch}")
            wt = Path(tmp)
            try:
                changelog = (wt / "CHANGELOG.md").read_text(encoding="utf-8")
                pkg = (wt / "package.json").read_text(encoding="utf-8")
                lock = (wt / "package-lock.json").read_text(encoding="utf-8")
                (wt / "CHANGELOG.md").write_text(
                    close_changelog(changelog, version), encoding="utf-8")
                (wt / "package.json").write_text(
                    bump_package_json(pkg, version), encoding="utf-8")
                (wt / "package-lock.json").write_text(
                    bump_package_lock(lock, version), encoding="utf-8")
                self._run(wt, "add", "CHANGELOG.md", "package.json", "package-lock.json")
                self._run(wt, "commit", "-m", f"chore: release v{version}")
                sha = self._run(wt, "rev-parse", "HEAD")
            finally:
                self._run(repo_dir, "worktree", "remove", "--force", tmp, check=False)
        log.info("%s: релизный коммит v%s @ %s", spec.full_path, version, sha[:10])
        return sha

    def push_branch(self, spec: RepoSpec, clones_dir: str, sha: str) -> None:
        repo_dir = Path(clones_dir) / spec.local_dir
        if self.dry_run:
            log.info("[dry-run] %s: push %s:%s без force", spec.full_path,
                     sha[:10], spec.working_branch)
            return
        result = subprocess.run(
            ["git", "push", "origin", f"{sha}:refs/heads/{spec.working_branch}"],
            cwd=repo_dir, capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise ReleaseStop(f"{spec.full_path}: push отклонён (non-ff?) — стоп, без force: "
                              f"{result.stderr.strip()}")

    def push_tag(self, spec: RepoSpec, clones_dir: str, tag: str, sha: str) -> None:
        repo_dir = Path(clones_dir) / spec.local_dir
        if self.dry_run:
            log.info("[dry-run] %s: annotated-тег %s на %s + push", spec.full_path, tag, sha[:10])
            return
        self._run(repo_dir, "fetch", "origin", spec.prod_branch or spec.working_branch)
        existing = self._run(repo_dir, "rev-parse", "--verify", f"refs/tags/{tag}", check=False)
        if existing:
            if existing != sha:
                raise ReleaseStop(f"{spec.full_path}: тег {tag} уже на другом SHA — не двигаем")
            log.info("%s: тег %s уже на нужном SHA — повторно не пушим", spec.full_path, tag)
            return
        self._run(repo_dir, "tag", "-a", tag, "-m", tag, sha)
        result = subprocess.run(
            ["git", "push", "origin", f"refs/tags/{tag}"],
            cwd=repo_dir, capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise ReleaseStop(f"{spec.full_path}: push тега {tag} отклонён: {result.stderr.strip()}")


class FakeGitOps:
    """Фейк для учебных сценариев: программируемые сбои, без реального git."""

    def __init__(self, fail: dict | None = None, head: str = "fakesha") -> None:
        self.fail = fail or {}
        self.head = head
        self.calls: list[str] = []

    def release_commit(self, spec, item, clones_dir):
        self.calls.append(f"commit:{spec.full_path}")
        if "commit" in self.fail.get(spec.full_path, set()):
            raise ReleaseStop(f"{spec.full_path}: учебный сбой commit")
        return self.head

    def push_branch(self, spec, clones_dir, sha):
        self.calls.append(f"push:{spec.full_path}")
        if "push" in self.fail.get(spec.full_path, set()):
            raise ReleaseStop(f"{spec.full_path}: push отклонён (non-ff) — стоп, без force")

    def push_tag(self, spec, clones_dir, tag, sha):
        self.calls.append(f"tag:{spec.full_path}")
        if "tag" in self.fail.get(spec.full_path, set()):
            raise ReleaseStop(f"{spec.full_path}: тег {tag} уже на другом SHA — не двигаем")