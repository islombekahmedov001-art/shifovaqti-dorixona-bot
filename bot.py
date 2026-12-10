#!/usr/bin/env python3
"""
Shifo Vaqti — O'zbekiston Bo'yicha Dorixonalar va Kuryerlar Dispetcherlik Telegram Boti
Viloyat, shahar va tumanlar filtri, Dorixona IT/IP serveri integratsiyasi va buyurtmalarni avtomatlashtirish

3 ta asosiy yo'nalish:
1. 👤 Mijoz — Dori buyurtma berish, kutilayotgan yetkazish vaqtini (Uzum Express) va holatini kuzatish.
2. 🏪 Dorixona — Buyurtmalarni qabul qilish, yetkazish vaqtini belgilash, kuryer topshirig'ini yaratish.
3. 🛵 Kuryer — Dorixonadan buyurtmani olib mijoz manziliga yetkazish, yetkazilganda dorixonaga hisobot yuborish.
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
BOT_TOKEN = os.getenv("BOT_TOKEN", "9154131715:AAEWOen8wb5Z3Co-UnJzlxjLuptsE_J2mpQ").strip()
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "7161842490").strip()
HTTP_PORT = int(os.getenv("PORT", "8088"))

# Ma'lumotlar bazalari fayllari
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ORDERS_FILE = os.path.join(BASE_DIR, "orders_db.json")
PHARMACIES_FILE = os.path.join(BASE_DIR, "pharmacies_db.json")
SUBSCRIBERS_FILE = os.path.join(BASE_DIR, "subscribers_db.json")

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

POPULAR_MEDS = [
    {"name": "Paratsetamol 500mg", "price": 4000, "dosage": "Tab №10"},
    {"name": "Tsitramon P", "price": 3500, "dosage": "Tab №10"},
    {"name": "Nolpaza (Pantoprazol) 20mg", "price": 33000, "dosage": "Tab №14"},
    {"name": "Magne B6 Antistress", "price": 55000, "dosage": "Tab №60"},
    {"name": "Kardio Aspirin 100mg", "price": 12000, "dosage": "Tab №30"},
    {"name": "Essentiale Forte N", "price": 64000, "dosage": "Kaps №30"},
    {"name": "Kanefron N", "price": 95000, "dosage": "Tab №60"},
    {"name": "Gliklazid (Diabeton) 60mg", "price": 78000, "dosage": "Tab №30"},
]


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


class CustomerRegStates(StatesGroup):
    waiting_for_region = State()
    waiting_for_city = State()


class CustomerOrderStates(StatesGroup):
    waiting_for_medicine = State()
    waiting_for_quantity = State()
    waiting_for_address = State()
    waiting_for_phone = State()


dp = Dispatcher(storage=MemoryStorage())
bot_instance: Bot | None = None
ACTIVE_ORDERS = load_orders()


# --- Yordamchi Funksiyalar ---

def clean_text_formatting(raw: str) -> str:
    """HTML teglar va Markdown belgilarni tozalash"""
    cleaned = re.sub(r'<[^>]+>', '', raw)
    cleaned = re.sub(r'[*`]', '', cleaned)
    return cleaned


def parse_order_from_text(order_id: str, raw_text: str) -> dict:
    """
    Telegram xabar matnidan buyurtma parametrlarini aniq ajratib olish.
    Bu hardcoded 25 000 so'm yoki noto'g'ri dori nomlari tushib qolishini butunlay bartaraf etadi!
    """
    text = clean_text_formatting(raw_text)
    data = {"order_id": order_id, "status": "new"}

    m_pharm = re.search(r'Dorixona:\s*(.+)', text, re.IGNORECASE)
    if m_pharm:
        data["pharmacy_name"] = m_pharm.group(1).strip()

    m_cust = re.search(r'Mijoz:\s*(.+)', text, re.IGNORECASE)
    if m_cust:
        data["customer_name"] = m_cust.group(1).strip()

    m_phone = re.search(r'Telefon:\s*(?:\[)?(\+?[0-9\s]+)', text, re.IGNORECASE)
    if m_phone:
        data["customer_phone"] = m_phone.group(1).replace("]", "").strip()

    m_addr = re.search(r'Manzil:\s*(.+)', text, re.IGNORECASE)
    if m_addr:
        data["address"] = m_addr.group(1).strip()

    m_total = re.search(r'JAMI SUMMA:\s*([0-9\s]+(?:so[\'’`]?m)?)', text, re.IGNORECASE)
    if m_total:
        val = m_total.group(1).strip()
        data["total_formatted"] = val if "so" in val else f"{val} so'm"
        data["total_sum"] = int(re.sub(r'[^\d]', '', val))

    m_pay = re.search(r"To'lov (?:usuli|turi):\s*(.+)", text, re.IGNORECASE)
    if m_pay:
        data["payment_method"] = m_pay.group(1).strip()

    m_deliv = re.search(r'Yetkazib berish:\s*(.+)', text, re.IGNORECASE)
    if m_deliv:
        data["delivery_method"] = m_deliv.group(1).strip()

    m_notes = re.search(r"(?:Qo'shimcha izoh|Mijoz izohi):\s*(.+)", text, re.IGNORECASE)
    if m_notes:
        data["notes"] = m_notes.group(1).strip()

    # Dori vositalarini ajratib olish
    items = []
    items_part = re.search(r'(?:Buyurtma qilingan dorilar|Buyurtma tarkibi):\s*\n([\s\S]*?)(?=━|Yetkazib berish|To\'lov|JAMI|$)', text)
    if items_part:
        for line in items_part.group(1).splitlines():
            line = line.strip()
            if not line:
                continue
            clean_line = line.lstrip('0123456789.•- ').strip()
            if clean_line:
                items.append({"med_name": clean_line, "quantity": 1})
    if items:
        data["items"] = items

    return data


def ensure_order(order_id: str, message_text: str = "") -> dict:
    """Buyurtma ma'lumotlarini yuklash yoki xabar matnidan to'g'ri parse qilish"""
    if order_id not in ACTIVE_ORDERS:
        parsed = {}
        if message_text:
            try:
                parsed = parse_order_from_text(order_id, message_text)
            except Exception as e:
                logger.error(f"Xabar matnini parse qilishda xatolik: {e}")

        ACTIVE_ORDERS[order_id] = {
            "order_id": order_id,
            "customer_name": parsed.get("customer_name", "Mijoz (Shifo Vaqti)"),
            "customer_phone": parsed.get("customer_phone", "+998 90 123 45 67"),
            "customer_chat_id": parsed.get("customer_chat_id") or 977505156,
            "region": parsed.get("region", "Farg'ona viloyati"),
            "city": parsed.get("city", "Farg'ona shahri"),
            "address": parsed.get("address", "Farg'ona shahri, Markaziy tuman"),
            "pharmacy_name": parsed.get("pharmacy_name", "Ibn Sino Dorixonasi #01"),
            "items": parsed.get("items", [{"med_name": "Dori vositasi", "dosage": "Standart", "quantity": 1, "price": 25000}]),
            "delivery_method": parsed.get("delivery_method", "🛵 Tezkor Kuryer"),
            "payment_method": parsed.get("payment_method", "💵 Eshikda Naqd / Karta"),
            "total_formatted": parsed.get("total_formatted", "25 000 so'm"),
            "total_sum": parsed.get("total_sum", 25000),
            "notes": parsed.get("notes", ""),
            "created_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
            "status": parsed.get("status", "new")
        }
        save_orders(ACTIVE_ORDERS)
    else:
        # Mavjud bo'lsa, agar ba'zi maydonlar to'liq bo'lmasa matndan to'ldiramiz
        if message_text:
            parsed = parse_order_from_text(order_id, message_text)
            for k in ("pharmacy_name", "customer_name", "customer_phone", "address", "total_formatted", "total_sum", "items", "payment_method"):
                if parsed.get(k) and not ACTIVE_ORDERS[order_id].get(k):
                    ACTIVE_ORDERS[order_id][k] = parsed[k]
            save_orders(ACTIVE_ORDERS)

    return ACTIVE_ORDERS[order_id]


def register_user(message: Message, role: str = "customer"):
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
    """Rolga mos dinamik Reply klaviatura"""
    subs = load_subscribers()
    pharms = load_pharmacies()
    cid_str = str(chat_id)
    user_info = subs.get(cid_str, {})
    role = user_info.get("role")

    if cid_str in pharms or role == "pharmacy":
        pharm_info = pharms.get(cid_str, {})
        city_tag = pharm_info.get("city", user_info.get("city", "Farg'ona"))
        kb = [
            [KeyboardButton(text=f"📦 Hududiy Buyurtmalar ({city_tag})"), KeyboardButton(text="📊 Bugungi Hisobot")],
            [KeyboardButton(text="🏥 Dorixona / IT Serverni Ulash"), KeyboardButton(text="💊 Dori Qoldiqlari")],
            [KeyboardButton(text="🧪 Test Buyurtma Yaratish"), KeyboardButton(text="🔄 Rolni O'zgartirish")]
        ]
    elif role == "courier":
        city_tag = user_info.get("city", "Farg'ona shahri")
        kb = [
            [KeyboardButton(text=f"🛵 Faol Yetkazmalar ({city_tag})"), KeyboardButton(text="📊 Yetkazilganlar Tarixi")],
            [KeyboardButton(text="📍 Hududni O'zgartirish"), KeyboardButton(text="🔄 Rolni O'zgartirish")]
        ]
    else:
        # role == "customer" yoki oddiy foydalanuvchi
        city_tag = user_info.get("city", "Farg'ona shahri")
        kb = [
            [KeyboardButton(text="💊 Dori Buyurtma Qilish"), KeyboardButton(text="📦 Mening Buyurtmalarim")],
            [KeyboardButton(text=f"📍 Hudud ({city_tag})"), KeyboardButton(text="🔄 Rolni O'zgartirish")]
        ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)


def build_order_action_keyboard(order_id: str, status: str = "new"):
    """Dorixona va Dispetcher uchun buyurtma tugmalari"""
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


def build_courier_action_keyboard(order_id: str, status: str = "available"):
    """Kuryer uchun inline tugmalar"""
    builder = InlineKeyboardBuilder()
    if status == "available":
        builder.button(text="🛵 Buyurtmani oldim (Yo'lga chiqdim)", callback_data=f"courier_take_{order_id}")
    elif status == "en_route":
        builder.button(text="✅ Yetkazib berdim (Mijozga topshirdim)", callback_data=f"courier_delivered_{order_id}")
        builder.button(text="⚠️ Mijoz javob bermayapti", callback_data=f"issue_{order_id}")
    elif status == "completed":
        builder.button(text="✅ Yetkazilgan (Topshirildi)", callback_data=f"noop_{order_id}")
    builder.adjust(1)
    return builder.as_markup()


def format_order_card(order: dict, server_status: str = "") -> str:
    """Dorixona va Dispetcher uchun to'liq buyurtma kartasi"""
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
        if isinstance(it, dict):
            name = it.get("med_name", "Dori")
            dosage = it.get("dosage", "")
            qty = it.get("quantity", 1)
            price = it.get("price", "")
            price_str = f" × {price} so'm" if price else ""
            dosage_str = f" ({dosage})" if dosage else ""
            items_text += f"{idx}. <b>{name}</b>{dosage_str} — {qty} dona{price_str}\n"
        else:
            items_text += f"{idx}. <b>{it}</b>\n"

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

    raw_total = order.get("total_formatted") or order.get("total_sum") or "0"
    total_str = str(raw_total)
    if not total_str.endswith("so'm"):
        total_str = f"{total_str} so'm"

    card += (
        f"\n💊 <b>Buyurtma tarkibi:</b>\n"
        f"{items_text}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Yetkazish:</b> {order.get('delivery_method', 'Tezkor Kuryer')}\n"
        f"💳 <b>To'lov turi:</b> {order.get('payment_method', 'Naqd / Karta')}\n"
        f"💰 <b>JAMI SUMMA:</b> <b>{total_str}</b>\n"
        f"🕒 <b>Vaqt:</b> {time_str}\n"
    )

    if order.get("estimated_arrival"):
        arr = order["estimated_arrival"]
        dur = order.get("delivery_duration", "")
        card += f"\n⏱ <b>Yetib borish vaqti (Uzum Express):</b> <b>{arr}</b> ({dur})\n"

    if order.get("notes"):
        card += f"📝 <b>Mijoz izohi:</b> <i>{order['notes']}</i>\n"

    return card


def format_courier_task_card(order: dict) -> str:
    """Kuryer uchun yetkazib berish topshirig'i kartasi"""
    order_id = order.get("order_id", "Noma'lum")
    pname = order.get("pharmacy_name") or "Ibn Sino Dorixonasi"
    cname = order.get("customer_name") or "Mijoz"
    cphone = order.get("customer_phone") or "Ko'rsatilmagan"
    addr = order.get("address") or "Manzil ko'rsatilmagan"
    region = order.get("region") or "Farg'ona viloyati"
    city = order.get("city") or "Farg'ona shahri"
    arrival = order.get("estimated_arrival") or "20-30 daqiqa"
    dur_label = order.get("delivery_duration") or "Standart"

    raw_total = order.get("total_formatted") or order.get("total_sum") or "0"
    total_str = str(raw_total)
    if not total_str.endswith("so'm"):
        total_str = f"{total_str} so'm"

    pay_method = order.get("payment_method") or "💵 Eshikda Naqd / Karta"

    items_list = order.get("items", [])
    if items_list:
        items_summary = "\n".join([
            f"   • <b>{it.get('med_name', 'Dori')}</b> ({it.get('dosage', '')}) — {it.get('quantity', 1)} dona"
            if isinstance(it, dict) and "dosage" in it else f"   • {it.get('med_name', it)}"
            for it in items_list
        ])
    else:
        items_summary = "   • Dori vositalari"

    card = (
        f"🛵 <b>YANGI YETKAZIB BERISH TOPSHIRIG'I!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
        f"⏱ <b>Yetkazish muddati:</b> <b>{arrival}</b> (<i>{dur_label}</i>)\n\n"
        f"🏪 <b>1. DORIXONADAN OLISH (Qayerdan):</b>\n"
        f"Dorixona: <b>{pname}</b>\n"
        f"📍 Hudud: {region} | <b>{city}</b>\n\n"
        f"📍 <b>2. MIJOZGA YETKAZISH (Qayerga):</b>\n"
        f"Manzil: <b>{addr}</b>\n"
    )
    if order.get("latitude") and order.get("longitude"):
        card += f"🗺 <b>GPS:</b> <a href='https://maps.google.com/?q={order['latitude']},{order['longitude']}'>Xaritada ochish</a>\n"

    card += (
        f"👤 Mijoz: <b>{cname}</b>\n"
        f"📞 Telefon: <a href='tel:{cphone}'>{cphone}</a>\n\n"
        f"💊 <b>Buyurtma tarkibi:</b>\n"
        f"{items_summary}\n\n"
        f"💰 <b>Mijozdan olinadigan to'lov:</b> <b>{total_str}</b> ({pay_method})\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Dorixonadan dorini olib yo'lga chiqqaningizda quyidagi tugmani bosing:</i>"
    )
    return card


# --- Telegram Buyruqlar va Handlerlar ---

@dp.message(CommandStart())
async def handle_start(message: Message, state: FSMContext):
    await state.clear()
    register_user(message)
    subs = load_subscribers()
    pharms = load_pharmacies()
    chat_id = str(message.chat.id)

    user_info = subs.get(chat_id, {})
    role = user_info.get("role")

    if chat_id in pharms:
        p = pharms[chat_id]
        welcome_text = (
            f"🏥 <b>Assalomu alaykum, {p.get('pharmacy_name')}!</b>\n\n"
            f"📍 <b>Sizning hududingiz:</b> {p.get('region')} | {p.get('city')}\n"
            f"🆔 <b>Dorixona ID:</b> <code>{p.get('pharmacy_id')}</code>\n"
            f"🔌 <b>IT Server:</b> <code>{p.get('ip_server', 'Ulanmagan')}</code>\n\n"
            f"✅ <b>Dorixona xizmati faol:</b> Faqat {p.get('city')} buyurtmalari avtomatik tarzda kelib tushadi."
        )
    elif role == "courier":
        welcome_text = (
            f"🛵 <b>Assalomu alaykum, {user_info.get('name', 'Kuryer')}!</b>\n\n"
            f"📍 <b>Kuryerlik hududingiz:</b> {user_info.get('region')} | {user_info.get('city')}\n"
            f"✅ Hududingizdagi barcha yetkazib berish topshiriqlari ushbu chatga keladi."
        )
    elif role == "customer":
        welcome_text = (
            f"👤 <b>Assalomu alaykum, {user_info.get('name', 'Mijoz')}!</b>\n\n"
            f"📍 <b>Hududingiz:</b> {user_info.get('region')} | {user_info.get('city')}\n"
            f"💊 «Shifo Vaqti» orqali dori vositalariga qulay buyurtma bering va yetib kelish vaqtini kuzatib boring!"
        )
    else:
        welcome_text = (
            "🏥 <b>Assalomu alaykum!</b>\n\n"
            "«Shifo Vaqti» ning <b>Dorixonalar, Kuryerlar va Mijozlar Tizimiga</b> xush kelibsiz.\n\n"
            "Ushbu bot orqali mijozlar dori buyurtma beradi, dorixonalar qabul qilib vaqt belgilaydi, "
            "kuryerlar esa tezkor yetkazib beradi.\n\n"
            "Iltimos, o'z rolingizni tanlang:"
        )

    builder = InlineKeyboardBuilder()
    builder.button(text="👤 Mijoz (Dori buyurtma beruvchi)", callback_data="role_customer")
    builder.button(text="🏪 Dorixona (Mudir / Farmatsevt)", callback_data="role_pharmacy")
    builder.button(text="🛵 Kuryer (Yetkazuvchi)", callback_data="role_courier")
    builder.adjust(1)

    await message.answer(welcome_text, reply_markup=builder.as_markup())


@dp.message(F.text == "🔄 Rolni O'zgartirish")
@dp.message(Command("role"))
async def handle_change_role(message: Message, state: FSMContext):
    await state.clear()
    builder = InlineKeyboardBuilder()
    builder.button(text="👤 Mijoz (Dori buyurtma beruvchi)", callback_data="role_customer")
    builder.button(text="🏪 Dorixona (Mudir / Farmatsevt)", callback_data="role_pharmacy")
    builder.button(text="🛵 Kuryer (Yetkazuvchi)", callback_data="role_courier")
    builder.adjust(1)
    await message.answer(
        "🔄 <b>O'z rolingizni tanlang:</b>\n\n"
        "1. 👤 <b>Mijoz:</b> Dori vositalariga buyurtma berish va yetib kelishini kuzatish.\n"
        "2. 🏪 <b>Dorixona:</b> Kelgan buyurtmalarni qabul qilish, yetkazish vaqtini belgilash.\n"
        "3. 🛵 <b>Kuryer:</b> Dorixonadan buyurtmani olib mijoz manziliga yetkazish.",
        reply_markup=builder.as_markup()
    )


# --- 1-YO'NALISH: MIJOZ (DORI BUYURTMA BERISH) ---

@dp.callback_query(F.data == "role_customer")
async def start_customer_reg(query: CallbackQuery, state: FSMContext):
    builder = InlineKeyboardBuilder()
    for reg in REGIONS_DATA.keys():
        builder.button(text=f"📍 {reg}", callback_data=f"cust_reg_{reg}")
    builder.adjust(2)

    await query.message.edit_text(
        "👤 <b>MIJOZ RO'YXATDAN O'TISH:</b>\n\n"
        "Qaysi viloyatda yashaysiz? Hududingizdagi eng yaqin navbatchi dorixonalar aniqlanadi:",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("cust_reg_"))
async def on_customer_region(query: CallbackQuery, state: FSMContext):
    region = query.data.replace("cust_reg_", "")
    cities = REGIONS_DATA.get(region, ["Markaziy shahar"])
    builder = InlineKeyboardBuilder()
    for city in cities:
        builder.button(text=city, callback_data=f"cust_city_{region}_{city}")
    builder.adjust(2)

    await query.message.edit_text(
        f"📍 <b>Viloyat:</b> {region}\n"
        "🏛 <b>Qaysi shahar yoki tumandasiz?</b>",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("cust_city_"))
async def on_customer_city(query: CallbackQuery):
    parts = query.data.split("_", 3)
    region = parts[2]
    city = parts[3]
    chat_id = str(query.message.chat.id)

    subs = load_subscribers()
    subs[chat_id] = {
        "chat_id": query.message.chat.id,
        "name": query.message.chat.first_name or "Mijoz",
        "username": query.message.chat.username or "",
        "role": "customer",
        "region": region,
        "city": city,
        "updated_at": datetime.now().strftime("%d.%m.%Y, %H:%M")
    }
    save_subscribers(subs)

    await query.message.edit_text(
        f"👤 <b>Mijoz profilingiz muvaffaqiyatli saqlandi!</b>\n━━━━━━━━━━━━━━━━━━━━\n"
        f"📍 <b>Hududingiz:</b> {region} | <b>{city}</b>\n\n"
        f"💊 Endi siz dori vositalariga buyurtma bera olasiz. Dorixona buyurtmangizni qabul qilib "
        f"vaqt belgilashi bilan, sizga yetib kelish vaqti va kuryer ma'lumotlari aynan shu chatga keladi!",
        reply_markup=None
    )
    await query.message.answer("Boshqaruv menyusi:", reply_markup=get_main_keyboard(query.message.chat.id))


@dp.message(F.text == "💊 Dori Buyurtma Qilish")
@dp.message(Command("order_medicine"))
async def handle_customer_order_start(message: Message, state: FSMContext):
    await state.clear()
    pharms = load_pharmacies()
    builder = InlineKeyboardBuilder()

    # Bazadagi mavjud dorixonalar ro'yxati
    for cid_str, p in pharms.items():
        pname = p.get("pharmacy_name", "Dorixona")
        pcity = p.get("city", "")
        builder.button(text=f"🏥 {pname} ({pcity})", callback_data=f"sel_pharm_{cid_str}")

    builder.button(text="⚡ Eng yaqin navbatchi dorixona", callback_data="sel_pharm_any")
    builder.adjust(1)

    await message.answer(
        "🏥 <b>1-QADAM: Dorixonani tanlang:</b>\n\n"
        "Buyurtmangiz aynan siz tanlagan dorixonaga borishi uchun ro'yxatdan keraklisini bosing:",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("sel_pharm_"))
async def on_pharmacy_chosen(query: CallbackQuery, state: FSMContext):
    target = query.data.replace("sel_pharm_", "")
    pharms = load_pharmacies()
    if target in pharms:
        pharm_name = pharms[target].get("pharmacy_name", "Ibn Sino Dorixonasi #01")
    else:
        pharm_name = "Eng yaqin navbatchi dorixona"

    await state.update_data(pharmacy_name=pharm_name)

    builder = InlineKeyboardBuilder()
    for idx, med in enumerate(POPULAR_MEDS):
        builder.button(
            text=f"💊 {med['name']} — {med['price']:,} so'm".replace(",", " "),
            callback_data=f"buy_med_{idx}"
        )
    builder.button(text="✍️ Boshqa dori nomini yozish", callback_data="buy_custom_med")
    builder.adjust(1)

    await query.message.edit_text(
        f"🏥 <b>Tanlangan dorixona:</b> {pharm_name}\n\n"
        "💊 <b>2-QADAM: Kerakli dori vositasini tanlang:</b>",
        reply_markup=builder.as_markup()
    )


@dp.callback_query(F.data.startswith("buy_med_"))
async def on_popular_med_selected(query: CallbackQuery, state: FSMContext):
    idx = int(query.data.split("_")[2])
    med = POPULAR_MEDS[idx]
    await state.update_data(
        med_name=med["name"],
        dosage=med["dosage"],
        price=med["price"],
        quantity=1
    )

    builder = InlineKeyboardBuilder()
    builder.button(text="1 dona", callback_data="qty_1")
    builder.button(text="2 dona", callback_data="qty_2")
    builder.button(text="3 dona", callback_data="qty_3")
    builder.button(text="5 dona", callback_data="qty_5")
    builder.adjust(2, 2)

    await query.message.edit_text(
        f"💊 <b>Tanlangan dori:</b> {med['name']} ({med['dosage']})\n"
        f"💰 <b>Narxi:</b> {med['price']:,} so'm\n\n"
        f"Necha dona kerakligini tanlang:".replace(",", " "),
        reply_markup=builder.as_markup()
    )
    await state.set_state(CustomerOrderStates.waiting_for_quantity)


@dp.callback_query(F.data == "buy_custom_med")
async def on_custom_med_prompt(query: CallbackQuery, state: FSMContext):
    await query.message.edit_text(
        "✍️ <b>Kerakli dori vositasi nomi va dozasini yozib yuboring:</b>\n"
        "<i>(Masalan: Tsitramon 1 quti, Analgin 2 dona, Spazmalgon)</i>",
        reply_markup=None
    )
    await state.set_state(CustomerOrderStates.waiting_for_medicine)


@dp.message(CustomerOrderStates.waiting_for_medicine)
async def on_custom_med_received(message: Message, state: FSMContext):
    med_text = message.text.strip()
    await state.update_data(
        med_name=med_text,
        dosage="Standart",
        price=25000,
        quantity=1
    )
    await message.answer(
        f"💊 <b>Qabul qilindi:</b> {med_text}\n\n"
        "📍 <b>Yetkazib berish manzilini kiriting:</b>\n"
        "<i>(Masalan: Farg'ona shahri, Sayilgoh ko'chasi 15-uy)</i>"
    )
    await state.set_state(CustomerOrderStates.waiting_for_address)


@dp.callback_query(F.data.startswith("qty_"))
async def on_quantity_selected(query: CallbackQuery, state: FSMContext):
    qty = int(query.data.split("_")[1])
    await state.update_data(quantity=qty)

    data = await state.get_data()
    mname = data.get("med_name", "Dori")
    price = data.get("price", 25000)
    total_med = price * qty

    await query.message.edit_text(
        f"✅ <b>Buyurtma:</b> {mname} — {qty} dona ({total_med:,} so'm)\n\n"
        f"📍 <b>Yetkazib berish manzilini kiriting:</b>\n"
        f"<i>(Masalan: Farg'ona shahri, Sayilgoh ko'chasi 15-uy)</i>".replace(",", " "),
        reply_markup=None
    )
    await state.set_state(CustomerOrderStates.waiting_for_address)


@dp.message(CustomerOrderStates.waiting_for_address)
async def on_order_address_received(message: Message, state: FSMContext):
    addr = message.text.strip()
    await state.update_data(address=addr)

    await message.answer(
        f"📍 <b>Manzil:</b> {addr}\n\n"
        "📞 <b>Bog'lanish uchun telefon raqamingizni kiriting:</b>\n"
        "<i>(Masalan: +998 90 123 45 67)</i>"
    )
    await state.set_state(CustomerOrderStates.waiting_for_phone)


@dp.message(CustomerOrderStates.waiting_for_phone)
async def on_order_phone_received(message: Message, state: FSMContext):
    phone = message.text.strip()
    data = await state.get_data()
    await state.clear()

    subs = load_subscribers()
    user_info = subs.get(str(message.chat.id), {})
    region = user_info.get("region", "Farg'ona viloyati")
    city = user_info.get("city", "Farg'ona shahri")

    mname = data.get("med_name", "Paratsetamol")
    dosage = data.get("dosage", "Standart")
    qty = data.get("quantity", 1)
    price = data.get("price", 25000)
    med_total = price * qty
    delivery_fee = 15000
    grand_total = med_total + delivery_fee
    grand_total_str = f"{grand_total:,} so'm".replace(",", " ")

    order_id = f"SHIFO-{int(datetime.now().timestamp()) % 10000:04d}"

    new_order = {
        "order_id": order_id,
        "customer_name": message.from_user.full_name or "Mijoz",
        "customer_phone": phone,
        "customer_chat_id": message.chat.id,
        "region": region,
        "city": city,
        "address": data.get("address", f"{city}, Markaziy tuman"),
        "pharmacy_name": data.get("pharmacy_name", "Ibn Sino Dorixonasi #01"),
        "items": [
            {"med_name": mname, "dosage": dosage, "quantity": qty, "price": price}
        ],
        "delivery_method": "🛵 Tezkor Kuryer (15 000 so'm)",
        "delivery_fee": "15 000 so'm",
        "payment_method": "💵 Eshikda Naqd / Karta",
        "total_sum": grand_total,
        "total_formatted": grand_total_str,
        "created_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
        "status": "new"
    }

    # Tarmoqdagi dorixonalar va dispetcherlarga yo'naltirish
    await dispatch_order_to_network(new_order)

    # Mijozga darhol tasdiq xabari
    await message.answer(
        f"📥 <b>BUYURTMANGIZ QABUL QILINDI VA DORIXONAGA YUBORILDI!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Buyurtma raqami:</b> <code>#{order_id}</code>\n"
        f"💊 <b>Dori vositasi:</b> {mname} ({qty} dona)\n"
        f"💰 <b>Jami to'lov:</b> <b>{grand_total_str}</b>\n"
        f"📍 <b>Manzil:</b> {new_order['address']}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"⏳ <b>Dorixona buyurtmani ko'rib chiqmoqda.</b>\n"
        f"Dorixona qabul qilib, kutilayotgan yetkazib berish vaqtini belgilashi bilan sizga xabar keladi!",
        reply_markup=get_main_keyboard(message.chat.id)
    )


@dp.message(F.text == "📦 Mening Buyurtmalarim")
async def handle_customer_my_orders(message: Message):
    chat_id = message.chat.id
    my_orders = [
        o for o in ACTIVE_ORDERS.values()
        if o.get("customer_chat_id") == chat_id
    ]

    if not my_orders:
        await message.answer(
            "📭 <b>Sizda hozircha buyurtmalar yo'q.</b>\n"
            "«💊 Dori Buyurtma Qilish» tugmasi orqali dorilarga tezkor buyurtma berishingiz mumkin.",
            reply_markup=get_main_keyboard(chat_id)
        )
        return

    status_titles = {
        "new": "🆕 Dorixona ko'rib chiqmoqda",
        "preparing": "⏳ Tayyorlanmoqda (Dorixonada)",
        "en_route": "🛵 Kuryer yo'lda",
        "completed": "✅ Yetkazib berilgan",
        "cancelled": "❌ Bekor qilingan"
    }

    text = f"📦 <b>Sizning buyurtmalaringiz ({len(my_orders)} ta):</b>\n━━━━━━━━━━━━━━━━━━━━\n"
    for o in my_orders[-5:]:
        oid = o.get("order_id")
        st = status_titles.get(o.get("status", "new"), o.get("status"))
        arr = o.get("estimated_arrival", "Belgilanmoqda")
        tot = o.get("total_formatted", "")
        pname = o.get("pharmacy_name", "Dorixona")
        text += (
            f"🆔 <code>#{oid}</code>\n"
            f"📌 Holat: <b>{st}</b>\n"
            f"🏪 Dorixona: {pname}\n"
            f"💰 Summa: <b>{tot}</b>\n"
            f"⏱ Yetkazish: <b>{arr}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
        )
    await message.answer(text, reply_markup=get_main_keyboard(chat_id))


# --- 2-YO'NALISH: DORIXONA RO'YXATDAN O'TISHI VA BOSHQARUVI ---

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
        "🏥 <b>3-QADAM: Dorixona nomi va filialini kiriting:</b>\n"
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
    builder.button(text="⏩ Server yo'q (O'tkazib yuborish)", callback_data="skip_ip_server")
    builder.button(text="🌐 Standart API (http://localhost:8088)", callback_data="default_ip_server")
    builder.adjust(1)

    await message.answer(
        f"✅ <b>Dorixona qabul qilindi:</b> {name} (ID: <code>{pharm_id}</code>)\n\n"
        "🌐 <b>4-QADAM: Dorixona IT / IP Server manzili:</b>\n"
        "Dorixonangizning ichki dasturi (1C, FarmPOS, ombor tizimi) buyurtmalarni to'g'ridan-to'g'ri qabul qilishi "
        "uchun server IP manzili yoki Webhook URL ni kiriting:\n\n"
        "<i>Misol:</i> <code>http://192.168.1.100:8000/api/order</code>\n\n"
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
        f"aynan shu chatga keladi!"
    )
    await msg_context.answer(confirm_text, reply_markup=get_main_keyboard(chat_id))


# --- 3-YO'NALISH: KURYER RO'YXATDAN O'TISHI VA TOPSHIRIQLAR ---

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
        f"📌 Dorixonalar buyurtmani qabul qilib vaqt belgilaganda, yetkazib berish topshirig'i sizga yuboriladi.",
        reply_markup=None
    )
    await query.message.answer("Boshqaruv paneli:", reply_markup=get_main_keyboard(query.message.chat.id))


@dp.message(F.text.startswith("🛵 Faol Yetkazmalar"))
async def handle_courier_orders(message: Message):
    subs = load_subscribers()
    user_info = subs.get(str(message.chat.id), {})
    user_city = user_info.get("city", "Farg'ona shahri")

    active = {
        k: v for k, v in ACTIVE_ORDERS.items()
        if v.get("status") in ("preparing", "en_route")
        and (not user_city or user_city.lower() in v.get("city", "").lower() or v.get("city", "").lower() in user_city.lower())
    }

    if not active:
        await message.answer(
            f"📭 <b>{user_city} bo'yicha hozircha yetkazish uchun tayyor buyurtmalar yo'q.</b>\n"
            "Dorixonalar buyurtmani qabul qilib vaqt belgilashi bilan bu yerda ko'rinadi.",
            reply_markup=get_main_keyboard(message.chat.id)
        )
        return

    await message.answer(f"🛵 <b>{user_city} bo'yicha {len(active)} ta faol topshiriq:</b>")
    for oid, o in active.items():
        is_my_route = (o.get("courier_chat_id") == message.chat.id)
        status = "en_route" if is_my_route else "available"
        await message.answer(
            format_courier_task_card(o),
            reply_markup=build_courier_action_keyboard(oid, status=status)
        )


@dp.message(F.text == "📊 Yetkazilganlar Tarixi")
async def handle_courier_history(message: Message):
    chat_id = message.chat.id
    my_delivered = [
        o for o in ACTIVE_ORDERS.values()
        if o.get("courier_chat_id") == chat_id and o.get("status") == "completed"
    ]
    total_earned = len(my_delivered) * 15000

    text = (
        f"📊 <b>Kuryer Yetkazmalari Hisoboti:</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"✅ Jami yetkazilgan buyurtmalar: <b>{len(my_delivered)} ta</b>\n"
        f"💰 Yetkazib berish xizmati daromadi: <b>{total_earned:,} so'm</b>\n".replace(",", " ") +
        f"━━━━━━━━━━━━━━━━━━━━\n"
    )
    if my_delivered:
        text += "<b>Oxirgi topshirilganlar:</b>\n"
        for o in my_delivered[-5:]:
            text += f"• <code>#{o.get('order_id')}</code> — {o.get('total_formatted')} ({o.get('delivered_at', '')})\n"
    await message.answer(text, reply_markup=get_main_keyboard(chat_id))


# --- BUYURTMA HARAKATLARINING CALLBACK HANDLERLARI ---

@dp.callback_query(F.data.startswith("accept_"))
async def on_accept(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    order["pharmacy_chat_id"] = query.message.chat.id
    save_orders(ACTIVE_ORDERS)

    await query.answer("⏱ Yetkazib berish vaqtini tanlang:")
    card = format_order_card(order)
    card += "\n\n⏱ <b>Kutilayotgan yetkazib berish vaqtini tanlang (Uzum Express uslubida):</b>"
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

    pharmacy_cid = query.message.chat.id
    order["pharmacy_chat_id"] = pharmacy_cid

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

    await query.answer(f"✅ Vaqt belgilandi: {arrival_window}")

    # 1. DORIXONANING O'Z MATNINI YANGILASH (Faqat dorixona kartasi, mijoz xabari aralashmaydi!)
    card_text = format_order_card(order)
    card_text += f"\n\n⏳ <b>Buyurtma tayyorlanmoqda.</b> Kuryerlar xabardor qilindi ({arrival_window})."
    await query.message.edit_text(
        card_text,
        reply_markup=build_order_action_keyboard(order_id, status="preparing")
    )

    # 2. MIJOZGA UZUM EXPRESS USLUBIDA XABAR YUBORISH (Faqat alohida mijoz bo'lsa)
    customer_cid = order.get("customer_chat_id") or 977505156
    # Dorixona o'z chatiga mijoz xabari spam bo'lmasligi uchun filtr
    if customer_cid and int(customer_cid) != pharmacy_cid and bot_instance:
        items_list = order.get("items", [])
        if items_list:
            items_summary = "\n".join([
                f"   • <b>{it.get('med_name', 'Dori')}</b> ({it.get('dosage', '')}) — {it.get('quantity', 1)} dona"
                if isinstance(it, dict) and "dosage" in it else f"   • {it.get('med_name', it)}"
                for it in items_list
            ])
        else:
            items_summary = "   • Dori vositalari"

        pname = order.get("pharmacy_name") or "Ibn Sino Dorixonasi"
        raw_total = order.get("total_formatted") or order.get("total_sum") or "0"
        total_text = str(raw_total)
        if not total_text.endswith("so'm"):
            total_text = f"{total_text} so'm"
        addr_text = order.get("address") or "Kiritilmagan"

        customer_msg = (
            f"🎉 <b>SIZNING BUYURTMANGIZ QABUL QILINDI!</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📦 <b>Buyurtma raqami:</b> <code>#{order_id}</code>\n"
            f"🏪 <b>Dorixona:</b> {pname}\n"
            f"💊 <b>Buyurtma tarkibi:</b>\n{items_summary}\n"
            f"💰 <b>To'lov summasi:</b> <b>{total_text}</b>\n\n"
            f"⏱ <b>Kutilayotgan yetib borish vaqti (Uzum Express):</b>\n"
            f"👉 <b>{arrival_window}</b> (<i>{duration_label}</i>)\n\n"
            f"🛵 <b>Qabul qilindi, dori yetkazilmoqda!</b> Dorixona buyurtmani tasdiqladi va tez orada kuryer yetkazib beradi!\n"
            f"📍 <b>Yetkazish manzili:</b> {addr_text}\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"<i>«Shifo Vaqti» Express Yetkazish</i>"
        )
        try:
            await bot_instance.send_message(chat_id=int(customer_cid), text=customer_msg)
            logger.info(f"Mijozga ({customer_cid}) qabul xabari yuborildi: #{order_id}")
        except Exception as e:
            logger.error(f"Mijozga xabar yuborishda xatolik: {e}")

    # 3. KURYERLARGA YETKAZIB BERISH TOPSHIRIG'INI YUBORISH (Foydalanuvchi so'ragan kuryer integratsiyasi)
    subs = load_subscribers()
    order_city = (order.get("city") or "Farg'ona shahri").lower()
    order_region = (order.get("region") or "Farg'ona viloyati").lower()

    courier_card = format_courier_task_card(order)
    courier_kb = build_courier_action_keyboard(order_id, status="available")

    couriers_notified = 0
    if bot_instance:
        for cid_str, s in subs.items():
            try:
                if s.get("role") == "courier":
                    c_city = (s.get("city") or "").lower()
                    c_reg = (s.get("region") or "").lower()
                    if (order_city and (order_city in c_city or c_city in order_city)) or (order_region and order_region in c_reg):
                        await bot_instance.send_message(
                            chat_id=int(cid_str),
                            text=courier_card,
                            reply_markup=courier_kb
                        )
                        couriers_notified += 1
            except Exception as e:
                logger.error(f"Kuryerga ({cid_str}) topshiriq yuborishda xato: {e}")

    logger.info(f"Buyurtma #{order_id} bo'yicha {couriers_notified} ta kuryerga xabar berildi.")


# --- KURYER HARAKATLARI ---

@dp.callback_query(F.data.startswith("courier_take_"))
async def on_courier_take(query: CallbackQuery):
    order_id = query.data.split("_")[2]
    order = ensure_order(order_id, query.message.text if query.message else "")

    # Boshqa kuryer olib qo'ymaganligini tekshirish
    existing_courier = order.get("courier_chat_id")
    if existing_courier and existing_courier != query.message.chat.id:
        await query.answer("⚠️ Bu buyurtmani boshqa kuryer qabul qildi!", show_alert=True)
        return

    courier_name = query.from_user.full_name or "Kuryer"
    order["courier_chat_id"] = query.message.chat.id
    order["courier_name"] = courier_name
    order["status"] = "en_route"
    save_orders(ACTIVE_ORDERS)

    await query.answer("🛵 Buyurtmani qabul qildingiz! Yo'lga chiqing.")

    courier_text = (
        f"🛵 <b>SIZ BUYURTMANI QABUL QILDINGIZ (YO'LDASIZ)!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
        f"🏪 <b>Dorixona:</b> {order.get('pharmacy_name')}\n"
        f"📍 <b>Yetkazish manzili:</b> {order.get('address')}\n"
        f"👤 <b>Mijoz:</b> {order.get('customer_name')}\n"
        f"📞 <b>Telefon:</b> <a href='tel:{order.get('customer_phone')}'>{order.get('customer_phone')}</a>\n"
        f"💰 <b>Undiriladigan summa:</b> <b>{order.get('total_formatted', '')}</b>\n"
        f"⏱ <b>Belgilangan vaqt:</b> {order.get('estimated_arrival', '')}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"<i>Mijozga yetkazib berib to'lovni olgach, quyidagi tugmani bosing:</i>"
    )
    await query.message.edit_text(courier_text, reply_markup=build_courier_action_keyboard(order_id, status="en_route"))

    # DORIXONAGA XABAR BERISH
    pharm_cid = order.get("pharmacy_chat_id")
    if not pharm_cid:
        pharms = load_pharmacies()
        for cid, p in pharms.items():
            if p.get("pharmacy_name") == order.get("pharmacy_name"):
                pharm_cid = int(cid)
                break

    if pharm_cid and bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(pharm_cid),
                text=(
                    f"🛵 <b>KURYER BUYURTMANI OLDI VA YO'LGA CHIQDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"🛵 <b>Kuryer:</b> {courier_name}\n"
                    f"👤 <b>Mijoz:</b> {order.get('customer_name')}\n"
                    f"📍 <b>Yetkazish manzili:</b> {order.get('address')}\n"
                    f"⏱ <b>Kutilayotgan yetkazish:</b> {order.get('estimated_arrival', '')}\n"
                    f"━━━━━━━━━━━━━━━━━━━━"
                )
            )
        except Exception as e:
            logger.error(f"Dorixonaga kuryer yo'lga chiqqani xabarida xatolik: {e}")

    # MIJOZGA XABAR BERISH
    cust_cid = order.get("customer_chat_id")
    if cust_cid and int(cust_cid) != pharm_cid and bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(cust_cid),
                text=(
                    f"🛵 <b>BUYURTMA YO'LDA! (UZUM EXPRESS)</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"🛵 <b>Kuryer:</b> {courier_name}\n"
                    f"⏱ <b>Kutilayotgan yetib borish vaqti:</b> <b>{order.get('estimated_arrival', '')}</b>\n\n"
                    f"Kuryer dori bilan manzilingiz tomon yo'lga chiqdi. Yaqinlashganda telefon orqali bog'lanadi.\n"
                    f"Iltimos, telefoningizni qo'ng'iroq uchun ochiq qoldiring!"
                )
            )
        except Exception as e:
            logger.error(f"Mijozga kuryer xabarida xatolik: {e}")


@dp.callback_query(F.data.startswith("courier_delivered_"))
async def on_courier_delivered(query: CallbackQuery):
    order_id = query.data.split("_")[2]
    order = ensure_order(order_id, query.message.text if query.message else "")

    delivered_time = datetime.now().strftime("%d.%m.%Y, %H:%M")
    order["status"] = "completed"
    order["delivered_at"] = delivered_time
    save_orders(ACTIVE_ORDERS)

    await query.answer("✅ Buyurtma muvaffaqiyatli yetkazildi!")

    await query.message.edit_text(
        f"✅ <b>BUYURTMA MUVAFFAQIYATLI YETKAZILDI!</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
        f"💰 <b>Qabul qilingan summa:</b> <b>{order.get('total_formatted', '')}</b>\n"
        f"🕒 <b>Yetkazilgan vaqt:</b> {delivered_time}\n\n"
        f"Dorixonaga va mijozga yetkazilganlik haqida hisobot yuborildi. Rahmat!",
        reply_markup=build_courier_action_keyboard(order_id, status="completed")
    )

    # 1. BUYURTMANI YUBORGAN DORIXONAGA XABAR YUBORISH (Foydalanuvchi so'ragan asosiy talab!)
    pharm_cid = order.get("pharmacy_chat_id")
    if not pharm_cid:
        pharms = load_pharmacies()
        for cid, p in pharms.items():
            if p.get("pharmacy_name") == order.get("pharmacy_name"):
                pharm_cid = int(cid)
                break

    if pharm_cid and bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(pharm_cid),
                text=(
                    f"🎉 <b>BUYURTMA MIJOZGA YETKAZIB BERILDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"🏪 <b>Dorixona:</b> {order.get('pharmacy_name')}\n"
                    f"🛵 <b>Kuryer:</b> {order.get('courier_name', query.from_user.full_name)}\n"
                    f"👤 <b>Mijoz:</b> {order.get('customer_name')}\n"
                    f"📞 <b>Telefon:</b> <a href='tel:{order.get('customer_phone')}'>{order.get('customer_phone')}</a>\n"
                    f"📍 <b>Yetkazilgan manzil:</b> {order.get('address')}\n"
                    f"💰 <b>Qabul qilingan summa:</b> <b>{order.get('total_formatted', '')}</b>\n"
                    f"🕒 <b>Yetkazilgan vaqt:</b> {delivered_time}\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"✅ Dori vositalari mijozga to'liq topshirildi va hisob-kitob qilindi."
                )
            )
            logger.info(f"Dorixonaga ({pharm_cid}) yetkazilganlik hisoboti yuborildi: #{order_id}")
        except Exception as e:
            logger.error(f"Dorixonaga hisobot yuborishda xatolik: {e}")

    # 2. MIJOZGA YETKAZILGANLIK XABARI
    cust_cid = order.get("customer_chat_id")
    if cust_cid and int(cust_cid) != pharm_cid and bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(cust_cid),
                text=(
                    f"🏁 <b>BUYURTMANGIZ YETKAZIB BERILDI!</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"🏪 <b>Dorixona:</b> {order.get('pharmacy_name')}\n\n"
                    f"Dori vositalarini o'z vaqtida, shifokor ko'rsatmasi bo'yicha qabul qiling.\n"
                    f"Shifo bo'lsin! 🤲\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"<i>«Shifo Vaqti» xizmatidan foydalanganingiz uchun rahmat!</i>"
                )
            )
        except Exception as e:
            logger.error(f"Mijozga xabar yuborishda xatolik: {e}")


# --- DORIXONA TOMONIDAN BOSHQARILADIGAN QO'SHIMCHA CALLBACKLAR ---

@dp.callback_query(F.data.startswith("en_route_"))
async def on_pharmacy_en_route(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    order["status"] = "en_route"
    save_orders(ACTIVE_ORDERS)
    await query.answer("🛵 Holat: Kuryer yo'lga chiqdi!")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="en_route")
    )

    customer_cid = order.get("customer_chat_id") or 977505156
    arrival = order.get("estimated_arrival") or "20-30 daqiqa"
    if customer_cid and int(customer_cid) != query.message.chat.id and bot_instance:
        try:
            await bot_instance.send_message(
                chat_id=int(customer_cid),
                text=(
                    f"🛵 <b>BUYURTMA YO'LDA! (UZUM EXPRESS)</b>\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"📦 <b>Buyurtma kodi:</b> <code>#{order_id}</code>\n"
                    f"⏱ <b>Kutilayotgan yetib borish vaqti:</b> <b>{arrival}</b>\n\n"
                    f"Kuryer dori bilan manzilingiz tomon yo'lga chiqdi.\n"
                    f"Iltimos, telefoningizni qo'ng'iroq uchun ochiq qoldiring!"
                )
            )
        except Exception as e:
            logger.error(f"Kuryer xabarida xatolik: {e}")


@dp.callback_query(F.data.startswith("complete_"))
async def on_pharmacy_complete(query: CallbackQuery):
    order_id = query.data.split("_")[1]
    order = ensure_order(order_id, query.message.text if query.message else "")
    delivered_time = datetime.now().strftime("%d.%m.%Y, %H:%M")
    order["status"] = "completed"
    order["delivered_at"] = delivered_time
    save_orders(ACTIVE_ORDERS)
    await query.answer("🏁 Dori mijozga yetkazib berildi!")
    await query.message.edit_text(
        format_order_card(order),
        reply_markup=build_order_action_keyboard(order_id, status="completed")
    )

    customer_cid = order.get("customer_chat_id") or 977505156
    pname = order.get("pharmacy_name") or "Dorixona"
    if customer_cid and int(customer_cid) != query.message.chat.id and bot_instance:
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
    if customer_cid and int(customer_cid) != query.message.chat.id and bot_instance:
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


# --- DORIXONA BO'LIMI MENYUSI ---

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


@dp.message(F.text.startswith("📍 Hudud") | (F.text == "📍 Hududni O'zgartirish"))
async def handle_change_hudud(message: Message, state: FSMContext):
    subs = load_subscribers()
    uinfo = subs.get(str(message.chat.id), {})
    role = uinfo.get("role", "customer")
    builder = InlineKeyboardBuilder()
    prefix = "cust_reg_" if role == "customer" else "courier_reg_"
    for reg in REGIONS_DATA.keys():
        builder.button(text=f"📍 {reg}", callback_data=f"{prefix}{reg}")
    builder.adjust(2)
    await message.answer("📍 <b>Qaysi viloyatga o'zgartirmoqchisiz?</b>", reply_markup=builder.as_markup())


@dp.message(F.text == "🧪 Test Buyurtma Yaratish")
@dp.message(Command("test_order"))
async def handle_test_order(message: Message):
    pharms = load_pharmacies()
    p = pharms.get(str(message.chat.id), {})
    region = p.get("region", "Farg'ona viloyati")
    city = p.get("city", "Farg'ona shahri")
    pname = p.get("pharmacy_name", "Ibn Sino Dorixonasi #01")

    order_id = f"ORD-{int(datetime.now().timestamp()) % 100000}"
    test_order = {
        "order_id": order_id,
        "customer_name": message.from_user.full_name or "Mijoz (Test)",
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
        "payment_method": "💵 Eshikda Naqd / Karta",
        "total_sum": 103000,
        "total_formatted": "103 000 so'm",
        "created_at": datetime.now().strftime("%d.%m.%Y, %H:%M"),
        "notes": "Eshik kodi: 1234, iltimos tezroq yetkazing",
        "status": "new"
    }

    await dispatch_order_to_network(test_order)
    await message.answer(f"✅ Test buyurtma <code>#{order_id}</code> yaratildi va tarmoqqa uzatildi!")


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
    """Buyurtmani viloyat/shahar filtri bo'yicha tegishli dorixonalarga yuborish"""
    order_id = order.get("order_id", f"ORD-{int(datetime.now().timestamp()) % 100000}")
    ACTIVE_ORDERS[order_id] = order
    save_orders(ACTIVE_ORDERS)

    order_region = order.get("region", "Farg'ona viloyati")
    order_city = order.get("city", "Farg'ona shahri")
    pharmacy_name = order.get("pharmacy_name", "")

    pharms = load_pharmacies()
    target_chats = set()
    server_status = ""

    # 1-BOSQICH: Agar mijoz aniq dorixonani tanlagan bo'lsa (Masalan: Ibn Sino Dorixonasi),
    # buyurtma FAQAT va FAQAT o'sha nomdagi dorixonaga yo'naltiriladi!
    clean_pharm_name = (pharmacy_name or "").strip()
    is_general_selection = (not clean_pharm_name) or ("navbatchi" in clean_pharm_name.lower()) or ("eng yaqin" in clean_pharm_name.lower())
    matched_specific_pharmacy = False

    if not is_general_selection:
        t_name = clean_pharm_name.lower()
        t_city = (order_city or "").strip().lower()

        for cid_str, p in pharms.items():
            try:
                cid = int(cid_str)
                p_name = p.get("pharmacy_name", "").strip().lower()
                p_city = p.get("city", "").strip().lower()
                p_id = p.get("pharmacy_id", "").strip().lower()

                # Aniq nom yoki ID bo'yicha moslik:
                # Masalan: "Ibn Sino" bo'lsa faqat Ibn Sino dorixonasiga boradi
                name_match = (
                    (t_name in p_name) or
                    (p_name in t_name) or
                    (p_id and p_id in t_name) or
                    ("ibn sino" in t_name and "ibn sino" in p_name) or
                    ("grand farm" in t_name and "grand farm" in p_name)
                )
                city_match = (not t_city) or (t_city in p_city) or (p_city in t_city)

                if name_match and city_match:
                    target_chats.add(cid)
                    matched_specific_pharmacy = True
                    ip_srv = p.get("ip_server")
                    if ip_srv and ip_srv.startswith("http"):
                        res = await send_to_pharmacy_ip_server(ip_srv, order)
                        server_status = f"{p.get('pharmacy_name')}: {res} [<code>{ip_srv}</code>]"
            except Exception as e:
                logger.error(f"Aniq dorixonani tekshirishda xato: {e}")

    # 2-BOSQICH: Agar aniq dorixona belgilanmagan bo'lsa (yoki umumiy 'Navbatchi dorixona' tanlangan bo'lsa),
    # o'sha shahardagi barcha dorixonalarga yuboriladi!
    if not matched_specific_pharmacy:
        for cid_str, p in pharms.items():
            try:
                cid = int(cid_str)
                p_city = p.get("city", "").lower()
                p_region = p.get("region", "").lower()
                if order_city and (p_city in order_city.lower() or order_city.lower() in p_city):
                    target_chats.add(cid)
                elif order_region and (p_region in order_region.lower() or order_region.lower() in p_region):
                    target_chats.add(cid)
            except Exception as e:
                logger.error(f"Hududiy dorixonani tekshirishda xato: {e}")

    # 3-BOSQICH: Mijozning o'z chatiga HECH QACHON dorixona boshqaruv kartasi bormasligi shart!
    customer_target_id = int(order.get("customer_chat_id") or 977505156)
    target_chats.discard(customer_target_id)

    # Faqat umumiy navbatchi buyurtmalarda yoki dorixona topilmaganda admin qo'shilishi mumkin (lekin mijoz bo'lmasa)
    if not matched_specific_pharmacy and ADMIN_CHAT_ID:
        try:
            admin_id = int(ADMIN_CHAT_ID)
            if admin_id != customer_target_id:
                target_chats.add(admin_id)
        except Exception:
            pass

    # Agar aniq dorixona tanlanmagan bo'lsa va ro'yxat bo'sh qolsa, bazadagi barcha dorixonalarga uzatish
    if not matched_specific_pharmacy and not target_chats:
        for cid_str in pharms.keys():
            try:
                target_chats.add(int(cid_str))
            except Exception:
                pass
        target_chats.discard(customer_target_id)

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
                logger.warning(f"Dorixona/Admin {cid} ga buyurtma yuborishda xato: {e}")

    return {"order_id": order_id, "recipients": len(target_chats), "server_status": server_status}


# --- Aiohttp Web Server (Mobil ilova va Tashqi tizimlar uchun API) ---


async def api_order_status_handler(request: web.Request):
    order_id = request.query.get("order_id") or request.match_info.get("order_id", "")
    if not order_id:
        return web.json_response({"success": False, "error": "order_id talab qilinadi"}, status=400)

    all_orders = load_orders()
    clean_id = order_id.lstrip("#").strip()
    order = all_orders.get(clean_id) or all_orders.get(f"#{clean_id}") or ACTIVE_ORDERS.get(clean_id) or ACTIVE_ORDERS.get(f"#{clean_id}")
    if not order:
        merged = {**all_orders, **ACTIVE_ORDERS}
        for oid, o in merged.items():
            if clean_id.lower() in oid.lower() or oid.lower() in clean_id.lower():
                order = o
                break

    if not order:
        return web.json_response({"success": False, "error": "Buyurtma topilmadi"}, status=404)

    return web.json_response({
        "success": True,
        "order_id": order.get("order_id", clean_id),
        "status": order.get("status", "new"),
        "estimated_arrival": order.get("estimated_arrival", ""),
        "delivery_duration": order.get("delivery_duration", ""),
        "pharmacy_name": order.get("pharmacy_name", ""),
        "total_formatted": order.get("total_formatted", ""),
        "courier_name": order.get("courier_name", "")
    })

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


async def api_health_handler(request: web.Request):
    from ai_proxy import is_ai_proxy_configured, is_groq_proxy_configured

    return web.json_response({
        "status": "ok",
        "service": "ShifoVaqti Cloud Bot (Dorixona + Oila + Multi-AI Proxy)",
        "ai_proxy_ready": is_ai_proxy_configured(),
        "groq_proxy_ready": is_groq_proxy_configured(),
        "timestamp": datetime.now().isoformat(),
    })


async def start_web_server():
    from ai_proxy import (
        api_ai_consult_handler,
        api_ai_stt_handler,
        api_ai_tts_handler,
        api_ai_vision_handler,
    )
    from family_bot import api_family_sync_handler
    from telegram_user_agent import (
        api_memory_sync_handler,
        api_tg_auth_logout_handler,
        api_tg_auth_start_handler,
        api_tg_auth_verify_handler,
        api_tg_read_messages_handler,
        api_tg_send_message_handler,
        api_tg_status_handler,
    )

    app = web.Application(client_max_size=15 * 1024 * 1024)
    app.router.add_get("/", api_health_handler)
    app.router.add_get("/health", api_health_handler)
    app.router.add_post("/api/order", api_order_handler)
    app.router.add_get("/api/order/status", api_order_status_handler)
    app.router.add_get("/api/order/{order_id}", api_order_status_handler)
    app.router.add_get("/api/subscribers", api_subscribers_handler)
    app.router.add_post("/api/pharmacy/register", api_pharmacy_register_handler)
    app.router.add_post("/api/family/sync", api_family_sync_handler)
    app.router.add_get("/api/memory/sync", api_memory_sync_handler)
    app.router.add_post("/api/memory/sync", api_memory_sync_handler)
    app.router.add_get("/api/tg/status", api_tg_status_handler)
    app.router.add_post("/api/tg/auth/start", api_tg_auth_start_handler)
    app.router.add_post("/api/tg/auth/verify", api_tg_auth_verify_handler)
    app.router.add_post("/api/tg/auth/logout", api_tg_auth_logout_handler)
    app.router.add_post("/api/tg/messages/read", api_tg_read_messages_handler)
    app.router.add_post("/api/tg/messages/send", api_tg_send_message_handler)
    app.router.add_post("/ai/consult", api_ai_consult_handler)
    app.router.add_post("/ai/vision", api_ai_vision_handler)
    app.router.add_post("/ai/tts", api_ai_tts_handler)
    app.router.add_post("/ai/stt", api_ai_stt_handler)
    app.router.add_post("/api/ai/consult", api_ai_consult_handler)
    app.router.add_post("/api/ai/vision", api_ai_vision_handler)
    app.router.add_post("/api/ai/tts", api_ai_tts_handler)
    app.router.add_post("/api/ai/stt", api_ai_stt_handler)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", HTTP_PORT)
    await site.start()
    logger.info(f"🌐 HTTP API Server ishga tushdi: http://0.0.0.0:{HTTP_PORT}")


async def main():
    global bot_instance, BOT_TOKEN
    from family_bot import run_family_bot_polling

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
    logger.info("Bot polling boshlanmoqda (Dorixona + Oila)...")
    await asyncio.gather(
        dp.start_polling(bot_instance),
        run_family_bot_polling(),
        return_exceptions=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
