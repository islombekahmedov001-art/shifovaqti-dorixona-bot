#!/bin/bash
# Shifo Vaqti — Dorixona Boti Ishga Tushirish Skripti
cd "$(dirname "$0")"

if [ ! -d "venv" ]; then
    echo "⚠️ Virtualenv topilmadi. Yaratilmoqda..."
    python3 -m venv venv
    ./venv/bin/pip install --upgrade pip
    ./venv/bin/pip install -r requirements.txt
fi

echo "🚀 Shifo Vaqti Dorixona Boti ishga tushmoqda..."
./venv/bin/python3 bot.py
