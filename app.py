from __future__ import annotations

import html
import json
import time
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from ai_analyst import MissingAPIKeyError, is_api_key_configured, save_api_key_to_env
from database import (
    add_or_update_position,
    add_to_watchlist,
    close_position,
    get_all_positions,
    get_all_tracked_tickers,
    get_analysis_history,
    get_latest_analyses_map,
    get_latest_analysis,
    get_position_by_ticker,
    get_watchlist,
    init_db,
    normalize_ticker,
    remove_from_watchlist,
)
from macro_engine import get_macro_regime
from news_engine import get_company_and_macro_news
from portfolio_engine import evaluate_portfolio
from quant_engine import InvalidTickerError, analyze_ticker_quant, get_quick_quote
from runner import run_single_ticker_analysis
from styles import (
    inject_custom_css,
    render_action_badge,
    render_case_card,
    render_kpi_card,
    render_macro_banner,
    render_metric_tile,
    render_terminal_header,
    render_verdict_card,
)

st.set_page_config(
    page_title="AI Equity Sentinel — Terminal Rynkowy",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
inject_custom_css()


# ---------------------------------------------------------------------------
# Warstwa cache dla wywołań sieciowych (TTL = 300s)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=300, show_spinner=False)
def cached_macro_regime() -> dict[str, Any]:
    return get_macro_regime()


@st.cache_data(ttl=300, show_spinner=False)
def cached_quick_quote(ticker: str) -> dict[str, Any]:
    return get_quick_quote(ticker)


@st.cache_data(ttl=300, show_spinner=False)
def cached_quant_data(ticker: str) -> dict[str, Any]:
    return analyze_ticker_quant(ticker)


@st.cache_data(ttl=300, show_spinner=False)
def cached_evaluate_portfolio(positions_json: str, base_currency: str) -> dict[str, Any]:
    positions = json.loads(positions_json) if positions_json else []
    return evaluate_portfolio(positions, base_currency=base_currency)


@st.cache_data(ttl=300, show_spinner=False)
def cached_company_and_macro_news(ticker: str, company_name: str, sector: str) -> list[dict[str, str]]:
    return get_company_and_macro_news(ticker=ticker, company_name=company_name, sector=sector)


# ---------------------------------------------------------------------------
# Pomocnicze formatowanie liczb
# ---------------------------------------------------------------------------

def _fmt_money(value: float | None, ccy: str, signed: bool = False) -> str:
    if value is None:
        return "—"
    prefix = "+" if signed and value > 0 else ""
    return f"{prefix}{value:,.2f} {ccy}"


def _fmt_pct(value: float | None, mult: float = 1.0, signed: bool = False) -> str:
    if value is None:
        return "—"
    val = float(value) * mult
    prefix = "+" if signed and val > 0 else ""
    return f"{prefix}{val:.2f}%"


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{decimals}f}"


def _fmt_large_money(value: int | float | None, ccy: str = "") -> str:
    if value is None:
        return "—"
    num = float(value)
    sign = "-" if num < 0 else ""
    abs_n = abs(num)
    if abs_n >= 1e12:
        s = f"{sign}{abs_n / 1e12:.2f}T"
    elif abs_n >= 1e9:
        s = f"{sign}{abs_n / 1e9:.2f}B"
    elif abs_n >= 1e6:
        s = f"{sign}{abs_n / 1e6:.2f}M"
    else:
        s = f"{sign}{abs_n:,.0f}"
    return f"{s} {ccy}".strip()


# ---------------------------------------------------------------------------
# Sidebar — Zarządzanie Portfelem i Watchlistą
# ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown("### ⚙️ Terminal & Portfel")
    base_currency = st.radio(
        "Waluta bazowa portfela",
        options=["PLN", "USD"],
        horizontal=True,
        key="base_currency_selector",
    )

    if st.button("🔄 Odśwież ceny (wyczyść cache)", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    api_ready = is_api_key_configured()
    with st.expander("🔑 Klucz Gemini API (.env)", expanded=not api_ready):
        if st.session_state.pop("api_key_saved_notice", False):
            st.success("Klucz API został zapisany w pliku `.env`.")
        if api_ready:
            st.success("✅ Klucz API skonfigurowany")
        else:
            st.warning("⚠️ Wklej klucz API poniżej, aby włączyć analizę AI")

        with st.form("api_key_form", clear_on_submit=True):
            api_key_input = st.text_input(
                "GEMINI_API_KEY",
                type="password",
                placeholder="AIzaSy...",
            )
            api_key_submit = st.form_submit_button(
                "💾 Zapisz klucz do .env",
                use_container_width=True,
                type="primary",
            )
        if api_key_submit:
            try:
                save_api_key_to_env(api_key_input)
                st.session_state["api_key_saved_notice"] = True
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Nie udało się zapisać klucza: {exc}")

    st.divider()

    # Sekcja: Dodaj lub edytuj pozycję w portfelu
    st.markdown("#### 💼 Dodaj lub edytuj pozycję w portfelu")
    with st.form("position_form", clear_on_submit=True):
        pos_ticker = st.text_input("Ticker", placeholder="np. NVDA, CDR.WA")
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            pos_shares = st.number_input(
                "Liczba akcji",
                min_value=0.0001,
                value=1.0,
                step=0.5,
                format="%.4f",
            )
        with col_s2:
            pos_avg_price = st.number_input(
                "Śr. cena zakupu",
                min_value=0.0001,
                value=100.0,
                step=1.0,
                format="%.4f",
            )
        pos_stop_loss = st.number_input(
            "Opcjonalny Stop Loss (0 = brak)",
            min_value=0.0,
            value=0.0,
            step=1.0,
            format="%.4f",
        )
        pos_notes = st.text_input("Notatka", placeholder="np. Konto IKE, Swing 4H")
        pos_average = st.checkbox("Uśrednij z istniejącą pozycją", value=False)
        pos_submit = st.form_submit_button("💾 Zapisz pozycję", use_container_width=True, type="primary")

    if pos_submit:
        norm_p = normalize_ticker(pos_ticker)
        if not norm_p:
            st.error("Podaj poprawny symbol tickera (np. NVDA lub CDR.WA).")
        else:
            try:
                with st.spinner(f"Weryfikuję ticker {norm_p}..."):
                    quote = cached_quick_quote(norm_p)
                    name_meta, sector_meta = norm_p, ""
                    try:
                        q_full = cached_quant_data(norm_p)
                        name_meta = q_full["fundamentals"].get("name") or norm_p
                        sector_meta = q_full["fundamentals"].get("sector") or ""
                    except Exception:
                        pass
                add_or_update_position(
                    ticker=norm_p,
                    shares=float(pos_shares),
                    avg_entry_price=float(pos_avg_price),
                    stop_loss=float(pos_stop_loss) if pos_stop_loss > 0 else None,
                    notes=pos_notes,
                    average_existing=pos_average,
                    name=name_meta,
                    sector=sector_meta,
                    currency=quote.get("currency", ""),
                )
                st.session_state["selected_ticker"] = norm_p
                st.success(f"Zapisano pozycję {norm_p}.")
                st.rerun()
            except InvalidTickerError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Błąd zapisu pozycji: {exc}")

    st.divider()

    # Sekcja: Dodaj spółkę do obserwacji (Watchlist)
    st.markdown("#### 👁️ Dodaj spółkę do obserwacji (Watchlist)")
    with st.form("watchlist_form", clear_on_submit=True):
        wl_ticker = st.text_input("Ticker spółki", placeholder="np. AAPL, PKO.WA")
        wl_notes = st.text_input("Notatka obserwacji", placeholder="Opcjonalna notatka")
        wl_submit = st.form_submit_button("➕ Dodaj i przeanalizuj", use_container_width=True)

    if wl_submit:
        norm_w = normalize_ticker(wl_ticker)
        if not norm_w:
            st.error("Podaj poprawny ticker.")
        else:
            try:
                with st.spinner(f"Pobieram dane dla {norm_w}..."):
                    q_data = cached_quant_data(norm_w)
                    fund = q_data.get("fundamentals", {})
                    add_to_watchlist(
                        ticker=norm_w,
                        name=str(fund.get("name") or norm_w),
                        sector=str(fund.get("sector") or ""),
                        currency=str(fund.get("currency") or ""),
                        notes=wl_notes,
                    )
                st.session_state["selected_ticker"] = norm_w
                if is_api_key_configured():
                    with st.spinner(f"Gemini 2.5 Flash analizuje {norm_w}..."):
                        macro_now = cached_macro_regime()
                        run_single_ticker_analysis(norm_w, macro_data=macro_now)
                    st.success(f"Dodano i przeanalizowano {norm_w}.")
                else:
                    st.warning(f"Dodano {norm_w} do obserwacji (analiza AI wymaga klucza GEMINI_API_KEY w `.env`).")
                st.rerun()
            except InvalidTickerError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Nie udało się dodać spółki {norm_w}: {exc}")

    st.divider()

    # Lista obserwowanych spółek + usuwanie + Skanuj wszystkie
    st.markdown("#### 📋 Lista obserwowanych")
    watchlist_items = get_watchlist()
    if not watchlist_items:
        st.caption("Watchlista jest pusta.")
    else:
        for item in watchlist_items:
            t_sym = item["ticker"]
            c_name, c_del = st.columns([0.78, 0.22])
            with c_name:
                st.markdown(
                    f'<div style="padding-top:4px;"><span class="mono-num" style="font-weight:700; color:#E6EDF3;">{html.escape(t_sym)}</span> '
                    f'<span style="font-size:0.75rem; color:#8B949E;">{html.escape((item.get("name") or "")[:20])}</span></div>',
                    unsafe_allow_html=True,
                )
            with c_del:
                if st.button("✕", key=f"del_wl_{t_sym}", help=f"Usuń {t_sym} z obserwacji"):
                    remove_from_watchlist(t_sym)
                    st.rerun()

    st.markdown("")
    scan_all_clicked = st.button("🚀 Skanuj wszystkie spółki teraz", use_container_width=True, type="primary")
    if scan_all_clicked:
        if not is_api_key_configured():
            st.error("Skonfiguruj `GEMINI_API_KEY` w pliku `.env`, aby uruchomić skanowanie AI.")
        else:
            tracked = get_all_tracked_tickers()
            if not tracked:
                st.info("Brak spółek do przeskanowania.")
            else:
                progress_bar = st.progress(0.0)
                status_box = st.empty()
                try:
                    macro_now = cached_macro_regime()
                    pos_list = get_all_positions()
                    pos_json = json.dumps(pos_list, sort_keys=True, default=str)
                    pf_eval = cached_evaluate_portfolio(pos_json, base_currency) if pos_list else None
                except Exception as exc:
                    st.error(f"Błąd pobierania danych makro/portfela: {exc}")
                    tracked = []
                    macro_now = None
                    pf_eval = None

                total = len(tracked)
                errors_found: list[str] = []
                for idx, sym in enumerate(tracked):
                    status_box.info(f"Analizuję {sym} ({idx + 1}/{total})...")
                    try:
                        run_single_ticker_analysis(sym, macro_data=macro_now, portfolio_eval=pf_eval)
                    except MissingAPIKeyError as exc:
                        errors_found.append(str(exc))
                        break
                    except Exception as exc:
                        errors_found.append(f"{sym}: {exc}")

                    progress_bar.progress((idx + 1) / total)
                    if idx < total - 1:
                        status_box.info(
                            f"Przeanalizowano {sym} ({idx + 1}/{total}). Oczekiwanie 7s na limit API..."
                        )
                        time.sleep(7)

                if errors_found:
                    st.error("Wystąpiły błędy podczas skanowania: " + " | ".join(errors_found))
                else:
                    status_box.success(f"Zakończono skanowanie {total} spółek.")
                st.rerun()


# ---------------------------------------------------------------------------
# Główny widok — Nagłówek i Górny pasek makro
# ---------------------------------------------------------------------------

render_terminal_header()

try:
    macro_data = cached_macro_regime()
except Exception as exc:
    macro_data = None
    st.error(f"Błąd pobierania wskaźników makroekonomicznych: {exc}")

render_macro_banner(macro_data)

if not api_ready:
    st.info(
        "🔑 **Tryb danych rynkowych na żywo (bez klucza Gemini API):** "
        "Notowania, wycena portfela, wykresy świecowe i artykuły działają w pełni poprawnie. "
        "Aby włączyć rekomendacje AI, wpisz klucz `GEMINI_API_KEY` w sekcji **„🔑 Klucz Gemini API (.env)”** w lewym panelu bocznym lub w pliku `.env`."
    )

positions_db = get_all_positions()
watchlist_db = get_watchlist()
latest_analyses = get_latest_analyses_map()

portfolio_eval: dict[str, Any] | None = None
portfolio_error: str | None = None
if positions_db:
    try:
        positions_json_key = json.dumps(positions_db, sort_keys=True, default=str)
        portfolio_eval = cached_evaluate_portfolio(positions_json_key, base_currency)
    except Exception as exc:
        portfolio_error = str(exc)

tab_portfolio, tab_radar, tab_deep_dive = st.tabs(
    [
        "💼 Mój Portfel & Pozycje",
        "📡 Radar Rynkowy (Watchlist)",
        "🔬 Analiza Szczegółowa Spółki (Deep-Dive)",
    ]
)


# ---------------------------------------------------------------------------
# Zakładka 1: Mój Portfel & Pozycje
# ---------------------------------------------------------------------------

with tab_portfolio:
    if portfolio_error:
        st.error(f"Błąd wyceny portfela: {portfolio_error}")
    elif not positions_db or not portfolio_eval:
        st.markdown(
            """
            <div class="sentinel-panel" style="text-align:center; padding:34px 20px;">
                <div style="font-size:1.1rem; font-weight:700; color:#E6EDF3; margin-bottom:6px;">
                    Brak otwartych pozycji w portfelu
                </div>
                <div style="font-size:0.9rem; color:#8B949E;">
                    Użyj formularza <b>„Dodaj lub edytuj pozycję w portfelu”</b> w panelu bocznym po lewej, aby śledzić realną wartość portfela, alokację oraz zysk/stratę P&amp;L w PLN lub USD.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        ccy = portfolio_eval["base_currency"]
        total_val = portfolio_eval["total_value"]
        total_cost = portfolio_eval["total_cost"]
        total_pnl = portfolio_eval["total_pnl"]
        total_pnl_pct = portfolio_eval["total_pnl_pct"]
        largest_t = portfolio_eval["largest_position_ticker"] or "—"
        largest_pct = portfolio_eval["largest_position_pct"]

        pnl_tone = "pos" if total_pnl >= 0 else "neg"
        conc_tone = "warn" if largest_pct >= 35.0 else "cyan"

        k1, k2, k3, k4 = st.columns(4)
        with k1:
            render_kpi_card(
                label="Łączna wartość portfela",
                value=_fmt_money(total_val, ccy),
                delta_text=f"Pozycje: {portfolio_eval['positions_count']}",
                delta_tone="cyan",
                sublabel=f"Waluta bazowa: {ccy}",
            )
        with k2:
            render_kpi_card(
                label="Zainwestowany kapitał",
                value=_fmt_money(total_cost, ccy),
                delta_text="Baza kosztowa (FX live)",
                delta_tone="neutral",
                sublabel="Przeliczenie po kursach bieżących",
            )
        with k3:
            render_kpi_card(
                label="Całkowity P&L (niezrealizowany)",
                value=_fmt_money(total_pnl, ccy, signed=True),
                delta_text=_fmt_pct(total_pnl_pct, signed=True),
                delta_tone=pnl_tone,
                sublabel="Łączny zwrot od ceny wejścia",
            )
        with k4:
            render_kpi_card(
                label="Największa pozycja",
                value=f"{largest_t} ({largest_pct:.1f}%)",
                delta_text="Wysoka koncentracja!" if largest_pct >= 35.0 else "Zdywersyfikowany udział",
                delta_tone=conc_tone,
                sublabel="Ryzyko koncentracji portfela",
            )

        st.markdown("<div style='height:14px;'></div>", unsafe_allow_html=True)

        # Dwa wykresy Plotly Dark obok siebie
        pos_items = portfolio_eval["positions"]
        c_chart1, c_chart2 = st.columns(2)
        with c_chart1:
            fig_donut = go.Figure(
                data=[
                    go.Pie(
                        labels=[p["ticker"] for p in pos_items],
                        values=[p["current_value"] for p in pos_items],
                        hole=0.58,
                        textinfo="label+percent",
                        textfont=dict(family="JetBrains Mono, monospace", size=12, color="#E6EDF3"),
                        marker=dict(
                            colors=["#00E5FF", "#00E676", "#38BDF8", "#FFB300", "#FF7043", "#26A69A"],
                            line=dict(color="#090C10", width=2),
                        ),
                        hovertemplate="<b>%{label}</b><br>Wartość: %{value:,.2f} "
                        + ccy
                        + "<br>Udział: %{percent}<extra></extra>",
                    )
                ]
            )
            fig_donut.update_layout(
                title=dict(text="Struktura portfela wg spółek", font=dict(size=14, color="#E6EDF3")),
                paper_bgcolor="#11161F",
                plot_bgcolor="#11161F",
                font=dict(family="Plus Jakarta Sans, sans-serif", color="#E6EDF3"),
                margin=dict(t=46, b=20, l=20, r=20),
                height=340,
                legend=dict(orientation="h", yanchor="bottom", y=-0.12, xanchor="center", x=0.5),
            )
            st.plotly_chart(fig_donut, use_container_width=True)

        with c_chart2:
            bar_colors = ["#00E676" if p["unrealized_pnl_pct"] >= 0 else "#FF3D57" for p in pos_items]
            fig_bar = go.Figure(
                data=[
                    go.Bar(
                        x=[p["ticker"] for p in pos_items],
                        y=[p["unrealized_pnl_pct"] for p in pos_items],
                        marker_color=bar_colors,
                        text=[f"{p['unrealized_pnl_pct']:+.2f}%" for p in pos_items],
                        textposition="outside",
                        textfont=dict(family="JetBrains Mono, monospace", size=11, color="#E6EDF3"),
                        hovertemplate="<b>%{x}</b><br>P&L: %{y:+.2f}%<extra></extra>",
                    )
                ]
            )
            fig_bar.update_layout(
                title=dict(text="Stopa zwrotu P&L (%) wg pozycji", font=dict(size=14, color="#E6EDF3")),
                paper_bgcolor="#11161F",
                plot_bgcolor="#11161F",
                font=dict(family="Plus Jakarta Sans, sans-serif", color="#E6EDF3"),
                margin=dict(t=46, b=30, l=30, r=20),
                height=340,
                xaxis=dict(gridcolor="#1F2937", zeroline=False),
                yaxis=dict(gridcolor="#1F2937", zerolinecolor="#374151", ticksuffix="%"),
            )
            st.plotly_chart(fig_bar, use_container_width=True)

        # Interaktywna tabela otwartych pozycji
        st.markdown("#### 📊 Otwarte pozycje")
        hdr = st.columns([1.05, 0.85, 1.05, 1.05, 1.25, 1.35, 0.75, 1.15, 1.25, 0.95])
        headers = [
            "Ticker",
            "Akcje",
            "Śr. zakup",
            "Cena akt.",
            f"Wartość ({ccy})",
            f"P&L ({ccy} / %)",
            "Waga",
            "Stop Loss",
            "Decyzja AI",
            "Akcja",
        ]
        for col, title in zip(hdr, headers):
            col.markdown(f'<div class="table-header-row">{html.escape(title)}</div>', unsafe_allow_html=True)

        for p in pos_items:
            t_sym = p["ticker"]
            n_ccy = p["currency"]
            analysis = latest_analyses.get(t_sym)
            action_badge = render_action_badge(
                analysis.get("action") if analysis else None,
                bool(analysis.get("market_headwind_alert")) if analysis else False,
            )

            pnl_color = "#00E676" if p["unrealized_pnl"] >= 0 else "#FF3D57"
            if p["stop_loss"] is not None:
                sl_dist = p["stop_loss_distance_pct"]
                if p["stop_loss_breached"]:
                    sl_html = f'<span class="mono-num" style="color:#FF3D57; font-weight:700;">⚠ {p["stop_loss"]:,.2f} ({sl_dist:+.1f}%)</span>'
                else:
                    sl_html = f'<span class="mono-num" style="color:#FFB300;">{p["stop_loss"]:,.2f} ({sl_dist:+.1f}%)</span>'
            else:
                sl_html = '<span class="mono-num" style="color:#8B949E;">Brak</span>'

            row = st.columns([1.05, 0.85, 1.05, 1.05, 1.25, 1.35, 0.75, 1.15, 1.25, 0.95])
            row[0].markdown(
                f'<div class="mono-num" style="font-weight:700; padding-top:6px;">{html.escape(t_sym)}</div>'
                f'<div style="font-size:0.72rem; color:#8B949E;">{html.escape(p["notes"][:22])}</div>',
                unsafe_allow_html=True,
            )
            row[1].markdown(f'<div class="mono-num" style="padding-top:8px;">{p["shares"]:.4g}</div>', unsafe_allow_html=True)
            row[2].markdown(
                f'<div class="mono-num" style="padding-top:8px;">{p["avg_entry_price"]:,.2f} {html.escape(n_ccy)}</div>',
                unsafe_allow_html=True,
            )
            row[3].markdown(
                f'<div class="mono-num" style="padding-top:8px;">{p["current_price"]:,.2f} {html.escape(n_ccy)}</div>',
                unsafe_allow_html=True,
            )
            row[4].markdown(
                f'<div class="mono-num" style="font-weight:600; padding-top:8px;">{p["current_value"]:,.2f} {html.escape(ccy)}</div>',
                unsafe_allow_html=True,
            )
            row[5].markdown(
                f'<div class="mono-num" style="color:{pnl_color}; font-weight:700; padding-top:6px;">'
                f'{p["unrealized_pnl"]:+,.2f} {html.escape(ccy)}<br>'
                f'<span style="font-size:0.78rem;">({p["unrealized_pnl_pct"]:+.2f}%)</span></div>',
                unsafe_allow_html=True,
            )
            row[6].markdown(
                f'<div class="mono-num" style="padding-top:8px;">{p["allocation_pct"]:.1f}%</div>',
                unsafe_allow_html=True,
            )
            row[7].markdown(f'<div style="padding-top:8px;">{sl_html}</div>', unsafe_allow_html=True)
            row[8].markdown(f'<div style="padding-top:5px;">{action_badge}</div>', unsafe_allow_html=True)
            with row[9]:
                if st.button("Zamknij", key=f"close_pos_{t_sym}", help=f"Zamknij / Usuń pozycję {t_sym}"):
                    close_position(t_sym)
                    st.rerun()


# ---------------------------------------------------------------------------
# Zakładka 2: Radar Rynkowy (Watchlist)
# ---------------------------------------------------------------------------

with tab_radar:
    st.markdown("#### 📡 Radar Rynkowy — wszystkie monitorowane spółki")
    tracked_tickers = get_all_tracked_tickers()
    held_tickers = {p["ticker"] for p in positions_db}
    wl_map = {w["ticker"]: w for w in watchlist_db}

    if not tracked_tickers:
        st.info("Brak monitorowanych spółek. Dodaj pierwszą spółkę w panelu bocznym.")
    else:
        r_hdr = st.columns([1.8, 1.0, 0.9, 0.9, 0.9, 1.3, 1.2, 0.9])
        for col, title in zip(
            r_hdr,
            ["Spółka", "Cena", "1D %", "1M %", "Score AI", "Decyzja AI", "Ostatnia analiza", "Szczegóły"],
        ):
            col.markdown(f'<div class="table-header-row">{html.escape(title)}</div>', unsafe_allow_html=True)

        for sym in tracked_tickers:
            meta = wl_map.get(sym, {})
            in_portfolio = sym in held_tickers
            analysis = latest_analyses.get(sym)

            try:
                q = cached_quick_quote(sym)
                price_txt = f"{q['price']:,.2f} {q['currency']}"
                d1 = q["change_1d_pct"]
                m1 = q["change_1m_pct"]
                d1_color = "#00E676" if d1 >= 0 else "#FF3D57"
                m1_color = "#00E676" if m1 >= 0 else "#FF3D57"
                d1_txt = f"{d1:+.2f}%"
                m1_txt = f"{m1:+.2f}%"
            except Exception:
                price_txt = "Błąd"
                d1_color = m1_color = "#8B949E"
                d1_txt = m1_txt = "—"

            portfolio_pill = ' <span class="badge-portfolio">W PORTFELU</span>' if in_portfolio else ""
            comp_name = str(meta.get("name") or sym)
            sector_txt = str(meta.get("sector") or "")

            if analysis:
                score_val = int(analysis.get("score") or 0)
                score_color = "#00E676" if score_val > 0 else ("#FF3D57" if score_val < 0 else "#FFB300")
                score_html = f'<span class="mono-num" style="color:{score_color}; font-weight:700;">{score_val:+d}/10</span>'
                badge_html = render_action_badge(
                    analysis.get("action"),
                    bool(analysis.get("market_headwind_alert")),
                )
                ts_txt = str(analysis.get("timestamp") or "")[:16]
            else:
                score_html = '<span class="mono-num" style="color:#8B949E;">—</span>'
                badge_html = render_action_badge(None)
                ts_txt = "Brak skanu"

            cols = st.columns([1.8, 1.0, 0.9, 0.9, 0.9, 1.3, 1.2, 0.9])
            cols[0].markdown(
                f'<div style="padding-top:4px;"><span class="mono-num" style="font-weight:700; color:#E6EDF3;">{html.escape(sym)}</span>{portfolio_pill}</div>'
                f'<div style="font-size:0.76rem; color:#8B949E;">{html.escape(comp_name)} {("• " + html.escape(sector_txt)) if sector_txt else ""}</div>',
                unsafe_allow_html=True,
            )
            cols[1].markdown(f'<div class="mono-num" style="padding-top:8px;">{html.escape(price_txt)}</div>', unsafe_allow_html=True)
            cols[2].markdown(f'<div class="mono-num" style="color:{d1_color}; padding-top:8px;">{d1_txt}</div>', unsafe_allow_html=True)
            cols[3].markdown(f'<div class="mono-num" style="color:{m1_color}; padding-top:8px;">{m1_txt}</div>', unsafe_allow_html=True)
            cols[4].markdown(f'<div style="padding-top:8px;">{score_html}</div>', unsafe_allow_html=True)
            cols[5].markdown(f'<div style="padding-top:5px;">{badge_html}</div>', unsafe_allow_html=True)
            cols[6].markdown(f'<div class="mono-num" style="font-size:0.78rem; color:#8B949E; padding-top:8px;">{html.escape(ts_txt)}</div>', unsafe_allow_html=True)
            with cols[7]:
                if st.button("Deep-Dive", key=f"goto_dd_{sym}"):
                    st.session_state["selected_ticker"] = sym
                    st.info(f"Wybrano {sym} w zakładce **Analiza Szczegółowa Spółki (Deep-Dive)**.")


# ---------------------------------------------------------------------------
# Zakładka 3: Analiza Szczegółowa Spółki (Deep-Dive)
# ---------------------------------------------------------------------------

with tab_deep_dive:
    tracked_all = get_all_tracked_tickers()
    if not tracked_all:
        st.info("Dodaj spółkę do obserwacji lub portfela, aby wyświetlić analizę szczegółową.")
    else:
        if "selected_ticker" not in st.session_state or st.session_state["selected_ticker"] not in tracked_all:
            st.session_state["selected_ticker"] = tracked_all[0]

        sel_col, btn_col = st.columns([0.72, 0.28])
        with sel_col:
            selected_ticker = st.selectbox(
                "Wybierz spółkę do analizy Deep-Dive",
                options=tracked_all,
                index=tracked_all.index(st.session_state["selected_ticker"]),
                key="deep_dive_selectbox",
            )
            st.session_state["selected_ticker"] = selected_ticker
        with btn_col:
            st.markdown("<div style='height:26px;'></div>", unsafe_allow_html=True)
            refresh_ai_clicked = st.button(
                "🤖 Odśwież analizę tej spółki",
                use_container_width=True,
                type="primary",
            )

        if refresh_ai_clicked:
            if not is_api_key_configured():
                st.error(
                    "Brak skonfigurowanego klucza `GEMINI_API_KEY`. Uzupełnij plik `.env`, aby uruchomić analizę Gemini 2.5 Flash."
                )
            else:
                try:
                    with st.spinner(f"Pobieram dane i uruchamiam Gemini 2.5 Flash dla {selected_ticker}..."):
                        run_single_ticker_analysis(
                            selected_ticker,
                            macro_data=macro_data,
                            portfolio_eval=portfolio_eval,
                        )
                    st.success(f"Zaktualizowano analizę AI dla {selected_ticker}.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Błąd analizy AI dla {selected_ticker}: {exc}")

        try:
            quant_data = cached_quant_data(selected_ticker)
        except Exception as exc:
            quant_data = None
            st.error(f"Nie udało się pobrać danych rynkowych dla {selected_ticker}: {exc}")

        if quant_data:
            hist_df: pd.DataFrame = quant_data["history"]
            tech = quant_data["technicals"]
            fund = quant_data["fundamentals"]
            stock_ccy = str(fund.get("currency") or "USD")
            comp_name = str(fund.get("name") or selected_ticker)
            analysis = get_latest_analysis(selected_ticker)
            open_pos = get_position_by_ticker(selected_ticker)

            # Wykres świecowy Plotly (ciemny motyw #090C10) z EMA 50, EMA 200, poziomami AI i pozycją użytkownika
            fig_candle = make_subplots(
                rows=2,
                cols=1,
                shared_xaxes=True,
                vertical_spacing=0.04,
                row_heights=[0.74, 0.26],
            )
            fig_candle.add_trace(
                go.Candlestick(
                    x=hist_df.index,
                    open=hist_df["Open"],
                    high=hist_df["High"],
                    low=hist_df["Low"],
                    close=hist_df["Close"],
                    name="Cena OHLC",
                    increasing_line_color="#00E676",
                    decreasing_line_color="#FF3D57",
                    increasing_fillcolor="rgba(0, 230, 118, 0.65)",
                    decreasing_fillcolor="rgba(255, 61, 87, 0.65)",
                ),
                row=1,
                col=1,
            )
            fig_candle.add_trace(
                go.Scatter(
                    x=hist_df.index,
                    y=hist_df["EMA_50"],
                    mode="lines",
                    name="EMA 50",
                    line=dict(color="#00E5FF", width=1.6),
                ),
                row=1,
                col=1,
            )
            fig_candle.add_trace(
                go.Scatter(
                    x=hist_df.index,
                    y=hist_df["EMA_200"],
                    mode="lines",
                    name="EMA 200",
                    line=dict(color="#FF9100", width=1.8),
                ),
                row=1,
                col=1,
            )

            vol_colors = [
                "rgba(0, 230, 118, 0.55)" if c >= o else "rgba(255, 61, 87, 0.55)"
                for o, c in zip(hist_df["Open"], hist_df["Close"])
            ]
            fig_candle.add_trace(
                go.Bar(
                    x=hist_df.index,
                    y=hist_df["Volume"],
                    name="Wolumen",
                    marker_color=vol_colors,
                ),
                row=2,
                col=1,
            )

            # Poziome linie przerywane: Wsparcie AI, Opór AI, Twoja cena zakupu, Twój Stop Loss
            if analysis:
                sup = analysis.get("support_level")
                res = analysis.get("resistance_level")
                if sup and sup > 0:
                    fig_candle.add_hline(
                        y=float(sup),
                        line_dash="dash",
                        line_color="#00E676",
                        line_width=1.4,
                        annotation_text=f"Wsparcie AI ({sup:,.2f})",
                        annotation_position="bottom right",
                        annotation_font=dict(color="#00E676", size=11),
                        row=1,
                        col=1,
                    )
                if res and res > 0:
                    fig_candle.add_hline(
                        y=float(res),
                        line_dash="dash",
                        line_color="#FF3D57",
                        line_width=1.4,
                        annotation_text=f"Opór AI ({res:,.2f})",
                        annotation_position="top right",
                        annotation_font=dict(color="#FF3D57", size=11),
                        row=1,
                        col=1,
                    )

            if open_pos:
                entry_p = float(open_pos["avg_entry_price"])
                fig_candle.add_hline(
                    y=entry_p,
                    line_dash="dash",
                    line_color="#38BDF8",
                    line_width=1.6,
                    annotation_text=f"Twoja cena zakupu ({entry_p:,.2f})",
                    annotation_position="top left",
                    annotation_font=dict(color="#38BDF8", size=11),
                    row=1,
                    col=1,
                )
                if open_pos.get("stop_loss"):
                    sl_p = float(open_pos["stop_loss"])
                    fig_candle.add_hline(
                        y=sl_p,
                        line_dash="dot",
                        line_color="#FACC15",
                        line_width=1.6,
                        annotation_text=f"Twój Stop Loss ({sl_p:,.2f})",
                        annotation_position="bottom left",
                        annotation_font=dict(color="#FACC15", size=11),
                        row=1,
                        col=1,
                    )

            fig_candle.update_layout(
                title=dict(
                    text=f"{selected_ticker} — {comp_name} ({quant_data['price']:,.2f} {stock_ccy} • {tech['change_1d_pct']:+.2f}% 1D)",
                    font=dict(size=15, color="#E6EDF3"),
                ),
                paper_bgcolor="#090C10",
                plot_bgcolor="#090C10",
                font=dict(family="Plus Jakarta Sans, sans-serif", color="#E6EDF3"),
                xaxis_rangeslider_visible=False,
                height=540,
                margin=dict(t=52, b=20, l=20, r=20),
                legend=dict(orientation="h", yanchor="bottom", y=1.01, xanchor="right", x=1.0),
                hovermode="x unified",
            )
            fig_candle.update_xaxes(gridcolor="#161D29", showgrid=True)
            fig_candle.update_yaxes(gridcolor="#161D29", showgrid=True)
            st.plotly_chart(fig_candle, use_container_width=True)

            # Sekcja Werdyktu AI & Fact-Checkingu
            if analysis:
                render_verdict_card(selected_ticker, comp_name, analysis, stock_ccy)

                highlights = analysis.get("news_highlights_list") or []
                st.markdown("#### 📰 Najważniejsze informacje ze świata i artykułów")
                if highlights:
                    with st.container(border=True):
                        for h_item in highlights:
                            fact = str(h_item.get("fact_summary") or "").strip()
                            src_name = str(h_item.get("source_name") or "Źródło").strip()
                            url = str(h_item.get("url") or "").strip()
                            if fact and url:
                                st.markdown(f"- {fact} — [Źródło: {src_name} ↗]({url})")
                else:
                    st.info("Brak zweryfikowanych wyróżnień prasowych w tej analizie.")

                # Bull vs Bear Case
                col_bull, col_bear = st.columns(2)
                with col_bull:
                    render_case_card("Argumenty ZA (Bull Case)", analysis.get("bull_case") or [], variant="bull")
                with col_bear:
                    render_case_card("Ryzyka i sygnały ostrzegawcze (Bear Case)", analysis.get("bear_case") or [], variant="bear")

                fact_articles = analysis.get("articles") or []
            else:
                st.info(
                    f"Spółka **{selected_ticker}** nie ma jeszcze zapisanej analizy Gemini 2.5 Flash. "
                    "Kliknij **„🤖 Odśwież analizę tej spółki”**, aby wygenerować werdykt."
                )
                try:
                    fact_articles = cached_company_and_macro_news(
                        selected_ticker, comp_name, str(fund.get("sector") or "")
                    )
                except Exception:
                    fact_articles = []

            # Rozwijana sekcja wszystkich artykułów do fact-checkingu
            with st.expander(f"Wszystkie przeanalizowane artykuły źródłowe (Fact-Check) ({len(fact_articles)})"):
                if not fact_articles:
                    st.caption("Brak pobranych artykułów dla tej spółki.")
                else:
                    for art in fact_articles:
                        cat_label = "Makro" if art.get("category") == "macro" else "Spółka"
                        title_a = str(art.get("title") or "Artykuł")
                        url_a = str(art.get("url") or "")
                        src_a = str(art.get("source") or "Źródło")
                        pub_a = str(art.get("published") or "")
                        if url_a:
                            st.markdown(f"- **[{cat_label}]** [{title_a}]({url_a}) — *{src_a}* ({pub_a})")

            st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)

            # Siatka 8 kafelków fundamentów i techniki w JetBrains Mono
            st.markdown("#### 📐 Wskaźniki techniczne i fundamentalne")
            g1 = st.columns(4)
            with g1[0]:
                rsi_val = tech.get("RSI_14")
                rsi_hint = "Wykupienie (>70)" if rsi_val and rsi_val > 70 else ("Wyprzedanie (<30)" if rsi_val and rsi_val < 30 else "Strefa neutralna")
                render_metric_tile("RSI 14", _fmt_num(rsi_val, 2), rsi_hint)
            with g1[1]:
                render_metric_tile(
                    "Forward P/E",
                    _fmt_num(fund.get("forwardPE"), 2),
                    f"Trailing P/E: {_fmt_num(fund.get('trailingPE'), 2)}",
                )
            with g1[2]:
                render_metric_tile(
                    "Wzrost przychodów YoY",
                    _fmt_pct(fund.get("revenueGrowth"), mult=100.0, signed=True),
                    f"Wzrost zysków: {_fmt_pct(fund.get('earningsGrowth'), mult=100.0, signed=True)}",
                )
            with g1[3]:
                render_metric_tile(
                    "Marża operacyjna",
                    _fmt_pct(fund.get("operatingMargins"), mult=100.0),
                    f"Marża netto: {_fmt_pct(fund.get('profitMargins'), mult=100.0)}",
                )

            st.markdown("<div style='height:10px;'></div>", unsafe_allow_html=True)
            g2 = st.columns(4)
            with g2[0]:
                render_metric_tile(
                    "Dług / Kapitał",
                    _fmt_num(fund.get("debtToEquity"), 2),
                    f"P/B: {_fmt_num(fund.get('priceToBook'), 2)}",
                )
            with g2[1]:
                render_metric_tile(
                    "Drawdown od 52W High",
                    _fmt_pct(tech.get("drawdown_52w"), signed=True),
                    f"52W High: {_fmt_num(tech.get('high_52w'), 2)} {stock_ccy}",
                )
            with g2[2]:
                render_metric_tile(
                    "ATR 14",
                    f"{_fmt_num(tech.get('ATR_14'), 2)} {stock_ccy}",
                    f"Zmienność dzienna: {_fmt_num(tech.get('ATR_14_pct'), 2)}%",
                )
            with g2[3]:
                render_metric_tile(
                    "Free Cash Flow",
                    _fmt_large_money(fund.get("freeCashflow"), stock_ccy),
                    f"Dystrybucja (5d): {'TAK (' + str(tech.get('distribution_days_5d', 0)) + 'd)' if tech.get('distribution_detected') else 'BRAK'}",
                )

            # Historia ocen AI
            st.markdown("<div style='height:16px;'></div>", unsafe_allow_html=True)
            st.markdown("#### 🕒 Historia ocen AI")
            history_rows = get_analysis_history(selected_ticker)
            if not history_rows:
                st.caption("Brak historycznych ocen AI dla tej spółki.")
            else:
                fig_hist = go.Figure(
                    data=[
                        go.Scatter(
                            x=[h["timestamp"] for h in history_rows],
                            y=[h["score"] for h in history_rows],
                            mode="lines+markers",
                            name="Score AI",
                            line=dict(color="#00E5FF", width=2.2),
                            marker=dict(size=8, color="#00E5FF", line=dict(color="#090C10", width=1.5)),
                            text=[f"{h['action']} ({h['score']:+d})" for h in history_rows],
                            hovertemplate="<b>%{x}</b><br>%{text}<extra></extra>",
                        )
                    ]
                )
                fig_hist.update_layout(
                    paper_bgcolor="#11161F",
                    plot_bgcolor="#11161F",
                    font=dict(family="Plus Jakarta Sans, sans-serif", color="#E6EDF3"),
                    height=240,
                    margin=dict(t=24, b=24, l=30, r=20),
                    yaxis=dict(range=[-10.5, 10.5], gridcolor="#1F2937", zerolinecolor="#374151"),
                    xaxis=dict(gridcolor="#1F2937"),
                )
                st.plotly_chart(fig_hist, use_container_width=True)

                hist_table = pd.DataFrame(
                    [
                        {
                            "Data": str(h.get("timestamp") or "")[:19],
                            "Cena": f"{float(h.get('price') or 0):,.2f} {stock_ccy}",
                            "Werdykt": h.get("action"),
                            "Score": h.get("score"),
                            "Reżim Makro": h.get("macro_regime"),
                        }
                        for h in reversed(history_rows)
                    ]
                )
                st.dataframe(hist_table, use_container_width=True, hide_index=True)
