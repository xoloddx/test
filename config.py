"""Настройки бота: читаются из .env рядом с этим файлом."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _require(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Не задана переменная {name}. "
            "Скопируйте .env.example в .env и заполните его."
        )
    return value


def _optional(name: str, default: str) -> str:
    return os.getenv(name, "").strip() or default


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    admin_id: int
    business_name: str
    business_phone: str
    business_address: str
    about_text: str
    proxy_url: str | None


def _load_config() -> Config:
    raw_admin_id = _require("ADMIN_ID")
    try:
        admin_id = int(raw_admin_id)
    except ValueError as exc:
        raise RuntimeError("ADMIN_ID должен быть числом — ваш Telegram ID.") from exc

    return Config(
        bot_token=_require("BOT_TOKEN"),
        admin_id=admin_id,
        business_name=_optional("BUSINESS_NAME", "Наш бизнес"),
        business_phone=_optional("BUSINESS_PHONE", "+7 900 000-00-00"),
        business_address=_optional("BUSINESS_ADDRESS", "г. Москва, ул. Примерная, д. 1"),
        about_text=_optional(
            "ABOUT_TEXT",
            "Мы — небольшая команда, которая делает своё дело с любовью. "
            "Записывайтесь онлайн в пару кликов!",
        ),
        # Необязательный прокси для api.telegram.org:
        # socks5://user:pass@host:port или http://host:port
        proxy_url=os.getenv("PROXY_URL", "").strip() or None,
    )


config = _load_config()
