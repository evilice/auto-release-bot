import httpx


class KaitenClient:
    """Тонкий адаптер Kaiten REST (прямой API, не MCP-шлюз).

    Эндпоинты уточняются в M1 по фактическому API; токен — личный API-токен
    Kaiten (создаётся в профиле пользователя).
    """

    def __init__(self, base_url: str, token: str) -> None:
        self._http = httpx.Client(
            base_url=f"{base_url.rstrip('/')}/api/v1",
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str) -> dict | list:
        resp = self._http.get(path)
        resp.raise_for_status()
        return resp.json()

    def current_user(self) -> dict:
        return self._get("/users/current")

    def card(self, card_id: str) -> dict:
        return self._get(f"/cards/{card_id}")
