"""Сценарий записи клиента: услуга → дата → время → имя → телефон."""
from __future__ import annotations

import logging
import sqlite3
from datetime import date, timedelta
from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from config import config
from database import db
from keyboards import (
    admin_booking_kb,
    booking_confirm_kb,
    calendar_kb,
    cancel_confirm_kb,
    my_bookings_kb,
    retry_booking_kb,
    services_kb,
    time_slots_kb,
)
from utils import (
    booking_card,
    format_date,
    format_price,
    is_slot_unavailable,
    normalize_phone,
    today_local,
)

logger = logging.getLogger(__name__)
router = Router(name="booking")

WORKDAY_SLOTS: tuple[str, ...] = tuple(
    f"{hour:02d}:00" for hour in range(10, 20)
)

# Нельзя записаться на слот, до которого осталось меньше 30 минут.
MIN_LEAD_MINUTES = 30


class BookingStates(StatesGroup):
    service = State()
    date = State()
    time = State()
    name = State()
    phone = State()
    confirm = State()


def _parse_id(data: str | None) -> int | None:
    if not data:
        return None
    try:
        return int(data.split(":", 1)[1])
    except (IndexError, ValueError):
        return None


def _draft_card(data: dict[str, Any]) -> str:
    """Карточка перед подтверждением (без статуса)."""
    return "\n".join(
        [
            "🧾 <b>Проверьте запись</b>",
            "━━━━━━━━━━━━━━━",
            f"💇 <b>Услуга:</b> {escape(str(data.get('service_name', '')))}",
            f"💰 <b>Стоимость:</b> "
            f"{format_price(int(data.get('service_price', 0)))}",
            f"📅 <b>Дата:</b> {format_date(str(data.get('date', '')))}",
            f"🕐 <b>Время:</b> {escape(str(data.get('time', '')))}",
            f"👤 <b>Имя:</b> {escape(str(data.get('name', '')))}",
            f"📱 <b>Телефон:</b> {escape(str(data.get('phone', '')))}",
            "━━━━━━━━━━━━━━━",
        ]
    )


@router.message(F.text == "📅 Записаться")
async def start_booking(message: Message, state: FSMContext) -> None:
    await state.clear()
    services = await db.get_services()
    if not services:
        await message.answer(
            "😔 Пока нет доступных услуг. Загляните чуть позже."
        )
        return

    await state.set_state(BookingStates.service)
    await message.answer(
        "💇 <b>Шаг 1 из 4.</b> Выберите услугу:",
        reply_markup=services_kb(services),
    )


@router.callback_query(F.data.startswith("svc:"), BookingStates.service)
async def choose_service(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    service_id = _parse_id(callback.data)
    service = await db.get_service(service_id) if service_id else None
    if service is None:
        await callback.answer("Услуга не найдена", show_alert=True)
        return

    await state.update_data(
        service_id=int(service["id"]),
        service_name=str(service["name"]),
        service_price=int(service["price"]),
    )
    await state.set_state(BookingStates.date)
    await callback.message.edit_text(
        f"💇 <b>{escape(str(service['name']))}</b> — "
        f"{format_price(int(service['price']))}\n\n"
        "📅 <b>Шаг 2 из 4.</b> Выберите дату:",
        reply_markup=calendar_kb(),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("date:"), BookingStates.date)
async def choose_date(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None or not callback.data:
        return
    booking_date = callback.data.split(":", 1)[1]
    try:
        selected_date = date.fromisoformat(booking_date)
    except ValueError:
        await callback.answer("Некорректная дата", show_alert=True)
        return

    today = today_local()
    if not today <= selected_date <= today + timedelta(days=13):
        await callback.answer(
            "Выбрать можно только дату в ближайшие 14 дней.",
            show_alert=True,
        )
        return

    booked = await db.get_booked_times(booking_date)
    # Прошедшие слоты и слоты ближе 30 минут не показываем.
    slots = [
        slot
        for slot in WORKDAY_SLOTS
        if not is_slot_unavailable(booking_date, slot, MIN_LEAD_MINUTES)
    ]
    available = [slot for slot in slots if slot not in booked]
    if not available:
        await callback.answer(
            "На эту дату свободных слотов не осталось. Выберите другую.",
            show_alert=True,
        )
        return

    await state.update_data(date=booking_date)
    await state.set_state(BookingStates.time)
    await callback.message.edit_text(
        f"📅 <b>{format_date(booking_date)}</b>\n\n"
        "🕐 <b>Шаг 3 из 4.</b> Выберите время:",
        reply_markup=time_slots_kb(available),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("slot:"), BookingStates.time)
async def choose_time(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None or not callback.data:
        return
    slot = callback.data.split(":", 1)[1]
    if slot not in WORKDAY_SLOTS:
        await callback.answer("Некорректное время", show_alert=True)
        return

    data = await state.get_data()
    booking_date = str(data.get("date", ""))
    if not booking_date:
        await state.clear()
        await callback.answer(
            "Сессия устарела, начните запись заново", show_alert=True
        )
        return

    # Нельзя записаться на прошедшее время или меньше чем за 30 минут.
    if is_slot_unavailable(booking_date, slot, MIN_LEAD_MINUTES):
        await callback.answer(
            f"Это время уже прошло или до него меньше "
            f"{MIN_LEAD_MINUTES} минут. Выберите другое.",
            show_alert=True,
        )
        return

    # Повторная проверка: слот мог занять кто-то другой, пока клиент думал.
    booked = await db.get_booked_times(booking_date)
    if slot in booked:
        await callback.answer(
            "Это время только что заняли. Выберите другое.", show_alert=True
        )
        return
    if await db.user_has_booking_at(
        callback.from_user.id, booking_date, slot
    ):
        await callback.answer(
            "У вас уже есть запись на это время.", show_alert=True
        )
        return

    await state.update_data(time=slot)
    await state.set_state(BookingStates.name)
    await callback.message.edit_text(
        "👤 <b>Шаг 4 из 4.</b> Как вас зовут?\n\n"
        "Напишите имя (можно с фамилией) — так мастер будет знать, "
        "кого ждать."
    )
    await callback.answer()


@router.message(BookingStates.name, F.text)
async def enter_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 60:
        await message.answer("Пожалуйста, напишите имя от 2 до 60 символов.")
        return

    await state.update_data(name=name)
    await state.set_state(BookingStates.phone)
    await message.answer(
        f"Приятно познакомиться, <b>{escape(name)}</b>! 👋\n\n"
        "📱 Теперь укажите телефон в формате "
        "<code>+7 999 123-45-67</code>.\n"
        "Он нужен, чтобы мастер мог связаться с вами."
    )


@router.message(BookingStates.name)
async def enter_name_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте имя текстом.")


@router.message(BookingStates.phone, F.text)
async def enter_phone(message: Message, state: FSMContext) -> None:
    phone = normalize_phone((message.text or "").strip())
    if phone is None:
        await message.answer(
            "Не похоже на российский номер 🤔\n"
            "Попробуйте так: <code>+7 999 123-45-67</code> "
            "или <code>8 999 123-45-67</code>."
        )
        return

    await state.update_data(phone=phone)
    await state.set_state(BookingStates.confirm)
    data = await state.get_data()
    await message.answer(
        _draft_card(data) + "\n\nВсё верно?",
        reply_markup=booking_confirm_kb(),
    )


@router.message(BookingStates.phone)
async def enter_phone_invalid(message: Message) -> None:
    await message.answer("Пожалуйста, отправьте номер телефона текстом.")


@router.callback_query(F.data == "bookok", BookingStates.confirm)
async def save_booking(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    data = await state.get_data()
    required = ("service_id", "service_name", "date", "time", "name", "phone")
    if any(not data.get(key) for key in required):
        await state.clear()
        await callback.answer(
            "Данные потерялись, начните запись заново", show_alert=True
        )
        return

    # Финальная проверка: пока клиент заполнял форму, время могло пройти.
    if is_slot_unavailable(
        str(data["date"]), str(data["time"]), MIN_LEAD_MINUTES
    ):
        await state.clear()
        await callback.message.edit_text(
            "😔 Это время уже прошло или до него меньше "
            f"{MIN_LEAD_MINUTES} минут, поэтому запись не создана.\n\n"
            "Выберите другое время.",
            reply_markup=retry_booking_kb(),
        )
        await callback.answer()
        return

    # Услугу могли удалить, пока клиент заполнял форму.
    service = await db.get_service(int(data["service_id"]))
    if service is None:
        await state.clear()
        await callback.message.edit_text(
            "😔 Эта услуга больше недоступна. Выберите другую.",
            reply_markup=retry_booking_kb(),
        )
        await callback.answer()
        return

    try:
        booking_id = await db.create_booking(
            user_id=callback.from_user.id,
            username=callback.from_user.username,
            name=str(data["name"]),
            phone=str(data["phone"]),
            service_id=int(data["service_id"]),
            booking_date=str(data["date"]),
            booking_time=str(data["time"]),
        )
    except sqlite3.IntegrityError:
        logger.warning(
            "Конфликт слота: %s %s, user=%s",
            data["date"],
            data["time"],
            callback.from_user.id,
        )
        await state.clear()
        await callback.message.edit_text(
            "😔 Увы, это время только что заняли "
            "или у вас уже есть запись на него.\n\n"
            "Попробуйте выбрать другое время.",
            reply_markup=retry_booking_kb(),
        )
        await callback.answer()
        return
    except Exception:
        logger.exception("Ошибка при создании записи")
        await callback.answer(
            "Что-то пошло не так. Попробуйте ещё раз.", show_alert=True
        )
        return

    await state.clear()
    booking = await db.get_booking(booking_id)
    card = booking_card(booking) if booking else ""
    await callback.message.edit_text(
        "🎉 <b>Вы записаны!</b>\n\n"
        f"{card}\n\n"
        "Администратор подтвердит запись — мы пришлём уведомление."
    )
    await callback.answer("Запись создана!")

    if booking is not None:
        try:
            await callback.bot.send_message(
                config.admin_id,
                "🔔 <b>Новая запись!</b>\n\n"
                + booking_card(
                    booking,
                    title="🆕 <b>Новая запись</b>",
                    show_user=True,
                ),
                reply_markup=admin_booking_kb(booking_id),
            )
        except Exception:
            logger.exception("Не удалось уведомить администратора")


@router.callback_query(F.data == "flow:services")
async def back_to_services(
    callback: CallbackQuery, state: FSMContext
) -> None:
    if callback.message is None:
        return
    await state.clear()
    services = await db.get_services()
    if not services:
        await callback.message.edit_text("😔 Сейчас нет доступных услуг.")
        await callback.answer()
        return

    await state.set_state(BookingStates.service)
    await callback.message.edit_text(
        "💇 <b>Выберите услугу:</b>",
        reply_markup=services_kb(services),
    )
    await callback.answer()


@router.callback_query(F.data == "flow:dates")
async def back_to_dates(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    data = await state.get_data()
    if not data.get("service_id"):
        await callback.answer(
            "Сессия устарела, начните запись заново", show_alert=True
        )
        return

    await state.set_state(BookingStates.date)
    await callback.message.edit_text(
        "📅 <b>Выберите дату:</b>", reply_markup=calendar_kb()
    )
    await callback.answer()


@router.callback_query(F.data == "flow:cancel")
async def cancel_flow(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message is None:
        return
    await state.clear()
    await callback.message.edit_text(
        "Запись отменена. Если передумаете — нажмите "
        "«📅 Записаться» в меню."
    )
    await callback.answer("Отменено")


@router.message(F.text == "📋 Мои записи")
async def my_bookings(message: Message, state: FSMContext) -> None:
    await state.clear()
    bookings = await db.get_user_bookings(message.from_user.id)
    if not bookings:
        await message.answer(
            "📋 У вас пока нет активных записей.\n\n"
            "Нажмите «📅 Записаться», чтобы выбрать время."
        )
        return

    await message.answer(f"📋 <b>Ваши записи:</b> {len(bookings)}")
    for booking in bookings:
        await message.answer(
            booking_card(booking),
            reply_markup=my_bookings_kb(int(booking["id"])),
        )


@router.callback_query(F.data.startswith("mycancelask:"))
async def ask_cancel(callback: CallbackQuery) -> None:
    if callback.message is None:
        return
    booking_id = _parse_id(callback.data)
    booking = await db.get_booking(booking_id) if booking_id else None
    if booking is None or booking["user_id"] != callback.from_user.id:
        await callback.answer("Запись не найдена", show_alert=True)
        return
    if booking["status"] == "cancelled":
        await callback.answer("Запись уже отменена", show_alert=True)
        return

    await callback.message.edit_text(
        booking_card(booking) + "\n\n❓ Точно отменить эту запись?",
        reply_markup=cancel_confirm_kb(booking_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mykeep:"))
async def keep_booking(callback: CallbackQuery) -> None:
    if callback.message is None:
        return
    booking_id = _parse_id(callback.data)
    booking = await db.get_booking(booking_id) if booking_id else None
    if booking is None or booking["user_id"] != callback.from_user.id:
        await callback.answer("Запись не найдена", show_alert=True)
        return

    await callback.message.edit_text(
        booking_card(booking),
        reply_markup=my_bookings_kb(booking_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("mycancel:"))
async def confirm_cancel(callback: CallbackQuery) -> None:
    if callback.message is None:
        return
    booking_id = _parse_id(callback.data)
    booking = await db.get_booking(booking_id) if booking_id else None
    if booking is None or booking["user_id"] != callback.from_user.id:
        await callback.answer("Запись не найдена", show_alert=True)
        return

    cancelled = await db.cancel_booking(booking_id, callback.from_user.id)
    if not cancelled:
        await callback.answer(
            "Не удалось отменить: возможно, запись уже обработана.",
            show_alert=True,
        )
        return

    await callback.message.edit_text(
        "✅ <b>Запись отменена.</b>\n\n"
        "Если хотите выбрать другое время — нажмите "
        "«📅 Записаться»."
    )
    await callback.answer("Отменено")

    try:
        await callback.bot.send_message(
            config.admin_id,
            f"❌ <b>Клиент отменил запись #{booking_id}</b>\n\n"
            + booking_card(
                {**booking, "status": "cancelled"},
                title="❌ <b>Отменённая запись</b>",
                show_user=True,
            ),
        )
    except Exception:
        logger.exception("Не удалось уведомить администратора об отмене")
