"""
US Market Hub Data Engine (0-Token, Free Official Public Sources)
Provides:
  1. Live US Market News (Traditional Chinese via Google News HK/TW RSS + English via CNBC / MarketWatch RSS)
  2. US Macro Economic Calendar (NASDAQ Official Economic Events API, converted to HKT & ET, impact-tagged)
  3. US Earnings Calendar (NASDAQ Official Earnings Calendar API, sorted by Market Cap)
  4. US 11 Sector ETFs Pulse (XLK, XLF, XLV, XLY, XLC, XLI, XLP, XLE, XLB, XLRE, XLU via yfinance batch)
All endpoints are cached in memory with short TTLs for instant responses on Render Free tier.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html as html_lib
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests
import yfinance as yf

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/xml, application/xml, */*",
    "Accept-Language": "en-US,en;q=0.9,zh-TW;q=0.8",
}

TZ_HKT = dt.timezone(dt.timedelta(hours=8))
TZ_ET = dt.timezone(dt.timedelta(hours=-5))

HIGH_IMPACT_KEYWORDS = (
    "fomc",
    "fed ",
    "federal reserve",
    "powell",
    "interest rate",
    "rate decision",
    "cpi",
    "consumer price",
    "core cpi",
    "pce",
    "ppi",
    "producer price",
    "nonfarm",
    "non-farm",
    "payrolls",
    "unemployment rate",
    "initial jobless",
    "gdp",
    "retail sales",
    "ism manufacturing",
    "ism services",
    "ism non-manufacturing",
    "consumer confidence",
    "michigan consumer",
    "durable goods",
    "jolts",
    "adp ",
    "treasury",
)

SECTOR_ETFS = [
    {"symbol": "XLK", "sector": "Technology", "zh": "科技"},
    {"symbol": "XLF", "sector": "Financial Services", "zh": "金融"},
    {"symbol": "XLV", "sector": "Healthcare", "zh": "醫療保健"},
    {"symbol": "XLY", "sector": "Consumer Cyclical", "zh": "非必需消費"},
    {"symbol": "XLC", "sector": "Communication Services", "zh": "通訊服務"},
    {"symbol": "XLI", "sector": "Industrials", "zh": "工業"},
    {"symbol": "XLP", "sector": "Consumer Defensive", "zh": "必需消費"},
    {"symbol": "XLE", "sector": "Energy", "zh": "能源"},
    {"symbol": "XLB", "sector": "Basic Materials", "zh": "原材料"},
    {"symbol": "XLRE", "sector": "Real Estate", "zh": "房地產"},
    {"symbol": "XLU", "sector": "Utilities", "zh": "公用事業"},
]

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")

_cache_lock = threading.Lock()
_news_cache: dict[str, Any] = {"ts": 0.0, "data": None}
_cal_cache: dict[str, Any] = {"ts": 0.0, "data": None}
_sector_cache: dict[str, Any] = {"ts": 0.0, "data": None}


def _clean_text(s: str | None) -> str:
    if not s:
        return ""
    text = html_lib.unescape(_TAG_RE.sub(" ", s))
    return _SPACE_RE.sub(" ", text).strip()


def _parse_pubdate(raw: str | None) -> tuple[float, str]:
    if not raw:
        return 0.0, ""
    try:
        parsed = email.utils.parsedate_to_datetime(raw.strip())
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        ts = parsed.timestamp()
        hkt_dt = parsed.astimezone(TZ_HKT)
        return ts, hkt_dt.strftime("%m-%d %H:%M HKT")
    except Exception:
        return 0.0, ""


def _fetch_rss(url: str, default_source: str, limit: int = 20, split_title_source: bool = False) -> list[dict[str, Any]]:
    items_out: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=9)
        if not r.ok:
            return []
        root = ET.fromstring(r.content)
        for item in root.findall(".//item")[:limit]:
            raw_title = _clean_text(item.findtext("title"))
            link = (item.findtext("link") or "").strip()
            if not raw_title or not link:
                continue
            source = default_source
            title = raw_title
            if split_title_source and " - " in raw_title:
                parts = raw_title.rsplit(" - ", 1)
                if len(parts) == 2 and parts[0].strip() and len(parts[1].strip()) <= 40:
                    title, source = parts[0].strip(), parts[1].strip()
            title = re.sub(r"\s*美股\s*US Stocks Quote.*$", "", title).strip()
            src_el = item.find("source")
            if src_el is not None and src_el.text:
                source = _clean_text(src_el.text) or source
            desc = _clean_text(item.findtext("description"))
            # Avoid echoing identical title as summary (common in Google News RSS)
            if desc and (desc.startswith(title[:24]) or len(desc) < 12):
                desc = ""
            if len(desc) > 160:
                desc = desc[:157].rstrip() + "…"
            ts, hkt_str = _parse_pubdate(item.findtext("pubDate"))
            items_out.append(
                {
                    "title": title,
                    "source": source,
                    "url": link,
                    "summary": desc,
                    "ts": ts,
                    "time_hkt": hkt_str,
                }
            )
    except Exception as e:
        print(f"[market_hub] RSS error ({default_source}): {e}")
        return []
    return items_out


def _dedupe_news(items: list[dict[str, Any]], max_items: int = 24) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    items.sort(key=lambda x: x.get("ts", 0.0), reverse=True)
    for it in items:
        key = re.sub(r"\W+", "", it["title"].lower())[:36]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(it)
        if len(out) >= max_items:
            break
    return out


def get_market_news(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    with _cache_lock:
        if not force_refresh and _news_cache["data"] and (now - _news_cache["ts"] < 600):
            return _news_cache["data"]

    feeds = [
        (
            "zh",
            "https://news.google.com/rss/search?q=%E7%BE%8E%E8%82%A1+OR+%E8%81%AF%E6%BA%96%E6%9C%83+OR+%E7%B4%8D%E6%96%AF%E9%81%94%E5%85%8B+OR+%E6%A8%99%E6%99%AE500&hl=zh-HK&gl=HK&ceid=HK:zh-Hant",
            "財經快訊",
            28,
            True,
        ),
        (
            "en",
            "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
            "CNBC Markets",
            20,
            False,
        ),
        (
            "en",
            "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664",
            "CNBC Finance",
            15,
            False,
        ),
        (
            "en",
            "https://feeds.content.dowjones.io/public/rss/mw_topstories",
            "MarketWatch",
            12,
            False,
        ),
    ]

    zh_items: list[dict[str, Any]] = []
    en_items: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [
            (lang, ex.submit(_fetch_rss, url, src, lim, split))
            for lang, url, src, lim, split in feeds
        ]
        for lang, fut in futs:
            res = fut.result()
            if lang == "zh":
                zh_items.extend(res)
            else:
                en_items.extend(res)

    payload = {
        "updated_hkt": dt.datetime.now(TZ_HKT).strftime("%Y-%m-%d %H:%M HKT"),
        "zh": _dedupe_news(zh_items, max_items=24),
        "en": _dedupe_news(en_items, max_items=24),
    }
    with _cache_lock:
        _news_cache["ts"] = now
        _news_cache["data"] = payload
    return payload


def _parse_mcap_b(raw: str | None) -> float:
    if not raw:
        return 0.0
    cleaned = raw.replace("$", "").replace(",", "").strip()
    try:
        return round(float(cleaned) / 1e9, 2)
    except Exception:
        return 0.0


def _gmt_to_hkt_et(date_iso: str, gmt_str: str) -> tuple[str, str, str]:
    """Convert NASDAQ GMT 'HH:MM' or '24H' into (hkt_str, et_str, sort_key)."""
    g = (gmt_str or "").strip()
    if not g or g.upper() == "24H" or ":" not in g:
        return "全日", "All Day", "99:99"
    try:
        parts = g.split(":")
        hh, mm = int(parts[0]), int(parts[1])
        base = dt.datetime.fromisoformat(date_iso).replace(
            hour=hh, minute=mm, tzinfo=dt.timezone.utc
        )
        hkt_dt = base.astimezone(TZ_HKT)
        et_dt = base.astimezone(TZ_ET)
        hkt_prefix = "+1日 " if hkt_dt.date() > base.date() else ""
        return (
            f"{hkt_prefix}{hkt_dt.strftime('%H:%M')}",
            et_dt.strftime("%H:%M ET"),
            f"{hh:02d}:{mm:02d}",
        )
    except Exception:
        return g, g, "99:99"


def _classify_impact(event_name: str) -> str:
    low = (event_name or "").lower()
    for kw in HIGH_IMPACT_KEYWORDS:
        if kw in low:
            return "high"
    return "medium"


def _fetch_econ_day(date_iso: str) -> tuple[str, list[dict[str, Any]]]:
    url = f"https://api.nasdaq.com/api/calendar/economicevents?date={date_iso}"
    out: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=9)
        if not r.ok:
            return date_iso, []
        rows = ((r.json().get("data") or {}).get("rows") or [])
        for row in rows:
            country = (row.get("country") or "").strip()
            if country.lower() != "united states":
                continue
            name = _clean_text(row.get("eventName"))
            if not name:
                continue
            hkt_time, et_time, sort_k = _gmt_to_hkt_et(date_iso, row.get("gmt") or "")
            out.append(
                {
                    "date": date_iso,
                    "time_hkt": hkt_time,
                    "time_et": et_time,
                    "sort_key": sort_k,
                    "event": name,
                    "impact": _classify_impact(name),
                    "actual": _clean_text(row.get("actual")) or "—",
                    "consensus": _clean_text(row.get("consensus")) or "—",
                    "previous": _clean_text(row.get("previous")) or "—",
                }
            )
        out.sort(key=lambda x: (x["sort_key"], 0 if x["impact"] == "high" else 1))
    except Exception:
        return date_iso, []
    return date_iso, out


def _fetch_earnings_day(date_iso: str) -> tuple[str, list[dict[str, Any]]]:
    url = f"https://api.nasdaq.com/api/calendar/earnings?date={date_iso}"
    out: list[dict[str, Any]] = []
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=9)
        if not r.ok:
            return date_iso, []
        rows = ((r.json().get("data") or {}).get("rows") or [])
        for row in rows:
            sym = (row.get("symbol") or "").strip().upper()
            if not sym:
                continue
            mcap_b = _parse_mcap_b(row.get("marketCap"))
            raw_t = (row.get("time") or "").lower()
            if "pre" in raw_t:
                timing = "盤前"
            elif "after" in raw_t:
                timing = "盤後"
            else:
                timing = "未定"
            out.append(
                {
                    "date": date_iso,
                    "symbol": sym,
                    "name": _clean_text(row.get("name")) or sym,
                    "market_cap_b": mcap_b,
                    "timing": timing,
                    "eps_forecast": _clean_text(row.get("epsForecast")) or "—",
                    "last_year_eps": _clean_text(row.get("lastYearEPS")) or "—",
                    "num_ests": _clean_text(str(row.get("noOfEsts") or "")) or "—",
                }
            )
        out.sort(key=lambda x: x["market_cap_b"], reverse=True)
        out = out[:18]
    except Exception:
        return date_iso, []
    return date_iso, out


def _upcoming_weekdays(count: int = 5) -> list[str]:
    # Use US Eastern date as reference for US market calendars
    today_et = dt.datetime.now(TZ_ET).date()
    dates: list[str] = []
    cur = today_et
    while len(dates) < count:
        if cur.weekday() < 5:  # Mon-Fri
            dates.append(cur.isoformat())
        cur += dt.timedelta(days=1)
    return dates


def get_market_calendar(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    with _cache_lock:
        if not force_refresh and _cal_cache["data"] and (now - _cal_cache["ts"] < 1800):
            return _cal_cache["data"]

    dates = _upcoming_weekdays(5)
    econ_by_day: dict[str, list[dict[str, Any]]] = {}
    earn_by_day: dict[str, list[dict[str, Any]]] = {}

    with ThreadPoolExecutor(max_workers=6) as ex:
        econ_futs = [ex.submit(_fetch_econ_day, d) for d in dates]
        earn_futs = [ex.submit(_fetch_earnings_day, d) for d in dates]
        for fut in econ_futs:
            d, rows = fut.result()
            econ_by_day[d] = rows
        for fut in earn_futs:
            d, rows = fut.result()
            earn_by_day[d] = rows

    weekday_zh = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    day_meta = []
    for d in dates:
        wd = weekday_zh[dt.date.fromisoformat(d).weekday()]
        day_meta.append({"date": d, "label": f"{d[5:]}（{wd}）"})

    payload = {
        "updated_hkt": dt.datetime.now(TZ_HKT).strftime("%Y-%m-%d %H:%M HKT"),
        "days": day_meta,
        "economic": econ_by_day,
        "earnings": earn_by_day,
    }
    with _cache_lock:
        _cal_cache["ts"] = now
        _cal_cache["data"] = payload
    return payload


def get_sector_pulse(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    with _cache_lock:
        if not force_refresh and _sector_cache["data"] and (now - _sector_cache["ts"] < 900):
            return _sector_cache["data"]

    tickers = [s["symbol"] for s in SECTOR_ETFS]
    sectors_out: list[dict[str, Any]] = []
    try:
        df = yf.download(
            tickers=tickers,
            period="1mo",
            interval="1d",
            group_by="ticker",
            auto_adjust=True,
            progress=False,
            threads=True,
        )
        for s in SECTOR_ETFS:
            sym = s["symbol"]
            try:
                sub = df[sym] if len(tickers) > 1 else df
                closes = sub["Close"].dropna()
                if len(closes) < 2:
                    continue
                last = float(closes.iloc[-1])
                prev = float(closes.iloc[-2])
                chg_1d = round(((last / prev) - 1.0) * 100.0, 2)
                ref_5d = float(closes.iloc[-6]) if len(closes) >= 6 else float(closes.iloc[0])
                chg_5d = round(((last / ref_5d) - 1.0) * 100.0, 2)
                sectors_out.append(
                    {
                        "symbol": sym,
                        "sector": s["sector"],
                        "zh": s["zh"],
                        "price": round(last, 2),
                        "chg_1d": chg_1d,
                        "chg_5d": chg_5d,
                    }
                )
            except Exception:
                continue
    except Exception:
        pass

    sectors_out.sort(key=lambda x: x["chg_1d"], reverse=True)
    payload = {
        "updated_hkt": dt.datetime.now(TZ_HKT).strftime("%Y-%m-%d %H:%M HKT"),
        "sectors": sectors_out,
    }
    with _cache_lock:
        _sector_cache["ts"] = now
        _sector_cache["data"] = payload
    return payload
