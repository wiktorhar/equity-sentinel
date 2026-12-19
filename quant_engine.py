from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf


class InvalidTickerError(ValueError):
    """Rzucany, gdy ticker nie istnieje lub nie zwraca danych cenowych."""


def _flatten_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df = df.copy()
        df.columns = df.columns.get_level_values(0)
    return df


def _clean_number(value: Any, as_int: bool = False) -> float | int | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return int(round(num)) if as_int else num


def _compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    # Gdy avg_loss == 0 i avg_gain > 0 -> RSI = 100; gdy oba 0 -> RSI = 50
    rsi = rsi.where(avg_loss != 0.0, np.where(avg_gain > 0.0, 100.0, 50.0))
    return rsi


def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    prev_close = df["Close"].astype(float).shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=min(period, len(df)), adjust=False).mean()


def _pct_change_sessions(close: pd.Series, sessions_back: int) -> float:
    if len(close) <= 1:
        return 0.0
    idx = max(0, len(close) - 1 - sessions_back)
    base = float(close.iloc[idx])
    last = float(close.iloc[-1])
    if base <= 0:
        return 0.0
    return ((last / base) - 1.0) * 100.0


def _pct_change_ytd(close: pd.Series) -> float:
    if close.empty:
        return 0.0
    last_ts = close.index[-1]
    year = getattr(last_ts, "year", None)
    if year is None:
        return _pct_change_sessions(close, len(close) - 1)
    same_year = close[close.index.year == year]
    if same_year.empty:
        return 0.0
    # Preferuj ostatnie zamknięcie poprzedniego roku jako punkt odniesienia YTD, jeśli istnieje
    prev_year = close[close.index.year < year]
    base = float(prev_year.iloc[-1]) if not prev_year.empty else float(same_year.iloc[0])
    last = float(close.iloc[-1])
    if base <= 0:
        return 0.0
    return ((last / base) - 1.0) * 100.0


def get_quick_quote(ticker: str) -> dict[str, Any]:
    norm = ticker.strip().upper()
    if not norm:
        raise InvalidTickerError("Ticker nie może być pusty.")

    t = yf.Ticker(norm)
    df = t.history(period="3mo", interval="1d")
    if df is None or df.empty:
        raise InvalidTickerError(f"Brak danych notowań dla tickera '{norm}'. Sprawdź poprawność symbolu.")

    df = _flatten_columns(df).dropna(subset=["Close"])
    if df.empty:
        raise InvalidTickerError(f"Ticker '{norm}' nie zawiera poprawnych cen zamknięcia.")

    close = df["Close"].astype(float)
    price = float(close.iloc[-1])
    change_1d = _pct_change_sessions(close, 1)
    change_1m = _pct_change_sessions(close, 21)

    ccy = "PLN" if norm.endswith(".WA") else "USD"
    try:
        fast_ccy = getattr(t.fast_info, "currency", None)
        if fast_ccy:
            ccy = str(fast_ccy).upper()
    except Exception:
        pass

    return {
        "ticker": norm,
        "price": round(price, 4),
        "change_1d_pct": round(change_1d, 2),
        "change_1m_pct": round(change_1m, 2),
        "currency": ccy,
    }


def analyze_ticker_quant(ticker: str) -> dict[str, Any]:
    norm = ticker.strip().upper()
    if not norm:
        raise InvalidTickerError("Ticker nie może być pusty.")

    yf_ticker = yf.Ticker(norm)
    df = yf_ticker.history(period="1y", interval="1d")
    if df is None or df.empty:
        raise InvalidTickerError(
            f"Nie znaleziono danych rynkowych dla tickera '{norm}'. Upewnij się, że symbol jest poprawny (np. NVDA, CDR.WA)."
        )

    df = _flatten_columns(df).copy()
    required_cols = {"Open", "High", "Low", "Close", "Volume"}
    if not required_cols.issubset(set(df.columns)):
        raise InvalidTickerError(f"Niekompletne dane OHLCV dla tickera '{norm}'.")

    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if len(df) < 5:
        raise InvalidTickerError(f"Zbyt krótka historia notowań dla '{norm}' ({len(df)} sesji).")

    df["Volume"] = df["Volume"].fillna(0.0).astype(float)
    close = df["Close"].astype(float)

    df["EMA_20"] = close.ewm(span=20, adjust=False).mean()
    df["EMA_50"] = close.ewm(span=50, adjust=False).mean()
    df["EMA_200"] = close.ewm(span=200, adjust=False).mean()
    df["RSI_14"] = _compute_rsi(close, period=14)
    df["ATR_14"] = _compute_atr(df, period=14)
    df["VOL_SMA_20"] = df["Volume"].rolling(window=min(20, len(df)), min_periods=1).mean()

    price = float(close.iloc[-1])
    ema_20 = float(df["EMA_20"].iloc[-1])
    ema_50 = float(df["EMA_50"].iloc[-1])
    ema_200 = float(df["EMA_200"].iloc[-1])

    rsi_series = df["RSI_14"].dropna()
    rsi_14 = float(rsi_series.iloc[-1]) if not rsi_series.empty else 50.0

    atr_series = df["ATR_14"].dropna()
    atr_14 = float(atr_series.iloc[-1]) if not atr_series.empty else 0.0

    high_52w = float(df["High"].astype(float).max())
    low_52w = float(df["Low"].astype(float).min())
    drawdown_52w = ((price / high_52w) - 1.0) * 100.0 if high_52w > 0 else 0.0

    # Wykrywanie dystrybucji: dni spadkowe w ostatnich 5 sesjach z wolumenem >= 1.30 * SMA20 wolumenu
    recent = df.tail(6).copy()
    recent["prev_close"] = recent["Close"].shift(1)
    recent_5 = recent.tail(5)
    dist_days = recent_5[
        (recent_5["Close"] < recent_5["prev_close"])
        & (recent_5["VOL_SMA_20"] > 0)
        & (recent_5["Volume"] >= 1.30 * recent_5["VOL_SMA_20"])
    ]
    distribution_days_count = int(len(dist_days))
    distribution_detected = distribution_days_count > 0

    technicals = {
        "EMA_20": round(ema_20, 4),
        "EMA_50": round(ema_50, 4),
        "EMA_200": round(ema_200, 4),
        "RSI_14": round(rsi_14, 2),
        "ATR_14": round(atr_14, 4),
        "ATR_14_pct": round((atr_14 / price) * 100.0, 2) if price > 0 else 0.0,
        "change_1d_pct": round(_pct_change_sessions(close, 1), 2),
        "change_1w_pct": round(_pct_change_sessions(close, 5), 2),
        "change_1m_pct": round(_pct_change_sessions(close, 21), 2),
        "change_3m_pct": round(_pct_change_sessions(close, 63), 2),
        "change_ytd_pct": round(_pct_change_ytd(close), 2),
        "high_52w": round(high_52w, 4),
        "low_52w": round(low_52w, 4),
        "drawdown_52w": round(drawdown_52w, 2),
        "distribution_detected": distribution_detected,
        "distribution_days_5d": distribution_days_count,
        "last_volume": int(round(float(df["Volume"].iloc[-1]))),
        "avg_volume_20d": int(round(float(df["VOL_SMA_20"].iloc[-1]))),
    }

    info: dict[str, Any] = {}
    try:
        raw_info = yf_ticker.info
        if isinstance(raw_info, dict):
            info = raw_info
    except Exception:
        info = {}

    default_ccy = "PLN" if norm.endswith(".WA") else "USD"
    raw_ccy = info.get("currency")
    if not raw_ccy:
        try:
            raw_ccy = getattr(yf_ticker.fast_info, "currency", None)
        except Exception:
            raw_ccy = None
    currency = str(raw_ccy or default_ccy).upper()

    fundamentals = {
        "name": str(info.get("longName") or info.get("shortName") or norm),
        "sector": str(info.get("sector") or info.get("industry") or "N/A"),
        "currency": currency,
        "marketCap": _clean_number(info.get("marketCap"), as_int=True),
        "trailingPE": _clean_number(info.get("trailingPE")),
        "forwardPE": _clean_number(info.get("forwardPE")),
        "priceToBook": _clean_number(info.get("priceToBook")),
        "revenueGrowth": _clean_number(info.get("revenueGrowth")),
        "earningsGrowth": _clean_number(info.get("earningsGrowth")),
        "operatingMargins": _clean_number(info.get("operatingMargins")),
        "profitMargins": _clean_number(info.get("profitMargins")),
        "debtToEquity": _clean_number(info.get("debtToEquity")),
        "freeCashflow": _clean_number(info.get("freeCashflow"), as_int=True),
    }

    return {
        "ticker": norm,
        "price": round(price, 4),
        "as_of": str(df.index[-1])[:10],
        "history": df,
        "technicals": technicals,
        "fundamentals": fundamentals,
    }
