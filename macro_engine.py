from __future__ import annotations

from typing import Any

import pandas as pd
import yfinance as yf


def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = df.columns.get_level_values(0)
    return df


def _fetch_series(symbol: str, period: str = "1y") -> pd.Series:
    df = yf.Ticker(symbol).history(period=period)
    if df is None or df.empty:
        raise ValueError(f"Brak danych rynkowych dla symbolu makro: {symbol}")
    df = _flatten_columns(df)
    if "Close" not in df.columns:
        raise ValueError(f"Brak kolumny Close dla symbolu makro: {symbol}")
    close = df["Close"].dropna().astype(float)
    if close.empty:
        raise ValueError(f"Pusta seria cen zamknięcia dla symbolu makro: {symbol}")
    return close


def determine_macro_regime(
    sp500_close: float,
    sp500_sma_200: float,
    sp500_ema_50: float,
    vix_close: float,
) -> str:
    """
    Wyznacza reżim rynkowy zgodnie ze specyfikacją:
    - RISK-OFF: S&P 500 < SMA 200 LUB VIX > 25
    - RISK-ON: S&P 500 > EMA 50 ORAZ S&P 500 > SMA 200 ORAZ VIX < 20
    - NEUTRAL: pozostałe przypadki (S&P 500 między EMA 50 a SMA 200 LUB 20 <= VIX <= 25)
    """
    if sp500_close < sp500_sma_200 or vix_close > 25.0:
        return "RISK-OFF"
    if sp500_close > sp500_ema_50 and sp500_close > sp500_sma_200 and vix_close < 20.0:
        return "RISK-ON"
    return "NEUTRAL"


def get_macro_regime() -> dict[str, Any]:
    sp_close_s = _fetch_series("^GSPC", period="1y")
    vix_close_s = _fetch_series("^VIX", period="1y")
    tnx_close_s = _fetch_series("^TNX", period="1y")

    sp500_close = float(sp_close_s.iloc[-1])
    sp500_prev = float(sp_close_s.iloc[-2]) if len(sp_close_s) >= 2 else sp500_close
    sp500_change_1d_pct = ((sp500_close / sp500_prev) - 1.0) * 100.0 if sp500_prev else 0.0

    sma_window = min(200, len(sp_close_s))
    sp500_sma_200 = float(sp_close_s.rolling(window=sma_window, min_periods=sma_window).mean().iloc[-1])
    sp500_ema_50 = float(sp_close_s.ewm(span=50, adjust=False).mean().iloc[-1])

    sp500_vs_sma200_pct = ((sp500_close / sp500_sma_200) - 1.0) * 100.0 if sp500_sma_200 else 0.0
    sp500_vs_ema50_pct = ((sp500_close / sp500_ema_50) - 1.0) * 100.0 if sp500_ema_50 else 0.0

    vix_close = float(vix_close_s.iloc[-1])
    vix_prev = float(vix_close_s.iloc[-2]) if len(vix_close_s) >= 2 else vix_close
    vix_change_1d_pct = ((vix_close / vix_prev) - 1.0) * 100.0 if vix_prev else 0.0

    # ^TNX w Yahoo Finance wyrażane jest np. jako 4.25 (lub 42.5 w niektórych historycznych feedach -> normalnie ~4.xx)
    us10y_yield = float(tnx_close_s.iloc[-1])
    us10y_prev = float(tnx_close_s.iloc[-2]) if len(tnx_close_s) >= 2 else us10y_yield
    us10y_change_1d_pct = ((us10y_yield / us10y_prev) - 1.0) * 100.0 if us10y_prev else 0.0

    regime = determine_macro_regime(
        sp500_close=sp500_close,
        sp500_sma_200=sp500_sma_200,
        sp500_ema_50=sp500_ema_50,
        vix_close=vix_close,
    )

    reasons: list[str] = []
    if sp500_close < sp500_sma_200:
        reasons.append(f"S&P 500 poniżej SMA 200 ({sp500_vs_sma200_pct:+.2f}%)")
    else:
        reasons.append(f"S&P 500 powyżej SMA 200 ({sp500_vs_sma200_pct:+.2f}%)")
    if sp500_close < sp500_ema_50:
        reasons.append(f"poniżej EMA 50 ({sp500_vs_ema50_pct:+.2f}%)")
    else:
        reasons.append(f"powyżej EMA 50 ({sp500_vs_ema50_pct:+.2f}%)")
    if vix_close > 25.0:
        reasons.append(f"VIX podwyższony ({vix_close:.2f} > 25)")
    elif vix_close >= 20.0:
        reasons.append(f"VIX strefa ostrożności ({vix_close:.2f})")
    else:
        reasons.append(f"VIX spokojny ({vix_close:.2f} < 20)")

    return {
        "regime": regime,
        "summary": " | ".join(reasons),
        "sp500_close": round(sp500_close, 2),
        "sp500_change_1d_pct": round(sp500_change_1d_pct, 2),
        "sp500_sma_200": round(sp500_sma_200, 2),
        "sp500_ema_50": round(sp500_ema_50, 2),
        "sp500_vs_sma200_pct": round(sp500_vs_sma200_pct, 2),
        "sp500_vs_ema50_pct": round(sp500_vs_ema50_pct, 2),
        "vix_close": round(vix_close, 2),
        "vix_change_1d_pct": round(vix_change_1d_pct, 2),
        "us10y_yield": round(us10y_yield, 3),
        "us10y_change_1d_pct": round(us10y_change_1d_pct, 2),
        "as_of": str(sp_close_s.index[-1])[:10],
    }
