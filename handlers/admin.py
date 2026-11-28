"""Админ-панель: записи, услуги и рассылка."""
from __future__ import annotations

import asyncio
import logging
from datetime import date
from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import config
from database import db
from keyboards import (
    admin_booking_kb,
    admin_menu_kb,
    back_to_admin_kb,
    delete_services_kb,
)
from utils import booking_card, format_date, format_price

logger = logging.getLogger(__name__)
router = Router(name="admin")


class AdminStates(StatesGroup):
    service_name = State()
    service_price = State()
    service_duration = State()
    broadcast = State()


def _is_admin(user_id: int) -> bool:
    return user_id == config.admin_id


def _parse_id(data: str | None) -> int | None:
    if not data:
        return None
    try:
        return int(data.split(":", 1)[1])
    except (IndexError, ValueError):
        return None


async def _ensure_admin(callback: CallbackQuery) -> bool:
    if not _is_admin(callback.from_user.id):
        await callback.answer("⛔ Нет доступа", show_alert=True)
        return False
    return True


async def _notify_client(
    callback: CallbackQuery, booking: dict[str, Any] | None, prefix: str
) -> None:
    if booking is None:
        return
    try:
        await callback.bot.send_message(
            int(booking["user_id"]),
            prefix + booking_card(booking),
        )
    except Exception:
        logger.exception(
            "Не удалось уведомить клиента user_id=%s", booking.get("user_id")
        )


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        await message.answer("⛔ У вас нет доступа к админ-панели.")
        return

    await state.clear()
    await message.answer(
        f"🛠 <b>Админ-панель</b>\n\n{escape(config.business_name)}",
        reply_markup=admin_menu_kb(),
    )


@router.callback_query(F.data == "admin:menu")
async def admin_menu(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_admin(callback):
        return
    await state.clear()
    if callback.message is not None:
        await callback.message.edit_text(
            f"🛠 <b>Админ-панель</b>\n\n{escape(config.business_name)}",
            reply_markup=admin_menu_kb(),
        )
    await callback.answer()


@router.callback_query(F.data == "admin:today")
async def today_bookings(
    callback: CallbackQuery, state: FSMContext
) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    await state.clear()

    today = date.today().isoformat()
    bookings = await db.get_bookings_by_date(today)
    if not bookings:
        await callback.message.edit_text(
            f"📊 <b>Записи на {format_date(today)}</b>\n\n"
            "На сегодня записей нет.",
            reply_markup=back_to_admin_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"📊 <b>Записи на сегодня ({len(bookings)})</b>",
        reply_markup=back_to_admin_kb(),
    )
    for booking in bookings:
        status = str(booking["status"])
        keyboard = (
            admin_booking_kb(int(booking["id"]), status)
            if status in {"pending", "confirmed"}
            else None
        )
        await callback.message.answer(
            booking_card(
                booking,
                title=f"🧾 <b>Запись #{booking['id']}</b>",
                show_user=True,
            ),
            reply_markup=keyboard,
        )
    await callback.answer()


@router.callback_query(F.data == "admin:all")
async def all_bookings(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    await state.clear()

    bookings = await db.get_recent_bookings(30)
    if not bookings:
        await callback.message.edit_text(
            "📊 <b>Все записи</b>\n\nЗаписей пока нет.",
            reply_markup=back_to_admin_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        f"📊 <b>Последние записи ({len(bookings)})</b>",
        reply_markup=back_to_admin_kb(),
    )
    for booking in bookings:
        status = str(booking["status"])
        keyboard = (
            admin_booking_kb(int(booking["id"]), status)
            if status in {"pending", "confirmed"}
            else None
        )
        await callback.message.answer(
            booking_card(
                booking,
                title=f"🧾 <b>Запись #{booking['id']}</b>",
                show_user=True,
            ),
            reply_markup=keyboard,
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admok:"))
async def approve_booking(callback: CallbackQuery) -> None:
    if not await _ensure_admin(callback):
        return
    booking_id = _parse_id(callback.data)
    booking = await db.get_booking(booking_id) if booking_id else None
    if booking is None:
        await callback.answer("Запись не найдена", show_alert=True)
        return

    changed = await db.set_booking_status(booking_id, "confirmed")
    if not changed:
        await callback.answer("Запись уже обработана", show_alert=True)
        return

    updated = await db.get_booking(booking_id)
    if callback.message is not None and updated is not None:
        await callback.message.edit_text(
            booking_card(
                updated,
                title=f"🧾 <b>Запись #{booking_id}</b>",
                show_user=True,
            ),
            reply_markup=admin_booking_kb(booking_id, "confirmed"),
        )
    await callback.answer("Подтверждено")
    await _notify_client(
        callback, updated, "✅ <b>Ваша запись подтверждена!</b>\n\n"
    )


@router.callback_query(F.data.startswith("admno:"))
async def decline_booking(callback: CallbackQuery) -> None:
    if not await _ensure_admin(callback):
        return
    booking_id = _parse_id(callback.data)
    booking = await db.get_booking(booking_id) if booking_id else None
    if booking is None:
        await callback.answer("Запись не найдена", show_alert=True)
        return

    changed = await db.set_booking_status(booking_id, "cancelled")
    if not changed:
        await callback.answer("Запись уже обработана", show_alert=True)
        return

    updated = await db.get_booking(booking_id)
    if callback.message is not None and updated is not None:
        await callback.message.edit_text(
            booking_card(
                updated,
                title=f"🧾 <b>Запись #{booking_id}</b>",
                show_user=True,
            )
        )
    if booking["status"] == "confirmed":
        await callback.answer("Запись отменена")
        prefix = (
            "😔 <b>Ваша запись отменена администратором.</b>\n\n"
            f"Свяжитесь с нами: {escape(config.business_phone)}\n\n"
        )
    else:
        await callback.answer("Отклонено")
        prefix = (
            "😔 <b>К сожалению, запись отклонена.</b>\n\n"
            f"Свяжитесь с нами: {escape(config.business_phone)}\n\n"
        )
    await _notify_client(callback, updated, prefix)


@router.callback_query(F.data == "admin:add")
async def add_service_start(
    callback: CallbackQuery, state: FSMContext
) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    await state.set_state(AdminStates.service_name)
    await callback.message.edit_text(
        "➕ <b>Новая услуга</b>\n\n"
        "Введите название, например «Стрижка»:"
    )
    await callback.answer()


@router.message(AdminStates.service_name, F.text)
async def add_service_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 80:
        await message.answer("Название должно быть от 2 до 80 символов.")
        return

    await state.update_data(service_name=name)
    await state.set_state(AdminStates.service_price)
    await message.answer("💰 Укажите цену в рублях (целое число):")


@router.message(AdminStates.service_name)
async def add_service_name_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте название текстом.")


@router.message(AdminStates.service_price, F.text)
async def add_service_price(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip().replace(" ", "").replace("₽", "")
    if not raw.isdigit():
        await message.answer("Цена должна быть целым числом, например 1500.")
        return

    price = int(raw)
    if not 0 <= price <= 1_000_000:
        await message.answer("Укажите цену от 0 до 1 000 000 ₽.")
        return

    await state.update_data(service_price=price)
    await state.set_state(AdminStates.service_duration)
    await message.answer(
        "⏱ Укажите длительность услуги в минутах (например, 60):"
    )


@router.message(AdminStates.service_price)
async def add_service_price_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте цену числом.")


@router.message(AdminStates.service_duration, F.text)
async def add_service_duration(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    if not raw.isdigit():
        await message.answer("Длительность должна быть целым числом минут.")
        return

    duration = int(raw)
    if not 5 <= duration <= 480:
        await message.answer("Укажите длительность от 5 до 480 минут.")
        return

    data = await state.get_data()
    name = str(data.get("service_name", ""))
    price = int(data.get("service_price", 0))
    await db.add_service(name, price, duration)
    await state.clear()
    await message.answer(
        f"✅ Услуга «{escape(name)}» добавлена: "
        f"{format_price(price)}, {duration} мин.",
        reply_markup=admin_menu_kb(),
    )


@router.message(AdminStates.service_duration)
async def add_service_duration_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте длительность числом.")


@router.callback_query(F.data == "admin:del")
async def delete_service_menu(
    callback: CallbackQuery, state: FSMContext
) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    await state.clear()

    services = await db.get_services()
    if not services:
        await callback.message.edit_text(
            "❌ <b>Удалить услугу</b>\n\nСписок услуг пуст.",
            reply_markup=back_to_admin_kb(),
        )
        await callback.answer()
        return

    await callback.message.edit_text(
        "❌ <b>Удалить услугу</b>\n\nВыберите услугу:",
        reply_markup=delete_services_kb(services),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admdel:"))
async def delete_service(callback: CallbackQuery) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    service_id = _parse_id(callback.data)
    service = await db.get_service(service_id) if service_id else None
    if service is None:
        await callback.answer("Услуга не найдена", show_alert=True)
        return

    if await db.service_has_active_bookings(service_id):
        await callback.answer(
            "Нельзя удалить: на эту услугу есть активные записи.",
            show_alert=True,
        )
        return

    await db.delete_service(service_id)
    await callback.message.edit_text(
        f"✅ Услуга «{escape(str(service['name']))}» удалена.",
        reply_markup=admin_menu_kb(),
    )
    await callback.answer("Удалено")


@router.callback_query(F.data == "admin:broadcast")
async def broadcast_start(
    callback: CallbackQuery, state: FSMContext
) -> None:
    if not await _ensure_admin(callback):
        return
    if callback.message is None:
        return
    await state.set_state(AdminStates.broadcast)
    await callback.message.edit_text(
        "📢 <b>Рассылка</b>\n\n"
        "Отправьте текст сообщения — он уйдёт всем клиентам, "
        "у которых есть записи.\n\n"
        "Чтобы передумать, отправьте /cancel."
    )
    await callback.answer()


@router.message(AdminStates.broadcast, F.text)
async def broadcast_send(message: Message, state: FSMContext) -> None:
    if not _is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if len(text) < 2:
        await message.answer("Сообщение слишком короткое.")
        return

    user_ids = await db.get_all_user_ids()
    await state.clear()

    sent = 0
    failed = 0
    for user_id in user_ids:
        try:
            await message.bot.send_message(
                user_id,
                f"📢 <b>Сообщение от {escape(config.business_name)}</b>\n\n"
                f"{escape(text)}",
            )
            sent += 1
        except Exception as exc:
            failed += 1
            logger.warning(
                "Не удалось отправить рассылку user_id=%s: %s",
                user_id,
                exc,
            )
        # Небольшая пауза, чтобы не упереться в лимиты Telegram.
        await asyncio.sleep(0.05)

    await message.answer(
        "✅ <b>Рассылка завершена.</b>\n\n"
        f"Отправлено: {sent}\nНе доставлено: {failed}",
        reply_markup=admin_menu_kb(),
    )


@router.message(AdminStates.broadcast)
async def broadcast_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте текст сообщения.")
