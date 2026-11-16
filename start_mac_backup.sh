#!/bin/bash
cd "$(dirname "$0")"
echo "🛡️ Shifo Vaqti — Mac Zaxira Serveri (Failover Watchdog) ishga tushmoqda..."
./venv/bin/python3 backup_failover_watchdog.py
