"""
Shifo Vaqti — Xavfsiz Multi-AI Bulut Proksi (/ai/consult, /ai/vision, /ai/stt, /ai/tts)
- Gemini (GEMINI_API_KEY) + Groq (GROQ_API_KEY: Whisper Large v3 Turbo + Llama 3.3 70B)
- Android ilova ichida ochiq API kalit saqlamaslik uchun kalitlar Render Environment Variables dan olinadi.
"""

import base64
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

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_LLM_MODEL = "llama-3.3-70b-versatile"
GROQ_STT_MODEL = "whisper-large-v3-turbo"

DEFAULT_MADINA_VOICE = "uz-UZ-MadinaNeural"

_TTS_CACHE_MAX = 64
_tts_cache: "OrderedDict[str, bytes]" = OrderedDict()

# Oddiy DDoS/spam himoyasi: bir IP dan daqiqasiga maks 45 ta so'rov
RATE_WINDOW_SEC = 60.0
RATE_MAX_REQ = 45
_ip_hits: Dict[str, List[float]] = defaultdict(list)


def _get_gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def _get_groq_key() -> str:
    return os.getenv("GROQ_API_KEY", "").strip()


def is_ai_proxy_configured() -> bool:
    return bool(_get_gemini_key() or _get_groq_key())


def is_groq_proxy_configured() -> bool:
    return bool(_get_groq_key())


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


def _gemini_payload_to_openai_messages(payload: dict) -> list:
    messages = []
    sys_inst = payload.get("system_instruction") or payload.get("systemInstruction")
    if isinstance(sys_inst, dict):
        sys_parts = sys_inst.get("parts") or []
        sys_texts = [p.get("text", "") for p in sys_parts if isinstance(p, dict) and p.get("text")]
        if sys_texts:
            messages.append({"role": "system", "content": "\n".join(sys_texts)})

    for item in payload.get("contents") or []:
        if not isinstance(item, dict):
            continue
        raw_role = str(item.get("role") or "user").lower()
        role = "assistant" if raw_role == "model" else "user"
        parts = item.get("parts") or []
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
        if texts:
            messages.append({"role": role, "content": "\n".join(texts)})
    return messages


async def _forward_to_groq_llm(payload: dict, timeout_sec: float) -> web.Response:
    groq_key = _get_groq_key()
    if not groq_key:
        return web.json_response({"success": False, "error": "GROQ_KEY_NOT_CONFIGURED"}, status=503)

    messages = _gemini_payload_to_openai_messages(payload)
    if not messages:
        return web.json_response({"success": False, "error": "EMPTY_MESSAGES"}, status=400)

    gen_cfg = payload.get("generationConfig") or {}
    groq_payload = {
        "model": GROQ_LLM_MODEL,
        "messages": messages,
        "temperature": float(gen_cfg.get("temperature", 0.25)),
        "max_tokens": int(gen_cfg.get("maxOutputTokens", 700)),
    }
    headers = {
        "Authorization": f"Bearer {groq_key}",
        "Content-Type": "application/json",
    }

    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(GROQ_CHAT_URL, json=groq_payload, headers=headers) as resp:
                if resp.status != 200:
                    err_txt = await resp.text()
                    logger.warning(f"Groq LLM HTTP {resp.status}: {err_txt[:200]}")
                    return web.Response(text=err_txt, status=resp.status, content_type="application/json")
                data = await resp.json()
                text_out = ""
                choices = data.get("choices") or []
                if choices:
                    text_out = (choices[0].get("message") or {}).get("content", "")
                gemini_wrapped = {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": text_out}],
                                "role": "model",
                            }
                        }
                    ],
                    "provider": GROQ_LLM_MODEL,
                }
                return web.json_response(gemini_wrapped, status=200)
    except Exception as e:
        logger.error(f"Groq LLM tarmoq xatosi: {e}")
        return web.json_response({"success": False, "error": "GROQ_UNREACHABLE", "detail": str(e)}, status=502)


async def _forward_to_gemini(payload: dict, timeout_sec: float, allow_groq_fallback: bool = True) -> web.Response:
    if not isinstance(payload, dict) or "contents" not in payload:
        return web.json_response(
            {"success": False, "error": "INVALID_PAYLOAD"},
            status=400,
        )

    api_key = _get_gemini_key()
    if api_key:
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
                        if resp.status in (400, 404, 429, 500, 502, 503) and model == PRIMARY_MODEL:
                            logger.warning(f"Gemini {model} HTTP {resp.status}, zaxira {FALLBACK_MODEL} sinab ko'rilmoqda")
                            continue
                        logger.error(f"Gemini proksi HTTP {resp.status}: {raw_text[:200]}")
                        if allow_groq_fallback and _get_groq_key():
                            break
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
                    if allow_groq_fallback and _get_groq_key():
                        break
                    return web.json_response(
                        {"success": False, "error": "UPSTREAM_UNREACHABLE", "detail": str(e)},
                        status=502,
                    )

    if allow_groq_fallback and _get_groq_key():
        return await _forward_to_groq_llm(payload, timeout_sec=timeout_sec)

    return web.json_response(
        {
            "success": False,
            "error": "SERVER_AI_KEYS_NOT_CONFIGURED",
            "message": "Render serverida GEMINI_API_KEY yoki GROQ_API_KEY sozlanmagan.",
        },
        status=503,
    )


async def api_ai_consult_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)
    return await _forward_to_gemini(payload, timeout_sec=22.0, allow_groq_fallback=True)


async def api_ai_vision_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)
    return await _forward_to_gemini(payload, timeout_sec=30.0, allow_groq_fallback=False)


async def api_ai_stt_handler(request: web.Request) -> web.Response:
    if not _check_rate_limit(request):
        return web.json_response({"success": False, "error": "RATE_LIMITED"}, status=429)
    groq_key = _get_groq_key()
    if not groq_key:
        return web.json_response({"success": False, "error": "GROQ_KEY_NOT_CONFIGURED"}, status=503)

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_JSON"}, status=400)

    audio_b64 = str(payload.get("audio_base64") or "").strip()
    if not audio_b64:
        return web.json_response({"success": False, "error": "EMPTY_AUDIO"}, status=400)

    try:
        wav_bytes = base64.b64decode(audio_b64)
    except Exception:
        return web.json_response({"success": False, "error": "INVALID_BASE64"}, status=400)

    lang = str(payload.get("language") or "uz").strip()[:5] or "uz"
    prompt_hint = str(payload.get("prompt") or "").strip()

    form = aiohttp.FormData()
    form.add_field("file", wav_bytes, filename="speech.wav", content_type="audio/wav")
    form.add_field("model", GROQ_STT_MODEL)
    form.add_field("language", lang)
    if prompt_hint:
        form.add_field("prompt", prompt_hint[:400])
    form.add_field("response_format", "json")

    timeout = aiohttp.ClientTimeout(total=15.0)
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                GROQ_STT_URL,
                data=form,
                headers={"Authorization": f"Bearer {groq_key}"},
            ) as resp:
                if resp.status != 200:
                    err_txt = await resp.text()
                    logger.warning(f"Groq Whisper HTTP {resp.status}: {err_txt[:200]}")
                    return web.json_response({"success": False, "error": "GROQ_STT_FAILED", "status": resp.status}, status=resp.status)
                data = await resp.json()
                txt = str(data.get("text") or "").strip()
                return web.json_response({"success": True, "text": txt, "provider": GROQ_STT_MODEL}, status=200)
    except Exception as e:
        logger.error(f"Groq Whisper tarmoq xatosi: {e}")
        return web.json_response({"success": False, "error": "GROQ_STT_ERROR", "detail": str(e)}, status=502)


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
