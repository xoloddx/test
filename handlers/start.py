"""Обработчики команд и главного меню."""
from __future__ import annotations

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import config
from keyboards import main_menu_kb

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    text = (
        f"👋 <b>Добро пожаловать в {escape(config.business_name)}!</b>\n\n"
        "Здесь можно записаться на услугу за пару минут.\n"
        "Выберите действие в меню ниже 👇"
    )
    await message.answer(text, reply_markup=main_menu_kb())


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Хорошо, отменил текущее действие. Вы снова в главном меню 👇",
        reply_markup=main_menu_kb(),
    )


@router.message(F.text == "ℹ️ О нас")
async def about(message: Message) -> None:
    text = (
        f"ℹ️ <b>{escape(config.business_name)}</b>\n\n"
        f"{escape(config.about_text)}\n\n"
        f"📍 <b>Адрес:</b> {escape(config.business_address)}\n"
        f"📞 <b>Телефон:</b> {escape(config.business_phone)}"
    )
    await message.answer(text)


@router.message(F.text == "📞 Связаться")
async def contacts(message: Message) -> None:
    text = (
        "📞 <b>Связаться с нами</b>\n\n"
        f"Телефон: <b>{escape(config.business_phone)}</b>\n"
        f"Адрес: {escape(config.business_address)}\n\n"
        "Если есть вопрос по записи — просто позвоните, мы поможем 💬"
    )
    await message.answer(text)
