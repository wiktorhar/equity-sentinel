from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from ai_analyst import (
    MissingAPIKeyError,
    analyze_stock_with_gemini,
    get_gemini_api_key,
)
from database import (
    add_to_watchlist,
    get_all_positions,
    get_all_tracked_tickers,
    get_position_by_ticker,
    init_db,
    normalize_ticker,
    save_analysis,
)
from macro_engine import get_macro_regime
from news_engine import get_company_and_macro_news
from portfolio_engine import evaluate_portfolio
from quant_engine import analyze_ticker_quant


def run_single_ticker_analysis(
    ticker: str,
    macro_data: dict[str, Any] | None = None,
    portfolio_eval: dict[str, Any] | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    norm_ticker = normalize_ticker(ticker)
    init_db(db_path)

    if macro_data is None:
        macro_data = get_macro_regime()

    quant_data = analyze_ticker_quant(norm_ticker)
    fundamentals = quant_data.get("fundamentals", {})

    add_to_watchlist(
        ticker=norm_ticker,
        name=str(fundamentals.get("name") or norm_ticker),
        sector=str(fundamentals.get("sector") or ""),
        currency=str(fundamentals.get("currency") or ""),
        db_path=db_path,
    )

    position_context: dict[str, Any] | None = None
    if portfolio_eval and isinstance(portfolio_eval.get("positions"), list):
        for p in portfolio_eval["positions"]:
            if p.get("ticker") == norm_ticker:
                position_context = p
                break
    else:
        pos_row = get_position_by_ticker(norm_ticker, db_path=db_path)
        if pos_row:
            all_pos = get_all_positions(db_path=db_path)
            eval_res = evaluate_portfolio(
                all_pos,
                base_currency="PLN",
                quotes_override={
                    norm_ticker: {
                        "price": quant_data["price"],
                        "change_1d_pct": quant_data["technicals"].get("change_1d_pct", 0.0),
                        "currency": fundamentals.get("currency", "USD"),
                    }
                },
            )
            for p in eval_res["positions"]:
                if p.get("ticker") == norm_ticker:
                    position_context = p
                    break

    articles = get_company_and_macro_news(
        ticker=norm_ticker,
        company_name=str(fundamentals.get("name") or norm_ticker),
        sector=str(fundamentals.get("sector") or ""),
    )

    ai_result = analyze_stock_with_gemini(
        ticker=norm_ticker,
        macro_data=macro_data,
        quant_data=quant_data,
        articles=articles,
        position_data=position_context,
    )

    highlights_dicts = [h.model_dump() for h in ai_result.news_highlights]
    raw_metrics = {
        "technicals": quant_data.get("technicals", {}),
        "fundamentals": fundamentals,
        "macro": {
            "regime": macro_data.get("regime"),
            "sp500_close": macro_data.get("sp500_close"),
            "vix_close": macro_data.get("vix_close"),
            "us10y_yield": macro_data.get("us10y_yield"),
        },
    }

    analysis_id = save_analysis(
        ticker=norm_ticker,
        price=quant_data["price"],
        action=ai_result.action,
        score=ai_result.score,
        macro_regime=str(macro_data.get("regime") or "NEUTRAL"),
        summary=ai_result.executive_summary,
        position_advice=ai_result.position_management_advice,
        news_highlights=highlights_dicts,
        articles=articles,
        bull_points=ai_result.bull_case,
        bear_points=ai_result.bear_case,
        support_level=ai_result.suggested_support,
        resistance_level=ai_result.suggested_resistance,
        raw_metrics=raw_metrics,
        market_headwind_alert=ai_result.market_headwind_alert,
        db_path=db_path,
    )

    return {
        "analysis_id": analysis_id,
        "ticker": norm_ticker,
        "price": quant_data["price"],
        "action": ai_result.action,
        "score": ai_result.score,
        "market_headwind_alert": ai_result.market_headwind_alert,
        "news_highlights": highlights_dicts,
        "articles_count": len(articles),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AI Equity Sentinel — skaner portfela i watchlisty w tle (Gemini 2.5 Flash)."
    )
    parser.add_argument(
        "--ticker",
        type=str,
        default=None,
        help="Opcjonalny pojedynczy ticker do przeskanowania (np. NVDA lub CDR.WA).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=7.0,
        help="Opóźnienie w sekundach między kolejnymi wywołaniami Gemini API (domyślnie 7s).",
    )
    args = parser.parse_args(argv)

    init_db()
    try:
        get_gemini_api_key()
    except MissingAPIKeyError as exc:
        print(f"[BŁĄD KONFIGURACJI] {exc}", file=sys.stderr)
        return 1

    tickers = (
        [normalize_ticker(args.ticker)]
        if args.ticker
        else get_all_tracked_tickers()
    )
    if not tickers:
        print("Brak spółek na watchliście oraz w portfelu.")
        return 0

    print(f"Rozpoczynam skanowanie makro oraz {len(tickers)} spółek: {', '.join(tickers)}")
    macro_data = get_macro_regime()
    print(f"[MAKRO] Reżim: {macro_data['regime']} | {macro_data['summary']}")

    positions = get_all_positions()
    portfolio_eval = evaluate_portfolio(positions, base_currency="PLN") if positions else None

    failures = 0
    for idx, ticker in enumerate(tickers):
        print(f"[{idx + 1}/{len(tickers)}] Analizuję {ticker}...")
        try:
            res = run_single_ticker_analysis(
                ticker=ticker,
                macro_data=macro_data,
                portfolio_eval=portfolio_eval,
            )
            print(
                f"  -> {res['ticker']}: {res['action']} (score={res['score']:+d}) | "
                f"cena={res['price']} | linki zweryfikowane={len(res['news_highlights'])}/{res['articles_count']}"
            )
        except Exception as exc:
            failures += 1
            print(f"  -> BŁĄD dla {ticker}: {exc}", file=sys.stderr)

        if idx < len(tickers) - 1 and args.delay > 0:
            print(f"  -> Oczekiwanie {args.delay:.0f}s na limit zapytań API...")
            time.sleep(args.delay)

    print("Skanowanie zakończone.")
    return 1 if failures and len(tickers) == 1 else 0


if __name__ == "__main__":
    raise SystemExit(main())
