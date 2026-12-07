"""
Shifo Vaqti — Xavfsiz Gemini 2.5 Bulut Proksi (/ai/consult & /ai/vision)
- Android ilova ichida ochiq API kalit saqlamaslik uchun barcha Gemini so'rovlari
  Render serveridagi GEMINI_API_KEY orqali xavfsiz yo'naltiriladi.
- Internet yoki server kaliti bo'lmagan holatda aniq 503 qaytaradi (ilova 0.05s da
  17 872 talik oflayn ICD-11 bazasiga tushadi).
"""

import hashlib
import logging
import os
import re
import time
from collections import OrderedDict, defaultdict
from typing import Dict, List

import aiohttp
from aiohttp import web

try:
    import edge_tts
except Exception:  # pragma: no cover
    edge_tts = None

logger = logging.getLogger("ShifoVaqtiAIProxy")

GEMINI_API_PREFIX = "https://generativelanguage.googleapis.com/v1beta/models/"
PRIMARY_MODEL = "gemini-3.5-flash-lite"
FALLBACK_MODEL = "gemini-flash-latest"
DEFAULT_MADINA_VOICE = "uz-UZ-MadinaNeural"

_TTS_CACHE_MAX = 64
_tts_cache: "OrderedDict[str, bytes]" = OrderedDict()

# Oddiy DDoS/spam himoyasi: bir IP dan daqiqasiga maks 45 ta so'rov
RATE_WINDOW_SEC = 60.0
RATE_MAX_REQ = 45
_ip_hits: Dict[str, List[float]] = defaultdict(list)


def _get_gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def is_ai_proxy_configured() -> bool:
    return bool(_get_gemini_key())


def _check_rate_limit(request: web.Request) -> bool:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    client_ip = forwarded or (request.remote or "unknown")
    now = time.time()
    recent = [t for t in _ip_hits[client_ip] if now - t < RATE_WINDOW_SEC]
    if len(recent) >= RATE_MAX_REQ:
        _ip_hits[client_ip] = recent
        return False
    recent.append(now)
    _ip_hits[client_ip] = recent
    return True


async def _forward_to_gemini(payload: dict, timeout_sec: float) -> web.Response:
    api_key = _get_gemini_key()
    if not api_key:
        return web.json_response(
            {
                "success": False,
                "error": "SERVER_GEMINI_KEY_NOT_CONFIGURED",
                "message": "Render serverida GEMINI_API_KEY sozlanmagan.",
            },
            status=503,
        )

    # Xavfsiz standart sozlamalarni tekshirish
    if not isinstance(payload, dict) or "contents" not in payload:
        return web.json_response(
            {"success": False, "error": "INVALID_PAYLOAD"},
            status=400,
        )

    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for model in (PRIMARY_MODEL, FALLBACK_MODEL):
            url = f"{GEMINI_API_PREFIX}{model}:generateContent?key={api_key}"
            try:
                async with session.post(url, json=payload) as resp:
                    raw_text = await resp.text()
                    if resp.status == 200:
                        return web.Response(
                            text=raw_text,
                            status=200,
                            content_type="application/json",
                        )
                    # Model topilmasa yoki vaqtinchalik yuklama bo'lsa zaxira modelga o'tamiz
                    if resp.status in (400, 404, 429, 500, 502, 503) and model == PRIMARY_MODEL:
                        logger.warning(f"Gemini {model} HTTP {resp.status}, zaxira {FALLBACK_MODEL} sinab ko'rilmoqda")
                        continue
                    logger.error(f"Gemini proksi HTTP {resp.status}: {raw_text[:200]}")
                    return web.Response(
                        text=raw_text,
                        status=resp.status,
                        content_type="application/json",
                    )
            except Exception as e:
                if model == PRIMARY_MODEL:
                    logger.warning(f"Gemini {model} xatosi ({e}), {FALLBACK_MODEL} ga o'tilmoqda")
                    continue
                logger.error(f"Gemini proksi tarmoq xatosi: {e}")
                return web.json_response(
                    {"success": False, "error": "UPSTREAM_UNREACHABLE", "detail": str(e)},
                    status=502,
                )

    return web.json_response({"success": False, "error": "GEMINI_FAILED"}, status=502)


async def api_ai_consult_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)
    return await _forward_to_gemini(payload, timeout_sec=22.0)


async def api_ai_vision_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)
    return await _forward_to_gemini(payload, timeout_sec=30.0)


def _clean_text_for_madina_tts(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    if not txt:
        return ""
    txt = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27BF]+", " ", txt)
    txt = txt.replace("**", "").replace("__", "").replace("`", "").replace("#", "")
    txt = txt.replace("*", " ").replace("•", ", ")
    txt = txt.replace("ʻ", "'").replace("ʼ", "'").replace("’", "'")
    txt = re.sub(r"mm\s*sim\.?\s*ust\.?", "millimetr simob ustuni", txt, flags=re.IGNORECASE)
    txt = re.sub(r"(\d+)\s*/\s*(\d+)", r"\1 ga \2", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > 1000:
        cut = txt[:1000].rsplit(" ", 1)[0].strip()
        txt = cut or txt[:1000]
    return txt


async def api_ai_tts_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    if edge_tts is None:
        return web.json_response({"success": False, "error": "EDGE_TTS_NOT_INSTALLED"}, status=503)

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    clean_text = _clean_text_for_madina_tts(payload.get("text", ""))
    if not clean_text:
        return web.json_response({"success": False, "error": "EMPTY_TEXT"}, status=400)

    voice = str(payload.get("voice") or DEFAULT_MADINA_VOICE).strip() or DEFAULT_MADINA_VOICE
    rate = str(payload.get("rate") or "+0%").strip() or "+0%"

    cache_key = hashlib.sha256(f"{voice}|{rate}|{clean_text}".encode("utf-8")).hexdigest()
    cached = _tts_cache.get(cache_key)
    if cached:
        _tts_cache.move_to_end(cache_key)
        return web.Response(body=cached, status=200, content_type="audio/mpeg")

    try:
        chunks = bytearray()
        communicate = edge_tts.Communicate(clean_text, voice=voice, rate=rate)
        async for chunk in communicate.stream():
            if chunk.get("type") == "audio":
                data = chunk.get("data")
                if data:
                    chunks.extend(data)
        audio_bytes = bytes(chunks)
        if not audio_bytes:
            return web.json_response({"success": False, "error": "EMPTY_AUDIO"}, status=502)

        _tts_cache[cache_key] = audio_bytes
        if len(_tts_cache) > _TTS_CACHE_MAX:
            _tts_cache.popitem(last=False)

        return web.Response(body=audio_bytes, status=200, content_type="audio/mpeg")
    except Exception as e:
        logger.error(f"Madina Neural TTS xatosi: {e}")
        return web.json_response({"success": False, "error": "TTS_FAILED", "detail": str(e)}, status=502)
