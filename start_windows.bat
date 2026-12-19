@echo off
chcp 65001 >nul
echo ======================================================
echo   AI EQUITY SENTINEL - Uruchamianie terminala...
echo ======================================================
cd /d "%~dp0"

python --version >nul 2>&1
if errorlevel 1 (
    echo [BLAD] Nie znaleziono Pythona! Zainstaluj Python 3.11+ z https://www.python.org/downloads/
    echo        Pamietaj o zaznaczeniu "Add python.exe to PATH" przy instalacji.
    pause
    exit /b 1
)

if not exist ".venv" (
    echo [1/3] Tworzenie srodowiska wirtualnego .venv...
    python -m venv .venv
)

echo [2/3] Sprawdzanie i instalacja pakietow...
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt

if not exist ".env" (
    copy .env.example .env >nul
)

echo [3/3] Otwieranie AI Equity Sentinel w przegladarce...
streamlit run app.py --server.headless false --server.address localhost --server.port 8501
pause
