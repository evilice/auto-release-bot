from urllib.parse import quote

import httpx


class GitlabClient:
    """Тонкий адаптер GitLab REST. Волновые операции добавляются в M3–M4."""

    def __init__(self, base_url: str, token: str) -> None:
        self._http = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/api/v4",
            headers={"PRIVATE-TOKEN": token},
            timeout=30,
        )

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str) -> dict | list:
        resp = self._http.get(path)
        resp.raise_for_status()
        return resp.json()

    def current_user(self) -> dict:
        return self._get("/user")

    def token_self(self) -> dict:
        return self._get("/personal_access_tokens/self")

    def project(self, full_path: str) -> dict:
        return self._get(f"/projects/{quote(full_path, safe='')}")

    def protected_branches(self, full_path: str) -> list:
        return self._get(f"/projects/{quote(full_path, safe='')}/protected_branches")

    def _project_path(self, full_path: str) -> str:
        return f"/projects/{quote(full_path, safe='')}"

    def branch_head(self, full_path: str, branch: str) -> dict:
        return self._get(f"{self._project_path(full_path)}/repository/branches/{quote(branch, safe='')}")

    def compare(self, full_path: str, base: str, head: str) -> dict:
        return self._get(
            f"{self._project_path(full_path)}/repository/compare"
            f"?from={quote(base, safe='')}&to={quote(head, safe='')}"
        )

    def tags(self, full_path: str, per_page: int = 30) -> list:
        return self._get(
            f"{self._project_path(full_path)}/repository/tags"
            f"?per_page={per_page}&order_by=updated&sort=desc"
        )

    def commit_refs(self, full_path: str, sha: str) -> list:
        return self._get(
            f"{self._project_path(full_path)}/repository/commits/{sha}/refs?type=branch"
        )

    def pipelines_for_sha(self, full_path: str, sha: str) -> list:
        return self._get(f"{self._project_path(full_path)}/pipelines?sha={sha}&per_page=20")

    def file_at_ref(self, full_path: str, file_path: str, ref: str) -> str:
        resp = self._http.get(
            f"{self._project_path(full_path)}/repository/files/{quote(file_path, safe='')}/raw",
            params={"ref": ref},
        )
        resp.raise_for_status()
        return resp.text
