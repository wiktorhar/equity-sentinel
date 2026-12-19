from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Literal

from dotenv import dotenv_values, set_key
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

GEMINI_MODEL = "gemini-3.5-flash-lite"
RETRY_DELAYS = (20, 40)
ENV_PATH = Path(__file__).resolve().parent / ".env"


class MissingAPIKeyError(RuntimeError):
    """Rzucany, gdy brak poprawnego klucza GEMINI_API_KEY w środowisku lub pliku .env."""


class NewsHighlight(BaseModel):
    fact_summary: str = Field(
        description="1-2 konkretne zdania po polsku streszczające fakt z artykułu."
    )
    source_name: str = Field(
        description="Dokładna nazwa wydawcy / źródła z przekazanych danych wejściowych."
    )
    url: str = Field(
        description="Dokładny adres URL skopiowany 1:1 z wejściowej listy artykułów."
    )


class StockAnalysisResult(BaseModel):
    action: Literal["STRONG BUY", "ACCUMULATE", "HOLD", "REDUCE", "EXIT"]
    score: int = Field(ge=-10, le=10, description="Ocena punktowa od -10 do +10.")
    market_headwind_alert: bool = Field(
        description="True, jeśli otoczenie makroekonomiczne lub wiadomości ze świata grożą przeceną."
    )
    executive_summary: str = Field(
        description="2-3 konkretne zdania po polsku uzasadniające finalny werdykt, łączące wykres z wiadomościami."
    )
    news_highlights: list[NewsHighlight] = Field(
        description="3-4 najważniejsze informacje z najnowszych artykułów o spółce, branży i makro."
    )
    position_management_advice: str = Field(
        description="Konkretna wskazówka dla otwartej pozycji użytkownika lub sugestia momentu wejścia przy braku pozycji."
    )
    bull_case: list[str] = Field(
        description="3 konkretne argumenty za wzrostem lub utrzymaniem akcji."
    )
    bear_case: list[str] = Field(
        description="3 konkretne ryzyka lub powody do redukcji/wyjścia."
    )
    suggested_support: float = Field(
        description="Kluczowy poziom wsparcia wynikający z danych technicznych."
    )
    suggested_resistance: float = Field(
        description="Najbliższy kluczowy poziom oporu wynikający z danych technicznych."
    )


SYSTEM_INSTRUCTION = """Jesteś starszym analitykiem instytucjonalnym (Buy-Side Equity & Risk Sentinel).
Twoim zadaniem jest ochrona kapitału oraz generowanie bezkompromisowych, opartych na faktach rekomendacji inwestycyjnych.

Zasady obowiązkowe:
1. Język: wszystkie pola opisowe (`executive_summary`, `fact_summary`, `position_management_advice`, `bull_case`, `bear_case`) pisz wyłącznie w języku polskim.
2. Synteza 3 filarów: musisz połączyć twarde dane techniczne z wykresu (EMA 20/50/200, RSI 14, ATR 14, dystrybucja wolumenu, drawdown od 52W High), fundamenty (wycena, wzrost przychodów, marże, dług, FCF) oraz aktualne wiadomości o spółce i makroekonomię ze świata.
3. Ochrona kapitału ("Detektor Słabych Czasów"):
   - Jeśli `macro_regime == "RISK-OFF"` lub w artykułach pojawiają się poważne zagrożenia makroekonomiczne/sektorowe, zaostrz kryteria, ustaw `market_headwind_alert = true` i wyraźnie preferuj rekomendacje ochronne (`REDUCE` lub `EXIT`, ewentualnie bardzo ostrożny `HOLD` wyłącznie dla spółek o wyjątkowo silnych fundamentach i trendzie).
   - Jeśli wykryto dystrybucję wolumenu lub cena spadła poniżej EMA 50/200 przy słabnących fundamentach, obniż `score` i ostrzeż użytkownika.
4. Zarządzanie pozycją użytkownika:
   - Jeśli przekazano otwartą pozycję użytkownika, w `position_management_advice` odnieś się konkretnie do jej wielkości/udziału w portfelu, aktualnego P&L %, ceny zakupu i ewentualnego Stop Lossa (np. przesunięcie SL na próg rentowności, częściowa realizacja zysków, cięcie straty).
   - Jeśli użytkownik nie ma otwartej pozycji, zasugeruj konkretne warunki i poziomy wejścia lub powstrzymania się od zakupu.
5. ZAKAZ HALUCYNACJI LINKÓW:
   - W `news_highlights` wybierz 3–4 najważniejsze fakty z dostarczonej listy artykułów (zarówno spółkowych, jak i makro).
   - Pole `url` MUSI być skopiowane znak po znaku (1:1) z pola `url` jednego z przekazanych artykułów wejściowych.
   - Pole `source_name` MUSI odpowiadać polu `source` wybranego artykułu.
   - Nigdy nie wymyślaj, nie skracaj ani nie modyfikuj adresów URL.
6. Zwróć 3 elementy w `bull_case` i 3 elementy w `bear_case`, a `suggested_support` i `suggested_resistance` oprzyj realnie na poziomach technicznych spółki."""


def _is_usable_api_key(val: str) -> bool:
    cleaned = (val or "").strip()
    if not cleaned or cleaned == "your_gemini_api_key_here":
        return False
    # Odfiltruj długie tokeny zastępcze z proxy (http_secret), których SDK google-genai nie podmienia
    if len(cleaned) > 150 and not cleaned.startswith("AIza"):
        return False
    return True


def get_gemini_api_key(env_path: Path | None = None) -> str:
    target_env = env_path if env_path is not None else ENV_PATH
    try:
        if target_env.exists():
            env_values = dotenv_values(target_env)
            file_key = str(env_values.get("GEMINI_API_KEY") or "").strip()
            if _is_usable_api_key(file_key):
                return file_key
    except OSError:
        pass

    env_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if _is_usable_api_key(env_key):
        return env_key

    raise MissingAPIKeyError(
        "Brak skonfigurowanego klucza GEMINI_API_KEY. "
        "Wpisz swój klucz z Google AI Studio (https://aistudio.google.com/apikey) w formularzu w panelu bocznym lub w pliku .env."
    )


def save_api_key_to_env(api_key: str, env_path: Path | None = None) -> None:
    target_env = env_path if env_path is not None else ENV_PATH
    cleaned = (api_key or "").strip()
    if not cleaned or "\n" in cleaned or "\r" in cleaned or not _is_usable_api_key(cleaned):
        raise ValueError("Podaj prawidłowy klucz API Google Gemini (bez znaków nowej linii i placeholderów).")

    if not target_env.exists():
        target_env.parent.mkdir(parents=True, exist_ok=True)
        target_env.write_text(
            "# Klucz API Google Gemini (https://aistudio.google.com/apikey)\nGEMINI_API_KEY=\n",
            encoding="utf-8",
        )

    set_key(str(target_env), "GEMINI_API_KEY", cleaned, quote_mode="never")
    os.chmod(target_env, 0o600)
    os.environ["GEMINI_API_KEY"] = cleaned


def is_api_key_configured(env_path: Path | None = None) -> bool:
    try:
        get_gemini_api_key(env_path=env_path)
        return True
    except (MissingAPIKeyError, OSError, ValueError):
        return False


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code == 429:
        return True
    msg = str(exc).upper()
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "RATE LIMIT" in msg


def validate_news_highlights(
    highlights: list[NewsHighlight],
    input_articles: list[dict[str, Any]],
) -> list[NewsHighlight]:
    """
    Twardy filtr po stronie Pythona:
    - przepuszcza tylko dokładne URL-e z listy wejściowej;
    - jeśli URL nie pasuje, próbuje dopasować artykuł po `source_name` i naprawić URL;
    - w przeciwnym razie odrzuca halucynowany wpis.
    """
    if not highlights or not input_articles:
        return []

    url_map: dict[str, dict[str, Any]] = {}
    for art in input_articles:
        u = str(art.get("url") or "").strip()
        if u:
            url_map[u] = art

    validated: list[NewsHighlight] = []
    used_urls: set[str] = set()

    for item in highlights:
        candidate_url = (item.url or "").strip()
        candidate_src = (item.source_name or "").strip()
        summary = (item.fact_summary or "").strip()
        if not summary:
            continue

        if candidate_url in url_map:
            matched_art = url_map[candidate_url]
            final_url = candidate_url
            final_source = candidate_src or str(matched_art.get("source") or "Źródło")
            if final_url not in used_urls:
                used_urls.add(final_url)
                validated.append(
                    NewsHighlight(
                        fact_summary=summary,
                        source_name=final_source,
                        url=final_url,
                    )
                )
            continue

        # Próba naprawy przez dopasowanie source_name do wejściowych artykułów
        matched_art = None
        src_lower = candidate_src.lower()
        if src_lower:
            for art in input_articles:
                art_url = str(art.get("url") or "").strip()
                art_src = str(art.get("source") or "").strip()
                if not art_url or art_url in used_urls:
                    continue
                art_src_lower = art_src.lower()
                if art_src_lower == src_lower or src_lower in art_src_lower or art_src_lower in src_lower:
                    matched_art = art
                    break

        if matched_art is not None:
            fixed_url = str(matched_art["url"]).strip()
            fixed_source = str(matched_art.get("source") or candidate_src).strip()
            used_urls.add(fixed_url)
            validated.append(
                NewsHighlight(
                    fact_summary=summary,
                    source_name=fixed_source,
                    url=fixed_url,
                )
            )

    return validated


def build_analysis_prompt(
    ticker: str,
    macro_data: dict[str, Any],
    quant_data: dict[str, Any],
    articles: list[dict[str, Any]],
    position_data: dict[str, Any] | None = None,
) -> str:
    payload = {
        "ticker": ticker,
        "current_price": quant_data.get("price"),
        "as_of": quant_data.get("as_of"),
        "macro_environment": {
            "macro_regime": macro_data.get("regime"),
            "summary": macro_data.get("summary"),
            "sp500_close": macro_data.get("sp500_close"),
            "sp500_sma_200": macro_data.get("sp500_sma_200"),
            "sp500_ema_50": macro_data.get("sp500_ema_50"),
            "vix_close": macro_data.get("vix_close"),
            "us10y_yield": macro_data.get("us10y_yield"),
        },
        "technicals": quant_data.get("technicals", {}),
        "fundamentals": quant_data.get("fundamentals", {}),
        "user_open_position": (
            {
                "has_open_position": True,
                "shares": position_data.get("shares"),
                "avg_entry_price": position_data.get("avg_entry_price"),
                "currency": position_data.get("currency"),
                "current_price": position_data.get("current_price"),
                "unrealized_pnl_pct": position_data.get("unrealized_pnl_pct"),
                "allocation_pct": position_data.get("allocation_pct"),
                "stop_loss": position_data.get("stop_loss"),
                "stop_loss_breached": position_data.get("stop_loss_breached"),
                "notes": position_data.get("notes"),
            }
            if position_data
            else {"has_open_position": False}
        ),
        "articles": articles,
    }
    return (
        "Przeanalizuj poniższe dane rynkowe, techniczne, fundamentalne, sytuację pozycji użytkownika "
        "oraz najnowsze artykuły ze świata i o spółce. Pamiętaj o użyciu dokładnych URL-i z pola `articles`.\n\n"
        f"{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def analyze_stock_with_gemini(
    ticker: str,
    macro_data: dict[str, Any],
    quant_data: dict[str, Any],
    articles: list[dict[str, Any]],
    position_data: dict[str, Any] | None = None,
    client: Any | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> StockAnalysisResult:
    if client is None:
        api_key = get_gemini_api_key()
        client = genai.Client(api_key=api_key)

    prompt = build_analysis_prompt(
        ticker=ticker,
        macro_data=macro_data,
        quant_data=quant_data,
        articles=articles,
        position_data=position_data,
    )

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        response_mime_type="application/json",
        response_schema=StockAnalysisResult,
        temperature=0.2,
    )

    max_attempts = 3
    last_error: Exception | None = None
    response = None

    for attempt in range(max_attempts):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=prompt,
                config=config,
            )
            break
        except Exception as exc:
            last_error = exc
            if _is_rate_limit_error(exc) and attempt < max_attempts - 1:
                delay = RETRY_DELAYS[attempt]
                sleep_fn(delay)
                continue
            raise

    if response is None:
        raise RuntimeError(f"Nie udało się uzyskać odpowiedzi z Gemini: {last_error}")

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, StockAnalysisResult):
        result = parsed
    elif isinstance(parsed, dict):
        result = StockAnalysisResult.model_validate(parsed)
    else:
        raw_text = getattr(response, "text", None) or ""
        result = StockAnalysisResult.model_validate_json(raw_text)

    validated_highlights = validate_news_highlights(result.news_highlights, articles)
    clamped_score = max(-10, min(10, int(result.score)))

    return result.model_copy(
        update={
            "score": clamped_score,
            "news_highlights": validated_highlights,
        }
    )
