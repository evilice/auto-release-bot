"""Общие фейки для учебных сценариев: подмена HTTP живого прода."""


class FakeResponse:
    def __init__(self, text: str = "", status_code: int = 200):
        self.text = text
        self.status_code = status_code


class FakeHttp:
    """Подмена httpx.Client: index.html → бандл с version и APP_LINK_*."""

    def __init__(self, shell_version: str = "0.7.12", links: dict | None = None,
                 module_status: int = 200):
        self.shell_version = shell_version
        self.links = links if links is not None else {
            "APP_LINK_EDO": "/apps/app-edo/v0.7.46/module.js",
        }
        self.module_status = module_status
        self.requests: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url: str, timeout=None) -> FakeResponse:
        self.requests.append(url)
        if url.endswith("/"):
            return FakeResponse('<script src="/shell/prod-v1-1/assets/index-abc.js">')
        if url.endswith("module.js"):
            return FakeResponse("", self.module_status)
        links = ",".join(f'{k}:"{v}"' for k, v in self.links.items())
        return FakeResponse(f'const x={{version:"{self.shell_version}",{links}}};')