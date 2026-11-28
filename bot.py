"""Точка входа: запуск бота в режиме long polling."""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand
from aiogram.types.error_event import ErrorEvent

from config import BASE_DIR, config
from database.db import DB_PATH, init_db
from handlers import admin, booking, start
from utils import now_local

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    """INFO — в консоль, WARNING и выше — в bot.log."""
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.setFormatter(formatter)

    log_dir = Path(os.getenv("DATA_DIR", "").strip() or BASE_DIR)
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(
        log_dir / "bot.log", encoding="utf-8"
    )
    file_handler.setLevel(logging.WARNING)
    file_handler.setFormatter(formatter)

    logging.basicConfig(
        level=logging.INFO,
        handlers=[console, file_handler],
        force=True,
    )
    # Служебные события aiogram не засоряют лог.
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


dp = Dispatcher(storage=MemoryStorage())
dp.include_router(start.router)
dp.include_router(admin.router)
dp.include_router(booking.router)


@dp.errors()
async def error_handler(event: ErrorEvent) -> bool:
    logger.error(
        "Необработанная ошибка при обновлении", exc_info=event.exception
    )

    update = event.update
    callback = update.callback_query
    if callback is not None:
        try:
            await callback.answer(
                "😔 Что-то пошло не так. Попробуйте ещё раз.",
                show_alert=True,
            )
        except Exception:
            pass

    message = update.message or (callback.message if callback else None)
    if message is not None:
        try:
            await message.answer(
                "😔 Что-то пошло не так. Попробуйте ещё раз "
                "или отправьте /start."
            )
        except Exception:
            logger.exception("Не удалось сообщить пользователю об ошибке")

    return True


async def main() -> None:
    setup_logging()
    await init_db()
    logger.info("База данных готова: %s", DB_PATH)
    logger.info(
        "Текущее время (часовой пояс бизнеса): %s",
        now_local().isoformat(timespec="seconds"),
    )

    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        session=(
            AiohttpSession(proxy=config.proxy_url)
            if config.proxy_url
            else None
        ),
    )
    if config.proxy_url:
        logger.info("Используется прокси из PROXY_URL")

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Главное меню"),
                BotCommand(command="cancel", description="Отменить действие"),
                BotCommand(command="admin", description="Админ-панель"),
            ]
        )

        # На случай, если ранее был установлен webhook.
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Бот запущен. Нажмите Ctrl+C для остановки")

        await dp.start_polling(
            bot, allowed_updates=dp.resolve_used_update_types()
        )
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TelegramNetworkError as exc:
        print("\n❌ Не удалось подключиться к api.telegram.org.")
        print("Похоже, провайдер блокирует Telegram (TLS-handshake).")
        print("Включите VPN в режиме TUN или укажите PROXY_URL в .env.")
        print(f"\nТехническая ошибка: {exc}")
    except TelegramUnauthorizedError:
        print("\n❌ Telegram отклонил токен. Проверьте BOT_TOKEN в .env.")
    except (KeyboardInterrupt, SystemExit):
        print("\nБот остановлен.")
    except RuntimeError as exc:
        print(f"\nОшибка запуска: {exc}")
        print("Проверьте файл .env — он должен лежать рядом с bot.py.")
