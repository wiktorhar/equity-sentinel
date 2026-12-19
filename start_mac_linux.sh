#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "======================================================"
echo "  AI EQUITY SENTINEL — Uruchamianie terminala..."
echo "======================================================"

if [ ! -d ".venv" ]; then
  echo "[1/3] Tworzenie środowiska wirtualnego .venv..."
  python3 -m venv .venv
fi

echo "[2/3] Sprawdzanie i instalacja pakietów..."
.venv/bin/pip install -q -r requirements.txt

if [ ! -f ".env" ]; then
  cp .env.example .env
fi

echo "[3/3] Otwieranie AI Equity Sentinel w przeglądarce..."
.venv/bin/streamlit run app.py --server.headless false --server.address localhost --server.port 8501
