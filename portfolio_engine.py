from __future__ import annotations

from typing import Any

import pandas as pd
import yfinance as yf

from quant_engine import get_quick_quote


def _fetch_direct_fx_rate(pair_symbol: str) -> float | None:
    try:
        df = yf.Ticker(pair_symbol).history(period="5d")
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df = df.copy()
            df.columns = df.columns.get_level_values(0)
        close = df["Close"].dropna().astype(float)
        if close.empty:
            return None
        rate = float(close.iloc[-1])
        if rate > 0:
            return rate
    except Exception:
        return None
    return None


def get_fx_rate(from_ccy: str, to_ccy: str) -> float:
    """
    Zwraca kurs przeliczeniowy z waluty `from_ccy` na `to_ccy` przy użyciu yfinance:
    1) 1.0 gdy waluty są identyczne
    2) para bezpośrednia {from_ccy}{to_ccy}=X
    3) para odwrotna 1 / {to_ccy}{from_ccy}=X
    4) triangulacja przez USD
    """
    src = (from_ccy or "USD").strip().upper()
    dst = (to_ccy or "PLN").strip().upper()

    # Obsługa podjednostek typu GBp / ZAc w Yahoo Finance
    scale = 1.0
    if from_ccy == "GBp":
        src = "GBP"
        scale = 0.01

    if src == dst:
        return scale

    direct = _fetch_direct_fx_rate(f"{src}{dst}=X")
    if direct is not None:
        return direct * scale

    inverse = _fetch_direct_fx_rate(f"{dst}{src}=X")
    if inverse is not None and inverse > 0:
        return (1.0 / inverse) * scale

    if src != "USD" and dst != "USD":
        src_to_usd = get_fx_rate(src, "USD")
        usd_to_dst = get_fx_rate("USD", dst)
        return src_to_usd * usd_to_dst * scale

    raise ValueError(f"Nie udało się pobrać kursu walutowego {src} -> {dst}.")


def evaluate_portfolio(
    positions: list[dict[str, Any]],
    base_currency: str = "PLN",
    quotes_override: dict[str, dict[str, Any]] | None = None,
    fx_override: dict[tuple[str, str], float] | None = None,
) -> dict[str, Any]:
    base_ccy = (base_currency or "PLN").strip().upper()
    fx_cache: dict[tuple[str, str], float] = dict(fx_override) if fx_override else {}

    def _resolve_fx(src_ccy: str) -> float:
        key = (src_ccy.upper(), base_ccy)
        if key not in fx_cache:
            fx_cache[key] = get_fx_rate(src_ccy, base_ccy)
        return fx_cache[key]

    evaluated: list[dict[str, Any]] = []
    total_value = 0.0
    total_cost = 0.0

    for pos in positions:
        ticker = str(pos["ticker"]).strip().upper()
        shares = float(pos["shares"])
        avg_entry = float(pos["avg_entry_price"])
        stop_loss = float(pos["stop_loss"]) if pos.get("stop_loss") is not None else None

        if quotes_override and ticker in quotes_override:
            quote = quotes_override[ticker]
        else:
            quote = get_quick_quote(ticker)

        current_price = float(quote["price"])
        native_ccy = str(pos.get("currency") or quote.get("currency") or ("PLN" if ticker.endswith(".WA") else "USD")).upper()
        fx_rate = _resolve_fx(native_ccy)

        native_cost = shares * avg_entry
        native_value = shares * current_price
        native_pnl = native_value - native_cost

        base_cost = native_cost * fx_rate
        base_value = native_value * fx_rate
        base_pnl = base_value - base_cost
        pnl_pct = ((current_price / avg_entry) - 1.0) * 100.0 if avg_entry > 0 else 0.0

        sl_distance_pct: float | None = None
        sl_breached = False
        if stop_loss is not None and stop_loss > 0:
            sl_distance_pct = ((current_price - stop_loss) / current_price) * 100.0 if current_price > 0 else 0.0
            sl_breached = current_price <= stop_loss

        total_value += base_value
        total_cost += base_cost

        evaluated.append(
            {
                "ticker": ticker,
                "name": str(pos.get("name") or ticker),
                "sector": str(pos.get("sector") or ""),
                "currency": native_ccy,
                "base_currency": base_ccy,
                "fx_rate": round(fx_rate, 6),
                "shares": shares,
                "avg_entry_price": round(avg_entry, 4),
                "current_price": round(current_price, 4),
                "change_1d_pct": round(float(quote.get("change_1d_pct", 0.0)), 2),
                "native_cost_basis": round(native_cost, 2),
                "native_value": round(native_value, 2),
                "native_pnl": round(native_pnl, 2),
                "cost_basis": round(base_cost, 2),
                "current_value": round(base_value, 2),
                "unrealized_pnl": round(base_pnl, 2),
                "unrealized_pnl_pct": round(pnl_pct, 2),
                "allocation_pct": 0.0,
                "stop_loss": round(stop_loss, 4) if stop_loss is not None else None,
                "stop_loss_distance_pct": round(sl_distance_pct, 2) if sl_distance_pct is not None else None,
                "stop_loss_breached": sl_breached,
                "notes": str(pos.get("notes") or ""),
            }
        )

    largest_ticker = ""
    largest_pct = 0.0
    for item in evaluated:
        alloc = (item["current_value"] / total_value) * 100.0 if total_value > 0 else 0.0
        item["allocation_pct"] = round(alloc, 2)
        if alloc > largest_pct:
            largest_pct = alloc
            largest_ticker = item["ticker"]

    evaluated.sort(key=lambda x: x["current_value"], reverse=True)

    total_pnl = total_value - total_cost
    total_pnl_pct = ((total_value / total_cost) - 1.0) * 100.0 if total_cost > 0 else 0.0

    return {
        "base_currency": base_ccy,
        "total_value": round(total_value, 2),
        "total_cost": round(total_cost, 2),
        "total_pnl": round(total_pnl, 2),
        "total_pnl_pct": round(total_pnl_pct, 2),
        "largest_position_ticker": largest_ticker,
        "largest_position_pct": round(largest_pct, 2),
        "positions_count": len(evaluated),
        "positions": evaluated,
        "fx_rates": {f"{src}->{dst}": round(rate, 6) for (src, dst), rate in fx_cache.items()},
    }
