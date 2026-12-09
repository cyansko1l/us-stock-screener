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
import json
import os
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FF_DISK_CACHE = os.path.join(BASE_DIR, "ff_calendar_cache.json")
FF_WEEK_JSON_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FF_WEEK_XML_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.xml"

# Strict allowlist matching ForexFactory Red-Folder USD High-Impact events (for cloud-safe NASDAQ fallback)
NASDAQ_RED_ALLOW = (
    ("fed interest rate decision", "美國聯準會利率決議"),
    ("federal funds rate", "美國聯準會利率決議"),
    ("fomc economic projections", "FOMC 經濟預測摘要（點陣圖）"),
    ("fomc statement", "FOMC 利率政策聲明"),
    ("fomc press conference", "聯準會主席新聞發佈會"),
    ("fomc minutes", "FOMC 會議紀要"),
    ("fomc meeting minutes", "FOMC 會議紀要"),
    ("fed chair powell", "聯準會主席鮑威爾講話"),
    ("core cpi", "美國核心 CPI 消費者物價指數"),
    ("cpi", "美國 CPI 消費者物價指數"),
    ("core pce price index", "美國核心 PCE 物價指數"),
    ("pce price index", "美國 PCE 物價指數"),
    ("core ppi", "美國核心 PPI 生產者物價指數"),
    ("ppi", "美國 PPI 生產者物價指數"),
    ("nonfarm payrolls", "美國非農就業人數（NFP）"),
    ("non-farm payrolls", "美國非農就業人數（NFP）"),
    ("unemployment rate", "美國失業率"),
    ("average hourly earnings", "美國平均時薪"),
    ("initial jobless claims", "美國初領失業金人數"),
    ("adp nonfarm employment", "美國 ADP 小非農就業人數"),
    ("jolts job openings", "美國 JOLTS 職位空缺數"),
    ("gdp growth rate", "美國 GDP 季度增長率"),
    ("advance gdp", "美國 GDP 初值"),
    ("prelim gdp", "美國 GDP 修正值"),
    ("final gdp", "美國 GDP 終值"),
    ("core retail sales", "美國核心零售銷售"),
    ("retail sales", "美國零售銷售"),
    ("ism manufacturing pmi", "美國 ISM 製造業 PMI"),
    ("ism non-manufacturing pmi", "美國 ISM 服務業 PMI"),
    ("ism services pmi", "美國 ISM 服務業 PMI"),
    ("cb consumer confidence", "美國諮商會消費者信心指數"),
    ("michigan consumer sentiment", "密歇根大學消費者信心指數"),
    ("core durable goods orders", "美國核心耐用品訂單"),
    ("durable goods orders", "美國耐用品訂單"),
)
NASDAQ_RED_EXCLUDE = (
    "index, n.s.a",
    "index, s.a",
    "core cpi index",
    "cpi, n.s.a",
    "cleveland",
    "atlanta fed",
    "weekly",
    "4-week",
    "continuing",
    "ex food",
    "ex energy",
    "price index (yoy)" if False else "__never__",
    "redbook",
    "employment cost",
    "projection -",
)

FF_ZH_TITLES: list[tuple[str, str]] = [
    ("federal funds rate", "美國聯準會利率決議"),
    ("fomc economic projections", "FOMC 經濟預測摘要（點陣圖）"),
    ("fomc statement", "FOMC 利率政策聲明"),
    ("fomc press conference", "聯準會主席新聞發佈會"),
    ("fomc meeting minutes", "FOMC 會議紀要"),
    ("fed chair powell", "聯準會主席鮑威爾講話"),
    ("core cpi m/m", "美國核心 CPI 月率"),
    ("core cpi y/y", "美國核心 CPI 年率"),
    ("cpi m/m", "美國 CPI 消費者物價月率"),
    ("cpi y/y", "美國 CPI 消費者物價年率"),
    ("core pce price index m/m", "美國核心 PCE 物價指數月率"),
    ("core pce price index y/y", "美國核心 PCE 物價指數年率"),
    ("pce price index", "美國 PCE 物價指數"),
    ("core ppi m/m", "美國核心 PPI 生產者物價月率"),
    ("ppi m/m", "美國 PPI 生產者物價月率"),
    ("non-farm employment change", "美國非農就業人數變動（NFP）"),
    ("unemployment rate", "美國失業率"),
    ("average hourly earnings", "美國平均時薪"),
    ("unemployment claims", "美國初領失業金人數"),
    ("adp non-farm employment change", "美國 ADP 小非農就業人數"),
    ("jolts job openings", "美國 JOLTS 職位空缺數"),
    ("advance gdp", "美國 GDP 初值"),
    ("prelim gdp", "美國 GDP 修正值"),
    ("final gdp", "美國 GDP 終值"),
    ("core retail sales m/m", "美國核心零售銷售月率"),
    ("retail sales m/m", "美國零售銷售月率"),
    ("ism manufacturing pmi", "美國 ISM 製造業 PMI"),
    ("ism services pmi", "美國 ISM 服務業 PMI"),
    ("flash manufacturing pmi", "美國標普製造業 PMI 初值"),
    ("flash services pmi", "美國標普服務業 PMI 初值"),
    ("cb consumer confidence", "美國諮商會消費者信心指數"),
    ("prelim uom consumer sentiment", "密歇根大學消費者信心指數初值"),
    ("revised uom consumer sentiment", "密歇根大學消費者信心指數終值"),
    ("core durable goods orders", "美國核心耐用品訂單"),
    ("durable goods orders", "美國耐用品訂單"),
    ("empire state manufacturing", "紐約聯儲製造業指數"),
    ("philly fed manufacturing", "費城聯儲製造業指數"),
    ("employment cost index", "美國就業成本指數"),
]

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
_heatmap_cache: dict[str, Any] = {"ts": 0.0, "data": None}

# Map NASDAQ screener sector names to Finviz-style display labels + our Screener filter values
HEATMAP_SECTOR_MAP = {
    "Technology": ("TECHNOLOGY", "科技", "Technology"),
    "Finance": ("FINANCIAL", "金融", "Financial Services"),
    "Health Care": ("HEALTHCARE", "醫療保健", "Healthcare"),
    "Telecommunications": ("COMMUNICATION", "通訊服務", "Communication Services"),
    "Consumer Discretionary": ("CONSUMER CYCLICAL", "非必需消費", "Consumer Cyclical"),
    "Industrials": ("INDUSTRIALS", "工業", "Industrials"),
    "Consumer Staples": ("CONSUMER DEFENSIVE", "必需消費", "Consumer Defensive"),
    "Energy": ("ENERGY", "能源", "Energy"),
    "Utilities": ("UTILITIES", "公用事業", "Utilities"),
    "Real Estate": ("REAL ESTATE", "房地產", "Real Estate"),
    "Basic Materials": ("BASIC MATERIALS", "原材料", "Basic Materials"),
}

# Reassign iconic S&P 500 mega-caps whose NASDAQ sector differs from Finviz's S&P 500 Map
HEATMAP_SECTOR_OVERRIDES = {
    # Communication Services
    "GOOGL": "Telecommunications", "META": "Telecommunications", "NFLX": "Telecommunications",
    "DIS": "Telecommunications", "TMUS": "Telecommunications", "VZ": "Telecommunications",
    "T": "Telecommunications", "CMCSA": "Telecommunications", "CHTR": "Telecommunications",
    "EA": "Telecommunications", "TTWO": "Telecommunications", "WBD": "Telecommunications",
    "SPOT": "Telecommunications", "RBLX": "Telecommunications", "OMC": "Telecommunications",
    "LYV": "Telecommunications",
    # Technology
    "CSCO": "Technology", "ANET": "Technology", "AVGO": "Technology", "PLTR": "Technology",
    "MSI": "Technology", "APH": "Technology", "GLW": "Technology", "TEL": "Technology",
    "ACN": "Technology", "IBM": "Technology", "ORCL": "Technology", "CRM": "Technology",
    "NOW": "Technology", "PANW": "Technology", "CRWD": "Technology", "FTNT": "Technology",
    # Financial
    "V": "Finance", "MA": "Finance", "AXP": "Finance", "BRK-B": "Finance",
    "PYPL": "Finance", "COF": "Finance", "SPGI": "Finance", "ICE": "Finance",
    "CME": "Finance", "MCO": "Finance", "BLK": "Finance", "BX": "Finance", "KKR": "Finance",
    # Consumer Cyclical
    "TSLA": "Consumer Discretionary", "AMZN": "Consumer Discretionary", "HD": "Consumer Discretionary",
    "MCD": "Consumer Discretionary", "TJX": "Consumer Discretionary", "LOW": "Consumer Discretionary",
    "BKNG": "Consumer Discretionary", "SBUX": "Consumer Discretionary", "ABNB": "Consumer Discretionary",
    "RCL": "Consumer Discretionary", "ORLY": "Consumer Discretionary", "NKE": "Consumer Discretionary",
    # Consumer Defensive
    "WMT": "Consumer Staples", "COST": "Consumer Staples", "PG": "Consumer Staples",
    "KO": "Consumer Staples", "PEP": "Consumer Staples", "PM": "Consumer Staples",
    "MO": "Consumer Staples", "CL": "Consumer Staples", "EL": "Consumer Staples",
    "KR": "Consumer Staples", "TGT": "Consumer Staples", "MDLZ": "Consumer Staples",
    # Healthcare
    "TMO": "Health Care", "DHR": "Health Care", "UNH": "Health Care", "CVS": "Health Care",
    "CI": "Health Care", "ELV": "Health Care", "ISRG": "Health Care", "SYK": "Health Care",
    "BSX": "Health Care", "MDT": "Health Care", "HCA": "Health Care", "MCK": "Health Care",
    # Energy
    "WMB": "Energy", "KMI": "Energy", "SLB": "Energy", "BKR": "Energy",
}

# Exclude duplicate share classes & non-S&P foreign ADRs / special tickers from the US S&P heatmap
HEATMAP_SKIP_SYMBOLS = {
    "GOOG", "BRK/A", "BRK.A", "FOX", "NWS", "NWSA", "LBRDA", "LILA", "DISCK",
    "SPCX", "ANT", "BABA", "PDD", "JD", "NVO", "AZN", "SAP", "ASML", "HSBC", "SONY",
    "TM", "SNY", "BHP", "RIO", "SHELL", "SHEL", "TTE", "BP", "UL", "DEO", "GSK",
    "NVS", "TD", "RY", "BMO", "BNS", "SHOP", "SE", "MELI", "NU", "ARM", "TSM",
    "VALE", "PBR", "SAN", "BBVA", "UBS", "ING", "HDB", "IBN", "INFY", "BIDU",
    "KOF", "BUD", "ENB", "AEM", "CNQ", "SU", "TRP", "BCE", "CP", "CNI", "NTR",
    "ITUB", "BTI", "RELX", "NGG", "AMX", "FMX", "SCCO", "WPM", "FNV", "GFI",
}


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


def _translate_ff_title(title: str) -> str:
    low = (title or "").strip().lower()
    for pat, zh in FF_ZH_TITLES:
        if pat in low:
            return zh
    return ""


def _parse_ff_events(raw_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    weekday_zh = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    out: list[dict[str, Any]] = []
    for row in raw_list:
        country = (row.get("country") or "").strip().upper()
        impact = (row.get("impact") or "").strip().lower()
        if country != "USD" or impact != "high":
            continue
        title = _clean_text(row.get("title"))
        raw_date = (row.get("date") or "").strip()
        if not title or not raw_date:
            continue
        try:
            dt_obj = dt.datetime.fromisoformat(raw_date)
            if dt_obj.tzinfo is None:
                dt_obj = dt_obj.replace(tzinfo=TZ_ET)
            dt_hkt = dt_obj.astimezone(TZ_HKT)
            dt_et = dt_obj.astimezone(TZ_ET)
            ts = dt_obj.timestamp()
            date_hkt = dt_hkt.strftime("%Y-%m-%d")
            day_label_hkt = f"{dt_hkt.strftime('%m-%d')}（{weekday_zh[dt_hkt.weekday()]}）"
            time_hkt = dt_hkt.strftime("%H:%M")
            time_et = dt_et.strftime("%m-%d %H:%M ET")
        except Exception:
            continue

        out.append(
            {
                "ts": ts,
                "date_hkt": date_hkt,
                "day_label_hkt": day_label_hkt,
                "time_hkt": time_hkt,
                "time_et": time_et,
                "event": title,
                "event_zh": _translate_ff_title(title),
                "impact": "high",
                "country": "USD",
                "forecast": _clean_text(row.get("forecast")) or "—",
                "previous": _clean_text(row.get("previous")) or "—",
            }
        )
    out.sort(key=lambda x: x["ts"])
    return out


def _parse_ff_xml(xml_bytes: bytes) -> list[dict[str, Any]]:
    weekday_zh = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    out: list[dict[str, Any]] = []
    root = ET.fromstring(xml_bytes)
    for ev in root.findall(".//event"):
        country = (ev.findtext("country") or "").strip().upper()
        impact = (ev.findtext("impact") or "").strip().lower()
        if country != "USD" or impact != "high":
            continue
        title = _clean_text(ev.findtext("title"))
        d_str = (ev.findtext("date") or "").strip()  # MM-DD-YYYY
        t_str = (ev.findtext("time") or "").strip().lower()  # e.g. 2:00pm
        if not title or not d_str:
            continue
        try:
            d_obj = dt.datetime.strptime(d_str, "%m-%d-%Y").date()
            if t_str and ("am" in t_str or "pm" in t_str):
                t_obj = dt.datetime.strptime(t_str.upper(), "%I:%M%p").time()
                # Faireconomy XML dates/times are in UTC/GMT
                dt_utc = dt.datetime.combine(d_obj, t_obj, tzinfo=dt.timezone.utc)
            else:
                dt_utc = dt.datetime.combine(d_obj, dt.time(13, 30), tzinfo=dt.timezone.utc)
            dt_hkt = dt_utc.astimezone(TZ_HKT)
            dt_et = dt_utc.astimezone(TZ_ET)
            out.append(
                {
                    "ts": dt_utc.timestamp(),
                    "date_hkt": dt_hkt.strftime("%Y-%m-%d"),
                    "day_label_hkt": f"{dt_hkt.strftime('%m-%d')}（{weekday_zh[dt_hkt.weekday()]}）",
                    "time_hkt": dt_hkt.strftime("%H:%M"),
                    "time_et": dt_et.strftime("%m-%d %H:%M ET"),
                    "event": title,
                    "event_zh": _translate_ff_title(title),
                    "impact": "high",
                    "country": "USD",
                    "forecast": _clean_text(ev.findtext("forecast")) or "—",
                    "previous": _clean_text(ev.findtext("previous")) or "—",
                }
            )
        except Exception:
            continue
    out.sort(key=lambda x: x["ts"])
    return out


def _match_nasdaq_red(event_name: str) -> str | None:
    low = (event_name or "").strip().lower()
    if not low:
        return None
    for ex in NASDAQ_RED_EXCLUDE:
        if ex in low:
            return None
    for pat, zh in NASDAQ_RED_ALLOW:
        if low == pat or low.startswith(pat + " ") or low.startswith(pat + "(") or pat in low:
            # Guard against substring false positives for short names 'cpi'/'ppi'/'gdp'
            if pat in ("cpi", "ppi", "gdp") and low not in (
                pat, f"{pat} m/m", f"{pat} y/y", f"{pat} (mom)", f"{pat} (yoy)",
                f"core {pat}", f"core {pat} m/m", f"core {pat} y/y",
            ):
                continue
            return zh
    return None


def _fetch_nasdaq_usd_red_week() -> list[dict[str, Any]]:
    """
    100% cloud-safe fallback using NASDAQ Official Economic Calendar filtered strictly
    to ForexFactory-equivalent USD Red High-Impact events.
    Note: NASDAQ's economicevents?date=YYYY-MM-DD endpoint is offset by +1 calendar day
    (requesting D+1 returns US Eastern date D), and its 'gmt' column is US Eastern Time (ET).
    """
    weekday_zh = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
    today_et = dt.datetime.now(TZ_ET).date()
    # Fetch Mon..Fri of the current US market week (or next week if Sat/Sun)
    monday = today_et - dt.timedelta(days=today_et.weekday())
    if today_et.weekday() >= 5:
        monday += dt.timedelta(days=7)
    week_et_dates = [monday + dt.timedelta(days=i) for i in range(5)]

    def fetch_one(et_date: dt.date) -> list[dict[str, Any]]:
        api_date = (et_date + dt.timedelta(days=1)).isoformat()
        url = f"https://api.nasdaq.com/api/calendar/economicevents?date={api_date}"
        found: list[dict[str, Any]] = []
        try:
            r = requests.get(url, headers=HTTP_HEADERS, timeout=9)
            if not r.ok:
                return []
            rows = ((r.json().get("data") or {}).get("rows") or [])
            for row in rows:
                if (row.get("country") or "").strip().lower() != "united states":
                    continue
                name = _clean_text(row.get("eventName"))
                zh = _match_nasdaq_red(name)
                if not zh:
                    continue
                t_raw = (row.get("gmt") or "").strip()
                if ":" not in t_raw:
                    continue
                try:
                    hh, mm = map(int, t_raw.split(":")[:2])
                    dt_et = dt.datetime(et_date.year, et_date.month, et_date.day, hh, mm, tzinfo=TZ_ET)
                    dt_hkt = dt_et.astimezone(TZ_HKT)
                except Exception:
                    continue

                cons = _clean_text(row.get("consensus")) or "—"
                prev = _clean_text(row.get("previous")) or "—"
                # Disambiguate NASDAQ's identical "Core CPI" / "CPI" rows into m/m vs y/y
                display_en = name
                display_zh = zh
                low_n = name.lower()
                if low_n in ("core cpi", "cpi", "core ppi", "ppi", "core pce price index", "pce price index"):
                    sample_val = cons if cons != "—" else prev
                    try:
                        num = abs(float(sample_val.replace("%", "").strip()))
                        if num >= 1.2:
                            display_en = f"{name} y/y"
                            display_zh = f"{zh}（年率）"
                        else:
                            display_en = f"{name} m/m"
                            display_zh = f"{zh}（月率）"
                    except Exception:
                        pass

                found.append(
                    {
                        "ts": dt_et.timestamp(),
                        "date_hkt": dt_hkt.strftime("%Y-%m-%d"),
                        "day_label_hkt": f"{dt_hkt.strftime('%m-%d')}（{weekday_zh[dt_hkt.weekday()]}）",
                        "time_hkt": dt_hkt.strftime("%H:%M"),
                        "time_et": dt_et.strftime("%m-%d %H:%M ET"),
                        "event": display_en,
                        "event_zh": display_zh,
                        "impact": "high",
                        "country": "USD",
                        "forecast": cons,
                        "previous": prev,
                    }
                )
        except Exception:
            return []
        return found

    all_events: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=5) as ex:
        for res in ex.map(fetch_one, week_et_dates):
            all_events.extend(res)

    all_events.sort(key=lambda x: (x["ts"], x["event"]))
    return all_events


def _fetch_forexfactory_usd_high(force_refresh: bool = False) -> tuple[list[dict[str, Any]], str]:
    """
    Fetch ForexFactory USD Red High-Impact weekly calendar:
      1. Try official Faireconomy JSON & XML weekly feeds (with polite rate-limit cooldown + disk cache)
      2. If cloud IP is rate-limited (HTTP 429 on Render), seamlessly fall back to NASDAQ Official
         Economic Calendar strictly filtered to the exact same USD Red High-Impact events!
    """
    now = time.time()
    cached_disk: dict[str, Any] = {}
    if os.path.exists(FF_DISK_CACHE):
        try:
            with open(FF_DISK_CACHE, "r", encoding="utf-8") as f:
                cached_disk = json.load(f)
        except Exception:
            cached_disk = {}

    disk_ts = float(cached_disk.get("ts") or 0.0)
    min_age = 600 if force_refresh else 1800
    if cached_disk.get("events") and (now - disk_ts) < min_age:
        return cached_disk["events"], cached_disk.get("source") or "ForexFactory (USD 紅色高影響)"

    # Attempt 1: Faireconomy JSON
    try:
        r = requests.get(FF_WEEK_JSON_URL, headers=HTTP_HEADERS, timeout=9)
        if r.ok:
            raw_list = r.json()
            if isinstance(raw_list, list) and raw_list:
                events = _parse_ff_events(raw_list)
                src = "ForexFactory（USD 紅色高影響）"
                try:
                    with open(FF_DISK_CACHE, "w", encoding="utf-8") as f:
                        json.dump({"ts": now, "source": src, "events": events}, f, ensure_ascii=False)
                except Exception:
                    pass
                return events, src
    except Exception as e:
        print(f"[market_hub] ForexFactory JSON error: {e}")

    # Attempt 2: Faireconomy XML mirror
    try:
        r = requests.get(FF_WEEK_XML_URL, headers=HTTP_HEADERS, timeout=9)
        if r.ok and r.content:
            events = _parse_ff_xml(r.content)
            if events:
                src = "ForexFactory（USD 紅色高影響）"
                try:
                    with open(FF_DISK_CACHE, "w", encoding="utf-8") as f:
                        json.dump({"ts": now, "source": src, "events": events}, f, ensure_ascii=False)
                except Exception:
                    pass
                return events, src
    except Exception as e:
        print(f"[market_hub] ForexFactory XML error: {e}")

    # Attempt 3: Cloud-safe NASDAQ Official Economic Calendar (strict USD Red-Folder filter)
    nasdaq_red = _fetch_nasdaq_usd_red_week()
    if nasdaq_red:
        src = "NASDAQ 官方經濟日曆（對標 ForexFactory USD 紅色高影響）"
        try:
            with open(FF_DISK_CACHE, "w", encoding="utf-8") as f:
                json.dump({"ts": now, "source": src, "events": nasdaq_red}, f, ensure_ascii=False)
        except Exception:
            pass
        return nasdaq_red, src

    if cached_disk.get("events"):
        return cached_disk["events"], cached_disk.get("source") or "ForexFactory（快取）"
    return [], "暫時無法連線"


def get_market_calendar(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    with _cache_lock:
        if not force_refresh and _cal_cache["data"]:
            ttl = 1800 if _cal_cache["data"].get("ff_usd_high") else 60
            if (now - _cal_cache["ts"]) < ttl:
                return _cal_cache["data"]

    dates = _upcoming_weekdays(5)
    earn_by_day: dict[str, list[dict[str, Any]]] = {}

    with ThreadPoolExecutor(max_workers=6) as ex:
        ff_fut = ex.submit(_fetch_forexfactory_usd_high, force_refresh)
        earn_futs = [ex.submit(_fetch_earnings_day, d) for d in dates]
        ff_events, ff_source = ff_fut.result()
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
        "ff_source": ff_source,
        "ff_usd_high": ff_events,
        "days": day_meta,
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


def get_market_heatmap(force_refresh: bool = False) -> dict[str, Any]:
    """
    Build Finviz-style S&P 500 / US mega-cap Market Heatmap data in 1 fast cloud-safe call
    using NASDAQ Official Screener API (0-Token, ~1s, cached 5 minutes).
    """
    now = time.time()
    with _cache_lock:
        if not force_refresh and _heatmap_cache["data"] and (now - _heatmap_cache["ts"] < 300):
            return _heatmap_cache["data"]

    url = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=400&offset=0&download=true"
    sectors_bucket: dict[str, list[dict[str, Any]]] = {}

    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=14)
        if r.ok:
            rows = (r.json().get("data") or {}).get("rows") or []
            parsed: list[dict[str, Any]] = []
            for row in rows:
                raw_sym = (row.get("symbol") or "").strip().upper()
                if not raw_sym or "^" in raw_sym or raw_sym in HEATMAP_SKIP_SYMBOLS:
                    continue
                # Normalize BRK/B -> BRK-B for chart/screener compatibility
                sym = raw_sym.replace("/", "-")
                if len(sym) > 5:
                    continue
                mcap_b = _parse_mcap_b(row.get("marketCap"))
                if mcap_b < 8.0:
                    continue
                raw_sec = (row.get("sector") or "").strip()
                sec_key = HEATMAP_SECTOR_OVERRIDES.get(sym, raw_sec)
                if sec_key not in HEATMAP_SECTOR_MAP:
                    continue
                # Parse live price & 1D % change
                p_str = (row.get("lastsale") or "").replace("$", "").replace(",", "").strip()
                pct_str = (row.get("pctchange") or "").replace("%", "").replace(",", "").strip()
                try:
                    price = round(float(p_str), 2)
                except Exception:
                    price = 0.0
                try:
                    pct = round(float(pct_str), 2)
                except Exception:
                    pct = 0.0
                parsed.append(
                    {
                        "symbol": sym,
                        "name": _clean_text(row.get("name")) or sym,
                        "sec_key": sec_key,
                        "price": price,
                        "pct": pct,
                        "mcap_b": mcap_b,
                    }
                )

            parsed.sort(key=lambda x: x["mcap_b"], reverse=True)
            # Cap per-sector counts to ~180 total stocks so mega-caps & smaller sectors both look crisp like Finviz
            per_sec_cap = {
                "Technology": 34,
                "Finance": 24,
                "Health Care": 22,
                "Consumer Discretionary": 18,
                "Telecommunications": 14,
                "Industrials": 20,
                "Consumer Staples": 14,
                "Energy": 12,
                "Utilities": 10,
                "Real Estate": 10,
                "Basic Materials": 10,
            }
            for item in parsed:
                sk = item["sec_key"]
                bucket = sectors_bucket.setdefault(sk, [])
                if len(bucket) < per_sec_cap.get(sk, 14):
                    bucket.append(
                        {
                            "symbol": item["symbol"],
                            "name": item["name"],
                            "price": item["price"],
                            "pct": item["pct"],
                            "mcap_b": item["mcap_b"],
                        }
                    )
    except Exception as e:
        print(f"[market_hub] Heatmap fetch error: {e}")

    sectors_out: list[dict[str, Any]] = []
    total_stocks = 0
    for sk, stocks in sectors_bucket.items():
        if not stocks:
            continue
        en_lbl, zh_lbl, filter_sec = HEATMAP_SECTOR_MAP[sk]
        total_mcap = round(sum(s["mcap_b"] for s in stocks), 2)
        weighted_pct = (
            round(sum(s["pct"] * s["mcap_b"] for s in stocks) / total_mcap, 2)
            if total_mcap > 0
            else 0.0
        )
        total_stocks += len(stocks)
        sectors_out.append(
            {
                "key": filter_sec,
                "label_en": en_lbl,
                "label_zh": zh_lbl,
                "total_mcap_b": total_mcap,
                "avg_pct": weighted_pct,
                "stocks": stocks,
            }
        )

    sectors_out.sort(key=lambda x: x["total_mcap_b"], reverse=True)
    payload = {
        "updated_hkt": dt.datetime.now(TZ_HKT).strftime("%Y-%m-%d %H:%M HKT"),
        "stock_count": total_stocks,
        "sectors": sectors_out,
    }
    if total_stocks > 0:
        with _cache_lock:
            _heatmap_cache["ts"] = now
            _heatmap_cache["data"] = payload
    return payload
