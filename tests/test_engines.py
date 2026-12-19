from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import ai_analyst
import database
import macro_engine
import news_engine
import portfolio_engine
import quant_engine


def test_database_seeding_positions_and_analyses(tmp_path: Path) -> None:
    db_file = tmp_path / "test_sentinel.db"
    database.init_db(db_file)

    wl = database.get_watchlist(db_file)
    wl_tickers = [item["ticker"] for item in wl]
    assert wl_tickers == ["NVDA", "MSFT", "CDR.WA"]

    # Dodanie pozycji nowego tickera automatycznie dopisuje go do watchlisty
    pos = database.add_or_update_position(
        ticker="AAPL",
        shares=2.5,
        avg_entry_price=200.0,
        stop_loss=180.0,
        notes="Konto IKE",
        db_path=db_file,
    )
    assert pos["ticker"] == "AAPL"
    assert pos["shares"] == pytest.approx(2.5)
    assert database.get_watchlist_item("AAPL", db_file) is not None

    # Uśrednianie istniejącej pozycji
    pos_avg = database.add_or_update_position(
        ticker="AAPL",
        shares=2.5,
        avg_entry_price=240.0,
        average_existing=True,
        db_path=db_file,
    )
    assert pos_avg["shares"] == pytest.approx(5.0)
    assert pos_avg["avg_entry_price"] == pytest.approx(220.0)
    assert pos_avg["stop_loss"] == pytest.approx(180.0)

    # Zapis i odczyt analizy
    aid = database.save_analysis(
        ticker="AAPL",
        price=235.0,
        action="ACCUMULATE",
        score=6,
        macro_regime="RISK-ON",
        summary="Solidny trend wzrostowy.",
        position_advice="Trzymaj i przesuń Stop Loss na 205 USD.",
        news_highlights=[
            {
                "fact_summary": "Nowe wyniki przewyższyły konsensus.",
                "source_name": "Reuters",
                "url": "https://example.com/aapl",
            }
        ],
        articles=[
            {
                "title": "Apple beats",
                "source": "Reuters",
                "published": "2026-12-17",
                "url": "https://example.com/aapl",
                "category": "company",
            }
        ],
        bull_points=["Silny FCF", "Wzrost usług", "Powyżej EMA 50"],
        bear_points=["Wysoka wycena", "Ryzyko ceł", "Konkurencja w Chinach"],
        support_level=215.0,
        resistance_level=250.0,
        raw_metrics={"rsi": 61.2},
        market_headwind_alert=False,
        db_path=db_file,
    )
    assert aid > 0
    latest = database.get_latest_analysis("AAPL", db_file)
    assert latest is not None
    assert latest["action"] == "ACCUMULATE"
    assert latest["news_highlights_list"][0]["url"] == "https://example.com/aapl"
    assert len(database.get_analysis_history("AAPL", db_path=db_file)) == 1

    assert database.close_position("AAPL", db_file) is True
    assert database.get_position_by_ticker("AAPL", db_file) is None


def test_macro_regime_logic_and_live_fetch() -> None:
    assert macro_engine.determine_macro_regime(5000, 5200, 5100, 18) == "RISK-OFF"
    assert macro_engine.determine_macro_regime(5500, 5200, 5400, 26) == "RISK-OFF"
    assert macro_engine.determine_macro_regime(5300, 5200, 5400, 17) == "NEUTRAL"
    assert macro_engine.determine_macro_regime(5500, 5200, 5400, 22) == "NEUTRAL"
    assert macro_engine.determine_macro_regime(5500, 5200, 5400, 15) == "RISK-ON"

    live = macro_engine.get_macro_regime()
    assert live["regime"] in {"RISK-ON", "NEUTRAL", "RISK-OFF"}
    for key in (
        "sp500_close",
        "sp500_sma_200",
        "sp500_ema_50",
        "vix_close",
        "us10y_yield",
    ):
        val = live[key]
        assert isinstance(val, (int, float))
        assert not math.isnan(val)


def test_news_engine_parsing_and_live_links() -> None:
    sample_mixed = [
        {
            "content": {
                "title": "Nested News Story",
                "pubDate": "2026-12-17T10:00:00Z",
                "provider": {"displayName": "Yahoo Finance"},
                "canonicalUrl": {"url": "https://finance.yahoo.com/news/nested"},
            }
        },
        {
            "title": "Flat News Story",
            "link": "https://example.com/flat",
            "publisher": "MarketWatch",
            "providerPublishTime": 1765965600,
        },
        {
            "title": "Invalid Link Story",
            "link": "ftp://invalid.url/item",
            "publisher": "Bad",
        },
    ]
    parsed = news_engine.parse_yfinance_news_items(sample_mixed)
    assert len(parsed) == 2
    assert parsed[0]["url"] == "https://finance.yahoo.com/news/nested"
    assert parsed[1]["url"] == "https://example.com/flat"

    nvda_news = news_engine.get_company_and_macro_news("NVDA", "NVIDIA", "Technology")
    assert len(nvda_news) >= 3
    for art in nvda_news:
        assert art["url"].startswith(("http://", "https://"))
        assert art["category"] in {"company", "macro"}
        assert art["title"]

    cdr_news = news_engine.get_company_and_macro_news("CDR.WA", "CD Projekt", "Communication Services")
    assert len(cdr_news) >= 2
    for art in cdr_news:
        assert art["url"].startswith(("http://", "https://"))


def test_quant_engine_live_us_and_gpw_and_invalid_ticker() -> None:
    for ticker, expected_ccy in (("NVDA", "USD"), ("CDR.WA", "PLN")):
        res = quant_engine.analyze_ticker_quant(ticker)
        assert res["ticker"] == ticker
        assert res["price"] > 0
        assert not math.isnan(res["price"])
        assert not res["history"].empty
        assert not hasattr(res["history"].columns, "levels")

        tech = res["technicals"]
        for k in (
            "EMA_20",
            "EMA_50",
            "EMA_200",
            "RSI_14",
            "ATR_14",
            "change_1d_pct",
            "change_1w_pct",
            "change_1m_pct",
            "change_3m_pct",
            "change_ytd_pct",
            "drawdown_52w",
        ):
            assert isinstance(tech[k], (int, float))
            assert not math.isnan(tech[k])
        assert isinstance(tech["distribution_detected"], bool)
        assert res["fundamentals"]["currency"] == expected_ccy

    with pytest.raises(quant_engine.InvalidTickerError):
        quant_engine.analyze_ticker_quant("TOTALLY_INVALID_TICKER_XYZ123")


def test_portfolio_engine_fx_and_multicurrency_valuation() -> None:
    assert portfolio_engine.get_fx_rate("PLN", "PLN") == pytest.approx(1.0)
    usd_pln = portfolio_engine.get_fx_rate("USD", "PLN")
    eur_pln = portfolio_engine.get_fx_rate("EUR", "PLN")
    pln_usd = portfolio_engine.get_fx_rate("PLN", "USD")
    assert 2.5 <= usd_pln <= 6.0
    assert 3.0 <= eur_pln <= 6.5
    assert 0.15 <= pln_usd <= 0.45

    sample_positions = [
        {
            "ticker": "NVDA",
            "name": "NVIDIA",
            "shares": 2.0,
            "avg_entry_price": 100.0,
            "stop_loss": 90.0,
            "currency": "USD",
            "notes": "USA",
        },
        {
            "ticker": "CDR.WA",
            "name": "CD Projekt",
            "shares": 10.0,
            "avg_entry_price": 150.0,
            "stop_loss": 200.0,
            "currency": "PLN",
            "notes": "GPW",
        },
        {
            "ticker": "SAP.DE",
            "name": "SAP",
            "shares": 1.0,
            "avg_entry_price": 200.0,
            "stop_loss": None,
            "currency": "EUR",
            "notes": "EU",
        },
    ]
    quotes_mock = {
        "NVDA": {"price": 120.0, "change_1d_pct": 1.5, "currency": "USD"},
        "CDR.WA": {"price": 180.0, "change_1d_pct": -0.5, "currency": "PLN"},
        "SAP.DE": {"price": 220.0, "change_1d_pct": 0.8, "currency": "EUR"},
    }
    eval_pln = portfolio_engine.evaluate_portfolio(
        sample_positions,
        base_currency="PLN",
        quotes_override=quotes_mock,
    )
    assert eval_pln["base_currency"] == "PLN"
    assert eval_pln["total_value"] > eval_pln["total_cost"]
    assert sum(p["allocation_pct"] for p in eval_pln["positions"]) == pytest.approx(100.0, abs=0.2)

    cdr_row = next(p for p in eval_pln["positions"] if p["ticker"] == "CDR.WA")
    assert cdr_row["stop_loss_breached"] is True

    eval_usd = portfolio_engine.evaluate_portfolio(
        sample_positions,
        base_currency="USD",
        quotes_override=quotes_mock,
    )
    assert eval_usd["base_currency"] == "USD"
    assert eval_usd["total_value"] < eval_pln["total_value"]


def test_ai_analyst_url_filter_and_429_retry() -> None:
    input_articles = [
        {"title": "T1", "source": "Reuters", "published": "2026-12-17", "url": "https://reuters.com/1"},
        {"title": "T2", "source": "Bloomberg", "published": "2026-12-17", "url": "https://bloomberg.com/2"},
    ]
    raw_highlights = [
        ai_analyst.NewsHighlight(
            fact_summary="Dokładny link z wejścia.",
            source_name="Reuters",
            url="https://reuters.com/1",
        ),
        ai_analyst.NewsHighlight(
            fact_summary="Ucięty link, ale źródło pasuje.",
            source_name="Bloomberg",
            url="https://bloomberg.com/hallucinated",
        ),
        ai_analyst.NewsHighlight(
            fact_summary="Całkowicie wymyślony link.",
            source_name="FakeNews",
            url="https://fake.example.com/x",
        ),
    ]
    filtered = ai_analyst.validate_news_highlights(raw_highlights, input_articles)
    assert len(filtered) == 2
    assert filtered[0].url == "https://reuters.com/1"
    assert filtered[1].url == "https://bloomberg.com/2"

    # Test mechanizmu retry dla 429 (20s, 40s)
    sleep_calls: list[float] = []

    class FakeModels:
        def __init__(self) -> None:
            self.calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            if self.calls < 3:
                raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

            class Resp:
                parsed = ai_analyst.StockAnalysisResult(
                    action="HOLD",
                    score=2,
                    market_headwind_alert=False,
                    executive_summary="Neutralny obraz po odbiciu.",
                    news_highlights=[
                        ai_analyst.NewsHighlight(
                            fact_summary="Fakt z Reuters.",
                            source_name="Reuters",
                            url="https://reuters.com/1",
                        )
                    ],
                    position_management_advice="Utrzymaj obecną pozycję.",
                    bull_case=["A", "B", "C"],
                    bear_case=["X", "Y", "Z"],
                    suggested_support=110.0,
                    suggested_resistance=140.0,
                )

            return Resp()

    class FakeClient:
        def __init__(self) -> None:
            self.models = FakeModels()

    fake_client = FakeClient()
    res = ai_analyst.analyze_stock_with_gemini(
        ticker="NVDA",
        macro_data={"regime": "NEUTRAL"},
        quant_data={"price": 125.0, "technicals": {}, "fundamentals": {}},
        articles=input_articles,
        client=fake_client,
        sleep_fn=lambda sec: sleep_calls.append(sec),
    )
    assert sleep_calls == [20, 40]
    assert res.action == "HOLD"
    assert res.news_highlights[0].url == "https://reuters.com/1"


def test_save_and_load_api_key_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("GEMINI_API_KEY=\n", encoding="utf-8")

    # Długi token zastępczy z proxy w os.environ powinien zostać zignorowany
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 219)
    assert ai_analyst.is_api_key_configured(env_path=env_file) is False
    with pytest.raises(ai_analyst.MissingAPIKeyError):
        ai_analyst.get_gemini_api_key(env_path=env_file)

    # Zapis prawidłowego klucza do .env ma priorytet i ustawia chmod 600
    ai_analyst.save_api_key_to_env("AIzaSyTestKey1234567890", env_path=env_file)
    assert ai_analyst.is_api_key_configured(env_path=env_file) is True
    assert ai_analyst.get_gemini_api_key(env_path=env_file) == "AIzaSyTestKey1234567890"
    assert (env_file.stat().st_mode & 0o777) == 0o600


def test_streamlit_app_renders_without_exceptions() -> None:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
    at.run()
    assert len(at.exception) == 0


def test_streamlit_app_renders_without_env_or_api_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(ai_analyst, "ENV_PATH", tmp_path / "nonexistent.env")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=60)
    at.run()
    assert len(at.exception) == 0
    assert any("GEMINI_API_KEY" in str(el.value) for el in at.info)
