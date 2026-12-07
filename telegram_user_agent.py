"""
Shifo Vaqti — Telethon User-Client Agent (/api/tg/*)
Foydalanuvchi o'z Telegram raqamini bir marta kod bilan ulasa:
- Istalgan kontakt/chatdan oxirgi xabarlarni o'qiydi
- Istalgan insonga matn, Madina AI ovozli xabar (voice note), rasm yoki hujjat yuboradi
"""

import asyncio
import base64
import difflib
import io
import json
import logging
import os
import re
import sqlite3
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
    from telethon.tl.functions.contacts import GetContactsRequest, SearchRequest
except Exception:
    TelegramClient = None
    SessionPasswordNeededError = Exception
    StringSession = None
    GetContactsRequest = None
    SearchRequest = None

logger = logging.getLogger("ShifoVaqtiTelegramUserAgent")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSIONS_FILE = os.path.join(BASE_DIR, "tg_user_sessions.json")
SQLITE_DB_FILE = os.path.join(BASE_DIR, "shifo_cloud_state.db")


def _db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(SQLITE_DB_FILE, timeout=10)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS kv_store (namespace TEXT NOT NULL, k TEXT NOT NULL, v TEXT NOT NULL, updated_at INTEGER NOT NULL, PRIMARY KEY(namespace, k))"
    )
    return conn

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
    merged: Dict[str, Dict[str, Any]] = {}
    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    merged.update(data)
        except Exception as e:
            logger.error(f"tg_user_sessions.json o'qishda xatolik: {e}")
    try:
        with _db_conn() as conn:
            for k, v in conn.execute("SELECT k, v FROM kv_store WHERE namespace='tg_sessions'").fetchall():
                obj = json.loads(v)
                if isinstance(obj, dict):
                    merged[k] = obj
    except Exception as e:
        logger.error(f"SQLite sessiyalarini o'qishda xatolik: {e}")
    return merged


def _save_sessions(data: Dict[str, Dict[str, Any]]) -> None:
    try:
        with open(SESSIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.error(f"tg_user_sessions.json saqlashda xatolik: {e}")
    try:
        import time
        now = int(time.time())
        with _db_conn() as conn:
            for k, obj in data.items():
                conn.execute(
                    "INSERT OR REPLACE INTO kv_store(namespace, k, v, updated_at) VALUES('tg_sessions', ?, ?, ?)",
                    (str(k), json.dumps(obj, ensure_ascii=False), now),
                )
            conn.commit()
    except Exception as e:
        logger.error(f"SQLite sessiyasini saqlashda xatolik: {e}")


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


_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo",
    "ж": "j", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya",
    "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}


def _normalize_text(s: str) -> str:
    lower = (s or "").lower()
    trans = "".join(_CYR_TO_LAT.get(ch, ch) for ch in lower)
    trans = trans.replace("ʻ", "").replace("ʼ", "").replace("’", "").replace("'", "").replace("`", "")
    trans = re.sub(r"\s+", " ", trans).strip()
    return trans


async def _with_connected_client(
    session_key: str,
    fallback_session: str = "",
    fallback_api_id: int = 0,
    fallback_api_hash: str = "",
):
    if TelegramClient is None or StringSession is None:
        return None, "TELETHON_NOT_INSTALLED"
    sessions = _load_sessions()
    entry = sessions.get(session_key)
    if (not entry or not entry.get("session_string")) and fallback_session.strip():
        env_id, env_hash = _default_api_creds()
        use_id = fallback_api_id if fallback_api_id > 0 else env_id
        use_hash = fallback_api_hash.strip() or env_hash
        if use_id > 0 and use_hash:
            entry = {
                "session_string": fallback_session.strip(),
                "api_id": use_id,
                "api_hash": use_hash,
            }
            sessions[session_key] = entry
            _save_sessions(sessions)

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
                "session_string": session_str,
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


async def _find_dialog_entity(client: "TelegramClient", recipient: str, phone_hint: str = ""):
    target_norm = _normalize_text(recipient)
    digits_hint = "".join(c for c in (phone_hint or "") if c.isdigit())
    digits_tail = digits_hint[-9:] if len(digits_hint) >= 9 else digits_hint

    if not target_norm and not digits_tail:
        return None, ""

    # 0. Telefon raqam yoki @username bo'yicha to'g'ridan-to'g'ri qidirish
    for direct in [phone_hint.strip(), recipient.strip()]:
        if direct and (direct.startswith("@") or direct.startswith("+") or direct.replace(" ", "").isdigit()):
            try:
                ent = await client.get_entity(direct)
                title = getattr(ent, "first_name", None) or getattr(ent, "title", None) or direct
                return ent, str(title)
            except Exception:
                pass

    best_entity = None
    best_title = ""
    best_score = 0

    def _score_candidate(title: str, username: str, phone: str) -> int:
        title_norm = _normalize_text(title)
        uname_norm = _normalize_text(username)
        phone_digits = "".join(c for c in (phone or "") if c.isdigit())
        if digits_tail and phone_digits and phone_digits.endswith(digits_tail):
            return 110
        if target_norm and (target_norm == title_norm or (uname_norm and target_norm == uname_norm)):
            return 100
        if target_norm and (target_norm in title_norm or (uname_norm and target_norm in uname_norm)):
            return 85
        words = [w for w in target_norm.split() if len(w) >= 2]
        if words and all(w in title_norm for w in words):
            return 78
        if target_norm and title_norm:
            sim = difflib.SequenceMatcher(None, target_norm, title_norm).ratio()
            first_word = title_norm.split(" ", 1)[0]
            sim_first = difflib.SequenceMatcher(None, target_norm, first_word).ratio()
            best_sim = max(sim, sim_first)
            if best_sim >= 0.72:
                return int(50 + best_sim * 30)
        return 0

    # 1. Oxirgi suhbatlar (Dialogs — kengaytirilgan 200 ta)
    async for dialog in client.iter_dialogs(limit=200):
        title = str(dialog.name or "")
        username = getattr(dialog.entity, "username", "") or ""
        phone = getattr(dialog.entity, "phone", "") or ""
        score = _score_candidate(title, username, phone)
        if score > best_score:
            best_score = score
            best_entity = dialog.entity
            best_title = title
            if score >= 100:
                return best_entity, best_title

    # 2. Telegram Kontaktlar ro'yxati (GetContactsRequest)
    if GetContactsRequest is not None:
        try:
            res = await client(GetContactsRequest(hash=0))
            for u in getattr(res, "users", []) or []:
                full_name = f"{getattr(u, 'first_name', '') or ''} {getattr(u, 'last_name', '') or ''}".strip()
                uname = getattr(u, "username", "") or ""
                phone = getattr(u, "phone", "") or ""
                score = _score_candidate(full_name, uname, phone)
                if score > best_score:
                    best_score = score
                    best_entity = u
                    best_title = full_name or uname or phone
                    if score >= 100:
                        return best_entity, best_title
        except Exception as e:
            logger.warning(f"GetContactsRequest xatosi: {e}")

    # 3. Telegram global qidiruv (SearchRequest)
    if best_entity is None and SearchRequest is not None and len(target_norm) >= 3:
        try:
            sres = await client(SearchRequest(q=recipient.strip(), limit=6))
            for u in getattr(sres, "users", []) or []:
                full_name = f"{getattr(u, 'first_name', '') or ''} {getattr(u, 'last_name', '') or ''}".strip()
                uname = getattr(u, "username", "") or ""
                score = _score_candidate(full_name, uname, getattr(u, "phone", "") or "")
                if score > best_score:
                    best_score = score
                    best_entity = u
                    best_title = full_name or uname
        except Exception as e:
            logger.warning(f"SearchRequest xatosi: {e}")

    return best_entity, best_title


async def api_tg_read_messages_handler(request: web.Request) -> web.Response:
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    query_name = str(payload.get("query_name") or "").strip()
    phone_hint = str(payload.get("phone_hint") or "").strip()
    limit = min(int(payload.get("limit") or 5), 10)
    fb_sess = str(payload.get("session_string") or "").strip()
    fb_id = int(str(payload.get("api_id") or 0).strip() or 0) if str(payload.get("api_id") or "").strip().isdigit() else 0
    fb_hash = str(payload.get("api_hash") or "").strip()

    client, err = await _with_connected_client(session_key, fb_sess, fb_id, fb_hash)
    if err or client is None:
        return web.json_response({"success": False, "needs_auth": True, "error": err}, status=401)

    try:
        items: List[Dict[str, Any]] = []
        if query_name or phone_hint:
            entity, resolved_title = await _find_dialog_entity(client, query_name, phone_hint)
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
    phone_hint = str(payload.get("phone_hint") or "").strip()
    text = str(payload.get("text") or "").strip()
    voice_note = bool(payload.get("voice_note", False))
    media_b64 = str(payload.get("media_base64") or "").strip()
    media_name = str(payload.get("media_name") or "shifo_fayl.bin").strip()
    fb_sess = str(payload.get("session_string") or "").strip()
    fb_id = int(str(payload.get("api_id") or 0).strip() or 0) if str(payload.get("api_id") or "").strip().isdigit() else 0
    fb_hash = str(payload.get("api_hash") or "").strip()

    if not recipient and not phone_hint:
        return web.json_response({"success": False, "error": "RECIPIENT_REQUIRED"}, status=400)
    if not text and not media_b64:
        return web.json_response({"success": False, "error": "EMPTY_MESSAGE"}, status=400)

    client, err = await _with_connected_client(session_key, fb_sess, fb_id, fb_hash)
    if err or client is None:
        return web.json_response({"success": False, "needs_auth": True, "error": err}, status=401)

    try:
        entity, resolved_title = await _find_dialog_entity(client, recipient, phone_hint)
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


async def api_memory_sync_handler(request: web.Request) -> web.Response:
    """Shaxsiy AI xotira (dadam/onam/uy/ish/sozlamalar) ni SQLite da saqlash va tiklash."""
    import time
    if request.method == "GET":
        session_key = str(request.query.get("session_key") or "default").strip() or "default"
        try:
            with _db_conn() as conn:
                row = conn.execute(
                    "SELECT v FROM kv_store WHERE namespace='personal_memory' AND k=?",
                    (session_key,),
                ).fetchone()
            facts = json.loads(row[0]) if row else {}
            return web.json_response({"success": True, "facts": facts if isinstance(facts, dict) else {}})
        except Exception as e:
            return web.json_response({"success": False, "error": str(e)}, status=500)

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    session_key = str(payload.get("session_key") or "default").strip() or "default"
    facts = payload.get("facts")
    if not isinstance(facts, dict):
        return web.json_response({"success": False, "error": "FACTS_DICT_REQUIRED"}, status=400)

    try:
        clean_facts = {str(k)[:120]: str(v)[:400] for k, v in facts.items() if str(k).strip() and str(v).strip()}
        with _db_conn() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO kv_store(namespace, k, v, updated_at) VALUES('personal_memory', ?, ?, ?)",
                (session_key, json.dumps(clean_facts, ensure_ascii=False), int(time.time())),
            )
            conn.commit()
        return web.json_response({"success": True, "count": len(clean_facts), "facts": clean_facts})
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, status=500)
