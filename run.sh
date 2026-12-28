#!/usr/bin/env bash
# Запуск Лизы. Делает файл исполняемым один раз:  chmod +x run.sh
cd "$(dirname "$0")"
source .venv/bin/activate
exec python bot.py
