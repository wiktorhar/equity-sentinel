from __future__ import annotations

import html
from typing import Any

import streamlit as st

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root {
    --bg-obsidian: #090C10;
    --bg-surface: #11161F;
    --bg-surface-elevated: #161D29;
    --border-subtle: #1F2937;
    --border-cyan: rgba(0, 229, 255, 0.35);
    --text-primary: #E6EDF3;
    --text-secondary: #8B949E;
    --accent-cyan: #00E5FF;
    --emerald: #00E676;
    --amber: #FFB300;
    --crimson: #FF3D57;
    --sky: #38BDF8;
}

html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
    background-color: var(--bg-obsidian);
    color: var(--text-primary);
}

.stApp {
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}

/* Ukrywamy wyłącznie zbędne chrome Streamlit, zachowując header i przycisk rozwijania Sidebara */
#MainMenu { visibility: hidden; display: none; }
footer { visibility: hidden; display: none; }
[data-testid="stDecoration"] { visibility: hidden; display: none; }
[data-testid="stStatusWidget"] { visibility: hidden; display: none; }

header, header[data-testid="stHeader"] {
    background: transparent !important;
}

[data-testid="collapsedControl"],
[data-testid="stSidebarCollapsedControl"],
[data-testid="stExpandSidebarButton"] {
    visibility: visible !important;
    opacity: 1 !important;
    z-index: 1000 !important;
}

.block-container {
    padding-top: 1.5rem !important;
    padding-bottom: 2.5rem !important;
    max-width: 1460px;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #0C1017;
    border-right: 1px solid var(--border-subtle);
}

section[data-testid="stSidebar"] .block-container {
    padding-top: 1.2rem !important;
}

/* Font mono dla wartości numerycznych i tickerów */
.mono-num,
[data-testid="stMetricValue"] {
    font-family: 'JetBrains Mono', monospace !important;
    font-variant-numeric: tabular-nums;
}

/* Zakładki st.tabs w stylu terminala */
.stTabs [data-baseweb="tab-list"] {
    gap: 8px;
    background-color: var(--bg-surface);
    padding: 6px;
    border-radius: 12px;
    border: 1px solid var(--border-subtle);
}

.stTabs [data-baseweb="tab"] {
    border-radius: 8px;
    padding: 8px 18px;
    font-weight: 600;
    font-size: 0.9rem;
    color: var(--text-secondary);
    background-color: transparent;
    border: 1px solid transparent;
    transition: all 0.15s ease;
}

.stTabs [aria-selected="true"] {
    background-color: rgba(0, 229, 255, 0.10) !important;
    color: var(--accent-cyan) !important;
    border-color: rgba(0, 229, 255, 0.28) !important;
}

/* Przyciski */
div.stButton > button {
    border-radius: 8px;
    border: 1px solid #263142;
    background-color: #141B26;
    color: var(--text-primary);
    font-weight: 600;
    transition: all 0.16s ease;
}

div.stButton > button:hover {
    border-color: var(--accent-cyan);
    color: var(--accent-cyan);
    background-color: rgba(0, 229, 255, 0.06);
}

div.stButton > button[kind="primary"] {
    background-color: rgba(0, 229, 255, 0.14);
    border-color: rgba(0, 229, 255, 0.50);
    color: var(--accent-cyan);
}

div.stButton > button[kind="primary"]:hover {
    background-color: rgba(0, 229, 255, 0.22);
    border-color: var(--accent-cyan);
}

/* Nagłówek terminala */
.terminal-topbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    margin-bottom: 14px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border-subtle);
}

.terminal-title {
    font-size: 1.45rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: var(--text-primary);
    margin: 0;
}

.terminal-subtitle {
    font-size: 0.82rem;
    color: var(--text-secondary);
    margin-top: 2px;
}

.terminal-tag {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--accent-cyan);
    background: rgba(0, 229, 255, 0.09);
    border: 1px solid rgba(0, 229, 255, 0.25);
    border-radius: 6px;
    padding: 4px 10px;
    letter-spacing: 0.04em;
}

/* Macro Regime Banner */
.macro-banner {
    background: linear-gradient(135deg, #11161F 0%, #0E131B 100%);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 14px 18px;
    margin-bottom: 18px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
}

.macro-left {
    display: flex;
    align-items: center;
    gap: 14px;
    flex-wrap: wrap;
}

.macro-metrics {
    display: flex;
    align-items: center;
    gap: 22px;
    flex-wrap: wrap;
}

.macro-item {
    display: flex;
    flex-direction: column;
    gap: 2px;
}

.macro-label {
    font-size: 0.7rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    font-weight: 600;
}

.macro-val {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
}

.macro-sub {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.74rem;
}

/* Karty KPI */
.kpi-card {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 16px 18px;
    transition: border-color 0.18s ease, transform 0.18s ease;
    height: 100%;
}

.kpi-card:hover {
    border-color: var(--border-cyan);
    transform: translateY(-1px);
}

.kpi-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    margin-bottom: 8px;
}

.kpi-value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1.48rem;
    font-weight: 700;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
    line-height: 1.2;
}

.kpi-delta {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.82rem;
    font-weight: 600;
    margin-top: 6px;
    font-variant-numeric: tabular-nums;
}

.kpi-sub {
    font-size: 0.76rem;
    color: var(--text-secondary);
    margin-top: 4px;
}

.tone-pos { color: var(--emerald); }
.tone-neg { color: var(--crimson); }
.tone-warn { color: var(--amber); }
.tone-neutral { color: var(--text-secondary); }
.tone-cyan { color: var(--accent-cyan); }

/* Pigułki decyzji (Status Badges) */
.status-badge {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 11px;
    border-radius: 999px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    white-space: nowrap;
}

.badge-buy {
    background-color: rgba(0, 230, 118, 0.12);
    color: #00E676;
    border: 1px solid #00E676;
}

.badge-hold {
    background-color: rgba(255, 179, 0, 0.12);
    color: #FFB300;
    border: 1px solid #FFB300;
}

.badge-sell {
    background-color: rgba(255, 61, 87, 0.12);
    color: #FF3D57;
    border: 1px solid #FF3D57;
}

.badge-muted {
    background-color: rgba(139, 148, 158, 0.10);
    color: #8B949E;
    border: 1px solid rgba(139, 148, 158, 0.30);
}

.badge-portfolio {
    display: inline-flex;
    align-items: center;
    padding: 2px 8px;
    border-radius: 6px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.68rem;
    font-weight: 700;
    background-color: rgba(0, 229, 255, 0.12);
    color: #00E5FF;
    border: 1px solid rgba(0, 229, 255, 0.35);
    letter-spacing: 0.04em;
}

/* Sekcje / Panele w Deep-Dive i Radarze */
.sentinel-panel {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 14px;
}

.sentinel-panel:hover {
    border-color: rgba(0, 229, 255, 0.25);
}

.panel-heading {
    font-size: 0.82rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    margin-bottom: 10px;
}

.advice-box {
    background: rgba(0, 229, 255, 0.05);
    border: 1px solid rgba(0, 229, 255, 0.28);
    border-left: 3px solid var(--accent-cyan);
    border-radius: 10px;
    padding: 14px 18px;
    margin-top: 12px;
}

.advice-title {
    font-size: 0.78rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--accent-cyan);
    margin-bottom: 6px;
}

.case-card-bull {
    background-color: var(--bg-surface);
    border: 1px solid rgba(0, 230, 118, 0.25);
    border-radius: 12px;
    padding: 16px 18px;
    height: 100%;
}

.case-card-bear {
    background-color: var(--bg-surface);
    border: 1px solid rgba(255, 61, 87, 0.25);
    border-radius: 12px;
    padding: 16px 18px;
    height: 100%;
}

.case-list {
    margin: 8px 0 0 0;
    padding-left: 18px;
    color: var(--text-primary);
    font-size: 0.9rem;
    line-height: 1.55;
}

.case-list li {
    margin-bottom: 6px;
}

.metric-tile {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 14px 16px;
    transition: border-color 0.15s ease;
}

.metric-tile:hover {
    border-color: var(--border-cyan);
}

.metric-tile-label {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-secondary);
    margin-bottom: 6px;
}

.metric-tile-val {
    font-family: 'JetBrains Mono', monospace;
    font-size: 1.18rem;
    font-weight: 700;
    color: var(--text-primary);
    font-variant-numeric: tabular-nums;
}

.metric-tile-hint {
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.72rem;
    color: var(--text-secondary);
    margin-top: 4px;
}

/* Tabela / wiersze pozycji i radaru */
.table-header-row {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--text-secondary);
    padding: 6px 0;
    border-bottom: 1px solid var(--border-subtle);
}

.radar-card {
    background-color: var(--bg-surface);
    border: 1px solid var(--border-subtle);
    border-radius: 12px;
    padding: 14px 16px;
    margin-bottom: 10px;
    transition: border-color 0.16s ease;
}

.radar-card:hover {
    border-color: var(--border-cyan);
}
</style>
"""


def inject_custom_css() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_terminal_header(subtitle: str = "Autonomiczny Terminal Analityczny • Portfel & Gemini 2.5 Flash") -> None:
    safe_sub = html.escape(subtitle)
    st.markdown(
        f"""
        <div class="terminal-topbar">
            <div>
                <div class="terminal-title">AI EQUITY SENTINEL</div>
                <div class="terminal-subtitle">{safe_sub}</div>
            </div>
            <div class="terminal-tag">OBSIDIAN TERMINAL // LIVE DATA</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_action_badge(action: str | None, market_headwind_alert: bool = False) -> str:
    if not action:
        return '<span class="status-badge badge-muted">BRAK ANALIZY</span>'

    act = action.strip().upper()
    if act in ("STRONG BUY", "ACCUMULATE"):
        cls = "badge-buy"
    elif act == "HOLD":
        cls = "badge-hold"
    elif act in ("REDUCE", "EXIT"):
        cls = "badge-sell"
    else:
        cls = "badge-muted"

    alert_prefix = "⚠ " if market_headwind_alert else ""
    return f'<span class="status-badge {cls}">{alert_prefix}{html.escape(act)}</span>'


def render_macro_banner(macro_data: dict[str, Any] | None) -> None:
    if not macro_data:
        st.warning("Nie udało się pobrać aktualnych danych makroekonomicznych.")
        return

    regime = str(macro_data.get("regime") or "NEUTRAL").upper()
    if regime == "RISK-ON":
        badge_cls = "badge-buy"
        regime_desc = "Hossa / Sprzyjające otoczenie"
    elif regime == "RISK-OFF":
        badge_cls = "badge-sell"
        regime_desc = "⚠ Słabe czasy / Podwyższone ryzyko"
    else:
        badge_cls = "badge-hold"
        regime_desc = "Podwyższona ostrożność"

    sp_close = float(macro_data.get("sp500_close", 0.0))
    sp_1d = float(macro_data.get("sp500_change_1d_pct", 0.0))
    sp_vs_200 = float(macro_data.get("sp500_vs_sma200_pct", 0.0))
    sp_vs_50 = float(macro_data.get("sp500_vs_ema50_pct", 0.0))
    vix = float(macro_data.get("vix_close", 0.0))
    vix_1d = float(macro_data.get("vix_change_1d_pct", 0.0))
    us10y = float(macro_data.get("us10y_yield", 0.0))
    us10y_1d = float(macro_data.get("us10y_change_1d_pct", 0.0))

    sp_tone = "tone-pos" if sp_1d >= 0 else "tone-neg"
    vix_tone = "tone-neg" if vix > 25 else ("tone-warn" if vix >= 20 else "tone-pos")

    st.markdown(
        f"""
        <div class="macro-banner">
            <div class="macro-left">
                <span class="status-badge {badge_cls}">MAKRO: {html.escape(regime)}</span>
                <div>
                    <div style="font-weight:700; font-size:0.9rem; color:#E6EDF3;">{html.escape(regime_desc)}</div>
                    <div style="font-size:0.78rem; color:#8B949E;">{html.escape(str(macro_data.get("summary") or ""))}</div>
                </div>
            </div>
            <div class="macro-metrics">
                <div class="macro-item">
                    <span class="macro-label">S&amp;P 500</span>
                    <span class="macro-val">{sp_close:,.2f} <span class="macro-sub {sp_tone}">({sp_1d:+.2f}%)</span></span>
                    <span class="macro-sub" style="color:#8B949E;">SMA200: {sp_vs_200:+.1f}% | EMA50: {sp_vs_50:+.1f}%</span>
                </div>
                <div class="macro-item">
                    <span class="macro-label">VIX (Strach)</span>
                    <span class="macro-val {vix_tone}">{vix:.2f} <span class="macro-sub">({vix_1d:+.2f}%)</span></span>
                    <span class="macro-sub" style="color:#8B949E;">Próg alarmowy: 25.0</span>
                </div>
                <div class="macro-item">
                    <span class="macro-label">US 10Y Yield</span>
                    <span class="macro-val">{us10y:.3f}% <span class="macro-sub" style="color:#8B949E;">({us10y_1d:+.2f}%)</span></span>
                    <span class="macro-sub" style="color:#8B949E;">Stan na: {html.escape(str(macro_data.get("as_of") or ""))}</span>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_card(
    label: str,
    value: str,
    delta_text: str = "",
    delta_tone: str = "neutral",
    sublabel: str = "",
) -> None:
    tone_cls = {
        "pos": "tone-pos",
        "neg": "tone-neg",
        "warn": "tone-warn",
        "cyan": "tone-cyan",
    }.get(delta_tone, "tone-neutral")

    delta_html = f'<div class="kpi-delta {tone_cls}">{html.escape(delta_text)}</div>' if delta_text else ""
    sub_html = f'<div class="kpi-sub">{html.escape(sublabel)}</div>' if sublabel else ""

    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{html.escape(label)}</div>
            <div class="kpi-value">{html.escape(value)}</div>
            {delta_html}
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_verdict_card(
    ticker: str,
    name: str,
    analysis: dict[str, Any],
    currency: str,
) -> None:
    action = str(analysis.get("action") or "HOLD")
    score = int(analysis.get("score") or 0)
    headwind = bool(analysis.get("market_headwind_alert", False))
    badge_html = render_action_badge(action, headwind)
    score_tone = "tone-pos" if score > 0 else ("tone-neg" if score < 0 else "tone-warn")
    summary = html.escape(str(analysis.get("summary") or ""))
    advice = html.escape(str(analysis.get("position_advice") or ""))
    ts = html.escape(str(analysis.get("timestamp") or "")[:16])
    regime = html.escape(str(analysis.get("macro_regime") or "NEUTRAL"))
    price_val = analysis.get("price")
    price_str = f"{float(price_val):,.2f} {html.escape(currency)}" if price_val is not None else "N/A"

    alert_banner = ""
    if headwind:
        alert_banner = (
            '<div style="margin-top:8px; padding:8px 12px; border-radius:8px; '
            'background:rgba(255,61,87,0.10); border:1px solid rgba(255,61,87,0.35); '
            'color:#FF8A98; font-size:0.82rem; font-weight:600;">'
            '⚠ ALERT MAKRO / SEKTOROWY: Otoczenie rynkowe lub wiadomości ze świata stwarzają podwyższone ryzyko przeceny.'
            '</div>'
        )

    st.markdown(
        f"""
        <div class="sentinel-panel">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:12px;">
                <div>
                    <div class="panel-heading" style="margin-bottom:4px;">Werdykt AI • <span class="mono-num">{html.escape(ticker)}</span> ({html.escape(name)})</div>
                    <div style="display:flex; align-items:center; gap:12px; flex-wrap:wrap;">
                        {badge_html}
                        <span class="mono-num {score_tone}" style="font-size:1.25rem; font-weight:700;">Score: {score:+d}/10</span>
                    </div>
                </div>
                <div style="text-align:right; font-size:0.78rem; color:#8B949E;">
                    <div>Analiza: <span class="mono-num">{ts}</span></div>
                    <div>Cena przy analizie: <span class="mono-num" style="color:#E6EDF3;">{price_str}</span> • Makro: <span class="mono-num">{regime}</span></div>
                </div>
            </div>
            {alert_banner}
            <div style="margin-top:14px; font-size:0.95rem; line-height:1.6; color:#E6EDF3;">
                {summary}
            </div>
            <div class="advice-box">
                <div class="advice-title">Zarządzanie Twoją pozycją</div>
                <div style="font-size:0.92rem; line-height:1.55; color:#E6EDF3;">{advice}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_case_card(title: str, points: list[str], variant: str = "bull") -> None:
    cls = "case-card-bull" if variant == "bull" else "case-card-bear"
    title_color = "#00E676" if variant == "bull" else "#FF3D57"
    items_html = "".join(f"<li>{html.escape(str(p))}</li>" for p in points) if points else "<li>Brak danych.</li>"
    st.markdown(
        f"""
        <div class="{cls}">
            <div style="font-size:0.82rem; font-weight:700; text-transform:uppercase; letter-spacing:0.06em; color:{title_color};">
                {html.escape(title)}
            </div>
            <ul class="case-list">
                {items_html}
            </ul>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_metric_tile(label: str, value: str, hint: str = "") -> None:
    hint_html = f'<div class="metric-tile-hint">{html.escape(hint)}</div>' if hint else ""
    st.markdown(
        f"""
        <div class="metric-tile">
            <div class="metric-tile-label">{html.escape(label)}</div>
            <div class="metric-tile-val">{html.escape(value)}</div>
            {hint_html}
        </div>
        """,
        unsafe_allow_html=True,
    )
