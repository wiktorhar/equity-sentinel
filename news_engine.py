from __future__ import annotations

import datetime as dt
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

import yfinance as yf

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


def _is_valid_http_url(url: Any) -> bool:
    if not isinstance(url, str):
        return False
    u = url.strip()
    return u.startswith("http://") or u.startswith("https://")


def _format_unix_timestamp(ts: Any) -> str:
    if ts is None:
        return ""
    try:
        val = int(ts)
        return dt.datetime.fromtimestamp(val, tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError, OSError):
        return str(ts)


def parse_yfinance_news_items(raw_items: list[dict[str, Any]] | None, max_items: int = 6) -> list[dict[str, str]]:
    """
    Bezpiecznie parsuje listę z yf.Ticker(ticker).news obsługując zarówno
    zagnieżdżoną strukturę (item.get("content", {})) jak i płaską (item.get("link")).
    """
    if not raw_items:
        return []

    parsed: list[dict[str, str]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue

        content = item.get("content")
        if isinstance(content, dict) and content:
            title = str(content.get("title") or item.get("title") or "").strip()
            canonical = content.get("canonicalUrl")
            click_through = content.get("clickThroughUrl")
            url = ""
            if isinstance(canonical, dict) and _is_valid_http_url(canonical.get("url")):
                url = str(canonical["url"]).strip()
            elif isinstance(click_through, dict) and _is_valid_http_url(click_through.get("url")):
                url = str(click_through["url"]).strip()
            elif _is_valid_http_url(item.get("link")):
                url = str(item["link"]).strip()

            provider = content.get("provider")
            source = ""
            if isinstance(provider, dict):
                source = str(provider.get("displayName") or "").strip()
            if not source:
                source = str(item.get("publisher") or "Yahoo Finance").strip()

            published = str(
                content.get("pubDate")
                or content.get("displayTime")
                or _format_unix_timestamp(item.get("providerPublishTime"))
                or ""
            ).strip()
        else:
            title = str(item.get("title") or "").strip()
            url = str(item.get("link") or item.get("url") or "").strip()
            source = str(item.get("publisher") or item.get("source") or "Yahoo Finance").strip()
            published = _format_unix_timestamp(item.get("providerPublishTime"))

        if not title or not _is_valid_http_url(url):
            continue

        parsed.append(
            {
                "title": title,
                "source": source or "Yahoo Finance",
                "published": published,
                "url": url,
                "category": "company",
            }
        )
        if len(parsed) >= max_items:
            break
    return parsed


def fetch_yfinance_news(ticker: str, max_items: int = 6) -> list[dict[str, str]]:
    try:
        raw = yf.Ticker(ticker).news
    except Exception:
        return []
    return parse_yfinance_news_items(raw, max_items=max_items)


def fetch_google_news_rss(
    query: str,
    is_polish: bool = False,
    max_items: int = 6,
    category: str = "company",
) -> list[dict[str, str]]:
    if not query or not query.strip():
        return []

    encoded_q = urllib.parse.quote_plus(query.strip())
    if is_polish:
        params = "hl=pl&gl=PL&ceid=PL:pl"
    else:
        params = "hl=en-US&gl=US&ceid=US:en"

    rss_url = f"https://news.google.com/rss/search?q={encoded_q}&{params}"
    req = urllib.request.Request(rss_url, headers={"User-Agent": USER_AGENT})

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
    except Exception:
        return []

    results: list[dict[str, str]] = []
    for item in root.findall("./channel/item"):
        title_raw = (item.findtext("title") or "").strip()
        url = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None and source_el.text else ""

        if not title_raw or not _is_valid_http_url(url):
            continue

        # Google News często dopisuje " - Nazwa Wydawcy" na końcu tytułu
        title = title_raw
        if source and title.endswith(f" - {source}"):
            title = title[: -len(f" - {source}")].strip()
        elif not source and " - " in title_raw:
            parts = title_raw.rsplit(" - ", 1)
            if len(parts) == 2 and len(parts[1]) <= 40:
                title, source = parts[0].strip(), parts[1].strip()

        results.append(
            {
                "title": title,
                "source": source or "Google News",
                "published": pub,
                "url": url,
                "category": category,
            }
        )
        if len(results) >= max_items:
            break

    return results


def deduplicate_articles(articles: list[dict[str, str]]) -> list[dict[str, str]]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    deduped: list[dict[str, str]] = []

    for art in articles:
        url = str(art.get("url") or "").strip()
        title = str(art.get("title") or "").strip()
        if not title or not _is_valid_http_url(url):
            continue
        norm_title = " ".join(title.lower().split())
        if url in seen_urls or norm_title in seen_titles:
            continue
        seen_urls.add(url)
        seen_titles.add(norm_title)
        deduped.append(
            {
                "title": title,
                "source": str(art.get("source") or "Nieznane źródło").strip(),
                "published": str(art.get("published") or "").strip(),
                "url": url,
                "category": "macro" if art.get("category") == "macro" else "company",
            }
        )
    return deduped


def get_company_and_macro_news(
    ticker: str,
    company_name: str = "",
    sector: str = "",
) -> list[dict[str, str]]:
    norm_ticker = ticker.strip().upper()
    is_polish = norm_ticker.endswith(".WA")

    yf_articles = fetch_yfinance_news(norm_ticker, max_items=6)

    clean_name = (company_name or norm_ticker.replace(".WA", "")).strip()
    # Usuwamy typowe przyrostki spółek dla skuteczniejszego wyszukiwania newsów
    short_name = clean_name
    for suffix in (" S.A.", " SA", " Inc.", " Inc", " Corporation", " Corp.", " Corp", " Ltd."):
        if short_name.endswith(suffix):
            short_name = short_name[: -len(suffix)].strip()

    if is_polish:
        company_query = f'"{short_name}" OR {norm_ticker.replace(".WA", "")} akcje giełda'
        if sector:
            company_query = f'"{short_name}" {sector} OR {norm_ticker.replace(".WA", "")}'
    else:
        base_symbol = norm_ticker.split(".")[0]
        company_query = f'"{short_name}" {base_symbol} stock'
        if sector:
            company_query = f'"{short_name}" {base_symbol} {sector} stock'

    gnews_company = fetch_google_news_rss(
        query=company_query,
        is_polish=is_polish,
        max_items=6,
        category="company",
    )

    # Fallback na prostsze zapytanie, jeśli z sektorem nie zwróciło wyników
    if not gnews_company:
        fallback_q = short_name if is_polish else f"{short_name} stock"
        gnews_company = fetch_google_news_rss(
            query=fallback_q,
            is_polish=is_polish,
            max_items=6,
            category="company",
        )

    gnews_macro = fetch_google_news_rss(
        query="stock market economy inflation interest rates",
        is_polish=False,
        max_items=4,
        category="macro",
    )

    combined = yf_articles + gnews_company + gnews_macro
    return deduplicate_articles(combined)
