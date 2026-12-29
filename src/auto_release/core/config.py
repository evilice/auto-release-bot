from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gitlab_url: str = "https://gitlab.easykassa.ru"
    gitlab_token: str = ""

    kaiten_url: str = "https://tusoft.kaiten.ru"
    kaiten_token: str = ""

    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_approver_ids: str = ""

    database_url: str = "postgresql://auto_release:auto_release@127.0.0.1:5434/auto_release"

    release_time: str = "09:00"

    clones_dir: str = "/home/sp/projects/TU"

    # D-017: реальные деплои заморожены. Real execution — только после явного
    # включения (REAL_EXECUTION_ENABLED=true) и команды оператора; по умолчанию
    # approve запускает симуляцию.
    real_execution_enabled: bool = False

    @property
    def approver_ids(self) -> set[int]:
        return {int(x) for x in self.telegram_approver_ids.split(",") if x.strip()}
