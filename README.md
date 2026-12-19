# AI Equity Sentinel 📊

Autonomiczny Terminal Analityczny, Portfel i Radar Rynkowy (USA + GPW) z analizą AI **Google Gemini** w estetyce **Dark Obsidian Fintech UI**.

---

## 🌐 1. Wersja online w przeglądarce (GitHub Pages — bez instalacji)
Strona działa od razu na każdym komputerze i telefonie pod adresem:
- **https://wiktorhar.github.io/equity-sentinel/**

W lewym panelu bocznym możesz:
- zarządzać swoim portfelem w `PLN` lub `USD` (zapisywanym lokalnie w Twojej przeglądarce),
- przeglądać wykresy świecowe Plotly, wskaźniki techniczne/fundamentalne i artykuły źródłowe,
- wkleić swój klucz **Gemini API** (zapisywany wyłącznie w Twojej przeglądarce) i generować nowe werdykty AI jednym kliknięciem.

---

## 💻 2. Uruchomienie pełnej wersji Python / Streamlit na własnym komputerze

1. Pobierz projekt z GitHuba (**Code → Download ZIP** i rozpakuj) lub sklonuj:
   ```bash
   git clone https://github.com/wiktorhar/equity-sentinel.git
   cd equity-sentinel
   ```
2. **Szybki start jednym kliknięciem:**
   - **Windows:** kliknij dwukrotnie plik `start_windows.bat` (wymagany zainstalowany Python 3.11+ z [python.org](https://www.python.org/downloads/)).
   - **macOS / Linux:** uruchom `./start_mac_linux.sh`.
3. Skrypt sam utworzy środowisko `.venv`, zainstaluje pakiety i otworzy aplikację w Twojej przeglądarce pod adresem `http://localhost:8501`.
4. Klucz `GEMINI_API_KEY` (z [Google AI Studio](https://aistudio.google.com/apikey)) możesz wkleić bezpośrednio w formularzu **„🔑 Klucz Gemini API (.env)”** w lewym panelu bocznym aplikacji.

---

## ☁️ 3. Darmowy hosting pełnej wersji Streamlit 24/7 (opcjonalnie)
1. Wejdź na [https://share.streamlit.io](https://share.streamlit.io) i zaloguj się kontem GitHub (`wiktorhar`).
2. Kliknij **Create app**, wybierz repozytorium `wiktorhar/equity-sentinel`, gałąź `main` i plik `app.py`.
3. W *Advanced settings → Secrets* wpisz:
   ```toml
   GEMINI_API_KEY = "twój_klucz_z_google_ai_studio"
   ```
4. Kliknij **Deploy** — otrzymasz stały link `https://....streamlit.app` całkowicie za darmo i bez karty płatniczej.
