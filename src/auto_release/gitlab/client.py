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

    # --- Write-операции волны (M3). Вызываются только реальным исполнителем
    # --- при dry_run=False и явной команде; dry-run их не трогает.

    def _post(self, path: str, data: dict) -> dict:
        resp = self._http.post(path, json=data)
        resp.raise_for_status()
        return resp.json()

    def _put(self, path: str, data: dict) -> dict:
        resp = self._http.put(path, json=data)
        resp.raise_for_status()
        return resp.json()

    def open_merge_requests(self, full_path: str, source: str, target: str) -> list:
        return self._get(
            f"{self._project_path(full_path)}/merge_requests"
            f"?source_branch={quote(source, safe='')}&target_branch={quote(target, safe='')}"
            "&state=opened"
        )

    def create_merge_request(self, full_path: str, source: str, target: str, title: str) -> dict:
        return self._post(f"{self._project_path(full_path)}/merge_requests", {
            "source_branch": source, "target_branch": target, "title": title,
            "squash": False, "remove_source_branch": False,
        })

    def update_merge_request(self, full_path: str, iid: int, **flags) -> dict:
        return self._put(f"{self._project_path(full_path)}/merge_requests/{iid}", flags)

    def get_merge_request(self, full_path: str, iid: int) -> dict:
        return self._get(f"{self._project_path(full_path)}/merge_requests/{iid}")

    def accept_merge_request(self, full_path: str, iid: int, sha: str) -> dict:
        return self._put(f"{self._project_path(full_path)}/merge_requests/{iid}/merge", {
            "squash": False, "should_remove_source_branch": False, "sha": sha,
        })

    def get_tag(self, full_path: str, tag: str) -> dict | None:
        resp = self._http.get(f"{self._project_path(full_path)}/repository/tags/{quote(tag, safe='')}")
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.json()

    def create_tag(self, full_path: str, tag: str, ref: str, message: str) -> dict:
        return self._post(f"{self._project_path(full_path)}/repository/tags", {
            "tag_name": tag, "ref": ref, "message": message,
        })

    def pipelines_for_ref(self, full_path: str, ref: str) -> list:
        return self._get(
            f"{self._project_path(full_path)}/pipelines"
            f"?ref={quote(ref, safe='')}&order_by=id&sort=desc&per_page=20"
        )

    def pipelines(self, full_path: str) -> list:
        return self._get(
            f"{self._project_path(full_path)}/pipelines?order_by=id&sort=desc&per_page=20"
        )

    def pipeline_jobs(self, full_path: str, pipeline_id: int) -> list:
        return self._get(
            f"{self._project_path(full_path)}/pipelines/{pipeline_id}/jobs?per_page=100"
        )

    def retry_job(self, full_path: str, job_id: int) -> dict:
        return self._post(f"{self._project_path(full_path)}/jobs/{job_id}/retry", {})

    def play_job(self, full_path: str, job_id: int, variables: dict | None = None) -> dict:
        data = {"job_variables_attributes": [
            {"key": k, "value": v} for k, v in (variables or {}).items()
        ]}
        return self._post(f"{self._project_path(full_path)}/jobs/{job_id}/play", data)

    def create_pipeline(self, full_path: str, ref: str, variables: dict | None = None) -> dict:
        data = {"ref": ref, "variables": [
            {"key": k, "value": v} for k, v in (variables or {}).items()
        ]}
        return self._post(f"{self._project_path(full_path)}/pipeline", data)

    def pipeline(self, full_path: str, pipeline_id: int) -> dict:
        return self._get(f"{self._project_path(full_path)}/pipelines/{pipeline_id}")

    def test_report_summary(self, full_path: str, pipeline_id: int) -> dict:
        return self._get(
            f"{self._project_path(full_path)}/pipelines/{pipeline_id}/test_report_summary"
        )

    def test_report(self, full_path: str, pipeline_id: int) -> dict:
        return self._get(
            f"{self._project_path(full_path)}/pipelines/{pipeline_id}/test_report"
        )
