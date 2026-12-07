"""
Shifo Vaqti — Telethon User-Client Agent (/api/tg/*)
Foydalanuvchi o'z Telegram raqamini bir marta kod bilan ulasa:
- Istalgan kontakt/chatdan oxirgi xabarlarni o'qiydi
- Istalgan insonga matn, Madina AI ovozli xabar (voice note), rasm yoki hujjat yuboradi
"""

import asyncio
import base64
import io
import json
import logging
import os
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from aiohttp import web

try:
    import edge_tts
except Exception:
    edge_tts = None

try:
    from telethon import TelegramClient
    from telethon.errors import SessionPasswordNeededError
    from telethon.sessions import StringSession
except Exception:
    TelegramClient = None
    SessionPasswordNeededError = Exception
    StringSession = None

logger = logging.getLogger("ShifoVaqtiTelegramUserAgent")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSIONS_FILE = os.path.join(BASE_DIR, "tg_user_sessions.json")

_lock = asyncio.Lock()
_pending_clients: Dict[str, Dict[str, Any]] = {}


def _default_api_creds() -> Tuple[int, str]:
    raw_id = os.getenv("TG_API_ID", "").strip()
    raw_hash = os.getenv("TG_API_HASH", "").strip()
    try:
        api_id = int(raw_id) if raw_id else 0
    except ValueError:
        api_id = 0
    return api_id, raw_hash


def _load_sessions() -> Dict[str, Dict[str, Any]]:
    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception as e:
            logger.error(f"tg_user_sessions.json o'qishda xatolik: {e}")
    return {}


def _save_sessions(data: Dict[str, Dict[str, Any]]) -> None:
    try:
        with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"tg_user_sessions.json saqlashda xatolik: {e}")


def _resolve_creds(payload: Dict[str, Any], saved: Optional[Dict[str, Any]] = None) -> Tuple[int, str]:
    env_id, env_hash = _default_api_creds()
    req_id = payload.get("api_id")
    req_hash = str(payload.get("api_hash") or "").strip()
    try:
        parsed_req_id = int(str(req_id).strip()) if req_id not in (None, "") else 0
    except ValueError:
        parsed_req_id = 0

    if parsed_req_id > 0 and req_hash:
        return parsed_req_id, req_hash
    if saved:
        try:
            sid = int(saved.get("api_id") or 0)
            shash = str(saved.get("api_hash") or "").strip()
            if sid > 0 and shash:
                return sid, shash
        except Exception:
            pass
    return env_id, env_hash


def _normalize_text(s: str) -> str:
    return (
        (s or "")
        .lower()
        .replace("ʻ", "'")
        .replace("ʼ", "'")
        .replace("’", "'")
        .strip()
    )


async def _with_connected_client(session_key: str):
    if TelegramClient is None or StringSession is None:
        return None, "TELETHON_NOT_INSTALLED"
    sessions = _load_sessions()
    entry = sessions.get(session_key)
    if not entry or not entry.get("session_string"):
        return None, "NOT_AUTHORIZED"
    api_id, api_hash = _resolve_creds({}, entry)
    if api_id <= 0 or not api_hash:
        return None, "MISSING_TG_API_CREDENTIALS"

    client = TelegramClient(StringSession(entry["session_string"]), api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        await client.disconnect()
        return None, "NOT_AUTHORIZED"
    return client, None


async def api_tg_status_handler(request: web.Request) -> web.Response:
    if TelegramClient is None:
        return web.json_response({"success": False, "error": "TELETHON_NOT_INSTALLED"}, status=503)

    session_key = str(request.query.get("session_key", "default")).strip() or "default"
    env_id, env_hash = _default_api_creds()
    sessions = _load_sessions()
    entry = sessions.get(session_key)
    has_creds = (env_id > 0 and bool(env_hash)) or bool(entry and entry.get("api_id") and entry.get("api_hash"))

    if not entry or not entry.get("session_string"):
        return web.json_response({
            "success": True,
            "has_server_api_keys": (env_id > 0 and bool(env_hash)),
            "has_api_keys": has_creds,
            "authorized": False,
        })

    return web.json_response({
        "success": True,
        "has_server_api_keys": (env_id > 0 and bool(env_hash)),
        "has_api_keys": has_creds,
        "authorized": True,
        "phone": entry.get("phone", ""),
        "name": entry.get("name", ""),
        "username": entry.get("username", ""),
    })


async def api_tg_auth_start_handler(request: web.Request) -> web.Response:
    if TelegramClient is None or StringSession is None:
        return web.json_response({"success": False, "error": "TELETHON_NOT_INSTALLED"}, status=503)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    phone = str(payload.get("phone") or "").strip().replace(" ", "")
    if not phone:
        return web.json_response({"success": False, "error": "PHONE_REQUIRED"}, status=400)
    if not phone.startswith("+"):
        phone = "+" + phone

    api_id, api_hash = _resolve_creds(payload, _load_sessions().get(session_key))
    if api_id <= 0 or not api_hash:
        return web.json_response({
            "success": False,
            "error": "MISSING_TG_API_CREDENTIALS",
            "message": "my.telegram.org dan API ID va API Hash kiriting yoki serverda TG_API_ID/TG_API_HASH sozlang.",
        }, status=400)

    async with _lock:
        old = _pending_clients.pop(session_key, None)
        if old and old.get("client"):
            try:
                await old["client"].disconnect()
            except Exception:
                pass

        client = TelegramClient(StringSession(), api_id, api_hash)
        try:
            await client.connect()
            sent = await client.send_code_request(phone)
            _pending_clients[session_key] = {
                "client": client,
                "phone": phone,
                "phone_code_hash": sent.phone_code_hash,
                "api_id": api_id,
                "api_hash": api_hash,
            }
            return web.json_response({
                "success": True,
                "phone_code_hash": sent.phone_code_hash,
                "message": "Telegram tasdiqlash kodi yuborildi.",
            })
        except Exception as e:
            try:
                await client.disconnect()
            except Exception:
                pass
            logger.error(f"TG auth start xatosi: {e}")
            return web.json_response({"success": False, "error": str(e)}, status=400)


async def api_tg_auth_verify_handler(request: web.Request) -> web.Response:
    if TelegramClient is None or StringSession is None:
        return web.json_response({"success": False, "error": "TELETHON_NOT_INSTALLED"}, status=503)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    code = str(payload.get("code") or "").strip()
    password = str(payload.get("password") or "").strip()

    async with _lock:
        pending = _pending_clients.get(session_key)
        if not pending:
            return web.json_response({"success": False, "error": "AUTH_NOT_STARTED"}, status=400)
        client: TelegramClient = pending["client"]
        phone = pending["phone"]
        phone_code_hash = pending["phone_code_hash"]

        try:
            if not client.is_connected():
                await client.connect()
            try:
                if code:
                    await client.sign_in(phone=phone, code=code, phone_code_hash=phone_code_hash)
                elif password:
                    await client.sign_in(password=password)
                else:
                    return web.json_response({"success": False, "error": "CODE_REQUIRED"}, status=400)
            except SessionPasswordNeededError:
                if not password:
                    return web.json_response({
                        "success": False,
                        "needs_password": True,
                        "error": "2FA_PASSWORD_REQUIRED",
                    }, status=401)
                await client.sign_in(password=password)

            me = await client.get_me()
            session_str = client.session.save()
            sessions = _load_sessions()
            sessions[session_key] = {
                "session_string": session_str,
                "phone": phone,
                "name": f"{me.first_name or ''} {me.last_name or ''}".strip(),
                "username": me.username or "",
                "api_id": pending["api_id"],
                "api_hash": pending["api_hash"],
            }
            _save_sessions(sessions)
            _pending_clients.pop(session_key, None)
            await client.disconnect()

            return web.json_response({
                "success": True,
                "authorized": True,
                "name": sessions[session_key]["name"],
                "username": sessions[session_key]["username"],
            })
        except Exception as e:
            logger.error(f"TG auth verify xatosi: {e}")
            return web.json_response({"success": False, "error": str(e)}, status=400)


async def api_tg_auth_logout_handler(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    session_key = str(payload.get("session_key") or "default").strip() or "default"
    sessions = _load_sessions()
    sessions.pop(session_key, None)
    _save_sessions(sessions)
    return web.json_response({"success": True})


async def _find_dialog_entity(client: "TelegramClient", recipient: str):
    target_norm = _normalize_text(recipient)
    if not target_norm:
        return None, ""

    if target_norm.startswith("@") or target_norm.startswith("+"):
        try:
            ent = await client.get_entity(recipient.strip())
            title = getattr(ent, "first_name", None) or getattr(ent, "title", None) or recipient
            return ent, str(title)
        except Exception:
            pass

    best_entity = None
    best_title = ""
    best_score = 0

    async for dialog in client.iter_dialogs(limit=60):
        title = str(dialog.name or "")
        title_norm = _normalize_text(title)
        username = _normalize_text(getattr(dialog.entity, "username", "") or "")
        phone = str(getattr(dialog.entity, "phone", "") or "")

        score = 0
        if target_norm == title_norm or (username and target_norm == username):
            score = 100
        elif target_norm in title_norm or (username and target_norm in username):
            score = 75
        elif phone and target_norm.lstrip("+") in phone:
            score = 80
        else:
            words = [w for w in target_norm.split() if len(w) >= 3]
            if words and all(w in title_norm for w in words):
                score = 60

        if score > best_score:
            best_score = score
            best_entity = dialog.entity
            best_title = title
            if score == 100:
                break

    if best_entity is None and (target_norm.isdigit() or (len(target_norm) >= 4 and " " not in target_norm)):
        try:
            ent = await client.get_entity(recipient.strip())
            title = getattr(ent, "first_name", None) or getattr(ent, "title", None) or recipient
            return ent, str(title)
        except Exception:
            pass

    return best_entity, best_title


async def api_tg_read_messages_handler(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    query_name = str(payload.get("query_name") or "").strip()
    limit = min(int(payload.get("limit") or 5), 10)

    client, err = await _with_connected_client(session_key)
    if err or client is None:
        return web.json_response({"success": False, "needs_auth": True, "error": err}, status=401)

    try:
        items: List[Dict[str, Any]] = []
        if query_name:
            entity, resolved_title = await _find_dialog_entity(client, query_name)
            if entity is None:
                return web.json_response({
                    "success": True,
                    "resolved_chat": "",
                    "messages": [],
                    "summary_uz": f"Telegramda '{query_name}' nomli suhbat topilmadi.",
                })

            async for msg in client.iter_messages(entity, limit=limit):
                txt = (msg.message or "").strip()
                if not txt:
                    if msg.voice:
                        txt = "[Ovozli xabar]"
                    elif msg.photo:
                        txt = "[Rasm]"
                    elif msg.document:
                        txt = "[Fayl]"
                if not txt:
                    continue
                sender_obj = await msg.get_sender()
                sender_name = getattr(sender_obj, "first_name", None) or getattr(sender_obj, "title", None) or resolved_title
                items.append({
                    "sender": "Siz" if msg.out else str(sender_name),
                    "chat_title": resolved_title,
                    "text": txt[:260],
                    "outgoing": bool(msg.out),
                    "date": msg.date.isoformat() if msg.date else "",
                })
        else:
            # Oxirgi o'qilmagan yoki eng yangi kiruvchi suhbatlardan o'qish
            async for dialog in client.iter_dialogs(limit=15):
                if dialog.unread_count > 0 or len(items) < 3:
                    top_msg = dialog.message
                    if top_msg and not top_msg.out:
                        txt = (top_msg.message or "[Media xabar]").strip()
                        items.append({
                            "sender": str(dialog.name or "Kontakt"),
                            "chat_title": str(dialog.name or ""),
                            "text": txt[:240],
                            "outgoing": False,
                            "unread": int(dialog.unread_count or 0),
                            "date": top_msg.date.isoformat() if top_msg.date else "",
                        })
                if len(items) >= limit:
                    break

        return web.json_response({
            "success": True,
            "messages": items,
        })
    except Exception as e:
        logger.error(f"TG read xatosi: {e}")
        return web.json_response({"success": False, "error": str(e)}, status=500)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def api_tg_send_message_handler(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    recipient = str(payload.get("recipient") or "").strip()
    text = str(payload.get("text") or "").strip()
    voice_note = bool(payload.get("voice_note", False))
    media_b64 = str(payload.get("media_base64") or "").strip()
    media_name = str(payload.get("media_name") or "shifo_fayl.bin").strip()

    if not recipient:
        return web.json_response({"success": False, "error": "RECIPIENT_REQUIRED"}, status=400)
    if not text and not media_b64:
        return web.json_response({"success": False, "error": "EMPTY_MESSAGE"}, status=400)

    client, err = await _with_connected_client(session_key)
    if err or client is None:
        return web.json_response({"success": False, "needs_auth": True, "error": err}, status=401)

    try:
        entity, resolved_title = await _find_dialog_entity(client, recipient)
        if entity is None:
            return web.json_response({
                "success": False,
                "error": "RECIPIENT_NOT_FOUND",
                "message": f"Telegramda '{recipient}' topilmadi.",
            }, status=404)

        if voice_note and text and edge_tts is not None:
            buf = bytearray()
            communicate = edge_tts.Communicate(text[:900], voice="uz-UZ-MadinaNeural")
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    buf.extend(chunk["data"])
            if len(buf) > 512:
                with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                    tf.write(bytes(buf))
                    tmp_path = tf.name
                try:
                    await client.send_file(entity, tmp_path, voice_note=True, caption="")
                    return web.json_response({
                        "success": True,
                        "recipient_title": resolved_title,
                        "mode": "voice",
                    })
                finally:
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass

        if media_b64:
            raw_bytes = base64.b64decode(media_b64)
            bio = io.BytesIO(raw_bytes)
            bio.name = media_name
            await client.send_file(entity, bio, caption=text, voice_note=voice_note)
            return web.json_response({
                "success": True,
                "recipient_title": resolved_title,
                "mode": "media",
            })

        await client.send_message(entity, text)
        return web.json_response({
            "success": True,
            "recipient_title": resolved_title,
            "mode": "text",
        })
    except Exception as e:
        logger.error(f"TG send xatosi: {e}")
        return web.json_response({"success": False, "error": str(e)}, status=500)
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass
