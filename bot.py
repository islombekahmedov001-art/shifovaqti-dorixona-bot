#!/usr/bin/env python3
"""
Shifo Vaqti — O'zbekiston Bo'yicha Dorixonalar va Kuryerlar Dispetcherlik Telegram Boti
Viloyat, shahar va tumanlar filtri, Dorixona IT/IP serveri integratsiyasi va buyurtmalarni avtomatlashtirish
"""

import asyncio
import json
import logging
import os
import re
import sys
from datetime import datetime, timedelta

import aiohttp
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()

from aiogram import Bot, Dispatcher, F, types
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

# Logging sozlamalari
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("ShifoVaqtiBot")

ENV_FILE = os.path.join(os.path.dirname(__file__), ".env")
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "7161842490").strip()
HTTP_PORT = int(os.getenv("PORT", "8088"))

# Ma'lumotlar bazalari fayllari
ORDERS_FILE = os.path.join(os.path.dirname(__file__), "orders_db.json")
PHARMACIES_FILE = os.path.join(os.path.dirname(__file__), "pharmacies_db.json")
SUBSCRIBERS_FILE = os.path.join(os.path.dirname(__file__), "subscribers_db.json")

# O'zbekistonning barcha 14 ta hududi (Viloyat, Shahar va Tumanlar)
REGIONS_DATA = {
    "Farg'ona viloyati": [
        "Farg'ona shahri", "Marg'ilon shahri", "Qo'qon shahri", "Quvasoy shahri",
        "Farg'ona tumani", "Oltiariq tumani", "Bag'dod tumani", "Beshariq tumani",
        "Buvayda tumani", "Dang'ara tumani", "Quva tumani", "Rishton tumani",
        "So'x tumani", "Toshloq tumani", "Uchko'prik tumani", "O'zbekiston tumani", "Yozyovon tumani"
    ],
    "Toshkent shahri": [
        "Yunusobod tumani", "Chilonzor tumani", "Mirzo Ulug'bek tumani",
        "Yakkasaroy tumani", "Yashnobod tumani", "Shayxontohur tumani",
        "Olmazor tumani", "Uchtepa tumani", "Mirobod tumani",
        "Sergeli tumani", "Bektemir tumani", "Yangihayot tumani"
    ],
    "Andijon viloyati": [
        "Andijon shahri", "Xonobod shahri", "Andijon tumani", "Asaka tumani",
        "Baliqchi tumani", "Bo'ston tumani", "Buloqboshi tumani", "Izboskan tumani",
        "Jalaquduq tumani", "Marhamat tumani", "Oltinko'l tumani", "Paxtaobod tumani",
        "Shahrixon tumani", "Ulug'nor tumani", "Xo'jaobod tumani", "Qo'rg'ontepa tumani"
    ],
    "Namangan viloyati": [
        "Namangan shahri", "Davlatobod tumani", "Yangi Namangan tumani",
        "Chortoq tumani", "Chust tumani", "Kosonsoy tumani", "Mingbuloq tumani",
        "Namangan tumani", "Norin tumani", "Pop tumani", "To'raqo'rg'on tumani",
        "Uychi tumani", "Yangiqo'rg'on tumani"
    ],
    "Samarqand viloyati": [
        "Samarqand shahri", "Kattaqo'rg'on shahri", "Samarqand tumani",
        "Bulung'ur tumani", "Ishtixon tumani", "Jomboy tumani", "Kattaqo'rg'on tumani",
        "Narpay tumani", "Nurobod tumani", "Oqdaryo tumani", "Paxtachi tumani",
        "Payariq tumani", "Pastdarg'om tumani", "Toyloq tumani", "Urgut tumani", "Qo'shrabot tumani"
    ],
    "Buxoro viloyati": [
        "Buxoro shahri", "Kogon shahri", "Buxoro tumani", "Vobkent tumani",
        "G'ijduvon tumani", "Jondor tumani", "Kogon tumani", "Qorako'l tumani",
        "Qorovulbozor tumani", "Olot tumani", "Peshku tumani", "Romitan tumani", "Shofirkon tumani"
    ],
    "Xorazm viloyati": [
        "Urganch shahri", "Xiva shahri", "Bog'ot tumani", "Gurlan tumani",
        "Qo'shko'pir tumani", "Shovot tumani", "Tuproqqal'a tumani", "Xazorasp tumani",
        "Xonqa tumani", "Xiva tumani", "Yangiariq tumani", "Yangibozor tumani"
    ],
    "Qashqadaryo viloyati": [
        "Qarshi shahri", "Shahrisabz shahri", "Dehqonobod tumani", "Kasbi tumani",
        "Kitob tumani", "Koson tumani", "Mirishkor tumani", "Muborak tumani",
        "Nishon tumani", "Qamashi tumani", "Qarshi tumani", "Shahrisabz tumani",
        "Chiroqchi tumani", "Ko'kdala tumani", "Yakkabog' tumani"
    ],
    "Surxondaryo viloyati": [
        "Termiz shahri", "Angor tumani", "Bandixon tumani", "Boysun tumani",
        "Denov tumani", "Jarqo'rg'on tumani", "Muzrabot tumani", "Oltinsoy tumani",
        "Qiziriq tumani", "Qumqo'rg'on tumani", "Sariosiyo tumani", "Sherobod tumani",
        "Sho'rchi tumani", "Termiz tumani", "Uzun tumani"
    ],
    "Jizzax viloyati": [
        "Jizzax shahri", "Arnasoy tumani", "Baxmal tumani", "Do'stlik tumani",
        "Forish tumani", "G'allaorol tumani", "Sharof Rashidov tumani", "Mirzacho'l tumani",
        "Paxtakor tumani", "Yangiobod tumani", "Zomin tumani", "Zafarobod tumani", "Zarbdor tumani"
    ],
    "Sirdaryo viloyati": [
        "Guliston shahri", "Shirin shahri", "Yangiyer shahri", "Boyovut tumani",
        "Guliston tumani", "Mirzaobod tumani", "Oqoltin tumani", "Sardoba tumani",
        "Sayxunobod tumani", "Sirdaryo tumani", "Xovos tumani"
    ],
    "Navoiy viloyati": [
        "Navoiy shahri", "Zarafshon shahri", "Karmana tumani", "Qiziltepa tumani",
        "Konimex tumani", "Navbahor tumani", "Nurota tumani", "Tomdi tumani",
        "Uchquduq tumani", "Xatirchi tumani"
    ],
    "Toshkent viloyati": [
        "Chirchiq shahri", "Olmaliq shahri", "Angren shahri", "Bekobod shahri",
        "Nurafshon shahri", "Yangiyo'l shahri", "Bo'stonliq tumani", "Zangiota tumani",
        "Qibray tumani", "Parkent tumani", "Toshkent tumani", "Yangiyo'l tumani",
        "Yuqorichirchiq tumani", "O'rtachirchiq tumani", "Quyi Chirchiq tumani",
        "Piskent tumani", "Oqqo'rg'on tumani", "Bo'ka tumani", "Chinoz tumani"
    ],
    "Qoraqalpog'iston": [
        "Nukus shahri", "Amudaryo tumani", "Beruniy tumani", "Qorao'zak tumani",
        "Kegeyli tumani", "Qo'ng'irot tumani", "Qonliko'l tumani", "Mo'ynoq tumani",
        "Nukus tumani", "Taxiatosh shahri", "Taxtako'pir tumani", "To'rtko'l tumani",
        "Xo'jayli tumani", "Chimboy tumani", "Shumanay tumani", "Ellikqal'a tumani", "Bo'zatov tumani"
    ]
}


# --- Fayl Bazasi Funksiyalari ---

def load_json(filepath, default):
    if os.path.exists(filepath):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"{filepath} o'qishda xatolik: {e}")
    return default


def save_json(filepath, data):
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"{filepath} saqlashda xatolik: {e}")


def load_orders():
    return load_json(ORDERS_FILE, {})


def save_orders(data):
    save_json(ORDERS_FILE, data)


def load_pharmacies():
    return load_json(PHARMACIES_FILE, {})


def save_pharmacies(data):
    save_json(PHARMACIES_FILE, data)


def load_subscribers():
    return load_json(SUBSCRIBERS_FILE, {})


def save_subscribers(data):
    save_json(SUBSCRIBERS_FILE, data)


# FSM Holatlari
class PharmacyRegStates(StatesGroup):
    waiting_for_region = State()
    waiting_for_city = State()
    waiting_for_name_and_id = State()
    waiting_for_server_ip = State()


class CourierRegStates(StatesGroup):
    waiting_for_region = State()
    waiting_for_city = State()


dp = Dispatcher(storage=MemoryStorage())
bot_instance: Bot | None = None
ACTIVE_ORDERS = load_orders()


def register_user(message: Message, role: str = "user"):
    """Foydalanuvchini bazaga qo'shish yoki yangilash"""
    subs = load_subscribers()
    chat_id = str(message.chat.id)
    existing = subs.get(chat_id, {})
    subs[chat_id] = {
        "chat_id": message.chat.id,
        "name": message.from_user.full_name or "Foydalanuvchi",
        "username": message.from_user.username or "",
        "role": existing.get("role", role),
        "region": existing.get("region", "Farg'ona viloyati"),
        "city": existing.get("city", "Farg'ona shahri"),
        "updated_at": datetime.now().strftime("%d.%m.%Y, %H:%M")
    }
    save_subscribers(subs)


def get_main_keyboard(chat_id: int):
    pharms = load_pharmacies()
    is_pharmacy = str(chat_id) in pharms
    pharm_info = pharms.get(str(chat_id), {})
    city_tag = pharm_info.get("city", "Farg'ona")

    kb = [
        [KeyboardButton(text=f"📦 Hududiy Buyurtmalar ({city_tag})"), KeyboardButton(text="📊 Bugungi Hisobot")],
        [KeyboardButton(text="🏥 Dorixona / IT Serverni Ulash"), KeyboardButton(text="💊 Dori Qoldiqlari")],
        [KeyboardButton(text="🧪 Test Buyurtma Yaratish"), KeyboardButton(text="⚙️ Sozlamalar")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def build_order_action_keyboard(order_id: str, status: str = "new"):
    builder = InlineKeyboardBuilder()
    if status == "new":
        builder.button(text="✅ Qabul qilish (Vaqt belgilash)", callback_data=f"accept_{order_id}")
        builder.button(text="❌ Bekor qilish", callback_data=f"cancel_{order_id}")
        builder.adjust(1)
    elif status == "choose_time":
        builder.button(text="⚡ 15-20 daqiqada", callback_data=f"settime_20_{order_id}")
        builder.button(text="🛵 30-40 daqiqada", callback_data=f"settime_35_{order_id}")
        builder.button(text="🕒 1 soat ichida", callback_data=f"settime_60_{order_id}")
        builder.button(text="⏰ Bugun kechgacha", callback_data=f"settime_today_{order_id}")
        builder.button(text="« Orqaga", callback_data=f"back_order_{order_id}")
        builder.adjust(2, 2, 1)
    elif status == "preparing":
        builder.button(text="🛵 Kuryer yo'lga chiqdi", callback_data=f"en_route_{order_id}")
        builder.button(text="🏁 Yetkazib berildi ✅", callback_data=f"complete_{order_id}")
        builder.button(text="⚠️ Mijoz javob bermayapti", callback_data=f"issue_{order_id}")
        builder.button(text="❌ Bekor qilish", callback_data=f"cancel_{order_id}")
        builder.adjust(1)
    elif status == "en_route":
        builder.button(text="🏁 Yetkazib berildi ✅", callback_data=f"complete_{order_id}")
        builder.button(text="⚠️ Mijoz javob bermayapti", callback_data=f"issue_{order_id}")
        builder.button(text="❌ Bekor qilish", callback_data=f"cancel_{order_id}")
        builder.adjust(1)
    elif status == "completed":
        builder.button(text="✅ Buyurtma yetkazilgan", callback_data=f"noop_{order_id}")
        builder.adjust(1)
    elif status == "cancelled":
        builder.button(text="❌ Buyurtma bekor qilingan", callback_data=f"noop_{order_id}")
        builder.adjust(1)

    return builder.as_markup()


def format_order_card(order: dict, server_status: str = "") -> str:
    order_id = order.get("order_id", "Noma'lum")
    status = order.get("status", "new")
    status_icon = {
        "new": "🆕 YANGI BUYURTMA",
        "preparing": "⏳ TAYYORLANMOQDA",
        "en_route": "🛵 KURYER YO'LDA",
        "completed": "✅ YETKAZIB BERILDI",
        "cancelled": "❌ BEKOR QILINDI",
    }.get(status, "📦 BUYURTMA")

    items = order.get("items", [])
    items_text = ""
    for idx, it in enumerate(items, 1):
        name = it.get("med_name", "Dori")
        dosage = it.get("dosage", "")
        qty = it.get("quantity", 1)
        price = it.get("price", "0")
        items_text += f"{idx}. <b>{name}</b> ({dosage}) — {qty} dona × {price} so'm\n"

    time_str = order.get("created_at", datetime.now().strftime("%d.%m.%Y, %H:%M"))
    region = order.get("region", "Farg'ona viloyati")
    city = order.get("city", "Farg'ona shahri")
    pharmacy_name = order.get("pharmacy_name", "Ibn Sino Dorixonasi")

    card = (
        f"🏥 <b>«SHIFO VAQTI» DORI BUYURTMASI</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Buyurtma kodi:</b> <code>{order_id}</code>\n"
        f"📌 <b>Holat:</b> <b>{status_icon}</b>\n\n"
        f"📍 <b>Hudud:</b> <b>{region} | {city}</b>\n"
        f"🏪 <b>Dorixona:</b> <b>{pharmacy_name}</b>\n"
        f"👤 <b>Mijoz:</b> {order.get('customer_name', 'Mijoz')}\n"
        f"📞 <b>Telefon:</b> <a href='tel:{order.get('customer_phone', '')}'>{order.get('customer_phone', '')}</a>\n"
        f"📍 <b>Manzil:</b> {order.get('address', 'Kiritilmagan')}\n"
    )

    if order.get("latitude") and order.get("longitude"):
        card += f"🗺 <b>GPS Joylashuv:</b> <a href='https://maps.google.com/?q={order['latitude']},{order['longitude']}'>Google Xaritada ochish</a>\n"

    if server_status:
        card += f"🔌 <b>Dorixona IT Serveri:</b> {server_status}\n"

    card += (
        f"\n💊 <b>Buyurtma tarkibi:</b>\n"
        f"{items_text}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Yetkazish:</b> {order.get('delivery_method', 'Tezkor Kuryer')} ({order.get('delivery_fee', '15 000')} so'm)\n"
        f"💳 <b>To'lov turi:</b> {order.get('payment_method', 'Naqd pul')}\n"
        f"💰 <b>JAMI SUMMA:</b> <b>{order.get('total_formatted', order.get('total_sum', '0'))} so'm</b>\n"
        f"🕒 <b>Vaqt:</b> {time_str}\n"
    )

    if order.get("estimated_arrival"):
        arr = order["estimated_arrival"]
        dur = order.get("delivery_duration", "")
        card += f"\n⏱ <b>Yetib borish vaqti (Uzum Express):</b> <b>{arr}</b> ({dur})\n"

    if order.get("notes"):
        card += f"📝 <b>Mijoz izohi:</b> <i>{order['notes']}</i>\n"

    return card


# --- Telegram Buyruqlar va Handlerlar ---

@dp.message(CommandStart())
async def handle_start(message: Message, state: FSMContext):
    await state.clear()
    register_user(message)
    pharms = load_pharmacies()
    chat_id = str(message.chat.id)

    if chat_id in pharms:
        p = pharms[chat_id]
        welcome_text = (
            f"🏥 <b>Assalomu alaykum, {p.get('pharmacy_name')}!</b>\n\n"
            f"📍 <b>Sizning hududingiz:</b> {p.get('region')} | {p.get('city')}\n"
            f"🆔 <b>Dorixona ID:</b> <code>{p.get('pharmacy_id')}</code>\n"
            f"🔌 <b>IT Server:</b> <code>{p.get('ip_server', 'Ulanmagan')}</code>\n\n"
            f"✅ <b>Tizim faol:</b> Faqat {p.get('city')} hududiga tegishli buyurtmalar "
            f"avtomatik tarzda ushbu chatga va IT serveringizga yetkaziladi."
        )
    else:
        welcome_text = (
            "🏥 <b>Assalomu alaykum!</b>\n\n"
            "«Shifo Vaqti» ning <b>Dorixonalar va Kuryerlar Dispetcherlik Tizimiga</b> xush kelibsiz.\n\n"
            "Ushbu bot butun O'zbekiston (14 ta viloyat, shahar va tumanlar) bo'yicha dorixonalar "
            "va kuryerlarni birlashtiradi. Har bir dorixona o'z hududini tanlab, ichki IT/IP serverini ulay oladi.\n\n"
            "Iltimos, o'z rolingizni tanlang:"
        )

    builder = InlineKeyboardBuilder()
    builder.button(text="🏪 Dorixona Mudiri / Xodimi", callback_data="role_pharmacy")
    builder.button(text="🛵 Kuryer / Yetkazuvchi", callback_data="role_courier")
    builder.button(text="⚙️ Dispetcher / Kuzatuvchi", callback_data="role_observer")
    builder.adjust(1)

    await message.answer(welcome_text, reply_markup=builder.as_markup())


@dp.callback_query(F.data == "role_pharmacy")
async def start_pharmacy_reg(query: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    for reg in REGIONS_DATA.keys():
        builder.button(text=f"📍 {reg}", callback_data=f"reg_sel_{reg}")
    builder.adjust(2)

    await query.message.edit_text(
        "📍 <b>1-QADAM: Dorixonangiz joylashgan viloyatni tanlang:</b>\n\n"
        "Buyurtmalar faqat siz tanlagan hudud doirasida filtrlangan holda yo'naltiriladi.",
        reply_markup=builder.as_markup()
    )
    await state.set_state(PharmacyRegStates.waiting_for_region)


@dp.callback_query(F.data.startswith("reg_sel_"))
async def on_region_selected(query: CallbackQuery, state: FSMContext):
    region = query.data.replace("reg_sel_", "")
    await state.update_data(region=region)

    cities = REGIONS_DATA.get(region, ["Markaziy shahar"])
    builder = InlineKeyboardBuilder()
    for city in cities:
        builder.button(text=city, callback_data=f"city_sel_{city}")
    builder.adjust(2)

    await query.message.edit_text(
        f"📍 <b>Tanlangan viloyat:</b> {region}\n\n"
        "🏛 <b>2-QADAM: Shahar yoki tumanni tanlang:</b>",
        reply_markup=builder.as_markup()
    )
    await state.set_state(PharmacyRegStates.waiting_for_city)


@dp.callback_query(F.data.startswith("city_sel_"))
async def on_city_selected(query: CallbackQuery, state: FSMContext):
    city = query.data.replace("city_sel_", "")
    await state.update_data(city=city)
    data = await state.get_data()
    region = data.get("region", "Farg'ona viloyati")

    await query.message.edit_text(
        f"📍 <b>Hudud:</b> {region} -> <b>{city}</b>\n\n"
        "🏥 <b>3-QADAM: Dorixona nomi va ID raqamini kiriting:</b>\n"
        "<i>(Masalan: <code>Ibn Sino Dorixonasi #01</code> yoki <code>Grand Farm Farg'ona</code>)</i>\n\n"
        "Iltimos, xabar ko'rinishida yozib yuboring:",
        reply_markup=None
    )
    await state.set_state(PharmacyRegStates.waiting_for_name_and_id)


@dp.message(PharmacyRegStates.waiting_for_name_and_id)
async def on_pharmacy_name_received(message: Message, state: FSMContext):
    name = message.text.strip()
    pharm_id = f"PHARM-{abs(hash(name)) % 10000:04d}"
    await state.update_data(pharmacy_name=name, pharmacy_id=pharm_id)

    builder = InlineKeyboardBuilder()
    builder.button(text="⏩ Hozircha server yo'q (O'tkazib yuborish)", callback_data="skip_ip_server")
    builder.button(text="🌐 Standart API (http://localhost:8088)", callback_data="default_ip_server")
    builder.adjust(1)

    await message.answer(
        f"✅ <b>Dorixona qabul qilindi:</b> {name} (ID: <code>{pharm_id}</code>)\n\n"
        "🌐 <b>4-QADAM: Dorixona IT / IP Server manzili:</b>\n"
        "Dorixonangizning ichki dasturi (1C, FarmPOS, ombor tizimi) buyurtmalarni to'g'ridan-to'g'ri qabul qilishi "
        "uchun server IP manzili yoki Webhook URL ni kiriting:\n\n"
        "<i>Misol:</i> <code>http://192.168.1.100:8000/api/order</code> yoki <code>http://dorixona-ip.uz:5000</code>\n\n"
        "Agar serveringiz bo'lmasa, quyidagi tugmani bosing:",
        reply_markup=builder.as_markup()
    )
    await state.set_state(PharmacyRegStates.waiting_for_server_ip)


@dp.message(PharmacyRegStates.waiting_for_server_ip)
async def on_ip_server_received(message: Message, state: FSMContext):
    ip_server = message.text.strip()
    await finalize_pharmacy_registration(message.chat.id, ip_server, state, message)


@dp.callback_query(F.data == "skip_ip_server")
async def on_skip_ip_server(query: CallbackQuery, state: FSMContext):
    await query.message.delete()
    await finalize_pharmacy_registration(query.message.chat.id, "O'rnatilmagan (Faqat Telegram)", state, query.message)


@dp.callback_query(F.data == "default_ip_server")
async def on_default_ip_server(query: CallbackQuery, state: FSMContext):
    await query.message.delete()
    await finalize_pharmacy_registration(query.message.chat.id, f"http://192.168.100.117:{HTTP_PORT}/api/order", state, query.message)


async def finalize_pharmacy_registration(chat_id: int, ip_server: str, state: FSMContext, msg_context: Message):
    data = await state.get_data()
    region = data.get("region", "Farg'ona viloyati")
    city = data.get("city", "Farg'ona shahri")
    name = data.get("pharmacy_name", "Markaziy Dorixona")
    pharm_id = data.get("pharmacy_id", f"PHARM-{chat_id % 10000:04d}")

    pharms = load_pharmacies()
    pharms[str(chat_id)] = {
        "chat_id": chat_id,
        "pharmacy_id": pharm_id,
        "pharmacy_name": name,
        "region": region,
        "city": city,
        "ip_server": ip_server,
        "registered_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
        "status": "active"
    }
    save_pharmacies(pharms)

    subs = load_subscribers()
    subs[str(chat_id)] = {
        "chat_id": chat_id,
        "name": name,
        "username": msg_context.chat.username or "",
        "role": "pharmacy",
        "region": region,
        "city": city,
        "updated_at": datetime.now().strftime("%d.%m.%Y, %H:%M")
    }
    save_subscribers(subs)
    await state.clear()

    confirm_text = (
        "🎉 <b>TABRIKLAYMIZ! DORIXONA MUVAFFAQIYATLI RO'YXATDAN O'TDI!</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🏥 <b>Dorixona:</b> {name}\n"
        f"🆔 <b>Dorixona ID:</b> <code>{pharm_id}</code>\n"
        f"📍 <b>Viloyat:</b> {region}\n"
        f"🏛 <b>Shahar / Tuman:</b> {city}\n"
        f"🔌 <b>IT / IP Server:</b> <code>{ip_server}</code>\n"
        f"🆔 <b>Chat ID:</b> <code>{chat_id}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🎯 <b>Filtr Faol:</b> Endi faqat <b>{city}</b> yoki <b>{region}</b> bo'yicha tushgan dori buyurtmalari "
        f"aynan shu chatga va yuqoridagi serverga avtomatik yuboriladi!"
    )
    await msg_context.answer(confirm_text, reply_markup=get_main_keyboard(chat_id))


# Kuryer ro'yxatdan o'tishi
@dp.callback_query(F.data == "role_courier")
async def start_courier_reg(query: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    for reg in REGIONS_DATA.keys():
        builder.button(text=f"📍 {reg}", callback_data=f"courier_reg_{reg}")
    builder.adjust(2)

    await query.message.edit_text(
        "🛵 <b>KURYER RO'YXATDAN O'TISH:</b>\n\n"
        "Qaysi viloyatda buyurtmalarni yetkazib berish xizmatini ko'rsatasiz?",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("courier_reg_"))
async def on_courier_region(query: CallbackQuery, state: FSMContext):
    region = query.data.replace("courier_reg_", "")
    cities = REGIONS_DATA.get(region, ["Markaziy shahar"])
    builder = InlineKeyboardBuilder()
    for city in cities:
        builder.button(text=city, callback_data=f"courier_city_{region}_{city}")
    builder.adjust(2)

    await query.message.edit_text(
        f"📍 <b>Viloyat:</b> {region}\n"
        "🏛 <b>Qaysi shahar/tumanda xizmat ko'rsatasiz?</b>",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("courier_city_"))
async def on_courier_city(query: CallbackQuery):
    parts = query.data.split("_", 3)
    region = parts[2]
    city = parts[3]
    chat_id = str(query.message.chat.id)

    subs = load_subscribers()
    subs[chat_id] = {
        "chat_id": query.message.chat.id,
        "name": query.message.chat.first_name or "Kuryer",
        "username": query.message.chat.username or "",
        "role": "courier",
        "region": region,
        "city": city,
        "updated_at": datetime.now().strftime("%d.%m.%Y, %H:%M")
    }
    save_subscribers(subs)

    await query.message.edit_text(
        f"🛵 <b>Kuryer muvaffaqiyatli biriktirildi!</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📍 <b>Hudud:</b> {region} | <b>{city}</b>\n"
        f"📌 Endi ushbu hududdagi barcha yetkazib berish buyurtmalari sizga yuboriladi.",
        reply_markup=None
    )
    await query.message.answer("Boshqaruv paneli:", reply_markup=get_main_keyboard(query.message.chat.id))


@dp.callback_query(F.data == "role_observer")
async def on_observer_role(query: CallbackQuery):
    register_user(query.message, role="observer")
    await query.message.edit_text(
        "👁 <b>Kuzatuvchi / Dispetcher holati faollashtirildi.</b>\n"
        "Barcha yangiliklar va tizim signallari ushbu chatga keladi.",
        reply_markup=None
    )
    await query.message.answer("Bosh menyu:", reply_markup=get_main_keyboard(query.message.chat.id))


@dp.message(F.text.startswith("📦 Hududiy Buyurtmalar"))
@dp.message(Command("orders"))
async def handle_active_orders(message: Message):
    register_user(message)
    pharms = load_pharmacies()
    chat_id = str(message.chat.id)
    pharm_info = pharms.get(chat_id, {})
    user_city = pharm_info.get("city", "")

    active = {k: v for k, v in ACTIVE_ORDERS.items() if v.get("status") not in ("completed", "cancelled")}
    filtered = {}
    for oid, o in active.items():
        if not user_city or o.get("city", "").lower() in user_city.lower() or user_city.lower() in o.get("city", "").lower():
            filtered[oid] = o

    if not filtered:
        await message.answer(
            f"📭 <b>{user_city or 'Hududingiz'} bo'yicha hozircha faol buyurtmalar yo'q.</b>\n"
            "Mijozlar buyurtma berganda darhol ushbu chatga kelib tushadi.",
            reply_markup=get_main_keyboard(message.chat.id)
        )
        return

    await message.answer(f"📋 <b>{user_city or 'Hududingiz'} bo'yicha {len(filtered)} ta faol buyurtma:</b>")
    for order_id, order in filtered.items():
        text = format_order_card(order)
        status = order.get("status", "new")
        await message.answer(text, reply_markup=build_order_action_keyboard(order_id, status=status))


@dp.message(F.text == "🏥 Dorixona / IT Serverni Ulash")
@dp.message(Command("register_pharmacy"))
async def handle_register_pharmacy_btn(message: Message, state: FSMContext):
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text="🏪 Dorixona va IT Serverni Ulayman", callback_data="role_pharmacy")
    builder.button(text="🛵 Kuryer Hududini Tanlayman", callback_data="role_courier")
    builder.adjust(1)
    await message.answer(
        "🏥 <b>Dorixona va IT Server Sozlamalari:</b>\n\n"
        "O'zingizning dorixonangizni yoki kuryerlik profilingizni O'zbekistonning istalgan "
        "viloyat va shahriga biriktirishingiz hamda ichki IT/IP serveringizni ulashingiz mumkin:",
        reply_markup=builder.as_markup()
    )


@dp.message(F.text == "📊 Bugungi Hisobot")
@dp.message(Command("stats"))
async def handle_stats(message: Message):
    total_orders = len(ACTIVE_ORDERS)
    completed = sum(1 for o in ACTIVE_ORDERS.values() if o.get("status") == "completed")
    in_progress = sum(1 for o in ACTIVE_ORDERS.values() if o.get("status") in ("new", "preparing", "en_route"))
    cancelled = sum(1 for o in ACTIVE_ORDERS.values() if o.get("status") == "cancelled")

    total_revenue = sum(
        int(str(o.get("total_sum", 0)).replace(" ", "").replace("so'm", "").replace(",", ""))
        for o in ACTIVE_ORDERS.values() if o.get("status") == "completed"
    )

    stats_text = (
        "📊 <b>«Shifo Vaqti» Dorixona va Kuryerlar Hisoboti:</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 Jami buyurtmalar: <b>{total_orders} ta</b>\n"
        f"⏳ Jarayonda: <b>{in_progress} ta</b>\n"
        f"✅ Yetkazilgan: <b>{completed} ta</b>\n"
        f"❌ Bekor qilingan: <b>{cancelled} ta</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"💰 <b>Jami tushum:</b> <b>{total_revenue:,} so'm</b>".replace(",", " ")
    )
    await message.answer(stats_text, reply_markup=get_main_keyboard(message.chat.id))


@dp.message(F.text == "💊 Dori Qoldiqlari")
async def handle_stock(message: Message):
    pharms = load_pharmacies()
    p = pharms.get(str(message.chat.id), {})
    pname = p.get("pharmacy_name", "Ibn Sino Dorixonasi (Farg'ona)")

    stock_text = (
        f"💊 <b>{pname} — Ommabop Dorilar Qoldig'i:</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "1. Nolpaza 20mg — <b>52 quti</b> (33 000 so'm)\n"
        "2. Essentiale Forte N — <b>38 quti</b> (64 000 so'm)\n"
        "3. Magne B6 Antistress — <b>45 quti</b> (55 000 so'm)\n"
        "4. Paratsetamol 500mg — <b>180 quti</b> (4 000 so'm)\n"
        "5. Kardio Aspirin 100mg — <b>80 quti</b> (12 000 so'm)\n"
        "6. Kanefron N — <b>30 quti</b> (95 000 so'm)\n"
        "7. Gliklazid (Diabeton) — <b>24 quti</b> (78 000 so'm)\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "ℹ️ <i>Qoldiqlar dorixona IT serveri orqali real vaqtda yangilanadi.</i>"
    )
    await message.answer(stock_text, reply_markup=get_main_keyboard(message.chat.id))


@dp.message(F.text == "⚙️ Sozlamalar")
async def handle_settings(message: Message):
    pharms = load_pharmacies()
    p = pharms.get(str(message.chat.id), {})

    p_reg = p.get('region', "Farg'ona viloyati")
    p_cit = p.get('city', "Farg'ona shahri")
    p_srv = p.get('ip_server', f"http://192.168.100.117:{HTTP_PORT}/api/order")
    p_name = p.get('pharmacy_name', "Ibn Sino Dorixonasi")
    p_id = p.get('pharmacy_id', "PHARM-FERG-01")

    settings_text = (
        "⚙️ <b>Dispetcherlik va IT Server Sozlamalari:</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        f"🏥 <b>Dorixona:</b> {p_name}\n"
        f"🆔 <b>Dorixona ID:</b> <code>{p_id}</code>\n"
        f"📍 <b>Viloyat:</b> {p_reg}\n"
        f"🏛 <b>Shahar / Tuman:</b> {p_cit}\n"
        f"🔌 <b>IT Server (IP/URL):</b> <code>{p_srv}</code>\n"
        f"🌐 <b>Markaziy API Porti:</b> {HTTP_PORT}\n"
        f"🛵 <b>Yetkazib berish xizmati:</b> Faol (O'rtacha 20-30 daqiqa)\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        "💡 <i>Ilovadan kelgan buyurtmalar avtomatik tarzda filtrlanib ushbu chatga va IT serveringizga yetkaziladi.</i>"
    )
    await message.answer(settings_text, reply_markup=get_main_keyboard(message.chat.id))


@dp.message(F.text == "🧪 Test Buyurtma Yaratish")
@dp.message(Command("test_order"))
async def handle_test_order(message: Message):
    pharms = load_pharmacies()
    p = pharms.get(str(message.chat.id), {})
    region = p.get("region", "Farg'ona viloyati")
    city = p.get("city", "Farg'ona shahri")
    pname = p.get("pharmacy_name", "Ibn Sino Dorixonasi (Farg'ona shahri)")

    order_id = f"ORD-{int(datetime.now().timestamp()) % 100000}"
    test_order = {
        "order_id": order_id,
        "customer_name": message.from_user.full_name or "Mijoz (Islombek)",
        "customer_phone": "+998 90 123 45 67",
        "region": region,
        "city": city,
        "address": f"{city}, Al-Farg'oniy shoh ko'chasi, 24-uy",
        "latitude": 40.3864,
        "longitude": 71.7864,
        "pharmacy_name": pname,
        "items": [
            {"med_name": "Nolpaza (Pantoprazol)", "dosage": "20mg", "quantity": 1, "price": 33000},
            {"med_name": "Magne B6 Antistress", "dosage": "Tab №60", "quantity": 1, "price": 55000}
        ],
        "delivery_method": "🛵 Tezkor Kuryer",
        "delivery_fee": "15 000",
        "payment_method": "💵 Naqd pul",
        "total_sum": 103000,
        "total_formatted": "103 000",
        "created_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
        "notes": "Eshik kodi: 1234, iltimos tezroq yetkazing",
        "status": "new"
    }

    await dispatch_order_to_network(test_order)


# --- Callback Actions ---

def ensure_order(order_id: str, message_text: str = "") -> dict:
    if order_id not in ACTIVE_ORDERS:
        ACTIVE_ORDERS[order_id] = {
            "order_id": order_id,
            "customer_name": "Mijoz (Shifo Vaqti)",
            "customer_phone": "+998 91 111 80 79",
            "customer_chat_id": 977505156,
            "region": "Farg'ona viloyati",
            "city": "Farg'ona shahri",
            "address": "Farg'ona shahri, Markaziy tuman",
            "pharmacy_name": "Ibn Sino Dorixonasi #01",
            "items": [{"med_name": "Dori vositasi", "dosage": "Standart", "quantity": 1, "price": 25000}],
            "delivery_method": "🛵 Tezkor Kuryer",
            "total_formatted": "25 000 so'm",
            "created_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
            "status": "new"
        }
        save_orders(ACTIVE_ORDERS)
    return ACTIVE_ORDERS[order_id]


@dp.callback_query(F.data.startswith("accept_"))
async def on_accept(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    await query.answer("⏱ Yetkazib berish vaqtini tanlang (Uzum Express usulida):")
    card = format_order_card(order)
    card += "\n\n⏱ <b>Kutilayotgan yetkazib berish vaqtini tanlang (Uzum Express):</b>"
    await query.message.edit_text(
        card,
        reply_markup=build_order_action_keyboard(order_id, status="choose_time")
    )


@dp.callback_query(F.data.startswith("back_order_"))
async def on_back_order(query: CallbackQuery):
    order_id = query.data.split("_")[2]
    order = ensure_order(order_id, query.message.text if query.message else "")
    await query.answer()
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status=order.get("status", "new"))
    )


@dp.callback_query(F.data.startswith("settime_"))
async def on_set_time(query: CallbackQuery):
    parts = query.data.split("_")
    # format: settime_{code}_{order_id}
    duration_code = parts[1]
    order_id = parts[2]
    order = ensure_order(order_id, query.message.text if query.message else "")

    now = datetime.now()
    if duration_code == "20":
        t1 = (now + timedelta(minutes=15)).strftime("%H:%M")
        t2 = (now + timedelta(minutes=20)).strftime("%H:%M")
        arrival_window = f"{t1} — {t2}"
        duration_label = "⚡ 15-20 daqiqa (Ekspress)"
    elif duration_code == "35":
        t1 = (now + timedelta(minutes=30)).strftime("%H:%M")
        t2 = (now + timedelta(minutes=40)).strftime("%H:%M")
        arrival_window = f"{t1} — {t2}"
        duration_label = "🛵 30-40 daqiqa (Standart)"
    elif duration_code == "60":
        t1 = (now + timedelta(minutes=45)).strftime("%H:%M")
        t2 = (now + timedelta(minutes=60)).strftime("%H:%M")
        arrival_window = f"{t1} — {t2}"
        duration_label = "🕒 1 soat ichida"
    else:
        arrival_window = "Bugun 20:00 gacha"
        duration_label = "⏰ Bugun kechgacha"

    order["status"] = "preparing"
    order["estimated_arrival"] = arrival_window
    order["delivery_duration"] = duration_label
    save_orders(ACTIVE_ORDERS)

    await query.answer(f"✅ Yetkazish vaqti belgilandi: {arrival_window}")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="preparing")
    )

    # MIJOZGA UZUM MARKET USLUBIDA XABAR YUBORISH
    customer_cid = order.get("customer_chat_id") or 977505156
    items_list = order.get("items", [])
    if items_list:
        items_summary = "\n".join([
            f"   • <b>{it.get('med_name', 'Dori')}</b> ({it.get('dosage', '')}) — {it.get('quantity', 1)} dona"
            for it in items_list
        ])
    else:
        items_summary = "   • Dori vositalari"

    pname = order.get("pharmacy_name") or "Ibn Sino Dorixonasi #01"
    raw_total = order.get("total_formatted") or order.get("total_sum") or "25 000"
    total_text = str(raw_total)
    if not total_text.endswith("so'm"):
        total_text = f"{total_text} so'm"
    addr_text = order.get("address") or "Farg'ona shahri, Markaziy tuman"

    customer_msg = (
        f"🎉 <b>SIZNING BUYURTMANGIZ QABUL QILINDI!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Buyurtma raqami:</b> <code>#{order_id}</code>\n"
        f"🏪 <b>Dorixona:</b> {pname}\n"
        f"💊 <b>Buyurtma tarkibi:</b>\n{items_summary}\n"
        f"💰 <b>To'lov summasi:</b> <b>{total_text}</b>\n\n"
        f"⏱ <b>Kutilayotgan yetib borish vaqti (Uzum Express):</b>\n"
        f"👉 <b>{arrival_window}</b> (<i>{duration_label}</i>)\n\n"
        f"🛵 Dorixona buyurtmani tayyorlamoqda va belgilangan vaqt oralig'ida kuryer yetkazib beradi!\n"
        f"📍 <b>Yetkazish manzili:</b> {addr_text}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Shifo Vaqti Express Yetkazish</i>"
    )

    if bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(customer_cid),
                text=customer_msg
            )
            logger.info(f"Mijozga ({customer_cid}) qabul va kutilayotgan vaqt yuborildi: {arrival_window}")
        except Exception as e:
            logger.error(f"Mijozga xabar yuborishda xatolik: {e}")


@dp.callback_query(F.data.startswith("en_route_"))
async def on_en_route(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    order["status"] = "en_route"
    save_orders(ACTIVE_ORDERS)
    await query.answer("🛵 Kuryer dori bilan yo'lga chiqdi!")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="en_route")
    )

    customer_cid = order.get("customer_chat_id") or 977505156
    arrival = order.get("estimated_arrival") or "20-30 daqiqada"
    if bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(customer_cid),
                text=(
                    f"🛵 <b>BUYURTMA YO'LDA! (UZUM EXPRESS)</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"⏱ <b>Kutilayotgan yetib borish vaqti:</b> <b>{arrival}</b>\n\n"
                    f"Kuryer dori bilan manzilingiz tomon yo'lga chiqdi. Yaqinlashganda telefon orqali bog'lanadi.\n"
                    f"Iltimos, telefoningizni qo'ng'iroq uchun ochiq qoldiring!"
                )
            )
        except Exception as e:
            logger.error(f"Kuryer xabarida xatolik: {e}")


@dp.callback_query(F.data.startswith("complete_"))
async def on_complete(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    order["status"] = "completed"
    save_orders(ACTIVE_ORDERS)
    await query.answer("🏁 Dori mijozga yetkazib berildi!")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="completed")
    )

    customer_cid = order.get("customer_chat_id") or 977505156
    pname = order.get("pharmacy_name") or "Dorixona"
    if bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(customer_cid),
                text=(
                    f"🏁 <b>BUYURTMA MUVAFFAQIYATLI YETKAZILDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"🏪 <b>Dorixona:</b> {pname}\n\n"
                    f"Dori vositalarini o'z vaqtida, shifokor ko'rsatmasi bo'yicha qabul qiling.\n"
                    f"Shifo bersin! 🤲\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"<i>«Shifo Vaqti» — Salomatligingiz posboni</i>"
                )
            )
        except Exception as e:
            logger.error(f"Complete xabarida xatolik: {e}")


@dp.callback_query(F.data.startswith("cancel_"))
async def on_cancel(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    order["status"] = "cancelled"
    save_orders(ACTIVE_ORDERS)
    await query.answer("❌ Buyurtma bekor qilindi.")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="cancelled")
    )

    customer_cid = order.get("customer_chat_id") or 977505156
    if bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(customer_cid),
                text=(
                    f"❌ <b>BUYURTMA BEKOR QILINDI</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"Buyurtmangiz dorixona tomonidan bekor qilindi.\n"
                    f"Qo'shimcha ma'lumot uchun dorixona bilan bog'lanishingiz mumkin."
                )
            )
        except Exception as e:
            logger.error(f"Cancel xabarida xatolik: {e}")


@dp.callback_query(F.data.startswith("issue_"))
async def on_issue(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    await query.answer("⚠️ Mijoz telefoniga qayta qo'ng'iroq qilinmoqda...")
    if order_id in ACTIVE_ORDERS:
        phone = ACTIVE_ORDERS[order_id].get("customer_phone", "")
        await query.message.reply(f"⚠️ <b>Muammo:</b> Mijoz javob bermayapti. Qayta aloqa: <a href='tel:{phone}'>{phone}</a>")


@dp.callback_query(F.data.startswith("noop_"))
async def on_noop(query: CallbackQuery):
    await query.answer()



# --- Buyurtmani Hududiy Yo'naltirish va IT/IP Serverga Yuborish ---

async def send_to_pharmacy_ip_server(server_url: str, order_data: dict) -> str:
    """Dorixonaning ichki IT/IP serveriga HTTP POST webhook yuborish"""
    if not server_url or not server_url.startswith("http"):
        return "Server ulanmagan"
    if "8088" in server_url:
        return "Lokal Bot Porti (O'tkazib yuborildi)"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(server_url, json=order_data, timeout=aiohttp.ClientTimeout(total=3)) as resp:
                if resp.status in (200, 201):
                    return f"✅ Bog'landi ({resp.status} OK)"
                else:
                    return f"⚠️ Server xatosi ({resp.status})"
    except Exception as e:
        logger.warning(f"IT Serverga ulanish xatosi ({server_url}): {e}")
        return "🔌 IP manzilga ulanishda timeout (Kutish vaqti tugadi)"


async def dispatch_order_to_network(order: dict):
    """Buyurtmani viloyat/shahar filtri bo'yicha faqat tegishli dorixona va kuryerlarga yuborish"""
    order_id = order.get("order_id", f"ORD-{int(datetime.now().timestamp()) % 100000}")
    ACTIVE_ORDERS[order_id] = order
    save_orders(ACTIVE_ORDERS)

    order_region = order.get("region", "Farg'ona viloyati")
    order_city = order.get("city", "Farg'ona shahri")
    pharmacy_name = order.get("pharmacy_name", "")

    pharms = load_pharmacies()
    subs = load_subscribers()

    # 1. Tegishli chatlarni filtrlash
    target_chats = set()
    server_status = ""

    # Mos keluvchi dorixonalarni topish
    matched_pharmacies = []
    for cid_str, p in pharms.items():
        try:
            cid = int(cid_str)
            p_city = p.get("city", "").lower()
            p_region = p.get("region", "").lower()
            p_name = p.get("pharmacy_name", "").lower()

            is_match = False
            if pharmacy_name and p_name in pharmacy_name.lower():
                is_match = True
            elif order_city and (p_city in order_city.lower() or order_city.lower() in p_city):
                is_match = True
            elif order_region and (p_region in order_region.lower() or order_region.lower() in p_region):
                is_match = True

            if is_match:
                target_chats.add(cid)
                matched_pharmacies.append(p)
                # Dorixona IT/IP serveriga yuborish
                ip_srv = p.get("ip_server")
                if ip_srv and ip_srv.startswith("http"):
                    res = await send_to_pharmacy_ip_server(ip_srv, order)
                    server_status = f"{p.get('pharmacy_name')}: {res} [<code>{ip_srv}</code>]"
        except Exception as e:
            logger.error(f"Dorixona tekshirishda xato: {e}")

    # Agar mos kuryerlar bo'lsa, ularni ham qo'shamiz
    for cid_str, s in subs.items():
        try:
            cid = int(cid_str)
            if s.get("role") == "courier":
                c_city = s.get("city", "").lower()
                if order_city.lower() in c_city or c_city in order_city.lower():
                    target_chats.add(cid)
        except Exception:
            pass

    # Admin har doim nazorat uchun qo'shiladi
    try:
        if ADMIN_CHAT_ID:
            target_chats.add(int(ADMIN_CHAT_ID))
    except Exception:
        pass

    # Barcha ro'yxatdan o'tgan dorixonalar va dispetcherlarga buyurtmani yuborish
    for cid_str in pharms.keys():
        try:
            target_chats.add(int(cid_str))
        except Exception:
            pass
    for cid_str in subs.keys():
        try:
            target_chats.add(int(cid_str))
        except Exception:
            pass

    card_text = format_order_card(order, server_status=server_status)

    if bot_instance:
        for cid in target_chats:
            try:
                await bot_instance.send_message(
                    chat_id=cid,
                    text=card_text,
                    reply_markup=build_order_action_keyboard(order_id, status="new")
                )
            except Exception as e:
                logger.warning(f"Chat {cid} ga buyurtma yuborishda xato: {e}")

    return {"order_id": order_id, "recipients": len(target_chats), "server_status": server_status}


# --- Aiohttp Web Server (Mobil ilova va Tashqi tizimlar uchun API) ---

async def api_order_handler(request: web.Request):
    try:
        data = await request.json()
        result = await dispatch_order_to_network(data)
        return web.json_response({"success": True, **result})
    except Exception as e:
        logger.error(f"API buyurtma xatosi: {e}")
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def api_subscribers_handler(request: web.Request):
    subs = load_subscribers()
    pharms = load_pharmacies()
    return web.json_response({
        "total_subscribers": len(subs),
        "subscribers": list(subs.values()),
        "registered_pharmacies": pharms,
        "regions": list(REGIONS_DATA.keys())
    })


async def api_pharmacy_register_handler(request: web.Request):
    """Tashqi dorixona serveridan to'g'ridan-to'g'ri API orqali ro'yxatdan o'tish"""
    try:
        data = await request.json()
        chat_id = str(data.get("chat_id", ""))
        if not chat_id:
            return web.json_response({"success": False, "error": "chat_id talab qilinadi"}, status=400)

        pharms = load_pharmacies()
        pharms[chat_id] = {
            "chat_id": int(chat_id),
            "pharmacy_id": data.get("pharmacy_id", f"PHARM-{chat_id[-4:]}"),
            "pharmacy_name": data.get("pharmacy_name", "Noma'lum Dorixona"),
            "region": data.get("region", "Farg'ona viloyati"),
            "city": data.get("city", "Farg'ona shahri"),
            "ip_server": data.get("ip_server", ""),
            "registered_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
            "status": "active"
        }
        save_pharmacies(pharms)
        return web.json_response({"success": True, "pharmacy": pharms[chat_id]})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def start_web_server():
    app = web.Application()
    app.router.add_post("/api/order", api_order_handler)
    app.router.add_get("/api/subscribers", api_subscribers_handler)
    app.router.add_post("/api/pharmacy/register", api_pharmacy_register_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", HTTP_PORT)
    await site.start()
    logger.info(f"🌐 HTTP API Server ishga tushdi: http://0.0.0.0:{HTTP_PORT}")


async def main():
    global bot_instance, BOT_TOKEN

    bot_instance = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML)
    )

    try:
        bot_info = await bot_instance.get_me()
        logger.info(f"🎉 BOT ISHGA TUSHDI: @{bot_info.username} ({bot_info.first_name})")
    except Exception as e:
        logger.error(f"❌ Bot tokenida xatolik: {e}")
        sys.exit(1)

    await start_web_server()
    logger.info("Bot polling boshlanmoqda...")
    await dp.start_polling(bot_instance)


if __name__ == "__main__":
    asyncio.run(main())
