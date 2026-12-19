from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(__file__).resolve().parent / "sentinel.db"

DEFAULT_WATCHLIST = [
    ("NVDA", "NVIDIA Corporation", "Technology", "USD", "Lider AI / GPU"),
    ("MSFT", "Microsoft Corporation", "Technology", "USD", "Cloud & Enterprise AI"),
    ("CDR.WA", "CD Projekt S.A.", "Communication Services", "PLN", "Gaming GPW"),
]


def _resolve_db_path(db_path: Path | str | None = None) -> Path:
    if db_path is None:
        return DB_PATH
    return Path(db_path)


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


def infer_default_currency(ticker: str) -> str:
    t = normalize_ticker(ticker)
    if t.endswith(".WA"):
        return "PLN"
    return "USD"


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    path = _resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | str | None = None, seed_defaults: bool = True) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                ticker TEXT PRIMARY KEY,
                name TEXT,
                sector TEXT,
                currency TEXT,
                added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notes TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT UNIQUE NOT NULL,
                shares REAL NOT NULL,
                avg_entry_price REAL NOT NULL,
                stop_loss REAL DEFAULT NULL,
                opened_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notes TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticker TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                price REAL,
                action TEXT,
                score INTEGER,
                macro_regime TEXT,
                summary TEXT,
                position_advice TEXT,
                news_highlights TEXT,
                articles_json TEXT,
                bull_points TEXT,
                bear_points TEXT,
                support_level REAL,
                resistance_level REAL,
                raw_metrics_json TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_analyses_ticker_ts ON analyses (ticker, timestamp DESC, id DESC)"
        )

        if seed_defaults:
            meta_row = conn.execute(
                "SELECT value FROM app_meta WHERE key = 'seeded_initial_watchlist'"
            ).fetchone()
            if meta_row is None:
                wl_count = conn.execute("SELECT COUNT(*) FROM watchlist").fetchone()[0]
                pos_count = conn.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
                if wl_count == 0 and pos_count == 0:
                    conn.executemany(
                        """
                        INSERT OR IGNORE INTO watchlist (ticker, name, sector, currency, notes)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        DEFAULT_WATCHLIST,
                    )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO app_meta (key, value)
                    VALUES ('seeded_initial_watchlist', '1')
                    """
                )


# ---------------------------------------------------------------------------
# Watchlist CRUD
# ---------------------------------------------------------------------------

def add_to_watchlist(
    ticker: str,
    name: str = "",
    sector: str = "",
    currency: str = "",
    notes: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    norm = normalize_ticker(ticker)
    if not norm:
        raise ValueError("Ticker nie może być pusty.")
    ccy = (currency or infer_default_currency(norm)).upper()

    init_db(db_path)
    with get_connection(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM watchlist WHERE ticker = ?", (norm,)
        ).fetchone()
        if existing:
            new_name = name or existing["name"] or norm
            new_sector = sector or existing["sector"] or ""
            new_ccy = currency.upper() if currency else (existing["currency"] or ccy)
            new_notes = notes if notes != "" else (existing["notes"] or "")
            conn.execute(
                """
                UPDATE watchlist
                SET name = ?, sector = ?, currency = ?, notes = ?
                WHERE ticker = ?
                """,
                (new_name, new_sector, new_ccy, new_notes, norm),
            )
        else:
            conn.execute(
                """
                INSERT INTO watchlist (ticker, name, sector, currency, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (norm, name or norm, sector or "", ccy, notes or ""),
            )
        row = conn.execute("SELECT * FROM watchlist WHERE ticker = ?", (norm,)).fetchone()
    return dict(row) if row else {}


def update_watchlist_metadata(
    ticker: str,
    name: str | None = None,
    sector: str | None = None,
    currency: str | None = None,
    db_path: Path | str | None = None,
) -> None:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute("SELECT * FROM watchlist WHERE ticker = ?", (norm,)).fetchone()
        if not row:
            return
        conn.execute(
            """
            UPDATE watchlist
            SET name = ?, sector = ?, currency = ?
            WHERE ticker = ?
            """,
            (
                name if name else row["name"],
                sector if sector is not None and sector != "" else row["sector"],
                currency.upper() if currency else row["currency"],
                norm,
            ),
        )


def remove_from_watchlist(ticker: str, db_path: Path | str | None = None) -> bool:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM watchlist WHERE ticker = ?", (norm,))
        return cur.rowcount > 0


def get_watchlist(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT ticker, name, sector, currency, added_at, notes FROM watchlist ORDER BY added_at ASC, rowid ASC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_watchlist_item(ticker: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT ticker, name, sector, currency, added_at, notes FROM watchlist WHERE ticker = ?",
            (norm,),
        ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Positions CRUD
# ---------------------------------------------------------------------------

def add_or_update_position(
    ticker: str,
    shares: float,
    avg_entry_price: float,
    stop_loss: float | None = None,
    notes: str = "",
    average_existing: bool = False,
    name: str = "",
    sector: str = "",
    currency: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    norm = normalize_ticker(ticker)
    if not norm:
        raise ValueError("Ticker nie może być pusty.")
    shares_val = float(shares)
    price_val = float(avg_entry_price)
    if shares_val <= 0:
        raise ValueError("Liczba akcji musi być większa od zera.")
    if price_val <= 0:
        raise ValueError("Średnia cena zakupu musi być większa od zera.")

    sl_val: float | None = None
    if stop_loss is not None and float(stop_loss) > 0:
        sl_val = float(stop_loss)

    init_db(db_path)
    with get_connection(db_path) as conn:
        wl_row = conn.execute("SELECT ticker FROM watchlist WHERE ticker = ?", (norm,)).fetchone()
        if wl_row is None:
            ccy = (currency or infer_default_currency(norm)).upper()
            conn.execute(
                """
                INSERT INTO watchlist (ticker, name, sector, currency, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (norm, name or norm, sector or "", ccy, ""),
            )
        elif name or sector or currency:
            existing_wl = conn.execute(
                "SELECT name, sector, currency FROM watchlist WHERE ticker = ?", (norm,)
            ).fetchone()
            conn.execute(
                """
                UPDATE watchlist
                SET name = ?, sector = ?, currency = ?
                WHERE ticker = ?
                """,
                (
                    name or existing_wl["name"],
                    sector or existing_wl["sector"],
                    (currency.upper() if currency else existing_wl["currency"]),
                    norm,
                ),
            )

        existing_pos = conn.execute(
            "SELECT * FROM positions WHERE ticker = ?", (norm,)
        ).fetchone()
        if existing_pos:
            if average_existing:
                old_shares = float(existing_pos["shares"])
                old_avg = float(existing_pos["avg_entry_price"])
                total_shares = old_shares + shares_val
                weighted_avg = ((old_shares * old_avg) + (shares_val * price_val)) / total_shares
                final_sl = sl_val if sl_val is not None else existing_pos["stop_loss"]
                final_notes = notes.strip() if notes and notes.strip() else (existing_pos["notes"] or "")
                conn.execute(
                    """
                    UPDATE positions
                    SET shares = ?, avg_entry_price = ?, stop_loss = ?, notes = ?
                    WHERE ticker = ?
                    """,
                    (total_shares, weighted_avg, final_sl, final_notes, norm),
                )
            else:
                conn.execute(
                    """
                    UPDATE positions
                    SET shares = ?, avg_entry_price = ?, stop_loss = ?, notes = ?
                    WHERE ticker = ?
                    """,
                    (shares_val, price_val, sl_val, notes.strip() if notes else "", norm),
                )
        else:
            conn.execute(
                """
                INSERT INTO positions (ticker, shares, avg_entry_price, stop_loss, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (norm, shares_val, price_val, sl_val, notes.strip() if notes else ""),
            )

        row = conn.execute("SELECT * FROM positions WHERE ticker = ?", (norm,)).fetchone()
    return dict(row) if row else {}


def close_position(ticker: str, db_path: Path | str | None = None) -> bool:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM positions WHERE ticker = ?", (norm,))
        return cur.rowcount > 0


def get_all_positions(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT p.id, p.ticker, p.shares, p.avg_entry_price, p.stop_loss, p.opened_at, p.notes,
                   COALESCE(w.name, p.ticker) AS name,
                   COALESCE(w.sector, '') AS sector,
                   COALESCE(w.currency, '') AS currency
            FROM positions p
            LEFT JOIN watchlist w ON w.ticker = p.ticker
            ORDER BY p.opened_at ASC, p.ticker ASC
            """
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        if not item.get("currency"):
            item["currency"] = infer_default_currency(item["ticker"])
        result.append(item)
    return result


def get_position_by_ticker(ticker: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT p.id, p.ticker, p.shares, p.avg_entry_price, p.stop_loss, p.opened_at, p.notes,
                   COALESCE(w.name, p.ticker) AS name,
                   COALESCE(w.sector, '') AS sector,
                   COALESCE(w.currency, '') AS currency
            FROM positions p
            LEFT JOIN watchlist w ON w.ticker = p.ticker
            WHERE p.ticker = ?
            """,
            (norm,),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    if not item.get("currency"):
        item["currency"] = infer_default_currency(item["ticker"])
    return item


# ---------------------------------------------------------------------------
# Analyses CRUD
# ---------------------------------------------------------------------------

def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


def _hydrate_analysis_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    d["news_highlights_list"] = _safe_json_loads(d.get("news_highlights"), [])
    d["articles"] = _safe_json_loads(d.get("articles_json"), [])
    d["bull_case"] = _safe_json_loads(d.get("bull_points"), [])
    d["bear_case"] = _safe_json_loads(d.get("bear_points"), [])
    raw_metrics = _safe_json_loads(d.get("raw_metrics_json"), {})
    if not isinstance(raw_metrics, dict):
        raw_metrics = {}
    d["raw_metrics"] = raw_metrics
    d["market_headwind_alert"] = bool(raw_metrics.get("market_headwind_alert", False))
    return d


def save_analysis(
    ticker: str,
    price: float,
    action: str,
    score: int,
    macro_regime: str,
    summary: str,
    position_advice: str,
    news_highlights: list[dict[str, Any]],
    articles: list[dict[str, Any]],
    bull_points: list[str],
    bear_points: list[str],
    support_level: float,
    resistance_level: float,
    raw_metrics: dict[str, Any] | None = None,
    market_headwind_alert: bool = False,
    db_path: Path | str | None = None,
) -> int:
    norm = normalize_ticker(ticker)
    init_db(db_path)

    metrics_payload = dict(raw_metrics) if raw_metrics else {}
    metrics_payload["market_headwind_alert"] = bool(market_headwind_alert)

    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO analyses (
                ticker, price, action, score, macro_regime, summary,
                position_advice, news_highlights, articles_json,
                bull_points, bear_points, support_level, resistance_level, raw_metrics_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                norm,
                float(price),
                action,
                int(score),
                macro_regime,
                summary,
                position_advice,
                json.dumps(news_highlights, ensure_ascii=False),
                json.dumps(articles, ensure_ascii=False),
                json.dumps(bull_points, ensure_ascii=False),
                json.dumps(bear_points, ensure_ascii=False),
                float(support_level) if support_level is not None else None,
                float(resistance_level) if resistance_level is not None else None,
                json.dumps(metrics_payload, ensure_ascii=False, default=str),
            ),
        )
        return int(cur.lastrowid)


def get_latest_analysis(ticker: str, db_path: Path | str | None = None) -> dict[str, Any] | None:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM analyses
            WHERE ticker = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT 1
            """,
            (norm,),
        ).fetchone()
    return _hydrate_analysis_row(row) if row else None


def get_latest_analyses_map(db_path: Path | str | None = None) -> dict[str, dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT a.*
            FROM analyses a
            INNER JOIN (
                SELECT ticker, MAX(id) AS max_id
                FROM analyses
                GROUP BY ticker
            ) latest ON a.id = latest.max_id
            """
        ).fetchall()
    return {r["ticker"]: _hydrate_analysis_row(r) for r in rows}


def get_analysis_history(
    ticker: str, limit: int = 50, db_path: Path | str | None = None
) -> list[dict[str, Any]]:
    norm = normalize_ticker(ticker)
    init_db(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT * FROM analyses
            WHERE ticker = ?
            ORDER BY timestamp ASC, id ASC
            LIMIT ?
            """,
            (norm, int(limit)),
        ).fetchall()
    return [_hydrate_analysis_row(r) for r in rows]


def get_all_tracked_tickers(db_path: Path | str | None = None) -> list[str]:
    init_db(db_path)
    wl = [row["ticker"] for row in get_watchlist(db_path)]
    pos = [row["ticker"] for row in get_all_positions(db_path)]
    seen: set[str] = set()
    ordered: list[str] = []
    for t in pos + wl:
        if t not in seen:
            seen.add(t)
            ordered.append(t)
    return ordered
