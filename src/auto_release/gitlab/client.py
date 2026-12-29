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
