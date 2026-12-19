from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from ai_analyst import is_api_key_configured
from database import get_all_tracked_tickers, get_latest_analyses_map, init_db
from macro_engine import get_macro_regime
from news_engine import get_company_and_macro_news
from portfolio_engine import get_fx_rate
from quant_engine import analyze_ticker_quant
from runner import run_single_ticker_analysis

DOCS_DIR = Path(__file__).resolve().parent / "docs"
DATA_DIR = DOCS_DIR / "data"


def export_static_snapshot(run_ai_if_key_present: bool = False) -> Path:
    init_db()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    macro = get_macro_regime()
    tickers = get_all_tracked_tickers()
    if not tickers:
        tickers = ["NVDA", "MSFT", "CDR.WA"]

    if run_ai_if_key_present and is_api_key_configured():
        for idx, sym in enumerate(tickers):
            try:
                run_single_ticker_analysis(sym, macro_data=macro)
            except Exception as exc:
                print(f"[WARN] AI scan skipped for {sym}: {exc}")

    analyses_map = get_latest_analyses_map()

    fx_rates = {"USD_PLN": 4.0, "EUR_PLN": 4.3, "PLN_USD": 0.25}
    try:
        usd_pln = get_fx_rate("USD", "PLN")
        eur_pln = get_fx_rate("EUR", "PLN")
        fx_rates = {
            "USD_PLN": round(usd_pln, 4),
            "EUR_PLN": round(eur_pln, 4),
            "PLN_USD": round(1.0 / usd_pln, 4) if usd_pln > 0 else 0.25,
            "EUR_USD": round(eur_pln / usd_pln, 4) if usd_pln > 0 else 1.08,
        }
    except Exception:
        pass

    stocks_payload: dict[str, Any] = {}
    for sym in tickers:
        try:
            q = analyze_ticker_quant(sym)
            hist_df = q["history"].tail(180)
            ohlcv = [
                {
                    "d": str(idx)[:10],
                    "o": round(float(row["Open"]), 2),
                    "h": round(float(row["High"]), 2),
                    "l": round(float(row["Low"]), 2),
                    "c": round(float(row["Close"]), 2),
                    "v": int(round(float(row["Volume"]))),
                    "e50": round(float(row["EMA_50"]), 2),
                    "e200": round(float(row["EMA_200"]), 2),
                }
                for idx, row in hist_df.iterrows()
            ]
            fund = q["fundamentals"]
            articles = get_company_and_macro_news(
                sym, str(fund.get("name") or sym), str(fund.get("sector") or "")
            )
            analysis = analyses_map.get(sym)
            stocks_payload[sym] = {
                "ticker": sym,
                "price": q["price"],
                "as_of": q["as_of"],
                "technicals": q["technicals"],
                "fundamentals": fund,
                "ohlcv": ohlcv,
                "articles": articles[:14],
                "analysis": (
                    {
                        "timestamp": str(analysis.get("timestamp") or "")[:16],
                        "action": analysis.get("action"),
                        "score": analysis.get("score"),
                        "macro_regime": analysis.get("macro_regime"),
                        "market_headwind_alert": analysis.get("market_headwind_alert", False),
                        "summary": analysis.get("summary"),
                        "position_advice": analysis.get("position_advice"),
                        "news_highlights": analysis.get("news_highlights_list") or [],
                        "bull_case": analysis.get("bull_case") or [],
                        "bear_case": analysis.get("bear_case") or [],
                        "support_level": analysis.get("support_level"),
                        "resistance_level": analysis.get("resistance_level"),
                    }
                    if analysis
                    else None
                ),
            }
        except Exception as exc:
            print(f"[WARN] Snapshot export failed for {sym}: {exc}")

    snapshot = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "macro": macro,
        "fx_rates": fx_rates,
        "tickers": list(stocks_payload.keys()),
        "stocks": stocks_payload,
    }
    out_file = DATA_DIR / "market_snapshot.json"
    out_file.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_file


if __name__ == "__main__":
    path = export_static_snapshot(run_ai_if_key_present=True)
    print(f"Snapshot zapisany: {path}")
