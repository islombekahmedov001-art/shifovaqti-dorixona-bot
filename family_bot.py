#!/usr/bin/env python3
"""
Shifo Vaqti — Oilaviy Vasiylik Telegram Boti (@shifo_vaqti_eslatuvchi_bot)
24/7 Bulut Backend (Render Free + Telefondan avto-sinxron JSON baza):
- Vasiylarni 6 xonali Oila Kodi yoki telefon raqami orqali ulash
- Telefon uxlab qolgan/band paytda ham Telegram xabarlariga darhol javob berish
- Masofaviy buyruqlarni (Manzil, Signal, Kamera, Video, Ovoz, PDF, Holat, 103/Ack) navbatga qo'yish va telefonga uzatish
"""

import asyncio
import json
import logging
import os
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from aiohttp import web

logger = logging.getLogger("ShifoVaqtiFamilyBot")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FAMILY_DB_FILE = os.path.join(BASE_DIR, "family_db.json")

DEFAULT_FAMILY_BOT_TOKEN = "8635075518:AAG1tw7V_sYQdB1KFPunspQkrfObyk7h2W0"
FAMILY_BOT_TOKEN = os.getenv("FAMILY_BOT_TOKEN", DEFAULT_FAMILY_BOT_TOKEN).strip()

family_router = Router()
_db_lock = asyncio.Lock()
_family_bot_instance: Optional[Bot] = None
_db_cache: Optional[Dict[str, Any]] = None
_patient_events: Dict[str, asyncio.Event] = {}


def _get_patient_event(code: str) -> asyncio.Event:
    ev = _patient_events.get(code)
    if ev is None:
        ev = asyncio.Event()
        _patient_events[code] = ev
    return ev


def _notify_patient_event(code: str) -> None:
    if not code:
        return
    ev = _patient_events.get(code)
    if ev is not None:
        ev.set()


def _default_db() -> Dict[str, Any]:
    return {
        "patients": {},
        "chat_to_code": {},
        "phone_to_code": {},
    }


def load_family_db() -> Dict[str, Any]:
    global _db_cache
    if _db_cache is not None:
        return _db_cache
    if os.path.exists(FAMILY_DB_FILE):
        try:
            with open(FAMILY_DB_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    data.setdefault("patients", {})
                    data.setdefault("chat_to_code", {})
                    data.setdefault("phone_to_code", {})
                    _db_cache = data
                    return _db_cache
        except Exception as e:
            logger.error(f"family_db.json o'qishda xatolik: {e}")
    _db_cache = _default_db()
    return _db_cache


def save_family_db(data: Dict[str, Any]) -> None:
    global _db_cache
    _db_cache = data
    tmp_file = f"{FAMILY_DB_FILE}.tmp"
    try:
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_file, FAMILY_DB_FILE)
    except Exception as e:
        logger.error(f"family_db.json saqlashda xatolik: {e}")


def _digits_only(val: str) -> str:
    return "".join(ch for ch in (val or "") if ch.isdigit())


def _normalize_phone_suffix(phone: str) -> str:
    d = _digits_only(phone)
    return d[-9:] if len(d) >= 9 else d


def get_guardian_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📍 Bemor Manzili"), KeyboardButton(text="🔊 Baland Signal (Mayoq)")],
            [KeyboardButton(text="📸 Jonli Rasm (Oldi+Orqa)"), KeyboardButton(text="🎥 10s Video (Old+Orqa)")],
            [KeyboardButton(text="🎙 10s Ovoz Eshitish"), KeyboardButton(text="📄 Shifokorga PDF Hisobot")],
            [KeyboardButton(text="ℹ️ Holatni tekshirish"), KeyboardButton(text="⏹ Ovozni o'chirish")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


def get_contact_prompt_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="📱 Telefon raqamimni tasdiqlash", request_contact=True)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def _find_or_create_patient(db: Dict[str, Any], code: str) -> Dict[str, Any]:
    patients = db["patients"]
    if code not in patients:
        patients[code] = {
            "family_code": code,
            "patient_name": "Bemor",
            "phones": [],
            "guardians": {},
            "telemetry": {},
            "is_emergency_active": False,
            "command_queue": [],
            "updated_at": time.time(),
        }
    return patients[code]


def _resolve_patient_for_chat(db: Dict[str, Any], chat_id: str) -> Optional[Dict[str, Any]]:
    code = db["chat_to_code"].get(str(chat_id))
    if code and code in db["patients"]:
        return db["patients"][code]
    # Agar tizimda yagona bemor bo'lsa ham bog'lab topish uchun fallback emas, faqat ulangan kodni qaytaramiz
    return None


def _enqueue_command(patient: Dict[str, Any], cmd_type: str, chat_id: str, sender_name: str, extra: str = "") -> None:
    queue: List[Dict[str, Any]] = patient.setdefault("command_queue", [])
    now_ms = int(time.time() * 1000)
    # 5 soniya ichida ketma-ket ikki marta bosilgan bir xil kamera/buyruqni dublikat qilmaslik
    if any(
        c.get("type") == cmd_type and c.get("chat_id") == str(chat_id) and (now_ms - int(c.get("created_at", 0))) < 5000
        for c in queue
    ):
        _notify_patient_event(str(patient.get("family_code", "")))
        return
    queue.append({
        "id": uuid.uuid4().hex[:12],
        "type": cmd_type,
        "chat_id": str(chat_id),
        "sender_name": sender_name,
        "extra": extra,
        "created_at": now_ms,
    })
    if len(queue) > 30:
        del queue[:-30]
    _notify_patient_event(str(patient.get("family_code", "")))


def _link_chat_to_patient(
    db: Dict[str, Any],
    patient: Dict[str, Any],
    chat_id: str,
    sender_name: str,
    phone: str = "",
) -> None:
    code = patient["family_code"]
    db["chat_to_code"][str(chat_id)] = code
    guardians = patient.setdefault("guardians", {})
    existing = guardians.get(str(chat_id), {})
    guardians[str(chat_id)] = {
        "chat_id": str(chat_id),
        "name": sender_name or existing.get("name") or "Yaqin inson",
        "phone": phone or existing.get("phone", ""),
        "linked_at": existing.get("linked_at") or datetime.now().strftime("%d.%m.%Y %H:%M"),
    }


def _build_location_text(patient: Dict[str, Any], title: str) -> str:
    tel = patient.get("telemetry") or {}
    name = patient.get("patient_name") or "Bemor"
    addr = tel.get("address") or "Manzil yangilanmoqda..."
    lat = tel.get("lat")
    lon = tel.get("lon")
    battery = tel.get("battery")
    bat_str = f"{battery}%" if battery is not None else "Noma'lum"
    map_line = (
        f'🌐 <a href="https://maps.google.com/?q={lat},{lon}">Google Xaritada ochish (Navigatsiya)</a>'
        if lat and lon
        else "🌐 <i>Koordinatalar telefondan olinmoqda...</i>"
    )
    return (
        f"📍 <b>[{title}]</b>\n\n"
        f"👤 <b>Bemor:</b> {name}\n"
        f"📍 <b>Oxirgi manzil:</b> {addr}\n"
        f"🔋 <b>Quvvat:</b> {bat_str}\n"
        f"{map_line}"
    )


@family_router.callback_query()
async def handle_family_callback(callback: CallbackQuery):
    data = callback.data or ""
    chat_id = str(callback.message.chat.id) if callback.message else str(callback.from_user.id)
    sender_name = callback.from_user.first_name or "Yaqin inson"

    async with _db_lock:
        db = load_family_db()
        patient = _resolve_patient_for_chat(db, chat_id)
        if not patient and len(db["patients"]) == 1:
            patient = next(iter(db["patients"].values()))
            _link_chat_to_patient(db, patient, chat_id, sender_name)

        if not patient:
            await callback.answer("⚠️ Avval 6 xonali Oila Kodini yuboring.", show_alert=True)
            return

        patient_name = patient.get("patient_name") or "Bemor"

        if data == "ack_emergency":
            _enqueue_command(patient, "ack_emergency", chat_id, sender_name)
            patient["is_emergency_active"] = False
            save_family_db(db)
            await callback.answer("✅ Rahmat! Bemorga xabar berildi.")
            await callback.message.answer(
                f"✅ <b>Assalomu alaykum, {sender_name}!</b>\n\n"
                f"Siz <b>{patient_name}</b>ga yordamga borayotganingizni tasdiqladingiz.\n"
                f"🛡 Bemor telefonidagi 103 Tez Yordamga avtomatik eskalatsiya to'xtatildi.\n\n"
                f"Alloh shifo bersin!",
                reply_markup=get_guardian_reply_keyboard(),
            )
            other_ids = [cid for cid in patient.get("guardians", {}) if cid != chat_id]
            for oid in other_ids:
                try:
                    await callback.bot.send_message(
                        int(oid),
                        f"ℹ️ <b>[Vasiylik xabari]</b>\n"
                        f"<b>{sender_name}</b> bemor ({patient_name})ga yordamga borayotganini bildirdi. 103 ga avtomatik ulanish to'xtatildi.",
                        reply_markup=get_guardian_reply_keyboard(),
                    )
                except Exception:
                    pass
            return

        if data == "call_103_now":
            _enqueue_command(patient, "call_103_now", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("🚨 103 Tez Yordam chaqiruvi so'raldi!")
            await callback.message.answer(
                f"🚨 <b>{sender_name}</b> tomonidan 103 Tez Yordam chaqiruvi tasdiqlandi!\n"
                f"Tizim hoziroq 103 raqamiga ulanmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        if data == "request_live_location":
            _enqueue_command(patient, "request_live_location", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("📍 Jonli manzil aniqlanmoqda...")
            markup = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔊 Baland signal chalish", callback_data="trigger_loud_alarm")],
                [
                    InlineKeyboardButton(text="📸 Jonli Rasm (Oldi+Orqa)", callback_data="request_camera_both"),
                    InlineKeyboardButton(text="🎥 5s Video", callback_data="request_camera_video"),
                ],
            ])
            await callback.message.answer(_build_location_text(patient, "Shifo Vaqti — Bemor Manzili"), reply_markup=markup)
            return

        if data == "trigger_loud_alarm":
            _enqueue_command(patient, "trigger_loud_alarm", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("🔊 Baland signal buyrug'i yuborildi!")
            stop_markup = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="⏹ Ovozni o'chirish", callback_data="stop_loud_alarm")]
            ])
            await callback.message.answer(
                f"🔊 <b>[Baland Qidiruv Mayog'i Yoqilmoqda]</b>\n\n"
                f"Bemor ({patient_name}) telefoniga 100% baland signal yuborildi.\n"
                f"Ovozni to'xtatish uchun pastdagi tugmani bosing:",
                reply_markup=stop_markup,
            )
            return

        if data == "stop_loud_alarm":
            _enqueue_command(patient, "stop_loud_alarm", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("⏹ Signal to'xtatildi.")
            await callback.message.answer(
                f"✅ <b>Qidiruv signali to'xtatildi.</b> ({sender_name} tomonidan)",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        if data == "request_camera_both":
            _enqueue_command(patient, "request_camera_both", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("📸 Oldi va orqa kamera so'raldi...")
            await callback.message.answer(
                f"⏳ <b>{patient_name}</b>ning oldi (yuz) va orqa (atrof) kameralaridan surat olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        if data == "request_camera_video":
            _enqueue_command(patient, "request_camera_video", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("🎥 Jonli video so'raldi...")
            await callback.message.answer(
                f"⏳ <b>{patient_name}</b> atrofidagi jonli ovozli video yozib olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        if data == "request_camera_audio":
            _enqueue_command(patient, "request_camera_audio", chat_id, sender_name)
            save_family_db(db)
            await callback.answer("🎙 10s ovoz so'raldi...")
            await callback.message.answer(
                f"⏳ <b>{patient_name}</b> atrofidagi 10 soniyalik jonli ovoz yozib olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        await callback.answer()


@family_router.message(F.contact)
async def handle_family_contact(message: Message):
    phone = message.contact.phone_number if message.contact else ""
    chat_id = str(message.chat.id)
    sender_name = message.from_user.first_name if message.from_user else "Yaqin inson"
    suffix = _normalize_phone_suffix(phone)

    async with _db_lock:
        db = load_family_db()
        code = db["phone_to_code"].get(suffix)
        patient = db["patients"].get(code) if code else None
        if not patient and len(db["patients"]) == 1:
            patient = next(iter(db["patients"].values()))

        if not patient:
            await message.answer(
                "⚠️ Telefon raqamingiz hali birorta bemorning Shifo Vaqti ilovasida topilmadi.\n"
                "Iltimos, bemorning ilovasidagi <b>6 xonali Oila Kodini</b> shu yerga yozib yuboring:"
            )
            return

        _link_chat_to_patient(db, patient, chat_id, sender_name, phone=phone)
        _enqueue_command(patient, "link_phone", chat_id, sender_name, extra=phone)
        save_family_db(db)
        patient_name = patient.get("patient_name") or "Bemor"

    await message.answer(
        f"✅ <b>Assalomu alaykum, {sender_name}!</b>\n\n"
        f"Siz <b>Shifo Vaqti</b> tizimiga <b>{patient_name}</b>ning vasiysi sifatida muvaffaqiyatli ulandingiz!\n\n"
        f"Bundan buyon bemor dori ichganida, kechikkanida va favqulodda SOS holatlarida shu yerga xabarnomalar kelib turadi.\n\n"
        f"👇 <b>Kerakli paytda yozib o'tirmasdan, pastdagi tugmalardan foydalaning:</b>",
        reply_markup=get_guardian_reply_keyboard(),
    )


@family_router.message(CommandStart())
async def handle_family_start(message: Message):
    raw = (message.text or "").strip()
    parts = raw.split(maxsplit=1)
    param = parts[1].strip() if len(parts) > 1 else ""
    chat_id = str(message.chat.id)
    sender_name = message.from_user.first_name if message.from_user else "Yaqin inson"

    async with _db_lock:
        db = load_family_db()

        if param:
            digits = _digits_only(param)
            patient = db["patients"].get(digits)
            if not patient and len(digits) >= 6:
                patient = db["patients"].get(digits[-6:])
            if not patient:
                suffix = _normalize_phone_suffix(param)
                code = db["phone_to_code"].get(suffix)
                if code:
                    patient = db["patients"].get(code)
            if not patient and len(digits) == 6:
                patient = _find_or_create_patient(db, digits)

            if patient:
                _link_chat_to_patient(db, patient, chat_id, sender_name, phone=param if len(digits) > 6 else "")
                _enqueue_command(patient, "guardian_linked", chat_id, sender_name, extra=param)
                save_family_db(db)
                patient_name = patient.get("patient_name") or "Bemor"
                await message.answer(
                    f"✅ <b>Assalomu alaykum, {sender_name}!</b>\n\n"
                    f"Siz <b>{patient_name}</b>ning vasiysi sifatida muvaffaqiyatli ulandingiz!\n\n"
                    f"💊 Dori ichilgani va kechikishlar\n"
                    f"🚨 Favqulodda yiqilish (SOS) va Is gazi signallari\n"
                    f"🪫 Kritik quvvat (5%) ogohlantirishlari\n\n"
                    f"👇 <b>Kerakli paytda pastdagi tayyor tugmalardan foydalaning:</b>",
                    reply_markup=get_guardian_reply_keyboard(),
                )
                return

        patient = _resolve_patient_for_chat(db, chat_id)
        if patient:
            patient_name = patient.get("patient_name") or "Bemor"
            await message.answer(
                f"🌿 <b>Shifo Vaqti — Oilaviy Vasiylik (24/7)</b>\n\n"
                f"Siz <b>{patient_name}</b> bilan ulangansiz. Pastdagi tugmalardan foydalanishingiz mumkin:",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

    await message.answer(
        "🌿 <b>Shifo Vaqti — Oilaviy Vasiylik</b>\n\n"
        "Bemor bilan bog'lanish uchun:\n\n"
        "1️⃣ Bemor ilovasidagi <b>6 xonali Oila Kodini</b> shu yerga yozing (masalan: <code>123456</code>)\n\n"
        "yoki\n\n"
        "2️⃣ Pastdagi <b>«📱 Telefon raqamimni tasdiqlash»</b> tugmasini bosing:",
        reply_markup=get_contact_prompt_keyboard(),
    )


@family_router.message(F.text)
async def handle_family_text(message: Message):
    raw_text = (message.text or "").strip()
    raw_lower = raw_text.lower()
    clean_digits = _digits_only(raw_text)
    chat_id = str(message.chat.id)
    sender_name = message.from_user.first_name if message.from_user else "Yaqin inson"

    async with _db_lock:
        db = load_family_db()

        # 1) 6 xonali Oila Kodi yuborilganda
        if len(clean_digits) == 6:
            patient = db["patients"].get(clean_digits)
            if not patient and len(db["patients"]) > 0:
                await message.answer(
                    "❌ <b>Kiritilgan Oila Kodi topilmadi!</b>\n\n"
                    "Iltimos, bemorning Shifo Vaqti ilovasidagi 6 xonali kodni tekshirib, qaytadan yuboring."
                )
                return
            if not patient:
                # Server endi ishga tushib hali telefon sinxron qilmagan bo'lsa ham kodni qabul qilib qo'yamiz
                patient = _find_or_create_patient(db, clean_digits)

            _link_chat_to_patient(db, patient, chat_id, sender_name)
            _enqueue_command(patient, "guardian_linked", chat_id, sender_name, extra=clean_digits)
            save_family_db(db)
            patient_name = patient.get("patient_name") or "Bemor"
            await message.answer(
                f"✅ <b>Assalomu alaykum, {sender_name}!</b>\n\n"
                f"🎉 <b>Oila Kodi muvaffaqiyatli tasdiqlandi!</b>\n"
                f"Siz <b>{patient_name}</b>ning vasiylik monitoringiga muvaffaqiyatli bog'landingiz.\n\n"
                f"👇 <b>Kerakli paytda pastdagi tugmalardan birini bosing:</b>",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        patient = _resolve_patient_for_chat(db, chat_id)
        if not patient and len(db["patients"]) == 1:
            patient = next(iter(db["patients"].values()))
            _link_chat_to_patient(db, patient, chat_id, sender_name)

        if not patient:
            await message.answer(
                "👋 <b>Shifo Vaqti — Oilaviy Vasiylik</b>\n\n"
                "Boshlash uchun bemor ilovasidagi <b>6 xonali Oila Kodini</b> yuboring yoki /start bosing.",
                reply_markup=get_contact_prompt_keyboard(),
            )
            return

        patient_name = patient.get("patient_name") or "Bemor"

        # 2) Favqulodda holatda matnli javob
        if patient.get("is_emergency_active") and any(
            k in raw_lower for k in ("bor", "kel", "qabul", "ok", "yordam", "ha")
        ):
            _enqueue_command(patient, "ack_emergency", chat_id, sender_name)
            patient["is_emergency_active"] = False
            save_family_db(db)
            await message.answer(
                f"✅ <b>Rahmat, {sender_name}!</b>\n"
                f"Xabaringiz qabul qilindi. 103 Tez Yordamga avtomatik chaqiruv to'xtatildi.",
                reply_markup=get_guardian_reply_keyboard(),
            )
            return

        is_stop = any(k in raw_lower for k in ("stop", "o'chirish", "ochirish", "toxta", "to'xtat", "tinch"))
        is_video = (not is_stop) and ("ovoz" not in raw_lower) and ("audio" not in raw_lower) and any(
            k in raw_lower for k in ("video", "vidio", "rolik", "klip", "10s video", "7s", "5s", "/video", "/vd")
        ) or (raw_lower == "vd")
        is_audio = (not is_stop) and (not is_video) and any(
            k in raw_lower for k in ("eshit", "audio", "voice", "mikrofon", "diktofon", "10s ovoz", "ovoz eshitish", "/ovoz", "/audio")
        ) or (raw_lower == "ovoz")
        is_alarm = (not is_stop) and (not is_video) and (not is_audio) and any(
            k in raw_lower for k in ("signal", "sirena", "mayoq", "alarm", "/signal", "/sirena", "/alarm")
        )
        is_camera = (not is_stop) and (not is_video) and (not is_audio) and (not is_alarm) and any(
            k in raw_lower for k in ("rasm", "kamera", "surat", "foto", "photo", "atrof", "/rasm", "/kamera")
        ) or (raw_lower == "pic")
        is_location = (not is_camera) and (not is_video) and (not is_audio) and (not is_alarm) and any(
            k in raw_lower for k in ("manzil", "qayerda", "lokatsiya", "joylashuv", "xarita", "koordinata")
        )
        is_pdf = (not is_audio) and (not is_alarm) and any(
            k in raw_lower for k in ("pdf", "hisobot", "hujjat", "doktor", "shifokor")
        )
        is_status = (not is_pdf) and (not is_camera) and (not is_video) and (not is_audio) and (not is_alarm) and any(
            k in raw_lower for k in ("holat", "tekshir", "status", "salomatlik", "info")
        )

        if is_stop:
            _enqueue_command(patient, "stop_loud_alarm", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"✅ <b>Qidiruv signali to'xtatildi.</b> ({sender_name} tomonidan)\nTelefon odatiy ovoz rejimiga qaytdi.",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_audio:
            _enqueue_command(patient, "request_camera_audio", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"⏳ <b>{patient_name}</b> atrofidagi 10 soniyalik jonli ovoz yozib olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_alarm:
            _enqueue_command(patient, "trigger_loud_alarm", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"🔊 <b>[Baland Qidiruv Mayog'i Yoqildi]</b>\n\n"
                f"Bemor (<b>{patient_name}</b>) telefoniga sirena signali yuborildi.\n"
                f"Ovozni to'xtatish uchun <b>«⏹ Ovozni o'chirish»</b> tugmasini bosing.",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_camera:
            _enqueue_command(patient, "request_camera_both", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"⏳ <b>{patient_name}</b>ning oldi (yuz) va orqa (atrof) kameralari orqali fotosurat olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_video:
            _enqueue_command(patient, "request_camera_video", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"⏳ <b>{patient_name}</b>ning kameralaridan jonli video yozib olinmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_location:
            _enqueue_command(patient, "request_live_location", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                _build_location_text(patient, "Bemorning Ayni Paytdagi Manzili")
                + "\n\n<i>🔄 Telefondan eng so'nggi aniq GPS yangilanmoqda...</i>",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_pdf:
            _enqueue_command(patient, "request_pdf", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                f"⏳ <b>{patient_name}</b>ning shifokor uchun rasmiy A4 tibbiy hisoboti tayyorlanmoqda...",
                reply_markup=get_guardian_reply_keyboard(),
            )
        elif is_status:
            _enqueue_command(patient, "request_status", chat_id, sender_name)
            save_family_db(db)
            await message.answer(
                _build_location_text(patient, "Shifo Vaqti — Bemor Holati")
                + "\n🛡 <b>2-Protokol:</b> Faol nazoratda\n🟢 <b>24/7 Cloud Aloqa:</b> Barqaror",
                reply_markup=get_guardian_reply_keyboard(),
            )
        else:
            await message.answer(
                f"👋 <b>Assalomu alaykum, {sender_name}!</b>\n\n"
                f"Bemor: <b>{patient_name}</b>\n"
                f"Kerakli ma'lumotni olish uchun pastdagi tugmalardan birini bosing:",
                reply_markup=get_guardian_reply_keyboard(),
            )


async def api_family_sync_handler(request: web.Request) -> web.Response:
    """
    Android ilovadan keladigan 24/7 avto-sinxronizatsiya va buyruqlar almashinuvi:
    - Bemor ma'lumotlari, Oila kodi, vasiylar va oxirgi telemetriyani saqlaydi (Render restartdan keyin avto-tiklaydi)
    - Yetkazilgan buyruqlarni (`ack_ids`) tozalaydi
    - Navbatdagi Telegram buyruqlarini va ulangan yangi vasiylarni telefonga qaytaradi
    """
    try:
        data = await request.json()
        code = _digits_only(str(data.get("family_code", "")))
        if len(code) != 6:
            return web.json_response({"success": False, "error": "6 xonali family_code talab qilinadi"}, status=400)

        patient_name = str(data.get("patient_name", "")).strip() or "Bemor"
        phones = [str(p).strip() for p in (data.get("phones") or []) if str(p).strip()]
        incoming_guardians = data.get("guardians") or []
        ack_ids = set(str(x) for x in (data.get("ack_ids") or []))
        is_emergency = bool(data.get("is_emergency_active", False))
        wait_ms = max(0, min(int(data.get("wait_ms", 0) or 0), 22000))

        async with _db_lock:
            db = load_family_db()
            is_new_patient = code not in db["patients"]
            patient = _find_or_create_patient(db, code)
            changed = is_new_patient or bool(ack_ids)

            if patient.get("patient_name") != patient_name or patient.get("phones") != phones or patient.get("is_emergency_active") != is_emergency:
                patient["patient_name"] = patient_name
                patient["phones"] = phones
                patient["is_emergency_active"] = is_emergency
                changed = True
            patient["updated_at"] = time.time()

            for p in phones:
                suf = _normalize_phone_suffix(p)
                if suf and db["phone_to_code"].get(suf) != code:
                    db["phone_to_code"][suf] = code
                    changed = True

            # Telefondagi mavjud vasiylarni server bazasiga ham qo'shish (avto-tiklash)
            guardians_map = patient.setdefault("guardians", {})
            for g in incoming_guardians:
                if isinstance(g, dict):
                    cid = str(g.get("chat_id", "")).strip()
                    if cid:
                        if db["chat_to_code"].get(cid) != code:
                            db["chat_to_code"][cid] = code
                            changed = True
                        if cid not in guardians_map:
                            guardians_map[cid] = {
                                "chat_id": cid,
                                "name": str(g.get("name", "Yaqin inson")).strip() or "Yaqin inson",
                                "phone": str(g.get("phone", "")).strip(),
                                "linked_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
                            }
                            changed = True

            # Telemetriya (GPS / Manzil / Batareya)
            lat = data.get("lat")
            lon = data.get("lon")
            address = str(data.get("address", "")).strip()
            battery = data.get("battery")
            if lat is not None and lon is not None:
                prev_tel = patient.get("telemetry", {})
                if prev_tel.get("lat") != lat or prev_tel.get("lon") != lon or prev_tel.get("battery") != battery or (address and prev_tel.get("address") != address):
                    changed = True
                patient["telemetry"] = {
                    "lat": lat,
                    "lon": lon,
                    "address": address or prev_tel.get("address", ""),
                    "battery": battery,
                    "updated_at": int(time.time()),
                }

            # Tasdiqlangan buyruqlarni tozalash
            queue: List[Dict[str, Any]] = patient.setdefault("command_queue", [])
            if ack_ids:
                queue = [c for c in queue if c.get("id") not in ack_ids]
                patient["command_queue"] = queue

            commands_out = list(queue)
            guardians_out = list(guardians_map.values())
            if changed:
                save_family_db(db)

        # Agar navbat bo'sh bo'lsa va long-polling so'ralgan bo'lsa — darhol kutib turamiz (tugma bosilganda <50ms uyg'onadi!)
        if not commands_out and wait_ms > 0:
            ev = _get_patient_event(code)
            ev.clear()
            # Event clear va check orasidagi poyga holatini tekshirish
            async with _db_lock:
                commands_out = list(load_family_db().get("patients", {}).get(code, {}).get("command_queue", []))
            if not commands_out:
                try:
                    await asyncio.wait_for(ev.wait(), timeout=wait_ms / 1000.0)
                except asyncio.TimeoutError:
                    pass
                async with _db_lock:
                    db2 = load_family_db()
                    p2 = db2.get("patients", {}).get(code, {})
                    commands_out = list(p2.get("command_queue", []))
                    guardians_out = list(p2.get("guardians", {}).values())

        return web.json_response({
            "success": True,
            "family_code": code,
            "guardians": guardians_out,
            "commands": commands_out,
        })
    except Exception as e:
        logger.error(f"api_family_sync xatosi: {e}")
        return web.json_response({"success": False, "error": str(e)}, status=400)


async def run_family_bot_polling() -> None:
    global _family_bot_instance
    if not FAMILY_BOT_TOKEN:
        logger.warning("⚠️ FAMILY_BOT_TOKEN bo'sh — Oilaviy Vasiylik boti o'chirilgan.")
        return

    _family_bot_instance = Bot(
        token=FAMILY_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    family_dp = Dispatcher(storage=MemoryStorage())
    family_dp.include_router(family_router)

    try:
        info = await _family_bot_instance.get_me()
        logger.info(f"🛡️ OILA BOTI ISHGA TUSHDI: @{info.username} ({info.first_name})")
        await family_dp.start_polling(_family_bot_instance, handle_signals=False)
    except Exception as e:
        logger.error(f"❌ Oila boti polling xatoligi: {e}")
