"""Общие помощники: форматирование дат, цен, карточек и телефонов."""
from __future__ import annotations

import html
import os
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Mapping
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEKDAYS: tuple[str, ...] = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")

# Российский формат: +7/8, 10 цифр после кода страны.
PHONE_RE = re.compile(
    r"^(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-()]*\d{2}[\s\-()]*\d{2}$"
)

STATUS_LABELS: dict[str, str] = {
    "pending": "⏳ ожидает подтверждения",
    "confirmed": "✅ подтверждена",
    "cancelled": "❌ отменена",
}

DEFAULT_TIMEZONE = "Europe/Moscow"


def get_timezone() -> ZoneInfo | None:
    """Часовой пояс бизнеса: BUSINESS_TZ → TZ → Europe/Moscow."""
    names: list[str] = []
    for raw in (
        os.getenv("BUSINESS_TZ"),
        os.getenv("TZ"),
        DEFAULT_TIMEZONE,
    ):
        name = (raw or "").strip()
        if name and name not in names:
            names.append(name)
    for name in names:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return None


def now_local() -> datetime:
    """Текущее время в часовом поясе бизнеса, а не сервера."""
    tz = get_timezone()
    return datetime.now(tz) if tz is not None else datetime.now()


def today_local() -> date:
    return now_local().date()


def is_slot_unavailable(
    iso_date: str, slot: str, lead_minutes: int = 0
) -> bool:
    """True, если слот прошёл или до него меньше lead_minutes минут."""
    try:
        day = date.fromisoformat(iso_date)
        hour, minute = (int(part) for part in slot.split(":", 1))
        moment = datetime.combine(day, time(hour, minute))
    except (ValueError, TypeError):
        return True

    now = now_local()
    if now.tzinfo is not None:
        moment = moment.replace(tzinfo=now.tzinfo)
    if lead_minutes > 0:
        return moment < now + timedelta(minutes=lead_minutes)
    return moment <= now


def format_date(iso_date: str) -> str:
    """'2026-11-28' -> '28.11.2026 (сб)'."""
    parsed = date.fromisoformat(iso_date)
    return f"{parsed.strftime('%d.%m.%Y')} ({WEEKDAYS[parsed.weekday()]})"


def format_price(price: int) -> str:
    """1500 -> '1 500 ₽'."""
    return f"{price:,}".replace(",", " ") + " ₽"


def normalize_phone(raw: str) -> str | None:
    """Приводит корректный российский номер к виду +7XXXXXXXXXX."""
    if not PHONE_RE.fullmatch(raw.strip()):
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] in {"7", "8"}:
        return "+7" + digits[1:]
    if len(digits) == 10:
        return "+7" + digits
    return None


def booking_card(
    booking: Mapping[str, Any],
    *,
    title: str = "🧾 <b>Ваша запись</b>",
    show_user: bool = False,
) -> str:
    """Единая карточка записи для клиента и админа."""
    username = f"@{booking['username']}" if booking.get("username") else "—"
    lines = [
        title,
        "━━━━━━━━━━━━━━━",
        f"💇 <b>Услуга:</b> {html.escape(str(booking['service_name']))}",
        f"💰 <b>Стоимость:</b> {format_price(int(booking['price']))}",
        f"📅 <b>Дата:</b> {format_date(str(booking['date']))}",
        f"🕐 <b>Время:</b> {html.escape(str(booking['time']))}",
        f"👤 <b>Имя:</b> {html.escape(str(booking['name']))}",
        f"📱 <b>Телефон:</b> {html.escape(str(booking['phone']))}",
    ]
    if show_user:
        lines.append(
            f"🆔 <b>Клиент:</b> {html.escape(username)} (id {booking['user_id']})"
        )
    status = str(booking.get("status", "pending"))
    lines.extend(
        [
            "━━━━━━━━━━━━━━━",
            f"<b>Статус:</b> {STATUS_LABELS.get(status, status)}",
        ]
    )
    return "\n".join(lines)
