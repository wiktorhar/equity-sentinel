# SPEC.md — AI Equity Sentinel (Agent Analityczny, Portfel i Terminal Rynkowy)

## 1. Cel projektu
Zbudowanie autonomicznego systemu analitycznego w języku Python z nowoczesnym interfejsem webowym (Dashboardem w estetyce ciemnego terminala finansowego), który:
1. Monitoruje wybrane spółki giełdowe (rynek USA, np. `NVDA`, `AAPL`, oraz GPW, np. `CDR.WA`, `PKO.WA`).
2. Śledzi **aktualne otwarte pozycje użytkownika i łączną wartość portfela** (z automatycznym przeliczaniem walut USD/EUR/PLN).
3. Zbiera **informacje ze świata, sytuację makroekonomiczną oraz najnowsze artykuły o spółkach wraz z bezpośrednimi linkami URL**, łącząc je z twardymi danymi wykresowymi i fundamentalnymi.
4. Przekazuje zebrany kontekst do **Gemini 2.5 Flash**, który generuje werdykt decyzyjny (`STRONG BUY`, `ACCUMULATE`, `HOLD`, `REDUCE`, `EXIT`), wskazówki zarządzania otwartą pozycją oraz najważniejsze wnioski z artykułów z odnośnikami do weryfikacji faktów (fact-checkingu).

---

## 2. Stos technologiczny i wymagania
- **Język:** Python 3.11+
- **Dane rynkowe i waluty:** `yfinance` (ceny OHLCV, wskaźniki fundamentalne, indeksy makro, kursy walut FX)
- **Wiadomości ze świata i artykuły o spółkach:** `yfinance` (`ticker.news`) + darmowy parser **Google News RSS** (wbudowane `urllib.request` + `xml.etree.ElementTree` — brak dodatkowych kluczy API, pełna obsługa wiadomości po polsku i angielsku)
- **Analiza AI:** `google-genai` (oficjalne, nowe SDK Google: `from google import genai`; model `gemini-2.5-flash` z wymuszonym schematem odpowiedzi Pydantic `response_schema`). **Uwaga:** użyj wyłącznie pakietu `google-genai` — NIE instaluj i NIE importuj przestarzałego `google-generativeai`.
- **Obliczenia techniczne:** `pandas`, `numpy` (własne, deterministyczne funkcje dla EMA, RSI, ATR, SMA — bez zależności C++ typu TA-Lib)
- **Baza danych:** `sqlite3` (wbudowany w Pythona — przechowywanie listy obserwowanych spółek, otwartych pozycji portfelowych oraz historii analiz wraz z linkami do źródeł)
- **Frontend / Dashboard:** `streamlit` + `plotly` + wstrzykiwany niestandardowy CSS
- **Konfiguracja:** `python-dotenv` (klucz `GEMINI_API_KEY` w pliku `.env`)

---

## 3. Architektura katalogów
Antigravity powinien utworzyć następującą strukturę projektu:

```text
equity-sentinel/
├── .env.example              # Szablon zmiennych środowiskowych (GEMINI_API_KEY)
├── .streamlit/
│   └── config.toml           # Konfiguracja ciemnego motywu bazowego
├── requirements.txt          # Lista zależności
├── database.py               # Obsługa SQLite (watchlist, pozycje portfela, historia analiz)
├── macro_engine.py           # Analiza reżimu rynkowego (S&P 500, VIX, US10Y)
├── news_engine.py            # Agregacja artykułów z linkami URL i informacji ze świata
├── quant_engine.py           # Pobieranie danych spółki, kursów FX, wskaźników tech. i fund.
├── portfolio_engine.py       # Wycena portfela, P&L niezrealizowany, wagi pozycji i przelicznik FX
├── ai_analyst.py             # Integracja z Gemini API (Structured Outputs + obsługa limitów 429)
├── runner.py                 # Skrypt CLI do automatycznego skanowania w tle (cron/CI)
├── styles.py                 # Niestandardowy CSS i komponenty HTML/UI dla Dashboardu
└── app.py                    # Główna aplikacja Dashboardu (Streamlit)
```

---

## 4. Szczegółowa specyfikacja modułów

### 4.1. `database.py` (Warstwa danych)
Baza SQLite zapisywana lokalnie jako `sentinel.db`. Wymagane tabele:

1. **Tabela `watchlist` (Obserwowane spółki):**
   - `ticker` (TEXT PRIMARY KEY, np. `NVDA`, `CDR.WA`)
   - `name` (TEXT, pełna nazwa spółki pobrana przy dodawaniu)
   - `sector` (TEXT)
   - `currency` (TEXT, np. `USD`, `PLN`)
   - `added_at` (TIMESTAMP)
   - `notes` (TEXT, opcjonalna notatka użytkownika)

2. **Tabela `positions` (Aktualne pozycje użytkownika w portfelu):**
   - `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
   - `ticker` (TEXT UNIQUE NOT NULL, powiązany ze spółką — jeden wiersz na spółkę; dodanie pozycji automatycznie dopisuje ticker do `watchlist`, jeśli jeszcze go tam nie ma)
   - `shares` (REAL, liczba posiadanych akcji — obsługuje również akcje ułamkowe)
   - `avg_entry_price` (REAL, średnia cena zakupu w walucie notowania spółki)
   - `stop_loss` (REAL, opcjonalny poziom obrony użytkownika, domyślnie `NULL`)
   - `opened_at` (TIMESTAMP)
   - `notes` (TEXT, np. „Konto IKE”, „Swing 4H”)

3. **Tabela `analyses` (Historia analiz AI):**
   - `id` (INTEGER PRIMARY KEY AUTOINCREMENT)
   - `ticker` (TEXT)
   - `timestamp` (TIMESTAMP)
   - `price` (REAL)
   - `action` (TEXT: `STRONG BUY`, `ACCUMULATE`, `HOLD`, `REDUCE`, `EXIT`)
   - `score` (INTEGER: od `-10` do `+10`)
   - `macro_regime` (TEXT: `RISK-ON`, `NEUTRAL`, `RISK-OFF`)
   - `summary` (TEXT)
   - `position_advice` (TEXT — konkretna wskazówka dla posiadacza pozycji)
   - `news_highlights` (TEXT — JSON list obiektów `{fact_summary, source_name, url}`)
   - `articles_json` (TEXT — JSON list wszystkich pobranych artykułów `{title, source, published, url}` do fact-checkingu)
   - `bull_points` (TEXT — JSON list)
   - `bear_points` (TEXT — JSON list)
   - `support_level` (REAL)
   - `resistance_level` (REAL)
   - `raw_metrics_json` (TEXT)

- Funkcje CRUD dla watchlisty, pozycji (`add_or_update_position`, `close_position`, `get_all_positions`, `get_position_by_ticker`) oraz historii analiz.
- Przy pierwszym uruchomieniu (gdy bazy są puste) zainicjuj 3 przykładowe tickery w `watchlist` (`NVDA`, `MSFT`, `CDR.WA`).

### 4.2. `macro_engine.py` (Detektor "Słabych Czasów")
Moduł ocenia kondycję szerokiego rynku przed analizą pojedynczych akcji:
1. Pobiera dane dla `^GSPC` (S&P 500), `^VIX` (indeks zmienności) oraz `^TNX` (rentowność 10-letnich obligacji USA). **Uwaga techniczna:** używać `yf.Ticker(symbol).history(period="1y")` (lub `multi_level_index=False` przy `yf.download()`), aby uniknąć kolumn typu `MultiIndex` w nowszych wersjach `yfinance`.
2. Wylicza dla S&P 500 relację ceny zamknięcia do `SMA 200` oraz `EMA 50`.
3. Wyznacza **Reżim Rynkowy**:
   - `RISK-OFF` (Słabe czasy / Bessa / Wysokie ryzyko): S&P 500 poniżej `SMA 200` LUB `VIX > 25`.
   - `NEUTRAL` (Podwyższona ostrożność): S&P 500 między `EMA 50` a `SMA 200` LUB `20 <= VIX <= 25`.
   - `RISK-ON` (Hossa / Sprzyjające otoczenie): S&P 500 powyżej `EMA 50` i `SMA 200` ORAZ `VIX < 20`.

### 4.3. `news_engine.py` (Informacje ze świata i artykuły o spółce z linkami URL)
Moduł zbierający kontekst informacyjny bez płatnych kluczy API:
1. Pobiera nagłówki, wydawców, daty i linki z `yf.Ticker(ticker).news` (maks. 6 najnowszych). Uwaga techniczna: funkcja musi bezpiecznie obsługiwać zarówno zagnieżdżoną strukturę słownika `item.get("content", {})` (gdzie URL znajduje się w `canonicalUrl.url` lub `clickThroughUrl.url`, tytuł w `title`, wydawca w `provider.displayName`), jak i płaską strukturę (`item.get("link")`).
2. Dodatkowo odpytuje **Google News RSS** (`https://news.google.com/rss/search?q=...`) dla nazwy spółki oraz jej sektora (dla spółek `.WA` z parametrami `hl=pl&gl=PL&ceid=PL:pl`, dla spółek z USA `hl=en-US&gl=US&ceid=US:en`), pobierając 6 najnowszych artykułów (`title`, `source`, `published`, `url` z tagu `<link>`).
3. Pobiera również 4 najnowsze globalne nagłówki makroekonomiczne (zapytanie `stock market economy inflation interest rates` w Google News RSS) wraz z ich linkami URL.
4. Odrzuca wpisy bez poprawnego adresu zaczynającego się od `http://` lub `https://`, deduplikuje po tytule/URL i zwraca listę słowników: `[{"title": ..., "source": ..., "published": ..., "url": ..., "category": "company" | "macro"}]`.

### 4.4. `quant_engine.py` (Dane wykresowe i fundamentalne spółki)
Dla podanego tickera pobiera historię notowań (min. 1 rok, interwał dzienny `1d`) za pomocą `yf.Ticker(ticker).history(period="1y")` (płaskie kolumny bez `MultiIndex`) oraz metadane (`yf.Ticker(ticker).info`):
1. **Walidacja:** Sprawdza, czy ticker istnieje i zwraca niepuste dane cenowe (jeśli nie — rzuca czytelny wyjątek obsługiwany przez UI).
2. **Wskaźniki techniczne (obliczane w `pandas`):**
   - `EMA_20`, `EMA_50`, `EMA_200`
   - `RSI_14`
   - `ATR_14` (zmienność)
   - Zmiana procentowa: `1D`, `1W`, `1M`, `3M`, `YTD`
   - Odległość ceny od szczytu 52-tygodniowego (`drawdown_52w`)
   - Wykrywanie dystrybucji: czy w ostatnich 5 sesjach wystąpiły dni spadkowe na wolumenie wyższym o min. 30% od 20-dniowej średniej wolumenu.
3. **Wskaźniki fundamentalne (bezpieczne pobieranie `.get()` z `ticker.info` z fallbackiem `None`):**
   - Nazwa spółki, sektor, waluta (`currency`), kapitalizacja rynkowa (`marketCap`)
   - `trailingPE`, `forwardPE`, `priceToBook`
   - `revenueGrowth` (YoY), `earningsGrowth`
   - `operatingMargins`, `profitMargins`
   - `debtToEquity`, `freeCashflow`

### 4.5. `portfolio_engine.py` (Wycena portfela i monitoring pozycji)
Moduł agreguje dane z tabeli `positions` i aktualne ceny rynkowe:
1. Implementuje uniwersalną funkcję `get_fx_rate(from_ccy: str, to_ccy: str) -> float` wykorzystującą `yfinance`:
   - Zwraca `1.0`, gdy `from_ccy == to_ccy`.
   - Próbuje pobrać bezpośrednią parę `{from_ccy}{to_ccy}=X` (np. `USDPLN=X`, `EURPLN=X`, `EURUSD=X`).
   - W razie braku — próbuje parę odwrotną (`1 / rate` dla `{to_ccy}{from_ccy}=X`) lub triangulację przez `USD`.
   - Umożliwia bezproblemowe przeliczenie całego portfela do wybranej waluty bazowej (**`PLN`** lub **`USD`**).
2. Dla każdej otwartej pozycji wylicza:
   - Aktualną cenę rynkową i wartość pozycji (`current_value`)
   - Zainwestowany kapitał (`cost_basis = shares * avg_entry_price`)
   - Niezrealizowany zysk/stratę kwotowo (`unrealized_pnl`) oraz procentowo (`unrealized_pnl_pct`)
   - Udział procentowy pozycji w całym portfelu (`allocation_pct`)
   - Odległość aktualnej ceny od zdefiniowanego `stop_loss` (w %) oraz flagę ostrzegawczą, jeśli cena spadła poniżej Stop Lossa.
3. Zwraca zbiorcze podsumowanie portfela: łączna wartość portfela, łączny koszt, łączny wynik P&L (kwotowo i %), największa pozycja (ryzyko koncentracji) oraz tabelę pozycji.

### 4.6. `ai_analyst.py` (Mózg decyzyjny Gemini 2.5 Flash + Rate Limit Guard)
- Wykorzystuje `from google import genai` (`genai.Client()`) i model `gemini-2.5-flash`.
- **Obsługa limitów darmowego planu API (Free Tier):**
  - Zaimplementować mechanizm retry (maks. 3 próby) w przypadku błędu HTTP `429` / `RESOURCE_EXHAUSTED` z czasem oczekiwania `20s`, `40s` przed ponowieniem zapytania.
- Definiuje zagnieżdżony model **Pydantic** `NewsHighlight`:
  - `fact_summary`: `str` (1–2 konkretne zdania po polsku streszczające fakt z artykułu)
  - `source_name`: `str` (nazwa wydawcy / źródła z przekazanych danych)
  - `url`: `str` (dokładny adres URL skopiowany 1:1 z listy wejściowych artykułów)
- Definiuje główny model **Pydantic** `StockAnalysisResult`:
  - `action`: `Literal["STRONG BUY", "ACCUMULATE", "HOLD", "REDUCE", "EXIT"]`
  - `score`: `int` (skala `-10` do `+10`)
  - `market_headwind_alert`: `bool` (`True`, jeśli otoczenie makro lub wiadomości ze świata grożą przeceną)
  - `executive_summary`: `str` (2–3 konkretne zdania po polsku uzasadniające finalny werdykt, łączące wykres z wiadomościami)
  - `news_highlights`: `list[NewsHighlight]` (3–4 najważniejsze informacje z najnowszych artykułów o spółce, branży i makro, każda przypisana do swojego źródłowego URL-a)
  - `position_management_advice`: `str` (konkretna rekomendacja dla otwartej pozycji użytkownika: np. trzymanie, przesunięcie Stop Lossa na próg rentowności, częściowa realizacja zysków lub cięcie straty; jeśli brak pozycji — sugestia optymalnego momentu wejścia)
  - `bull_case`: `list[str]` (3 konkretne argumenty za wzrostem / trzymaniem)
  - `bear_case`: `list[str]` (3 konkretne ryzyka / powody do wycofania się)
  - `suggested_support`: `float` (kluczowy poziom obrony z danych technicznych)
  - `suggested_resistance`: `float` (najbliższy opór)
- **Zasady promptu systemowego i walidacja po stronie Pythona:**
  - Agent musi aktywnie syntetyzować **dane techniczne z wykresu**, **fundamenty** oraz **bieżące wiadomości ze świata i artykuły o spółce**.
  - **Zakaz halucynacji linków + twardy filtr w Pythonie:** Model może umieszczać w `news_highlights.url` WYŁĄCZNIE dokładne adresy URL dostarczone w wejściowym JSON-ie z artykułami. Dodatkowo, po odebraniu odpowiedzi z Gemini, kod w Pythonie weryfikuje każdy element `news_highlights` względem zbioru wejściowych URL-i — odrzuca halucynowane lub ucięte linki (lub naprawia URL dopasowując `source_name` do wejściowego artykułu).
  - Do promptu przekazywane są również dane o otwartej pozycji użytkownika (jeśli istnieje: liczba akcji, średnia cena zakupu, aktualny wynik % P&L, udział w portfelu).
  - Analityk ma chronić kapitał: jeśli `macro_regime == "RISK-OFF"` lub w artykułach pojawiają się poważne sygnały ostrzegawcze dla sektora, agent zaostrza kryteria i wyraźnie rekomenduje redukcję lub zamknięcie pozycji (`REDUCE` / `EXIT`).
  - Język odpowiedzi w polach tekstowych: **polski**.

### 4.7. `runner.py` (Automatyzacja w tle)
- Samodzielny skrypt uruchamiany z linii poleceń:
  - `python runner.py` — skanuje wszystkie spółki z tabeli `watchlist` i `positions`, zapisując wyniki oraz listę artykułów z linkami w SQLite.
  - `python runner.py --ticker NVDA` — skanuje pojedynczą spółkę.
- **Rate Limiting:** Przy skanowaniu listy wielu spółek skrypt musi stosować pauzę `time.sleep(7)` (konfigurowalną parametrem `--delay`, domyślnie `7` sekund) pomiędzy kolejnymi wywołaniami Gemini API, aby bezpiecznie zmieścić się w limicie zapytań na minutę w darmowym planie.

---

## 5. Wymagania wizualne, wydajność i UX Dashboardu (`app.py` + `styles.py`)

Interfejs **NIE MOŻE** wyglądać jak surowy, domyślny szablon Streamlit. Należy zaprojektować go w estetyce **nowoczesnego terminala instytucjonalnego (Dark Obsidian Fintech UI)**:

### 5.1. Konfiguracja motywu (`.streamlit/config.toml`)
Plik `.streamlit/config.toml` ma zawierać ustawienia:
- `base = "dark"`
- `primaryColor = "#00E5FF"`
- `backgroundColor = "#090C10"`
- `secondaryBackgroundColor = "#11161F"`
- `textColor = "#E6EDF3"`
- `font = "sans serif"`

### 5.2. Niestandardowy CSS (`styles.py`)
- Zaimportować czcionki Google Fonts: **`Plus Jakarta Sans`** (nagłówki i tekst) oraz **`JetBrains Mono`** (wszystkie ceny, P&L, procenty, wskaźniki techniczne i tickery).
- Ukryć domyślne elementy chrome Streamlit (`#MainMenu`, `footer`, `[data-testid="stDecoration"]`, `[data-testid="stStatusWidget"]`), ustawić `header {background: transparent;}` i zmniejszyć zbędne marginesy górne — **NIE ukrywać całego `header` ani `[data-testid="collapsedControl"]`**, aby przycisk ponownego otwarcia panelu bocznego (Sidebara) pozostał zawsze dostępny.
- Zbudować autorskie komponenty HTML renderowane przez `st.markdown(..., unsafe_allow_html=True)`:
  - **Glass/Bordered KPI Cards:** ciemne karty (`#11161F`) z subtelnym obramowaniem (`1px solid #1F2937`), zaokrągleniem `12px` i delikatnym efektem hover.
  - **Status Badges (Pigułki decyzji):**
    - `STRONG BUY` / `ACCUMULATE`: szmaragdowe tło `rgba(0, 230, 118, 0.12)`, tekst i ramka `#00E676`.
    - `HOLD`: bursztynowe tło `rgba(255, 179, 0, 0.12)`, tekst i ramka `#FFB300`.
    - `REDUCE` / `EXIT`: karmazynowe tło `rgba(255, 61, 87, 0.12)`, tekst i ramka `#FF3D57` + ikona ostrzegawcza przy `market_headwind_alert = True`.
  - **Macro Regime Banner:** górny pasek statusu całego rynku (S&P 500, VIX, US10Y + aktualny tryb `RISK-ON` / `NEUTRAL` / `RISK-OFF`).

### 5.3. Cache'owanie i responsywność UI (`app.py`)
- Wszystkie funkcje pobierające dane sieciowe w `app.py` (dane makro z `macro_engine`, wycena portfela i kursy FX z `portfolio_engine`, dane wykresowe i fundamentalne z `quant_engine`) muszą być opakowane w `@st.cache_data(ttl=300)`, aby klikanie po zakładkach i formularzach nie zamrażało interfejsu.
- W panelu bocznym dodać przycisk **`Odśwież ceny (wyczyść cache)`** wywołujący `st.cache_data.clear()` i `st.rerun()`.

### 5.4. Układ i funkcjonalności Dashboardu (`app.py`)
1. **Panel boczny (Sidebar — Zarządzanie Portfelem i Watchlistą):**
   - Przełącznik waluty bazowej portfela: **`PLN`** / **`USD`** oraz przycisk **`Odśwież ceny (wyczyść cache)`**.
   - **Sekcja „Dodaj lub edytuj pozycję w portfelu”:**
     - Pola: Ticker (np. `NVDA`, `CDR.WA`), Liczba akcji (`shares`), Średnia cena zakupu (`avg_entry_price`), Opcjonalny Stop Loss (`stop_loss`), Notatka.
     - Przycisk `Zapisz pozycję` — zapisuje w bazie (jeśli ticker już istnieje w portfelu, aktualizuje pozycję lub uśrednia cenę — dodać checkbox „Uśrednij z istniejącą pozycją”).
   - **Sekcja „Dodaj spółkę do obserwacji (Watchlist)”:**
     - Pole na ticker + notatka + przycisk `Dodaj i przeanalizuj`.
   - Lista obserwowanych spółek z przyciskiem usuwania (`✕`) oraz przycisk globalny **`Skanuj wszystkie spółki teraz`** (z paskiem postępu `st.progress`, pauzą `time.sleep(7)` między spółkami i komunikatem statusu np. *„Analizuję NVDA (2/5)... Oczekiwanie 7s na limit API”*).

2. **Górny pasek makro:**
   - Widoczny na górze — pokazuje kondycję S&P 500, poziom strachu VIX oraz aktualny reżim rynku.

3. **Główna nawigacja w Dashboardzie (3 przejrzyste zakładki `st.tabs`):**
   - **Zakładka 1: `Mój Portfel & Pozycje`**
     - 4 główne karty KPI na górze: **Łączna wartość portfela**, **Zainwestowany kapitał**, **Całkowity P&L (kwotowo i %)**, **Największa pozycja (% alokacji)**.
     - Dwa wykresy obok siebie (Plotly Dark): wykres pierścieniowy (Donut Chart) struktury portfela wg spółek oraz wykres słupkowy P&L (%) dla każdej otwartej pozycji.
     - Interaktywna tabela otwartych pozycji: Ticker, Liczba akcji, Średnia cena zakupu, Aktualna cena, Wartość pozycji, P&L (kwota i %), Waga w portfelu %, Stop Loss, Aktualna rekomendacja AI (`action`) oraz szybki przycisk **Zamknij / Usuń pozycję**.
   - **Zakładka 2: `Radar Rynkowy (Watchlist)`**
     - Tabela / siatka kart wszystkich obserwowanych spółek (zarówno posiadanych, jak i obserwowanych): Ticker, Badge „W PORTFELU” (jeśli posiadana), Cena, Zmiana 1D/1M, Wynik AI (`Score` od -10 do +10), Pigułka Decyzji (`action`), Data ostatniej analizy.
   - **Zakładka 3: `Analiza Szczegółowa Spółki (Deep-Dive)`**
     - Selektor spółki + przycisk `Odśwież analizę tej spółki`.
     - **Interaktywny wykres świecowy Plotly (ciemny motyw `#090C10`):**
       - Świece OHLC + nałożone linie `EMA 50` (cyjan) i `EMA 200` (pomarańczowy).
       - Poziome linie przerywane: `Wsparcie AI` (zielony), `Opór AI` (czerwony) oraz — jeśli użytkownik ma otwartą pozycję — linia **`Twoja cena zakupu`** (niebieska przerywana) i **`Twój Stop Loss`** (żółta kropkowana).
       - Dolny panel z wolumenem.
     - **Sekcja werdyktu AI i weryfikacji źródeł (Fact-Checking):**
       - Karta z oceną punktową, uzasadnieniem (`executive_summary`), dedykowaną ramką **„Zarządzanie Twoją pozycją”** (`position_management_advice`).
       - Dedykowany panel **„Najważniejsze informacje ze świata i artykułów”**: każdy element z `news_highlights` renderowany jako punkt z czytelnym streszczeniem faktu oraz klikalnym linkiem Markdown `[Źródło: {source_name} ↗]({url})` otwierającym oryginał artykułu w nowej karcie.
       - Rozwijana sekcja `st.expander("Wszystkie przeanalizowane artykuły źródłowe (Fact-Check)")` zawierająca pełną listę pobranych publikacji (zarówno spółkowych, jak i makro) w formie klikalnych linków `[Tytuł artykułu](url)` wraz z datą publikacji i nazwą wydawcy.
       - Dwie kolumny: **Argumenty ZA (Bull Case)** vs **Ryzyka i sygnały ostrzegawcze (Bear Case)**.
     - **Siatka fundamentów i techniki:** 8 kafelków z liczbami (`RSI 14`, `Forward P/E`, `Wzrost przychodów YoY`, `Marża operacyjna`, `Dług/Kapitał`, `Drawdown od 52W High`, `ATR 14`, `Free Cash Flow`) sformatowanych czcionką `JetBrains Mono`.
     - **Historia ocen AI:** wykres liniowy lub tabela pokazująca, jak zmieniała się ocena (`score` i `action`) danej spółki w czasie.

---

## 6. Kryteria akceptacji i kroki weryfikacji dla Antigravity
Po wygenerowaniu wszystkich plików Antigravity musi samodzielnie wykonać w terminalu:
1. Utworzenie środowiska wirtualnego i instalację pakietów z `requirements.txt`.
2. Uruchomienie testu jednostkowego modułów `macro_engine.py`, `news_engine.py` (sprawdzenie, czy zwraca poprawne linki `https://...`), `quant_engine.py` oraz `portfolio_engine.py` (z przeliczeniem walutowym PLN/USD/EUR dla przykładowych pozycji), aby potwierdzić poprawne pobieranie danych bez błędów `KeyError`, `MultiIndex` lub `NaN`.
3. Jeśli w środowisku jest ustawiony `GEMINI_API_KEY`, uruchomienie `python runner.py --ticker NVDA` i weryfikację zapisu do `sentinel.db` oraz poprawności linków w `news_highlights`. Jeśli klucz nie jest jeszcze ustawiony — utworzenie pliku `.env.example` i wyświetlenie instrukcji jego uzupełnienia.
4. Uruchomienie `streamlit run app.py --server.headless true` na kilka sekund w celu sprawdzenia, czy aplikacja startuje bez błędów składniowych i importów.
