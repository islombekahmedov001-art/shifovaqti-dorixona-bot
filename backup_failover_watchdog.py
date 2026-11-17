#!/usr/bin/env python3
"""
Shifo Vaqti — Mac Zaxira Serveri (Failover Watchdog)
Ushbu skript Mac kompyuteringizda fon rejimida turadi.
Asosiy bulut serverini doimiy kuzatib boradi:
- Agar Bulut serveri ishlab tursa -> Mac zaxirada (kutish rejimida) turadi.
- Agar Bulut serveri to'xtab qolsa -> Mac zaxira serveri DARHOL botni ishga tushiradi!
- Bulut qayta tiklansa -> Mac botni to'xtatib, yana kutish rejimiga qaytadi.
"""

import os
import sys
import time
import subprocess
import urllib.request
import urllib.error
import ssl
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - [Mac Zaxira Tizimi] - %(message)s"
)
logger = logging.getLogger("FailoverWatchdog")

DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON_BIN = os.path.join(DIR, "venv", "bin", "python3")
if not os.path.exists(PYTHON_BIN):
    PYTHON_BIN = sys.executable

BOT_SCRIPT = os.path.join(DIR, "bot.py")

# Asosiy Bulut server manzili (.env faylidan yoki sozlamadan olinadi)
PRIMARY_SERVER_URL = os.getenv("PRIMARY_SERVER_URL", "https://shifovaqti-dorixona-bot.onrender.com").rstrip("/")
CHECK_INTERVAL_SECONDS = 12

local_bot_process = None
ssl_ctx = ssl._create_unverified_context()


def is_primary_alive(url: str) -> bool:
    """Asosiy bulut serverining holatini tekshirish"""
    if not url or "onrender.com" not in url and not url.startswith("http"):
        return False
    
    check_url = f"{url}/api/subscribers"
    try:
        req = urllib.request.Request(
            check_url,
            headers={"User-Agent": "ShifoVaqti-Failover-Watchdog/1.0"}
        )
        with urllib.request.urlopen(req, timeout=5, context=ssl_ctx) as response:
            return response.status in (200, 204)
    except Exception:
        return False


def start_local_backup_bot():
    """Mac-da zaxira botni ishga tushirish"""
    global local_bot_process
    if local_bot_process is None or local_bot_process.poll() is not None:
        logger.warning("🚨 DIQQAT: Asosiy bulut serveri javob bermayapti!")
        logger.info("🔄 Zaxira rejim faollashmoqda: Mac-dagi mahalliy bot ishga tushirilmoqda...")
        local_bot_process = subprocess.Popen([PYTHON_BIN, BOT_SCRIPT], cwd=DIR)
        logger.info(f"✅ Mac zaxira boti ishga tushdi (PID: {local_bot_process.pid})")


def stop_local_backup_bot():
    """Mac zaxira botini to'xtatish (Asosiy server tiklanganda)"""
    global local_bot_process
    if local_bot_process is not None and local_bot_process.poll() is None:
        logger.info("🟢 Asosiy bulut serveri qayta tiklandi! Mac zaxira boti to'xtatilmoqda...")
        local_bot_process.terminate()
        try:
            local_bot_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            local_bot_process.kill()
        local_bot_process = None
        logger.info("💤 Mac zaxira tizimi kutish (Standby) rejimiga o'tdi.")


def main():
    logger.info("=" * 60)
    logger.info("🛡️ SHIFO VAQTI — MAC ZAXIRA FAILOVER TIZIMI ISHGA TUSHDI")
    logger.info(f"📍 Kuzatilayotgan Asosiy Server: {PRIMARY_SERVER_URL}")
    logger.info(f"⏱️ Tekshirish intervali: {CHECK_INTERVAL_SECONDS} soniya")
    logger.info("=" * 60)

    try:
        while True:
            alive = is_primary_alive(PRIMARY_SERVER_URL)
            if alive:
                stop_local_backup_bot()
            else:
                start_local_backup_bot()
            
            time.sleep(CHECK_INTERVAL_SECONDS)
    except KeyboardInterrupt:
        logger.info("To'xtatildi.")
        stop_local_backup_bot()


if __name__ == "__main__":
    main()
