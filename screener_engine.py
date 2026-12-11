import io
import json
import math
import os
import sys
import threading
import time
import warnings
from collections import defaultdict
from datetime import datetime
from typing import Any, Optional

warnings.filterwarnings("ignore")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VCP_CORE_DIR = os.path.join(BASE_DIR, "vcp_core")
CACHE_DIR = os.path.join(BASE_DIR, "cache")
SNAPSHOT_FILE = os.path.join(CACHE_DIR, "snapshot.json")

if VCP_CORE_DIR not in sys.path:
    sys.path.insert(0, VCP_CORE_DIR)

import pandas as pd
import requests
import yfinance as yf
from yfinance import EquityQuery

from calculators.relative_strength_calculator import (
    calculate_relative_strength,
    rank_relative_strength_universe,
)
from calculators.setup_rank_calculator import rank_setup_candidates
from calculators.trend_template_calculator import calculate_trend_template
from coverage_client import MIN_SCREEN_HISTORY
from scorer import calculate_composite_score
from screen_vcp import (
    analyze_stock,
    compute_entry_ready,
    is_stale_price,
    passes_trend_filter,
)

SECTORS = [
    "All",
    "Technology",
    "Communication Services",
    "Healthcare",
    "Financial Services",
    "Consumer Cyclical",
    "Industrials",
    "Energy",
    "Consumer Defensive",
    "Basic Materials",
    "Real Estate",
    "Utilities",
]

CACHE_TTL_SECONDS = 900  # 15 minutes


def _clean_num(val: Any, default: Any = None) -> Any:
    if val is None:
        return default
    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        return default
    return val


def df_to_history(df: pd.DataFrame) -> list[dict]:
    if df is None or df.empty:
        return []
    df = df.dropna(subset=["Open", "High", "Low", "Close", "Volume"])
    if df.empty:
        return []
    df = df.sort_index(ascending=False)
    rows = []
    seen = set()
    for idx, row in df.iterrows():
        d_str = idx.strftime("%Y-%m-%d")
        if d_str in seen:
            continue
        seen.add(d_str)
        h = float(row["High"])
        l = float(row["Low"])
        c = float(row["Close"])
        o = float(row["Open"])
        v = float(row["Volume"])
        if h <= 0 or l <= 0 or c <= 0 or o <= 0:
            continue
        rows.append(
            {
                "date": d_str,
                "open": round(o, 4),
                "high": round(h, 4),
                "low": round(l, 4),
                "close": round(c, 4),
                "volume": int(v),
            }
        )
    return rows


def build_quote(symbol: str, hist: list[dict], mcap: float = 0) -> dict:
    latest = hist[0]
    trailing_1y = hist[:252]
    trailing_50 = hist[:50]
    year_high = max(b["high"] for b in trailing_1y)
    year_low = min(b["low"] for b in trailing_1y)
    avg_vol = sum(b["volume"] for b in trailing_50) / len(trailing_50)
    return {
        "symbol": symbol,
        "date": latest["date"],
        "price": latest["close"],
        "yearHigh": year_high,
        "yearLow": year_low,
        "avgVolume": avg_vol,
        "volume": latest["volume"],
        "marketCap": mcap,
    }


def compute_ema_series(closes_chrono: list[float], span: int) -> list[Optional[float]]:
    """Compute standard EMA series chronologically; returns None for indices < span - 1."""
    n = len(closes_chrono)
    if n < span:
        return [None] * n
    s = pd.Series(closes_chrono, dtype="float64")
    ema = s.ewm(span=span, adjust=False).mean().tolist()
    return [None if i < span - 1 else round(ema[i], 2) for i in range(n)]


def compute_latest_emas(hist: list[dict]) -> dict[str, Any]:
    """Compute latest 9/21/50/200/240 EMA values and alignment booleans from newest-first hist."""
    chrono_closes = [b["close"] for b in reversed(hist)]
    n = len(chrono_closes)
    price = chrono_closes[-1] if n else 0.0

    def last_ema(span: int) -> Optional[float]:
        if n < span:
            return None
        s = pd.Series(chrono_closes, dtype="float64")
        return round(float(s.ewm(span=span, adjust=False).mean().iloc[-1]), 2)

    e9 = last_ema(9)
    e21 = last_ema(21)
    e50 = last_ema(50)
    e200 = last_ema(200)
    e240 = last_ema(240)

    p_gt_9 = bool(e9 is not None and price > e9)
    e9_gt_21 = bool(e9 is not None and e21 is not None and e9 > e21)
    e21_gt_50 = bool(e21 is not None and e50 is not None and e21 > e50)
    e50_gt_200 = bool(e50 is not None and e200 is not None and e50 > e200)
    e200_gt_240 = bool(e200 is not None and e240 is not None and e200 > e240)
    perfect_bull = bool(e9_gt_21 and e21_gt_50 and e50_gt_200 and e200_gt_240)

    return {
        "ema9": e9,
        "ema21": e21,
        "ema50": e50,
        "ema200": e200,
        "ema240": e240,
        "price_gt_ema9": p_gt_9,
        "ema9_gt_21": e9_gt_21,
        "ema21_gt_50": e21_gt_50,
        "ema50_gt_200": e50_gt_200,
        "ema200_gt_240": e200_gt_240,
        "ema_perfect_bull": perfect_bull,
    }


def build_chart_bars(hist: list[dict], limit: int = 140) -> list[dict]:
    """Build chronological OHLCV + EMA(9/21/50/200/240) + SMA(50/150/200) + 50d Avg Vol."""
    if not hist:
        return []
    chrono = list(reversed(hist))
    closes = [b["close"] for b in chrono]
    vols = [b["volume"] for b in chrono]
    n = len(chrono)

    ema9 = compute_ema_series(closes, 9)
    ema21 = compute_ema_series(closes, 21)
    ema50 = compute_ema_series(closes, 50)
    ema200 = compute_ema_series(closes, 200)
    ema240 = compute_ema_series(closes, 240)

    bars = []
    start = max(0, n - limit)
    for i in range(start, n):
        b = chrono[i]
        ma50 = round(sum(closes[i - 49 : i + 1]) / 50, 2) if i >= 49 else None
        ma150 = round(sum(closes[i - 149 : i + 1]) / 150, 2) if i >= 149 else None
        ma200 = round(sum(closes[i - 199 : i + 1]) / 200, 2) if i >= 199 else None
        v50 = int(sum(vols[i - 49 : i + 1]) / 50) if i >= 49 else None
        bars.append(
            {
                "d": b["date"],
                "o": round(b["open"], 2),
                "h": round(b["high"], 2),
                "l": round(b["low"], 2),
                "c": round(b["close"], 2),
                "v": b["volume"],
                "ema9": ema9[i],
                "ema21": ema21[i],
                "ema50": ema50[i],
                "ema200": ema200[i],
                "ema240": ema240[i],
                "ma50": ma50,
                "ma150": ma150,
                "ma200": ma200,
                "v50": v50,
            }
        )
    return bars


def compute_sma_at(closes_chrono: list[float], end_idx: int, window: int) -> Optional[float]:
    """Compute SMA ending at chronological index `end_idx` (inclusive)."""
    if end_idx + 1 < window or end_idx >= len(closes_chrono):
        return None
    return sum(closes_chrono[end_idx - window + 1 : end_idx + 1]) / window


def classify_market_stage(
    hist: list[dict],
    stage2_passed: bool,
    trend_score: float,
) -> dict[str, Any]:
    """
    Classify stock into Stan Weinstein / Mark Minervini Stage 1-4:
      - Stage 1: Accumulation / Basing (築底吸籌期)
      - Stage 2: Advancing / Uptrend (上升期 - 唯一適合做多買入)
      - Stage 3: Distribution / Topping (築頂派發期)
      - Stage 4: Declining / Downtrend (下跌期 - 避開做多)
    Uses 50-day, 150-day (~30-week), and 200-day (~40-week) SMAs and their slopes.
    """
    chrono = list(reversed(hist))
    closes = [b["close"] for b in chrono]
    n = len(closes)
    price = closes[-1] if n else 0.0

    if n < 160:
        sma50 = compute_sma_at(closes, n - 1, 50)
        sma50_prev = compute_sma_at(closes, n - 16, 50) if n >= 66 else None
        if sma50 and price > sma50 and (sma50_prev is None or sma50 >= sma50_prev):
            return {
                "stage": 2,
                "stage_code": "Stage 2",
                "stage_label": "Stage 2（新股上升期）",
                "stage_reason": f"上市不足 200 日（{n} 日），現價高於上升 50 日線（${sma50:.2f}）",
                "stage_advice": "屬次新股上升結構，可配合 IPO 底部型態觀察，但波動一般較大。",
            }
        return {
            "stage": 1,
            "stage_code": "Stage 1",
            "stage_label": "Stage 1（新股築底期）",
            "stage_reason": f"上市不足 200 日（{n} 日），尚未建立完整長期均線趨勢",
            "stage_advice": "歷史數據較短，宜先觀察底部成形後再考慮。",
        }

    last = n - 1
    sma50 = compute_sma_at(closes, last, 50)
    sma150 = compute_sma_at(closes, last, 150)
    sma200 = compute_sma_at(closes, last, 200) if n >= 200 else sma150

    sma150_20d = compute_sma_at(closes, last - 20, 150) if last >= 170 else None
    sma200_20d = compute_sma_at(closes, last - 20, 200) if last >= 220 else sma150_20d
    sma150_60d = compute_sma_at(closes, last - 60, 150) if last >= 210 else None

    slope150 = ((sma150 - sma150_20d) / sma150_20d * 100) if sma150_20d else 0.0
    slope200 = ((sma200 - sma200_20d) / sma200_20d * 100) if sma200_20d else slope150
    prior_150_change = ((sma150_20d - sma150_60d) / sma150_60d * 100) if (sma150_20d and sma150_60d) else 0.0

    # Check 52w high vs low ordering to distinguish Stage 1 (after decline) vs Stage 3 (after advance)
    trail_252 = closes[max(0, n - 252) :]
    hi_idx = trail_252.index(max(trail_252))
    lo_idx = trail_252.index(min(trail_252))
    prior_advance = (prior_150_change > 2.5) or (hi_idx > lo_idx and (max(trail_252) / max(0.01, min(trail_252)) - 1) > 0.35)

    # --- STAGE 2: Confirmed Advancing Uptrend ---
    if stage2_passed or (
        price > sma150
        and price > sma200
        and sma150 > sma200
        and slope150 > 0.4
        and slope200 >= 0.0
        and sma50 is not None
        and price >= sma50 * 0.98
    ):
        sub = "強勢上升期" if (sma50 and price > sma50 > sma150 > sma200) else "上升期"
        return {
            "stage": 2,
            "stage_code": "Stage 2",
            "stage_label": f"Stage 2（{sub}）",
            "stage_reason": f"股價站穩上升中的 150/200 日線上方（150日線斜率 {slope150:+.1f}%，200日線 {slope200:+.1f}%，趨勢分 {trend_score:.0f}）",
            "stage_advice": "唯一適合做多買入的階段，可配合 VCP 縮量突破樞紐點進場。",
        }

    # --- STAGE 4: Confirmed Declining Downtrend (including Bear Market Rally trap) ---
    if (
        price < sma150
        and price < sma200
        and (
            slope150 < -0.5
            or slope200 < -0.3
            or (sma50 is not None and sma50 < sma150 and sma150 < sma200)
        )
    ) or (price < sma150 * 0.92 and slope150 < -0.3):
        return {
            "stage": 4,
            "stage_code": "Stage 4",
            "stage_label": "Stage 4（下跌期）",
            "stage_reason": f"股價跌穿下行的 150/200 日線（現價低於 150MA {(price/sma150-1)*100:.1f}%，150日線斜率 {slope150:+.1f}%）",
            "stage_advice": "處於空頭下跌階段，反彈多屬減倉機會，切勿盲目抄底買入。",
        }

    # Bear-market rally trap: 150/200 MA still plunging steeply even if price spiked above MA
    if slope150 < -2.0 and slope200 < -1.5 and (sma50 is None or sma50 < sma200):
        return {
            "stage": 4,
            "stage_code": "Stage 4",
            "stage_label": "Stage 4（熊市反彈 · 高風險）",
            "stage_reason": f"150/200 日長期均線仍急速下行（150日線 {slope150:+.1f}%，200日線 {slope200:+.1f}%），短線急彈尚未確認築底",
            "stage_advice": "長期趨勢仍屬 Stage 4 下跌，未見 30 週線走平前切勿誤當 Stage 1B 抄底。",
        }

    # --- STAGE 3: Topping / Distribution (after prior advance) ---
    if prior_advance and (
        (sma150 >= sma200 * 0.98 and (price < sma50 or slope150 <= 0.6))
        or (price < sma150 and sma150 >= sma200 * 0.96)
    ):
        return {
            "stage": 3,
            "stage_code": "Stage 3",
            "stage_label": "Stage 3（築頂派發期）",
            "stage_reason": f"前期升浪後動能轉弱，30週（150日）線趨平或股價跌破 50 日線（150日線斜率 {slope150:+.1f}%）",
            "stage_advice": "屬高位派發震盪階段，隨時可能轉入 Stage 4 下跌，不宜開立新多倉，持股宜設好保護止盈。",
        }

    # --- STAGE 1: Basing / Accumulation (after prior decline) ---
    is_1b = bool(sma50 and price > sma50 and price >= sma150 * 0.97)
    sub_lbl = "Stage 1B（築底轉強初期）" if is_1b else "Stage 1（築底吸籌期）"
    return {
        "stage": 1,
        "stage_code": "Stage 1",
        "stage_label": sub_lbl,
        "stage_reason": f"經歷下跌後 150/200 日線正築底走平（150日線斜率 {slope150:+.1f}%，200日線 {slope200:+.1f}%，趨勢分 {trend_score:.0f}）",
        "stage_advice": "尚處底部吸籌／轉勢觀察期，未確認進入 Stage 2 主升浪，宜列入觀察名單待均線多頭確認。",
    }


def format_record(r: dict, hist: list[dict], quote: dict, info: dict) -> dict[str, Any]:
    """Flatten vcp-screener analysis + EMA data into a clean JSON-safe record."""
    vcp = r.get("vcp_pattern", {}) or {}
    piv = r.get("pivot_proximity", {}) or {}
    vol = r.get("volume_pattern", {}) or {}
    rs = r.get("relative_strength", {}) or {}
    tt = r.get("trend_template", {}) or {}
    sc = r.get("setup_candidate", {}) or {}
    bt = r.get("breakout_today", {}) or {}
    ee = r.get("early_entry", {}) or {}

    contractions = [round(c["depth_pct"], 1) for c in vcp.get("contractions", [])]
    vcp_traits = sc.get("vcp_traits") or {}

    pivot_price = _clean_num(sc.get("pivot_price") if sc.get("candidate") else vcp.get("pivot_price"))
    if not pivot_price:
        pivot_price = _clean_num(vcp.get("pivot_price"))
    dist_pct = _clean_num(
        sc.get("distance_to_pivot_pct") if sc.get("candidate") else piv.get("distance_from_pivot_pct")
    )
    if dist_pct is None:
        dist_pct = _clean_num(piv.get("distance_from_pivot_pct"))

    stop_price = _clean_num(piv.get("stop_loss_price"))
    risk_pct = _clean_num(piv.get("risk_pct"))

    price = float(quote.get("price", r.get("price", 0)))
    year_high = float(quote.get("yearHigh", 0) or 0)
    year_low = float(quote.get("yearLow", 0) or 0)
    pct_from_high = round(((price - year_high) / year_high) * 100, 1) if year_high > 0 else None
    pct_from_low = round(((price - year_low) / year_low) * 100, 1) if year_low > 0 else None

    avg_vol = float(quote.get("avgVolume", 0) or 0)
    mcap = float(quote.get("marketCap", r.get("market_cap", 0)) or 0)
    emas = compute_latest_emas(hist)
    stage2_ok = bool(passes_trend_filter(tt, trend_min_score=85.0))
    trend_score_val = round(float(tt.get("raw_score", tt.get("score", 0)) or 0), 1)
    stage_info = classify_market_stage(hist, stage2_ok, trend_score_val)

    rec = {
        "symbol": r["symbol"],
        "company_name": info.get("name") or r.get("company_name") or r["symbol"],
        "sector": info.get("sector") or r.get("sector") or "Unknown",
        "industry": info.get("industry") or "",
        "price": round(price, 2),
        "market_cap_b": round(mcap / 1e9, 3),
        "avg_vol_m": round(avg_vol / 1e6, 2),
        "dollar_vol_m": round((avg_vol * price) / 1e6, 2),
        "bars_count": len(hist),
        "pct_from_52w_high": pct_from_high,
        "pct_from_52w_low": pct_from_low,
        "stage2_passed": stage2_ok,
        "trend_score": trend_score_val,
        **stage_info,
        "composite_score": round(float(r.get("composite_score", 0) or 0), 1),
        "rating": r.get("rating", ""),
        "execution_state": r.get("execution_state", ""),
        "pattern_type": r.get("pattern_type", ""),
        "valid_vcp": bool(r.get("valid_vcp", False)),
        "setup_candidate": bool(sc.get("candidate", False)),
        "setup_type": sc.get("setup_type"),
        "entry_zone": sc.get("entry_zone"),
        "focus": bool(sc.get("focus", False)),
        "base_depth_pct": _clean_num(sc.get("base_depth_pct")),
        "footprint": vcp_traits.get("footprint"),
        "breakout_today": bool(bt.get("triggered_today") or ee.get("triggered_today")),
        "rs_rank": int(rs.get("rs_rank_estimate", 0) or 0),
        "weighted_rs": _clean_num(rs.get("weighted_rs"), 0.0),
        "rs_sector_pct": int(rs.get("rs_percentile", 0) or 0),
        "pivot_price": round(float(pivot_price), 2) if pivot_price else None,
        "dist_to_pivot_pct": round(float(dist_pct), 2) if dist_pct is not None else None,
        "stop_price": round(float(stop_price), 2) if stop_price and stop_price > 0 else None,
        "risk_pct": round(float(risk_pct), 1) if risk_pct and risk_pct > 0 else None,
        "contractions": contractions,
        "dry_up_ratio": round(float(vol.get("dry_up_ratio", 0)), 2) if vol.get("dry_up_ratio") else None,
        "sma50": _clean_num(tt.get("sma50")),
        "sma150": _clean_num(tt.get("sma150")),
        "sma200": _clean_num(tt.get("sma200")),
        **emas,
    }
    verdict = evaluate_trade_suitability(rec)
    checks = verdict.get("checks") or []
    passed_cnt = sum(1 for c in checks if c.get("passed"))
    total_cnt = len(checks) or 6
    rec["checkup_passed"] = passed_cnt
    rec["checkup_total"] = total_cnt
    rec["checkup_all_passed"] = passed_cnt == total_cnt
    rec["verdict_status"] = verdict.get("status", "unsuitable")
    return rec


def evaluate_trade_suitability(rec: dict[str, Any]) -> dict[str, Any]:
    """Auto-evaluate whether a single stock is suitable for Minervini/VCP swing trading."""
    checks = []
    blockers = 0
    warnings_cnt = 0

    # 1. Stage 1-4 Analysis (Weinstein / Minervini)
    stage_num = rec.get("stage", 1)
    stage_lbl = rec.get("stage_label", f"Stage {stage_num}")
    stage_reason = rec.get("stage_reason", "")
    stage_advice = rec.get("stage_advice", "")
    if stage_num == 2 and rec["stage2_passed"]:
        checks.append({"label": f"階段分析：{stage_lbl}", "passed": True, "detail": f"{stage_reason}。{stage_advice}"})
    elif stage_num == 2:
        warnings_cnt += 1
        checks.append({"label": f"階段分析：{stage_lbl}", "passed": True, "detail": f"{stage_reason}（趨勢模板 {rec['trend_score']}/100，略低於嚴格 85 分）"})
    else:
        blockers += 1
        checks.append({"label": f"階段分析：{stage_lbl}", "passed": False, "detail": f"{stage_reason}。{stage_advice}"})

    # 2. EMA Alignment 9 > 21 > 50 > 200 > 240
    if rec["ema_perfect_bull"]:
        checks.append({
            "label": "EMA 多頭排列 (9>21>50>200>240)",
            "passed": True,
            "detail": f"完美多頭：9({rec['ema9']}) > 21({rec['ema21']}) > 50({rec['ema50']}) > 200({rec['ema200']}) > 240({rec['ema240']})",
        })
    else:
        warnings_cnt += 1
        missing = []
        if not rec["ema9_gt_21"]:
            missing.append(f"9EMA({rec['ema9']}) ≤ 21EMA({rec['ema21']})")
        if not rec["ema21_gt_50"]:
            missing.append(f"21EMA({rec['ema21']}) ≤ 50EMA({rec['ema50']})")
        if not rec["ema50_gt_200"]:
            missing.append(f"50EMA({rec['ema50']}) ≤ 200EMA({rec['ema200']})")
        if not rec["ema200_gt_240"]:
            if rec["ema240"] is None:
                missing.append("上市日數不足 240 日")
            else:
                missing.append(f"200EMA({rec['ema200']}) ≤ 240EMA({rec['ema240']})")
        checks.append({
            "label": "EMA 多頭排列 (9>21>50>200>240)",
            "passed": False,
            "detail": "未完全符合：" + "；".join(missing),
        })

    # 3. Relative Strength
    rs = rec["rs_rank"]
    if rs >= 80:
        checks.append({"label": "相對強弱 RS (vs SPY)", "passed": True, "detail": f"RS {rs}（加權跑贏 SPY {rec['weighted_rs']:+.1f}%）"})
    else:
        blockers += 1
        checks.append({"label": "相對強弱 RS (vs SPY)", "passed": False, "detail": f"RS 僅 {rs}（加權 {rec['weighted_rs']:+.1f}%，低於強勢股門檻 80）"})

    # 4. VCP / Setup Structure
    if rec["valid_vcp"]:
        checks.append({"label": "VCP / 樞紐點型態", "passed": True, "detail": f"嚴格 VCP 成立（評分 {rec['composite_score']}，收縮 {rec['contractions']}）"})
    elif rec["setup_candidate"] or rec["focus"]:
        checks.append({"label": "VCP / 樞紐點型態", "passed": True, "detail": f"進入觀察底部（{rec['setup_type']} / Focus={rec['focus']}，評分 {rec['composite_score']}）"})
    else:
        warnings_cnt += 1
        checks.append({"label": "VCP / 樞紐點型態", "passed": False, "detail": f"未形成標準 VCP 整理（狀態：{rec['execution_state']}，評分 {rec['composite_score']}）"})

    # 5. Execution State & Risk
    st = rec["execution_state"]
    if st in ("Pre-breakout", "Breakout", "Early-post-breakout"):
        risk = rec.get("risk_pct")
        if risk is not None and risk <= 12:
            checks.append({"label": "入場時機與止損風險", "passed": True, "detail": f"狀態 {st}，止損風險 {risk}% 屬可控範圍"})
        elif risk is not None:
            warnings_cnt += 1
            checks.append({"label": "入場時機與止損風險", "passed": False, "detail": f"狀態 {st}，但止損距離達 {risk}%（偏寬，建議收緊止損或等待回測）"})
        else:
            checks.append({"label": "入場時機與止損風險", "passed": True, "detail": f"狀態 {st}，請配合樞紐點與近期低點設定止損"})
    else:
        blockers += 1
        checks.append({"label": "入場時機與止損風險", "passed": False, "detail": f"目前狀態為 {st}（超買延伸或型態受損，不宜現價追買）"})

    # 6. Liquidity
    if rec["dollar_vol_m"] >= 10 and rec["price"] >= 5:
        checks.append({"label": "流動性與股價穩定度", "passed": True, "detail": f"現價 ${rec['price']:.2f}，50日均額 ${rec['dollar_vol_m']:.1f}M/日"})
    else:
        blockers += 1
        checks.append({"label": "流動性與股價穩定度", "passed": False, "detail": f"低價或偏低流動性（現價 ${rec['price']:.2f}，日均額 ${rec['dollar_vol_m']:.1f}M）"})

    if blockers == 0 and warnings_cnt == 0:
        status = "suitable"
        title = "適合部署交易（符合核心交易條件）"
        summary = "趨勢、均線多頭排列、RS 強弱、型態與風險皆達標，可等放量突破樞紐點部署。"
    elif blockers == 0 and warnings_cnt <= 2:
        status = "watch"
        title = "暫列觀察（接近條件，未屬完美買點）"
        summary = "大方向屬多頭強勢股，但部分均線／型態／止損未完全收緊，建議等型態更成熟或縮量突破再考慮。"
    else:
        status = "unsuitable"
        title = "不符合交易條件（不建議買入）"
        summary = f"存在 {blockers} 項核心不合規項目（如趨勢未轉強、RS 偏弱、狀態受損／超買或流動性不足），風險偏高，不建議現價交易。"

    return {"status": status, "title": title, "summary": summary, "checks": checks}


class ScreenerManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._spy_cache: tuple[float, list[dict]] = (0.0, [])
        self._indices_cache: tuple[float, list[dict]] = (0.0, [])
        self._directory_cache: tuple[float, list[dict]] = (0.0, [])
        self._hist_cache: dict[str, tuple[float, list[dict]]] = {}
        self._single_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._rate_hits: dict[str, list[float]] = defaultdict(list)
        self._last_scan_ts: float = 0.0
        self._scan_state: dict[str, Any] = {
            "status": "idle",
            "progress": 0,
            "message": "就緒，請選擇條件並按「開始掃描」，或直接搜尋任意美股代號進行即時體檢",
            "error": None,
            "params": {},
            "summary": {},
            "results": [],
            "as_of_date": "",
            "updated_at": "",
        }
        self._load_snapshot()

    def _load_snapshot(self) -> None:
        try:
            if os.path.isfile(SNAPSHOT_FILE):
                with open(SNAPSHOT_FILE, "r", encoding="utf-8") as f:
                    snap = json.load(f)
                if isinstance(snap, dict) and snap.get("results"):
                    snap_rows = snap.get("results", [])
                    for row in snap_rows:
                        if "checkup_passed" not in row:
                            v = evaluate_trade_suitability(row)
                            c = v.get("checks") or []
                            p_cnt = sum(1 for x in c if x.get("passed"))
                            t_cnt = len(c) or 6
                            row["checkup_passed"] = p_cnt
                            row["checkup_total"] = t_cnt
                            row["checkup_all_passed"] = p_cnt == t_cnt
                            row["verdict_status"] = v.get("status", "unsuitable")
                    snap_summary = dict(snap.get("summary") or {})
                    snap_summary["checkup_all"] = sum(1 for x in snap_rows if x.get("checkup_all_passed"))
                    with self._lock:
                        self._scan_state.update(
                            {
                                "status": "done",
                                "progress": 100,
                                "message": snap.get("message", "已載入共享市場快取"),
                                "params": snap.get("params", {}),
                                "summary": snap_summary,
                                "results": snap_rows,
                                "as_of_date": snap.get("as_of_date", ""),
                                "updated_at": snap.get("updated_at", ""),
                            }
                        )
        except Exception:
            pass

    def _save_snapshot(self) -> None:
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with self._lock:
                snap = {
                    "message": self._scan_state.get("message", ""),
                    "params": self._scan_state.get("params", {}),
                    "summary": self._scan_state.get("summary", {}),
                    "results": self._scan_state.get("results", []),
                    "as_of_date": self._scan_state.get("as_of_date", ""),
                    "updated_at": self._scan_state.get("updated_at", ""),
                }
            tmp = SNAPSHOT_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False)
            os.replace(tmp, SNAPSHOT_FILE)
        except Exception:
            pass

    def check_rate_limit(self, client_ip: str, max_per_min: int = 15) -> bool:
        now = time.time()
        with self._lock:
            hits = [t for t in self._rate_hits[client_ip] if now - t < 60.0]
            if len(hits) >= max_per_min:
                self._rate_hits[client_ip] = hits
                return False
            hits.append(now)
            self._rate_hits[client_ip] = hits
            return True

    def start_background_scheduler(self, interval_minutes: int = 30, default_size: int = 500) -> None:
        """Periodically refresh the shared US market snapshot so all public visitors read instant cache."""
        if interval_minutes <= 0:
            return

        def _loop():
            # If no snapshot loaded yet, trigger initial background scan after 3s
            if not self.get_status().get("results"):
                time.sleep(3)
                self.start_scan(
                    {
                        "sector": "All",
                        "min_price": 5,
                        "min_market_cap_b": 2,
                        "min_avg_volume": 300_000,
                        "max_stocks": default_size,
                        "force_refresh": False,
                    }
                )
            while True:
                time.sleep(interval_minutes * 60)
                self.start_scan(
                    {
                        "sector": "All",
                        "min_price": 5,
                        "min_market_cap_b": 2,
                        "min_avg_volume": 300_000,
                        "max_stocks": default_size,
                        "force_refresh": True,
                    }
                )

        threading.Thread(target=_loop, daemon=True).start()

    def get_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._scan_state)

    def _update_state(self, **kwargs: Any) -> None:
        with self._lock:
            self._scan_state.update(kwargs)

    def _get_spy_history(self, force_refresh: bool = False) -> list[dict]:
        now = time.time()
        ts, hist = self._spy_cache
        if not force_refresh and hist and (now - ts) < CACHE_TTL_SECONDS:
            return hist
        spy_df = yf.download("SPY", period="2y", interval="1d", auto_adjust=False, progress=False)
        if isinstance(spy_df.columns, pd.MultiIndex):
            spy_df = spy_df.droplevel(1, axis=1)
        hist = df_to_history(spy_df)
        self._spy_cache = (now, hist)
        return hist

    def _fetch_universe_nasdaq(
        self,
        sector: str,
        min_price: float,
        min_market_cap_b: float,
        min_avg_vol: int,
        max_stocks: int = 350,
    ) -> dict[str, dict]:
        """Primary cloud-safe US stock universe from NASDAQ official public screener (NYSE/NASDAQ/AMEX only, no OTC)."""
        sector_map = {
            "Technology": "Technology",
            "Health Care": "Healthcare",
            "Healthcare": "Healthcare",
            "Finance": "Financial Services",
            "Financial Services": "Financial Services",
            "Consumer Discretionary": "Consumer Cyclical",
            "Consumer Cyclical": "Consumer Cyclical",
            "Consumer Staples": "Consumer Defensive",
            "Consumer Defensive": "Consumer Defensive",
            "Telecommunications": "Communication Services",
            "Communication Services": "Communication Services",
            "Industrials": "Industrials",
            "Energy": "Energy",
            "Basic Materials": "Basic Materials",
            "Real Estate": "Real Estate",
            "Utilities": "Utilities",
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
        }
        resp = requests.get(
            "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true",
            headers=headers,
            timeout=25,
        )
        resp.raise_for_status()
        rows = resp.json().get("data", {}).get("rows", []) or []

        parsed = []
        min_mcap_val = min_market_cap_b * 1e9
        for item in rows:
            sym = str(item.get("symbol", "")).strip().upper()
            if not sym or "/" in sym or "^" in sym or "." in sym or len(sym) > 5:
                continue
            try:
                price = float(str(item.get("lastsale", "0")).replace("$", "").replace(",", "").strip() or 0)
            except ValueError:
                price = 0.0
            try:
                mcap = float(str(item.get("marketCap", "0")).replace(",", "").strip() or 0)
            except ValueError:
                mcap = 0.0
            try:
                vol = int(float(str(item.get("volume", "0")).replace(",", "").strip() or 0))
            except ValueError:
                vol = 0

            raw_sec = str(item.get("sector", "")).strip()
            norm_sec = sector_map.get(raw_sec, raw_sec or "Unknown")

            if sector and sector != "All" and norm_sec.lower() != sector.lower():
                continue
            if min_price > 0 and price < min_price:
                continue
            if min_mcap_val > 0 and mcap < min_mcap_val:
                continue
            # Use 0.5x cushion on single-day volume so 50d avg vol filter does exact check later
            if min_avg_vol > 0 and vol < int(min_avg_vol * 0.5):
                continue

            parsed.append(
                (
                    mcap,
                    sym,
                    {
                        "name": str(item.get("name", sym)).replace(" Common Stock", "").strip(),
                        "sector": norm_sec,
                        "industry": str(item.get("industry", "")).strip(),
                        "market_cap": mcap,
                        "avg_vol_3m": vol,
                    },
                )
            )

        parsed.sort(key=lambda x: x[0], reverse=True)
        meta: dict[str, dict] = {}
        for _, sym, info in parsed[:max_stocks]:
            meta[sym] = info
        return meta

    def _fetch_universe_wiki(self, sector: str, max_stocks: int = 350) -> dict[str, dict]:
        """Ultimate fallback: S&P 500 + S&P 400 MidCap from Wikipedia."""
        gics_map = {
            "Information Technology": "Technology",
            "Health Care": "Healthcare",
            "Financials": "Financial Services",
            "Consumer Discretionary": "Consumer Cyclical",
            "Consumer Staples": "Consumer Defensive",
            "Communication Services": "Communication Services",
            "Industrials": "Industrials",
            "Energy": "Energy",
            "Materials": "Basic Materials",
            "Real Estate": "Real Estate",
            "Utilities": "Utilities",
        }
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        meta: dict[str, dict] = {}
        for url in (
            "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
            "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
        ):
            try:
                r = requests.get(url, headers=headers, timeout=20)
                r.raise_for_status()
                df = pd.read_html(io.StringIO(r.text))[0]
                sym_col = "Symbol" if "Symbol" in df.columns else df.columns[0]
                name_col = "Security" if "Security" in df.columns else df.columns[1]
                sec_col = "GICS Sector" if "GICS Sector" in df.columns else None
                for _, row in df.iterrows():
                    sym = str(row[sym_col]).strip().replace(".", "-")
                    if not sym or sym == "nan" or sym in meta:
                        continue
                    raw_sec = str(row.get(sec_col, "Unknown")) if sec_col else "Unknown"
                    norm_sec = gics_map.get(raw_sec, raw_sec)
                    if sector and sector != "All" and norm_sec.lower() != sector.lower():
                        continue
                    meta[sym] = {
                        "name": str(row.get(name_col, sym)),
                        "sector": norm_sec,
                        "industry": "",
                        "market_cap": 10e9,
                        "avg_vol_3m": 1_000_000,
                    }
                    if len(meta) >= max_stocks:
                        return meta
            except Exception:
                continue
        return meta

    def _fetch_universe(
        self,
        sector: str,
        min_price: float,
        min_market_cap_b: float,
        min_avg_vol: int,
        max_stocks: int = 350,
    ) -> dict[str, dict]:
        # Tier 1: NASDAQ Official Public Screener (cloud-safe, zero HTTP 401, excludes OTC)
        try:
            meta = self._fetch_universe_nasdaq(sector, min_price, min_market_cap_b, min_avg_vol, max_stocks)
            if meta:
                return meta
        except Exception:
            pass

        # Tier 2: Yahoo Finance EquityQuery (works on residential IPs)
        try:
            conds = [
                EquityQuery("eq", ["region", "us"]),
                EquityQuery("is-in", ["exchange", "NYQ", "NMS", "NGM", "NCM", "ASE", "PCX", "BTS"]),
            ]
            if sector and sector != "All":
                conds.append(EquityQuery("eq", ["sector", sector]))
            if min_market_cap_b > 0:
                conds.append(EquityQuery("gte", ["intradaymarketcap", min_market_cap_b * 1e9]))
            if min_price > 0:
                conds.append(EquityQuery("gte", ["intradayprice", min_price]))
            if min_avg_vol > 0:
                conds.append(EquityQuery("gte", ["avgdailyvol3m", min_avg_vol]))

            q = EquityQuery("and", conds) if len(conds) > 1 else conds[0]
            meta = {}
            offset = 0
            page_size = 250
            while len(meta) < max_stocks:
                res = yf.screen(
                    q,
                    size=page_size,
                    offset=offset,
                    sortField="intradaymarketcap",
                    sortAsc=False,
                )
                quotes = res.get("quotes", [])
                if not quotes:
                    break
                for item in quotes:
                    sym = item.get("symbol", "")
                    if not sym or "." in sym or "^" in sym:
                        continue
                    meta[sym] = {
                        "name": item.get("shortName") or item.get("longName") or sym,
                        "sector": item.get("sector") or (sector if sector != "All" else "Unknown"),
                        "industry": item.get("industry", ""),
                        "market_cap": item.get("marketCap", 0) or 0,
                        "avg_vol_3m": item.get("averageDailyVolume3Month", 0) or 0,
                    }
                    if len(meta) >= max_stocks:
                        break
                if len(quotes) < page_size:
                    break
                offset += page_size
            if meta:
                return meta
        except Exception:
            pass

        # Tier 3: Wikipedia S&P 500 + S&P 400 fallback
        return self._fetch_universe_wiki(sector, max_stocks=max_stocks)

    def _get_histories_batch(
        self,
        symbols: list[str],
        force_refresh: bool = False,
        progress_cb=None,
    ) -> dict[str, list[dict]]:
        now = time.time()
        histories: dict[str, list[dict]] = {}
        to_download: list[str] = []

        for sym in symbols:
            cached = self._hist_cache.get(sym)
            if not force_refresh and cached and (now - cached[0]) < CACHE_TTL_SECONDS:
                histories[sym] = cached[1]
            else:
                to_download.append(sym)

        batch_size = 100
        total_batches = max(1, (len(to_download) + batch_size - 1) // batch_size)
        for idx in range(0, len(to_download), batch_size):
            batch = to_download[idx : idx + batch_size]
            b_num = idx // batch_size + 1
            if progress_cb:
                pct = 15 + int((b_num / total_batches) * 50)
                progress_cb(pct, f"正在下載 2 年日線數據（第 {b_num}/{total_batches} 批，共 {len(to_download)} 隻）...")
            try:
                data = yf.download(
                    batch,
                    period="2y",
                    interval="1d",
                    group_by="ticker",
                    auto_adjust=False,
                    progress=False,
                    threads=True,
                )
                if len(batch) == 1:
                    hist = df_to_history(data)
                    histories[batch[0]] = hist
                    self._hist_cache[batch[0]] = (now, hist)
                elif isinstance(data.columns, pd.MultiIndex):
                    lvl0 = set(data.columns.get_level_values(0))
                    for sym in batch:
                        if sym in lvl0:
                            hist = df_to_history(data[sym])
                            histories[sym] = hist
                            self._hist_cache[sym] = (now, hist)
            except Exception:
                pass
        return histories

    def start_scan(self, params: dict[str, Any]) -> bool:
        with self._lock:
            if self._scan_state["status"] == "running":
                return False
            self._scan_state.update(
                {
                    "status": "running",
                    "progress": 5,
                    "message": "正在連接 Yahoo Finance 獲取股票清單...",
                    "error": None,
                    "params": params,
                }
            )
        t = threading.Thread(target=self._run_scan, args=(params,), daemon=True)
        t.start()
        return True

    def _run_scan(self, params: dict[str, Any]) -> None:
        try:
            sector = str(params.get("sector", "Technology"))
            min_price = float(params.get("min_price") or 0)
            min_market_cap_b = float(params.get("min_market_cap_b") or 0)
            min_avg_vol = int(params.get("min_avg_volume") or 0)
            max_stocks = int(params.get("max_stocks") or 350)
            force_refresh = bool(params.get("force_refresh", False))

            meta = self._fetch_universe(
                sector=sector,
                min_price=min_price,
                min_market_cap_b=min_market_cap_b,
                min_avg_vol=min_avg_vol,
                max_stocks=max_stocks,
            )
            symbols = sorted(meta.keys())
            if not symbols:
                self._update_state(
                    status="done",
                    progress=100,
                    message="未找到符合基本條件的美股，請放寬股價／市值／成交量門檻。",
                    results=[],
                    summary={"universe": 0, "analyzed": 0, "stage2": 0, "ema_bull": 0, "strict_vcp": 0, "focus": 0, "breakouts": 0, "checkup_all": 0},
                    updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                )
                return

            self._update_state(progress=12, message=f"已獲取 {len(symbols)} 隻股票，正在載入 SPY 基準數據...")
            sp500_history = self._get_spy_history(force_refresh=force_refresh)
            as_of_date = sp500_history[0]["date"] if sp500_history else ""

            histories = self._get_histories_batch(
                symbols,
                force_refresh=force_refresh,
                progress_cb=lambda pct, msg: self._update_state(progress=pct, message=msg),
            )

            self._update_state(progress=72, message=f"正在計算 EMA (9/21/50/200/240)、Stage 2 與 VCP（共 {len(symbols)} 隻）...")

            raw_results = []
            candidate_histories = {}
            quotes_map = {}

            for sym in symbols:
                hist = histories.get(sym, [])
                if len(hist) < 65:
                    continue
                q = build_quote(sym, hist, mcap=meta[sym]["market_cap"])
                if min_price > 0 and q["price"] < min_price:
                    continue
                if min_avg_vol > 0 and q["avgVolume"] < min_avg_vol:
                    continue
                try:
                    if is_stale_price(hist, lookback=10, threshold=0.3):
                        continue
                except Exception:
                    continue

                info = meta[sym]
                analysis = analyze_stock(
                    symbol=sym,
                    historical=hist,
                    quote=q,
                    sp500_history=sp500_history,
                    sector=info.get("sector", "Unknown"),
                    company_name=info.get("name", ""),
                )
                if analysis:
                    candidate_histories[sym] = hist
                    quotes_map[sym] = q
                    raw_results.append(analysis)

            self._update_state(progress=90, message=f"已完成 {len(raw_results)} 隻分析，正在計算綜合排序與 Focus List...")

            if raw_results:
                rs_map = {
                    r["symbol"]: r["relative_strength"]
                    for r in raw_results
                    if len(candidate_histories.get(r["symbol"], [])) >= MIN_SCREEN_HISTORY
                }
                ranked_rs = rank_relative_strength_universe(rs_map) if rs_map else {}
                for r in raw_results:
                    if r["symbol"] in ranked_rs:
                        r["relative_strength"] = ranked_rs[r["symbol"]]
                        comp = calculate_composite_score(
                            trend_score=r["trend_template"].get("score", 0),
                            contraction_score=r["vcp_pattern"].get("score", 0),
                            volume_score=r["volume_pattern"].get("score", 0),
                            pivot_score=r["pivot_proximity"].get("score", 0),
                            rs_score=r["relative_strength"].get("score", 0),
                            valid_vcp=r.get("valid_vcp", False),
                            execution_state=r.get("execution_state"),
                            pattern_type=r.get("pattern_type"),
                            wide_and_loose=r.get("wide_and_loose", False),
                            sma200_extension_pct=r.get("sma200_distance_pct"),
                        )
                        r["composite_score"] = comp["composite_score"]
                        r["rating"] = comp["rating"]

                rank_setup_candidates(raw_results, candidate_histories, sp500_history)
                for r in raw_results:
                    r["entry_ready"] = compute_entry_ready(r, max_above_pivot=3.0, max_risk=15.0, require_valid_vcp=True)

            clean_rows = [
                format_record(r, candidate_histories[r["symbol"]], quotes_map[r["symbol"]], meta[r["symbol"]])
                for r in raw_results
            ]
            clean_rows.sort(key=lambda x: x["composite_score"], reverse=True)

            summary = {
                "universe": len(symbols),
                "analyzed": len(clean_rows),
                "stage2": sum(1 for x in clean_rows if x["stage2_passed"]),
                "ema_bull": sum(1 for x in clean_rows if x["ema_perfect_bull"]),
                "strict_vcp": sum(1 for x in clean_rows if x["valid_vcp"]),
                "focus": sum(1 for x in clean_rows if x["focus"]),
                "breakouts": sum(1 for x in clean_rows if x["breakout_today"]),
                "checkup_all": sum(1 for x in clean_rows if x.get("checkup_all_passed")),
            }

            self._update_state(
                status="done",
                progress=100,
                message=f"掃描完成！共分析 {len(clean_rows)} 隻美股（數據截至 {as_of_date}）",
                results=clean_rows,
                summary=summary,
                as_of_date=as_of_date,
                updated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
            self._last_scan_ts = time.time()
            self._save_snapshot()
        except Exception as e:
            self._update_state(
                status="error",
                progress=0,
                message=f"掃描出錯：{e}",
                error=str(e),
            )

    def analyze_single_ticker(self, symbol: str, force_refresh: bool = False) -> dict[str, Any]:
        """Fetch and run full VCP + EMA(9/21/50/200/240) + Trade Suitability Diagnosis on ANY US ticker."""
        sym = symbol.upper().strip()
        if not sym:
            raise ValueError("請輸入有效美股代號")

        now = time.time()
        if not force_refresh:
            cached_single = self._single_cache.get(sym)
            if cached_single and (now - cached_single[0]) < CACHE_TTL_SECONDS:
                return cached_single[1]

        cached = self._hist_cache.get(sym)
        if not force_refresh and cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            hist = cached[1]
        else:
            df = yf.download(sym, period="2y", interval="1d", auto_adjust=False, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df = df.droplevel(1, axis=1)
            hist = df_to_history(df)
            if hist:
                self._hist_cache[sym] = (now, hist)

        if not hist or len(hist) < 30:
            raise ValueError(f"找不到代號「{sym}」或上市交易日數不足 30 日，請確認美股代號是否正確。")

        # Fetch company info & market cap gracefully
        info = {"name": sym, "sector": "Unknown", "industry": "", "market_cap": 0}
        try:
            tk = yf.Ticker(sym)
            try:
                fi = tk.fast_info
                mcap = getattr(fi, "market_cap", None) or (fi.get("marketCap") if hasattr(fi, "get") else 0)
                if mcap:
                    info["market_cap"] = float(mcap)
            except Exception:
                pass
            try:
                raw_info = tk.info or {}
                info["name"] = raw_info.get("shortName") or raw_info.get("longName") or sym
                info["sector"] = raw_info.get("sector") or "Unknown"
                info["industry"] = raw_info.get("industry") or ""
                if not info["market_cap"] and raw_info.get("marketCap"):
                    info["market_cap"] = float(raw_info["marketCap"])
            except Exception:
                pass
        except Exception:
            pass

        sp500_history = self._get_spy_history(force_refresh=False)
        quote = build_quote(sym, hist, mcap=info["market_cap"])

        analysis = analyze_stock(
            symbol=sym,
            historical=hist,
            quote=quote,
            sp500_history=sp500_history,
            sector=info["sector"],
            company_name=info["name"],
        )
        if not analysis:
            raise ValueError(f"無法完成 {sym} 的技術指標計算（可能存在缺失價格資料）。")

        rec = format_record(analysis, hist, quote, info)
        verdict = evaluate_trade_suitability(rec)
        bars = build_chart_bars(hist, limit=140)
        payload = {
            "symbol": sym,
            "record": rec,
            "verdict": verdict,
            "bars": bars,
            "as_of_date": hist[0]["date"],
        }
        self._single_cache[sym] = (time.time(), payload)
        return payload

    def _get_ticker_directory(self) -> list[dict[str, Any]]:
        """Cached directory of all ~7,000 NYSE/NASDAQ/AMEX stocks (no OTC) for instant autocomplete."""
        now = time.time()
        ts, cached = self._directory_cache
        if cached and (now - ts) < 21600:  # 6 hours
            return cached

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
        }
        items: list[dict[str, Any]] = []
        try:
            resp = requests.get(
                "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true",
                headers=headers,
                timeout=20,
            )
            resp.raise_for_status()
            rows = resp.json().get("data", {}).get("rows", []) or []
            for item in rows:
                sym = str(item.get("symbol", "")).strip().upper()
                if not sym or "/" in sym or "^" in sym or "." in sym or len(sym) > 5:
                    continue
                try:
                    mcap = float(str(item.get("marketCap", "0")).replace(",", "").strip() or 0)
                except ValueError:
                    mcap = 0.0
                try:
                    price = float(str(item.get("lastsale", "0")).replace("$", "").replace(",", "").strip() or 0)
                except ValueError:
                    price = 0.0
                name = str(item.get("name", sym)).replace(" Common Stock", "").strip()
                items.append(
                    {
                        "symbol": sym,
                        "name": name,
                        "sector": str(item.get("sector", "")).strip(),
                        "market_cap": mcap,
                        "price": round(price, 2),
                    }
                )
        except Exception:
            pass

        if items:
            self._directory_cache = (now, items)
            return items

        # Fallback to currently scanned results if NASDAQ API temporarily unavailable
        with self._lock:
            return [
                {
                    "symbol": r["symbol"],
                    "name": r.get("company_name", r["symbol"]),
                    "sector": r.get("sector", ""),
                    "market_cap": r.get("market_cap_b", 0) * 1e9,
                    "price": r.get("price", 0),
                }
                for r in self._scan_state.get("results", [])
            ]

    def search_tickers(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Autocomplete search across all US mainboard stocks by symbol prefix or company name."""
        q = (query or "").strip().upper()
        if not q:
            return []
        directory = self._get_ticker_directory()
        exact = []
        prefix = []
        name_hit = []
        for item in directory:
            sym = item["symbol"]
            nm = item["name"].upper()
            if sym == q:
                exact.append(item)
            elif sym.startswith(q):
                prefix.append(item)
            elif len(q) >= 2 and q in nm:
                name_hit.append(item)

        prefix.sort(key=lambda x: x["market_cap"], reverse=True)
        name_hit.sort(key=lambda x: x["market_cap"], reverse=True)
        merged = (exact + prefix + name_hit)[:limit]
        return [
            {
                "symbol": x["symbol"],
                "name": x["name"],
                "sector": x["sector"],
                "price": x["price"],
                "market_cap_b": round(x["market_cap"] / 1e9, 2),
            }
            for x in merged
        ]

    def get_market_indices(self) -> list[dict[str, Any]]:
        """Fetch latest Dow Jones (^DJI), Nasdaq (^IXIC), S&P 500 (^GSPC) quotes with 60s cache."""
        now = time.time()
        ts, cached = self._indices_cache
        if cached and (now - ts) < 60.0:
            return cached

        defs = [
            ("^DJI", "道瓊斯"),
            ("^IXIC", "納斯達克"),
            ("^GSPC", "標普500"),
        ]
        syms = [d[0] for d in defs]
        out: list[dict[str, Any]] = []
        try:
            data = yf.download(
                syms,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
            for sym, label in defs:
                try:
                    df = data[sym] if isinstance(data.columns, pd.MultiIndex) else data
                    closes = df["Close"].dropna()
                    if len(closes) >= 2:
                        last = float(closes.iloc[-1])
                        prev = float(closes.iloc[-2])
                        chg = last - prev
                        pct = (chg / prev * 100.0) if prev else 0.0
                        date_str = closes.index[-1].strftime("%Y-%m-%d")
                        out.append(
                            {
                                "symbol": sym,
                                "name": label,
                                "price": round(last, 2),
                                "change": round(chg, 2),
                                "change_pct": round(pct, 2),
                                "date": date_str,
                            }
                        )
                except Exception:
                    continue
        except Exception:
            pass

        if out:
            self._indices_cache = (now, out)
        return out or cached

    def get_chart_data(self, symbol: str) -> dict[str, Any]:
        sym = symbol.upper().strip()
        now = time.time()
        cached = self._hist_cache.get(sym)
        if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
            hist = cached[1]
        else:
            df = yf.download(sym, period="2y", interval="1d", auto_adjust=False, progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df = df.droplevel(1, axis=1)
            hist = df_to_history(df)
            if hist:
                self._hist_cache[sym] = (now, hist)

        bars = build_chart_bars(hist, limit=140)
        meta = None
        with self._lock:
            for r in self._scan_state.get("results", []):
                if r["symbol"] == sym:
                    meta = r
                    break
        verdict = evaluate_trade_suitability(meta) if meta else None
        return {"symbol": sym, "bars": bars, "meta": meta, "verdict": verdict}
