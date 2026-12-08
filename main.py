import asyncio
import logging
import os
from datetime import datetime
from html import escape

import aiosqlite
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_NAME = os.getenv("DB_NAME", "detailing.db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

router = Router()

SERVICES = {
    "svc_1": "Комплексная мойка (1 500 ₽)",
    "svc_2": "Химчистка салона (от 6 000 ₽)",
    "svc_3": "Полировка кузова (от 10 000 ₽)",
}

CAR_CLASSES = {
    "car_1": "Седан / Хэтчбек",
    "car_2": "Кроссовер / Внедорожник",
}

WELCOME_TEXT = (
    "👋 Привет, <b>{name}</b>!\n\n"
    "Добро пожаловать в студию детейлинга и автомойку <b>«AutoShine»</b>.\n\n"
    "Мы возвращаем автомобилям идеальный вид:\n"
    "• Профессиональная мойка\n"
    "• Химчистка салона\n"
    "• Полировка и защита кузова\n\n"
    "Выберите действие в меню ниже."
)

SERVICES_TEXT = (
    "📋 <b>Услуги и цены</b>\n\n"
    "🚿 <b>Комплексная мойка</b> — 1 500 ₽\n"
    "Кузов, колёса, стёкла, сушка, чернение шин.\n\n"
    "🧼 <b>Химчистка салона</b> — от 6 000 ₽\n"
    "Глубокая чистка всех элементов салона, устранение пятен и запахов.\n\n"
    "✨ <b>Полировка кузова</b> — от 10 000 ₽\n"
    "Удаление царапин, восстановление блеска, защитное покрытие.\n\n"
    "Все работы выполняют опытные мастера на профессиональной химии."
)

PROMO_TEXT = (
    "🎁 <b>Акция для новых клиентов</b>\n\n"
    "При первом обращении дарим <b>скидку 15%</b> на любую услугу.\n\n"
    "А при заказе комплексной мойки и химчистки — "
    "<b>бесплатная полировка фар</b> в подарок."
)

LOCATION_TEXT = (
    "📍 <b>Как нас найти</b>\n\n"
    "🏠 Адрес: г. Москва, ул. Автомобильная, д. 10\n"
    "🕒 Режим работы: ежедневно с 9:00 до 22:00\n"
    "📞 Телефон: +7 (900) 000-00-00\n\n"
    "🗺 Мы в 5 минутах от метро, рядом с ТЦ «Колёса».\n"
    "Удобный въезд и бесплатная парковка для клиентов."
)


class Booking(StatesGroup):
    service = State()
    car_class = State()
    visit_time = State()
    phone = State()


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚿 Записаться на мойку / детейлинг", callback_data="menu_book")],
            [InlineKeyboardButton(text="📋 Услуги и цены", callback_data="menu_services")],
            [InlineKeyboardButton(text="🎁 Акция для новых клиентов", callback_data="menu_promo")],
            [InlineKeyboardButton(text="📍 Как нас найти", callback_data="menu_location")],
        ]
    )


def back_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⬅️ Назад в меню", callback_data="menu_back")],
        ]
    )


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отменить запись", callback_data="cancel_booking")],
        ]
    )


def service_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=label, callback_data=key)]
        for key, label in SERVICES.items()
    ]
    rows.append([InlineKeyboardButton(text="❌ Отменить запись", callback_data="cancel_booking")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def car_class_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=label, callback_data=key)]
        for key, label in CAR_CLASSES.items()
    ]
    rows.append([InlineKeyboardButton(text="❌ Отменить запись", callback_data="cancel_booking")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def init_db() -> None:
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS leads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                service TEXT,
                car_class TEXT,
                visit_time TEXT,
                phone TEXT,
                created_at TEXT
            )
            """
        )
        await db.commit()
    logger.info("Database initialized: %s", DB_NAME)


async def save_lead(
    user_id: int,
    username: str,
    service: str,
    car_class: str,
    visit_time: str,
    phone: str,
) -> None:
    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute(
            "INSERT INTO leads "
            "(user_id, username, service, car_class, visit_time, phone, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, username, service, car_class, visit_time, phone, created_at),
        )
        await db.commit()


async def get_stats() -> tuple[int, list[tuple]]:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT COUNT(*) FROM leads") as cursor:
            row = await cursor.fetchone()
            total = row[0] if row else 0
        async with db.execute(
            "SELECT id, username, service, car_class, visit_time, phone, created_at "
            "FROM leads ORDER BY id DESC LIMIT 5"
        ) as cursor:
            rows = await cursor.fetchall()
    return total, rows


async def send_admin_card(bot: Bot, message: Message, data: dict, phone: str) -> None:
    user = message.from_user
    username = f"@{user.username}" if user.username else "—"
    full_name = escape(user.full_name)
    card = (
        "🚗 <b>Новая заявка</b>\n\n"
        f"👤 Клиент: <b>{full_name}</b>\n"
        f"🔗 Username: {username}\n"
        f"🆔 ID: <code>{user.id}</code>\n\n"
        f"🚿 Услуга: <b>{data['service']}</b>\n"
        f"🚙 Класс авто: <b>{data['car_class']}</b>\n"
        f"📅 Время визита: <b>{escape(data['visit_time'])}</b>\n"
        f"📱 Телефон: <b>{escape(phone)}</b>"
    )
    try:
        await bot.send_message(ADMIN_ID, card)
    except TelegramAPIError as exc:
        logger.warning("Failed to deliver lead to admin: %s", exc)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    name = escape(message.from_user.first_name or "друг")
    await message.answer(
        WELCOME_TEXT.format(name=name),
        reply_markup=main_menu_kb(),
    )


@router.callback_query(F.data == "menu_back")
async def cb_menu_back(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    name = escape(callback.from_user.first_name or "друг")
    await callback.message.edit_text(
        WELCOME_TEXT.format(name=name),
        reply_markup=main_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "menu_services")
async def cb_services(callback: CallbackQuery) -> None:
    await callback.message.edit_text(SERVICES_TEXT, reply_markup=back_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "menu_promo")
async def cb_promo(callback: CallbackQuery) -> None:
    await callback.message.edit_text(PROMO_TEXT, reply_markup=back_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "menu_location")
async def cb_location(callback: CallbackQuery) -> None:
    await callback.message.edit_text(LOCATION_TEXT, reply_markup=back_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "menu_book")
async def cb_start_booking(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(Booking.service)
    await callback.message.edit_text(
        "🚿 <b>Шаг 1 из 4.</b> Выберите услугу:",
        reply_markup=service_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "cancel_booking")
async def cb_cancel_booking(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.edit_text(
        "❌ Запись отменена. Возвращаемся в главное меню.",
        reply_markup=main_menu_kb(),
    )
    await callback.answer("Запись отменена")


@router.callback_query(Booking.service, F.data.in_(set(SERVICES.keys())))
async def cb_service_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    service = SERVICES[callback.data]
    await state.update_data(service=service)
    await state.set_state(Booking.car_class)
    await callback.message.edit_text(
        f"✅ Услуга: <b>{service}</b>\n\n"
        "🚗 <b>Шаг 2 из 4.</b> Выберите класс автомобиля:",
        reply_markup=car_class_kb(),
    )
    await callback.answer()


@router.callback_query(Booking.car_class, F.data.in_(set(CAR_CLASSES.keys())))
async def cb_car_class_chosen(callback: CallbackQuery, state: FSMContext) -> None:
    car_class = CAR_CLASSES[callback.data]
    await state.update_data(car_class=car_class)
    await state.set_state(Booking.visit_time)
    await callback.message.edit_text(
        f"✅ Класс авто: <b>{car_class}</b>\n\n"
        "📅 <b>Шаг 3 из 4.</b> Напишите удобные дату и время текстом.\n"
        "Например: <i>«Завтра в 16:00»</i>",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


@router.message(Booking.visit_time, F.text)
async def msg_visit_time(message: Message, state: FSMContext) -> None:
    visit_time = message.text.strip()
    if not visit_time:
        await message.answer(
            "Пожалуйста, отправьте дату и время текстом.",
            reply_markup=cancel_kb(),
        )
        return
    await state.update_data(visit_time=visit_time)
    await state.set_state(Booking.phone)
    await message.answer(
        f"✅ Время: <b>{escape(visit_time)}</b>\n\n"
        "📱 <b>Шаг 4 из 4.</b> Отправьте номер телефона текстом.\n"
        "Например: <i>+7 900 123-45-67</i>",
        reply_markup=cancel_kb(),
    )


@router.message(Booking.visit_time)
async def msg_visit_time_invalid(message: Message) -> None:
    await message.answer(
        "🙏 Пожалуйста, отправьте дату и время <b>текстом</b>.\n"
        "Например: <i>«Завтра в 16:00»</i>",
        reply_markup=cancel_kb(),
    )


@router.message(Booking.phone, F.text)
async def msg_phone(message: Message, state: FSMContext, bot: Bot) -> None:
    phone = message.text.strip()
    if not phone:
        await message.answer(
            "Пожалуйста, отправьте номер телефона текстом.",
            reply_markup=cancel_kb(),
        )
        return

    data = await state.get_data()
    user = message.from_user
    username = f"@{user.username}" if user.username else "—"

    await save_lead(
        user_id=user.id,
        username=username,
        service=data["service"],
        car_class=data["car_class"],
        visit_time=data["visit_time"],
        phone=phone,
    )
    await state.clear()

    await message.answer(
        "✅ <b>Заявка принята!</b>\nАдминистратор скоро свяжется с вами.",
        reply_markup=main_menu_kb(),
    )
    await send_admin_card(bot, message, data, phone)


@router.message(Booking.phone)
async def msg_phone_invalid(message: Message) -> None:
    await message.answer(
        "🙏 Пожалуйста, отправьте номер телефона <b>текстом</b>.\n"
        "Например: <i>+7 900 123-45-67</i>",
        reply_markup=cancel_kb(),
    )


@router.message(Command("stats"))
async def cmd_stats(message: Message) -> None:
    if message.from_user.id != ADMIN_ID:
        await message.answer("У вас нет доступа к этой команде.")
        return

    total, rows = await get_stats()
    text = f"📊 <b>Статистика</b>\n\nВсего заявок за всё время: <b>{total}</b>\n"

    if not rows:
        text += "\nПока нет ни одной заявки."
    else:
        text += "\n<b>Последние 5 заявок:</b>\n"
        for row in rows:
            lead_id, username, service, car_class, visit_time, phone, created_at = row
            text += (
                f"\n<b>#{lead_id}</b> — {created_at}\n"
                f"👤 {escape(username or '—')}\n"
                f"🚿 {escape(service)}\n"
                f"🚙 {escape(car_class)}\n"
                f"📅 {escape(visit_time)}\n"
                f"📱 {escape(phone)}"
            )

    await message.answer(text)


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set")
    if not ADMIN_ID:
        raise RuntimeError("ADMIN_ID is not set")

    await init_db()
    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Bot started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped")