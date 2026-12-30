"""Telegram-бот (M2): карточки подтверждения, события дирижёра, команды.

Запуск: python -m auto_release.bot
"""

import asyncio
import logging
import socket

from aiogram import Bot, Dispatcher, F
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramAPIError, TelegramNetworkError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from auto_release.bot.render import TG_LIMIT, composition_card, history_text, released_text
from auto_release.core import Settings
from auto_release.core.models import Manifest
from auto_release.orchestrator import db
from auto_release.orchestrator.triage import render_triage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

dp = Dispatcher()
settings = Settings()

DELIVER_SECONDS = 3
MAX_EVENT_ATTEMPTS = 10

SHELL_ALIASES = {"tudocs": "fe/core-tudocs", "gme": "fe/core-goods-manager-external"}


def approval_keyboard(release_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Выпустить", callback_data=f"approve:{release_id}"),
        InlineKeyboardButton(text="Отложить", callback_data=f"postpone:{release_id}"),
        InlineKeyboardButton(text="Отменить", callback_data=f"cancel:{release_id}"),
    ]])


def incident_keyboard(release_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Продолжить", callback_data=f"retry:{release_id}"),
        InlineKeyboardButton(text="Прервать", callback_data=f"abort:{release_id}"),
    ]])


def _authorized(user_id: int) -> bool:
    return not settings.approver_ids or user_id in settings.approver_ids


def _chat_ok(chat_id: int) -> bool:
    return str(chat_id) == settings.telegram_chat_id


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "auto-release bot.\n"
        "/status — текущий релиз\n"
        "/history — последние релизы\n"
        "/compose — собрать состав сейчас\n"
        "/rollback <app-dir> <vX.Y.Z> [tudocs|gme] — откат модуля (с подтверждением)"
    )


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    release = db.latest_release(settings.database_url)
    if not release:
        await message.answer("Релизов ещё не было.")
        return
    manifest = Manifest.model_validate(release["manifest"])
    sim = " (симуляция)" if release["simulation"] else ""
    changed = ", ".join(i.repo for i in manifest.with_changes) or "нет"
    await message.answer(
        f"Релиз #{release['id']}: {release['status']}{sim}\n"
        f"Создан: {release['created_at'][:16]}\n"
        f"С изменениями: {changed}"
    )


@dp.message(Command("history"))
async def cmd_history(message: Message) -> None:
    await message.answer(history_text(db.history(settings.database_url)))


@dp.message(Command("compose"))
async def cmd_compose(message: Message) -> None:
    if not _chat_ok(message.chat.id):
        return
    if not _authorized(message.from_user.id):
        await message.answer("Нет прав на запуск сбора состава.")
        return
    db.enqueue_command(
        settings.database_url, "compose",
        author_id=message.from_user.id, author_name=message.from_user.full_name,
    )
    await message.answer("Сбор состава поставлен в очередь (занимает ~2 минуты).")


@dp.message(Command("rollback"))
async def cmd_rollback(message: Message) -> None:
    if not _chat_ok(message.chat.id):
        return
    if not _authorized(message.from_user.id):
        await message.answer("Нет прав на откат.")
        return
    parts = (message.text or "").split()
    if len(parts) not in (3, 4):
        await message.answer(
            "Формат: /rollback <app-dir> <vX.Y.Z> [tudocs|gme]\n"
            "Пример: /rollback app-edo v0.7.45 tudocs"
        )
        return
    app, version = parts[1], parts[2]
    shell_key = parts[3] if len(parts) == 4 else "tudocs"
    if shell_key not in SHELL_ALIASES:
        await message.answer("Оболочка: tudocs или gme.")
        return
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Подтвердить откат",
                             callback_data=f"rbok:{app}:{version}:{shell_key}"),
        InlineKeyboardButton(text="Отмена", callback_data="rbno"),
    ]])
    await message.answer(
        f"Откат модуля {app} до {version} в оболочке {SHELL_ALIASES[shell_key]}.\n"
        "Оболочка будет пересобрана и выложена на проде. Подтвердите:",
        reply_markup=keyboard,
    )


@dp.callback_query(F.data.regexp(r"^rbok:[a-z0-9-]+:v[0-9.]+:(tudocs|gme)$|^rbno$"))
async def on_rollback_decision(callback: CallbackQuery) -> None:
    user = callback.from_user
    if not _chat_ok(callback.message.chat.id):
        await callback.answer("Команды принимаются только в чате релизов.", show_alert=True)
        return
    if not _authorized(user.id):
        await callback.answer("Нет прав на откат.", show_alert=True)
        return
    if callback.data == "rbno":
        decision = "Откат отменён"
    else:
        _, app, version, shell_key = callback.data.split(":")
        db.enqueue_command(
            settings.database_url, "rollback",
            payload={"app": app, "version": version, "shell": SHELL_ALIASES[shell_key]},
            author_id=user.id, author_name=user.full_name,
        )
        decision = "Откат подтверждён"
    await callback.answer("Команда принята.")
    try:
        await callback.message.edit_text(
            callback.message.text + f"\n\n{decision} ({user.full_name}).",
            reply_markup=None,
        )
    except TelegramAPIError as exc:
        log.warning("не удалось обновить карточку отката: %s", exc)


@dp.callback_query(F.data.regexp(r"^(approve|postpone|cancel|abort|retry):\d+$"))
async def on_decision(callback: CallbackQuery) -> None:
    kind, release_id_s = callback.data.split(":")
    release_id = int(release_id_s)
    user = callback.from_user
    if not _chat_ok(callback.message.chat.id):
        await callback.answer("Команды принимаются только в чате релизов.", show_alert=True)
        return
    if not _authorized(user.id):
        await callback.answer("Нет прав на подтверждение релиза.", show_alert=True)
        return
    db.enqueue_command(
        settings.database_url, kind, release_id=release_id,
        author_id=user.id, author_name=user.full_name,
    )
    await callback.answer("Команда принята.")
    labels = {
        "approve": "Выпустить", "postpone": "Отложить", "cancel": "Отменить",
        "abort": "Прервать", "retry": "Продолжить",
    }
    try:
        await callback.message.edit_text(
            callback.message.text + f"\n\nРешение: {labels[kind]} ({user.full_name}). Обрабатывается…",
            reply_markup=None,
        )
    except TelegramAPIError as exc:
        log.warning("не удалось обновить карточку решения: %s", exc)


async def deliver_events(bot: Bot) -> None:
    while True:
        for event in db.undelivered_events(settings.database_url):
            try:
                await deliver_one(bot, event)
                db.mark_delivered(settings.database_url, event["id"])
            except Exception as exc:  # noqa: BLE001 — одно событие не блокирует очередь
                attempts = db.bump_event_attempt(settings.database_url, event["id"])
                if attempts >= MAX_EVENT_ATTEMPTS:
                    log.error("событие %s (%s) не доставлено за %d попыток — dead-letter: %s",
                              event["id"], event["kind"], attempts, exc)
                    db.mark_delivered(settings.database_url, event["id"])
                else:
                    log.warning("доставка события %s (%s), попытка %d: %s",
                                event["id"], event["kind"], attempts, exc)
        await asyncio.sleep(DELIVER_SECONDS)


async def deliver_one(bot: Bot, event: dict) -> None:
    chat_id = settings.telegram_chat_id
    kind = event["kind"]
    release_id = event["release_id"]
    payload = event["payload"]

    if kind == "composition_ready":
        release = db.get_release(settings.database_url, release_id)
        if release is None:
            log.warning("событие composition_ready: релиз %s не найден", release_id)
            return
        manifest = Manifest.model_validate(release["manifest"])
        await bot.send_message(
            chat_id, composition_card(release_id, manifest),
            reply_markup=approval_keyboard(release_id),
        )
    elif kind == "released":
        release = db.get_release(settings.database_url, release_id)
        if release is None:
            log.warning("событие released: релиз %s не найден", release_id)
            return
        manifest = Manifest.model_validate(release["manifest"])
        await bot.send_message(
            chat_id,
            released_text(release_id, manifest, payload.get("simulation", False),
                          payload.get("steps", 0)),
        )
    elif kind == "wave_progress":
        repos = ", ".join(payload.get("repos", []))
        text = (f"Релиз #{release_id}: волна ({payload.get('mode')}) — "
                f"{payload.get('steps')} шагов по {repos}")
        e2e = payload.get("e2e") or {}
        if e2e:
            passed = sum(1 for r in e2e.values() if r.get("verdict") == "passed")
            text += f"\ne2e (qa-e2e CI): {passed}/{len(e2e)} разделов зелёные"
        verdict = payload.get("e2e_verdict") or {}
        if verdict.get("defects"):
            text += "\n" + "\n".join(render_triage(verdict))
        await bot.send_message(chat_id, text)
    elif kind == "postponed":
        await bot.send_message(chat_id, f"Релиз #{release_id} отложен ({payload.get('author')}).")
    elif kind == "cancelled":
        await bot.send_message(chat_id, f"Релиз #{release_id} отменён ({payload.get('author')}).")
    elif kind == "no_changes":
        await bot.send_message(chat_id, f"Релиз #{release_id}: изменений нет — сегодня без релиза.")
    elif kind == "compose_skipped":
        await bot.send_message(
            chat_id, f"Сбор состава пропущен: уже есть активный релиз #{release_id}.")
    elif kind == "command_rejected":
        await bot.send_message(
            chat_id,
            f"Команда {payload.get('kind')} к релизу #{release_id} отклонена "
            f"(статус {payload.get('status')}).",
        )
    elif kind == "gate_blocked":
        bad = [g for g in payload.get("gates", []) if g["gate"] != "success"]
        lines = [f"Релиз #{release_id} заблокирован: gate не success (строгая политика).", ""]
        lines += [f"• {g['repo']}: {g['gate']} {g['web_url']}" for g in bad]
        lines += ["", "Релиз не выпущен. После исправления gate — /compose."]
        await bot.send_message(chat_id, "\n".join(lines)[:TG_LIMIT])
    elif kind == "manifest_stale":
        stale = ", ".join(payload.get("stale", []))
        await bot.send_message(
            chat_id,
            f"Релиз #{release_id}: головы веток ушли вперёд ({stale}) — манифест устарел, "
            "релиз заблокирован. Запустите /compose для нового состава.",
        )
    elif kind == "wave_failed":
        await bot.send_message(
            chat_id,
            f"Релиз #{release_id}: шаг «{payload.get('step')}» ({payload.get('repo')}) упал: "
            f"{payload.get('error')}. Волна остановлена (INCIDENT).",
            reply_markup=incident_keyboard(release_id),
        )
    elif kind == "wave_stalled":
        await bot.send_message(
            chat_id,
            f"Релиз #{release_id}: волна не прогрессирует {payload.get('minutes')} мин — "
            "INCIDENT. Проверьте CI/сеть.",
            reply_markup=incident_keyboard(release_id),
        )
    elif kind == "aborted":
        await bot.send_message(
            chat_id,
            f"Релиз #{release_id} прерван оператором ({payload.get('author')}) "
            f"из статуса {payload.get('from')}.",
        )
    elif kind == "rollback_started":
        sim = " (симуляция)" if payload.get("simulation") else ""
        await bot.send_message(
            chat_id,
            f"Откат{sim}: {payload.get('app')} → {payload.get('version')} "
            f"в {payload.get('shell')} — запущен ({payload.get('author')}).",
        )
    elif kind == "rollback_done":
        sim = " (симуляция)" if payload.get("simulation") else ""
        lines = [(f"Откат{sim} завершён: {payload.get('app')} → {payload.get('version')} "
                 f"в {payload.get('shell')} ({payload.get('author')}).")]
        if payload.get("backup"):
            lines.append(f"Бэкап прежнего состояния: {payload['backup']}")
        await bot.send_message(chat_id, "\n".join(lines))
    elif kind == "rollback_failed":
        await bot.send_message(
            chat_id,
            f"Откат {payload.get('app')} → {payload.get('version')} "
            f"({payload.get('shell')}) остановлен: {payload.get('error')}. "
            "Дальше — вручную по runbook (docs/rollback-runbook.md).",
        )
    else:
        log.warning("неизвестное событие %s", kind)


async def run() -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        log.error("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID не заданы — заполните .env")
        return
    session = AiohttpSession()
    # IPv6 до api.telegram.org с машины sp не работает (VPN маршрутизирует только IPv4)
    session._connector_init["family"] = socket.AF_INET
    bot = Bot(token=settings.telegram_bot_token, session=session)
    db.ensure_schema(settings.database_url)
    asyncio.create_task(deliver_events(bot))
    log.info("бот запущен (long polling), чат %s", settings.telegram_chat_id)
    try:
        await bot.send_message(
            settings.telegram_chat_id,
            "auto-release bot запущен (M2): карточки релизов с кнопками подтверждения, "
            "симуляция волны. Реальные деплои — M3/M4.",
        )
    except TelegramAPIError as exc:
        log.warning("стартовое сообщение не доставлено (сеть/бот не в чате?): %s", exc)
    delay = 5
    try:
        while True:
            try:
                await dp.start_polling(bot)
                break
            except (TelegramNetworkError, OSError) as exc:
                # api.telegram.org с машины sp доступен нестабильно — не падаем, ждём сеть
                log.warning("polling недоступен: %s — повтор через %dс", exc, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(run())
