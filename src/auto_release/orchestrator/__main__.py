import logging

from auto_release.core import ReleaseState, Settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("orchestrator")


def main() -> None:
    settings = Settings()
    log.info("auto-release orchestrator (скелет M0)")
    log.info("ежедневный запуск: %s (локальное время машины)", settings.release_time)
    log.info("начальное состояние релиза: %s", ReleaseState.DRAFT)
    log.info(
        "готовность доступов: gitlab=%s kaiten=%s telegram=%s",
        bool(settings.gitlab_token),
        bool(settings.kaiten_token),
        bool(settings.telegram_bot_token),
    )
    log.info("планировщик и фазы реализуются в M1–M2; пока только проверка конфигурации")


if __name__ == "__main__":
    main()
