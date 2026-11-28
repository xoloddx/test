"""Все клавиатуры бота в одном месте."""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Sequence

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from utils import today_local

WEEKDAYS: tuple[str, ...] = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")


def main_menu_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📅 Записаться"), KeyboardButton(text="📋 Мои записи")],
            [KeyboardButton(text="ℹ️ О нас"), KeyboardButton(text="📞 Связаться")],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие 👇",
    )


def services_kb(services: Sequence[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{service['name']} — {service['price']} ₽ "
                f"({service['duration_min']} мин)",
                callback_data=f"svc:{service['id']}",
            )
        ]
        for service in services
    ]
    rows.append(
        [InlineKeyboardButton(text="✖️ Отмена", callback_data="flow:cancel")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def calendar_kb(days: int = 14) -> InlineKeyboardMarkup:
    """Inline-календарь на ближайшие N дней, по 3 кнопки в ряд."""
    today = today_local()
    buttons: list[InlineKeyboardButton] = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        label = f"{day.strftime('%d.%m')} {WEEKDAYS[day.weekday()]}"
        buttons.append(
            InlineKeyboardButton(
                text=label, callback_data=f"date:{day.isoformat()}"
            )
        )

    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="flow:services")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def time_slots_kb(slots: Sequence[str]) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=slot, callback_data=f"slot:{slot}")
        for slot in slots
    ]
    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="flow:dates")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def booking_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить", callback_data="bookok"
                ),
                InlineKeyboardButton(
                    text="❌ Отмена", callback_data="flow:cancel"
                ),
            ]
        ]
    )


def my_bookings_kb(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="❌ Отменить запись",
                    callback_data=f"mycancelask:{booking_id}",
                )
            ]
        ]
    )


def cancel_confirm_kb(booking_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Да, отменить",
                    callback_data=f"mycancel:{booking_id}",
                ),
                InlineKeyboardButton(
                    text="↩️ Оставить",
                    callback_data=f"mykeep:{booking_id}",
                ),
            ]
        ]
    )


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📊 Записи на сегодня", callback_data="admin:today"
                ),
                InlineKeyboardButton(
                    text="📊 Все записи", callback_data="admin:all"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="➕ Добавить услугу", callback_data="admin:add"
                ),
                InlineKeyboardButton(
                    text="❌ Удалить услугу", callback_data="admin:del"
                ),
            ],
            [
                InlineKeyboardButton(
                    text="📢 Рассылка", callback_data="admin:broadcast"
                )
            ],
        ]
    )


def admin_booking_kb(
    booking_id: int, status: str = "pending"
) -> InlineKeyboardMarkup:
    if status == "confirmed":
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="❌ Отменить запись",
                        callback_data=f"admno:{booking_id}",
                    )
                ]
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="✅ Подтвердить", callback_data=f"admok:{booking_id}"
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить", callback_data=f"admno:{booking_id}"
                ),
            ]
        ]
    )


def delete_services_kb(
    services: Sequence[dict[str, Any]],
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"❌ {service['name']}",
                callback_data=f"admdel:{service['id']}",
            )
        ]
        for service in services
    ]
    rows.append(
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="admin:menu")]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ В админ-меню", callback_data="admin:menu")]
        ]
    )


def retry_booking_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="📅 Выбрать другое время",
                    callback_data="flow:services",
                )
            ]
        ]
    )
