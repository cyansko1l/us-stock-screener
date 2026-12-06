"""
SEC EDGAR Form 4 Insider Trading & Options Flow / Hedging Analyzer
100% free public data sources:
  1. Official US SEC EDGAR API (company_tickers.json, submissions JSON, Form 4 XML)
  2. Yahoo Finance Options Chain via yfinance (nearest active expirations)
"""

import math
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any, Optional

import requests
import yfinance as yf

SEC_HEADERS = {
    "User-Agent": "USStockScan Research contact@usstockscan.com",
    "Accept-Encoding": "gzip, deflate",
}

TX_CODE_LABELS = {
    "P": ("公開買入", "buy"),
    "S": ("公開賣出", "sell"),
    "M": ("期權行權", "other"),
    "A": ("股權授予", "other"),
    "F": ("扣稅處置", "other"),
    "G": ("贈與轉讓", "other"),
    "C": ("衍生轉換", "other"),
    "D": ("回售公司", "other"),
    "J": ("其他變動", "other"),
}


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        v = float(val)
        return default if (math.isnan(v) or math.isinf(v)) else v
    except Exception:
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        v = float(val)
        return default if (math.isnan(v) or math.isinf(v)) else int(v)
    except Exception:
        return default


class SecOptionsAnalyzer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cik_map_cache: tuple[float, dict[str, tuple[str, str]]] = (0.0, {})
        self._insider_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._options_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    # ------------------------------------------------------------------
    # 1. SEC EDGAR Form 4 Insider Trading
    # ------------------------------------------------------------------
    def _get_cik_map(self) -> dict[str, tuple[str, str]]:
        now = time.time()
        with self._lock:
            ts, cached = self._cik_map_cache
            if cached and (now - ts) < 86400:  # 24h
                return cached

        r = requests.get(
            "https://www.sec.gov/files/company_tickers.json",
            headers=SEC_HEADERS,
            timeout=20,
        )
        r.raise_for_status()
        data = r.json()
        mapping: dict[str, tuple[str, str]] = {}
        for item in data.values():
            tk = str(item.get("ticker", "")).strip().upper()
            cik = str(item.get("cik_str", "")).zfill(10)
            title = str(item.get("title", tk))
            if tk:
                mapping[tk] = (cik, title)

        with self._lock:
            self._cik_map_cache = (now, mapping)
        return mapping

    def _parse_form4_xml(self, xml_text: str, filing_date: str, sec_url: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        try:
            root = ET.fromstring(xml_text)
        except Exception:
            return rows

        owner_name = (root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName") or "Unknown").strip()
        officer_title = (root.findtext(".//reportingOwner/reportingOwnerRelationship/officerTitle") or "").strip()
        is_director = (root.findtext(".//reportingOwner/reportingOwnerRelationship/isDirector") or "").strip().lower() in ("1", "true")
        is_ten_pct = (root.findtext(".//reportingOwner/reportingOwnerRelationship/isTenPercentOwner") or "").strip().lower() in ("1", "true")

        role_parts = []
        if officer_title:
            role_parts.append(officer_title)
        elif is_director:
            role_parts.append("董事 (Director)")
        if is_ten_pct and not role_parts:
            role_parts.append("10%以上大股東")
        role = " / ".join(role_parts) if role_parts else "內部人"

        for tx in root.findall(".//nonDerivativeTable/nonDerivativeTransaction"):
            tx_date = (tx.findtext(".//transactionDate/value") or filing_date).strip()
            code = (tx.findtext(".//transactionCoding/transactionCode") or "").strip().upper()
            shares = _safe_float(tx.findtext(".//transactionAmounts/transactionShares/value"), 0.0)
            price = _safe_float(tx.findtext(".//transactionAmounts/transactionPricePerShare/value"), 0.0)
            acq_disp = (tx.findtext(".//transactionAmounts/transactionAcquiredDisposedCode/value") or "").strip().upper()
            shares_after = _safe_float(tx.findtext(".//postTransactionAmounts/sharesOwnedFollowingTransaction/value"), 0.0)

            if shares <= 0:
                continue

            label, action = TX_CODE_LABELS.get(code, (f"代碼 {code or '?'}", "other"))
            value_usd = round(shares * price, 2) if price > 0 else 0.0

            rows.append(
                {
                    "tx_date": tx_date,
                    "filing_date": filing_date,
                    "insider_name": owner_name,
                    "role": role,
                    "code": code,
                    "label": label,
                    "action": action,  # buy | sell | other
                    "acq_disp": acq_disp,
                    "shares": int(round(shares)),
                    "price": round(price, 2) if price > 0 else None,
                    "value_usd": value_usd,
                    "shares_after": int(round(shares_after)) if shares_after > 0 else None,
                    "sec_url": sec_url,
                }
            )
        return rows

    def get_sec_insiders(self, symbol: str, max_filings: int = 12, force_refresh: bool = False) -> dict[str, Any]:
        sym = symbol.upper().strip()
        now = time.time()
        if not force_refresh:
            with self._lock:
                cached = self._insider_cache.get(sym)
                if cached and (now - cached[0]) < 1800:  # 30 min cache
                    return cached[1]

        cik_map = self._get_cik_map()
        entry = cik_map.get(sym) or cik_map.get(sym.replace("-", ".")) or cik_map.get(sym.replace(".", "-"))
        if not entry:
            return {
                "symbol": sym,
                "available": False,
                "reason": f"美國證監會（SEC EDGAR）資料庫未找到「{sym}」的 CIK 紀錄（可能為 ETF、非美國本土申報企業或剛上市）。",
                "summary": {},
                "transactions": [],
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

        cik, company_title = entry
        sub_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
        sr = requests.get(sub_url, headers=SEC_HEADERS, timeout=20)
        sr.raise_for_status()
        sub = sr.json()
        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        accessions = recent.get("accessionNumber", [])
        filing_dates = recent.get("filingDate", [])
        primary_docs = recent.get("primaryDocument", [])

        f4_indices = [i for i, f in enumerate(forms) if f in ("4", "4/A")][:max_filings]

        if not f4_indices:
            res = {
                "symbol": sym,
                "cik": cik,
                "company_name": company_title,
                "available": True,
                "signal": "neutral",
                "signal_title": "近期無 SEC Form 4 內部人申報紀錄",
                "signal_summary": "該公司近期未有高管提交 Form 4 交易申報（注意：部分外國 ADR 如台積電、諾和諾德屬 Foreign Private Issuer，按 SEC 規定毋須提交 Form 4）。",
                "summary": {
                    "filings_checked": 0,
                    "buy_count": 0,
                    "buy_shares": 0,
                    "buy_value_usd": 0,
                    "sell_count": 0,
                    "sell_shares": 0,
                    "sell_value_usd": 0,
                    "net_value_usd": 0,
                },
                "transactions": [],
                "sec_company_url": f"https://www.sec.gov/edgar/browse/?CIK={cik}",
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            with self._lock:
                self._insider_cache[sym] = (now, res)
            return res

        transactions: list[dict[str, Any]] = []
        cik_int = int(cik)
        for idx in f4_indices:
            acc_raw = accessions[idx]
            acc_clean = acc_raw.replace("-", "")
            f_date = filing_dates[idx]
            doc_raw = primary_docs[idx]
            # Strip XSL stylesheet prefix (e.g. "xslF345X05/form4.xml" -> "form4.xml") to fetch raw XML
            xml_filename = doc_raw.split("/")[-1]
            xml_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{xml_filename}"
            viewer_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_clean}/{doc_raw}"
            try:
                xr = requests.get(xml_url, headers=SEC_HEADERS, timeout=15)
                if xr.status_code == 200 and "<ownershipDocument" in xr.text:
                    transactions.extend(self._parse_form4_xml(xr.text, f_date, viewer_url))
                time.sleep(0.11)  # Polite SEC EDGAR rate limit (<10 req/s)
            except Exception:
                continue

        # Sort newest first
        transactions.sort(key=lambda x: (x["tx_date"], x["filing_date"]), reverse=True)

        buys = [t for t in transactions if t["action"] == "buy"]
        sells = [t for t in transactions if t["action"] == "sell"]
        buy_val = round(sum(t["value_usd"] for t in buys), 2)
        sell_val = round(sum(t["value_usd"] for t in sells), 2)
        buy_sh = sum(t["shares"] for t in buys)
        sell_sh = sum(t["shares"] for t in sells)
        net_val = round(buy_val - sell_val, 2)

        if buys and (not sells or buy_val >= sell_val):
            signal = "bullish"
            signal_title = "高管公開市場真金白銀買入（偏多訊號）"
            signal_summary = f"最近 {len(f4_indices)} 份 SEC Form 4 中錄得 {len(buys)} 筆公開市場買入，總額約 ${buy_val:,.0f}，高管自掏腰包增持具正面參考價值。"
        elif buys and sells:
            signal = "mixed"
            signal_title = "高管既有買入亦有賣出（多空分歧）"
            signal_summary = f"錄得公開買入 ${buy_val:,.0f}（{len(buys)} 筆）及公開賣出 ${sell_val:,.0f}（{len(sells)} 筆），建議細看個別高管職位與股價位置。"
        elif sells and not buys:
            signal = "bearish"
            signal_title = "近期以高管公開減持為主（留意上方賣壓）"
            signal_summary = f"最近 {len(f4_indices)} 份申報錄得 {len(sells)} 筆公開賣出，總額約 ${sell_val:,.0f}、無公開買入（註：高管定期透過 10b5-1 計劃套現亦屬常見，宜配合趨勢與量能綜合判斷）。"
        else:
            signal = "neutral"
            signal_title = "近期無公開市場買賣（多為股權激勵／行權／扣稅）"
            signal_summary = f"已檢視最近 {len(f4_indices)} 份 Form 4，全數屬股權授予、期權行權或稅務處置，未見主動公開市場買入或賣出。"

        res = {
            "symbol": sym,
            "cik": cik,
            "company_name": company_title,
            "available": True,
            "signal": signal,
            "signal_title": signal_title,
            "signal_summary": signal_summary,
            "summary": {
                "filings_checked": len(f4_indices),
                "buy_count": len(buys),
                "buy_shares": buy_sh,
                "buy_value_usd": buy_val,
                "sell_count": len(sells),
                "sell_shares": sell_sh,
                "sell_value_usd": sell_val,
                "net_value_usd": net_val,
            },
            "transactions": transactions[:40],
            "sec_company_url": f"https://www.sec.gov/edgar/browse/?CIK={cik}",
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with self._lock:
            self._insider_cache[sym] = (now, res)
        return res

    # ------------------------------------------------------------------
    # 2. Options Flow, Unusual Activity & Hedging Analysis
    # ------------------------------------------------------------------
    def _fetch_options_nasdaq(self, sym: str) -> tuple[list[str], list[dict[str, Any]], float]:
        """Cloud-safe primary options chain source via NASDAQ official API (zero HTTP 401 on Render)."""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
        }
        rows = []
        last_trade_price = 0.0
        for asset_class in ("stocks", "etf"):
            url = (
                f"https://api.nasdaq.com/api/quote/{sym}/option-chain"
                f"?assetclass={asset_class}&limit=600&fromdate=all&todate=undefined"
                f"&excode=oprac&callput=callput&money=all&type=all"
            )
            try:
                r = requests.get(url, headers=headers, timeout=20)
                if r.status_code != 200:
                    continue
                payload = r.json()
                data = payload.get("data") or {}
                tbl = (data.get("table") or {}).get("rows") or []
                if tbl:
                    rows = tbl
                    lt_str = str(data.get("lastTrade") or "")
                    if "$" in lt_str:
                        try:
                            part = lt_str.split("$", 1)[1].split(" ", 1)[0].replace(",", "")
                            last_trade_price = float(part)
                        except Exception:
                            pass
                    break
            except Exception:
                continue

        if not rows:
            return [], [], last_trade_price

        def parse_num(s: Any) -> float:
            txt = str(s or "").replace(",", "").replace("$", "").strip()
            if not txt or txt == "--":
                return 0.0
            try:
                return float(txt)
            except ValueError:
                return 0.0

        def parse_exp_label(label: str) -> str:
            txt = (label or "").strip()
            for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(txt, fmt).strftime("%Y-%m-%d")
                except Exception:
                    continue
            return txt

        current_exp = ""
        exps_seen: list[str] = []
        raw_contracts: list[dict[str, Any]] = []

        for row in rows:
            eg = str(row.get("expirygroup") or "").strip()
            if eg:
                current_exp = parse_exp_label(eg)
                if current_exp and current_exp not in exps_seen:
                    exps_seen.append(current_exp)
                continue
            if len(exps_seen) > 4:
                break
            strike = parse_num(row.get("strike"))
            if strike <= 0 or not current_exp:
                continue

            # Call side
            c_vol = int(parse_num(row.get("c_Volume")))
            c_oi = int(parse_num(row.get("c_Openinterest")))
            c_last = parse_num(row.get("c_Last"))
            c_bid = parse_num(row.get("c_Bid"))
            c_ask = parse_num(row.get("c_Ask"))
            raw_contracts.append(
                {
                    "side": "CALL",
                    "expiration": current_exp,
                    "strike": strike,
                    "volume": c_vol,
                    "open_interest": c_oi,
                    "last": c_last,
                    "bid": c_bid,
                    "ask": c_ask,
                    "iv": None,
                }
            )
            # Put side
            p_vol = int(parse_num(row.get("p_Volume")))
            p_oi = int(parse_num(row.get("p_Openinterest")))
            p_last = parse_num(row.get("p_Last"))
            p_bid = parse_num(row.get("p_Bid"))
            p_ask = parse_num(row.get("p_Ask"))
            raw_contracts.append(
                {
                    "side": "PUT",
                    "expiration": current_exp,
                    "strike": strike,
                    "volume": p_vol,
                    "open_interest": p_oi,
                    "last": p_last,
                    "bid": p_bid,
                    "ask": p_ask,
                    "iv": None,
                }
            )

        return exps_seen[:4], raw_contracts, last_trade_price

    def _fetch_options_yfinance(self, sym: str) -> tuple[list[str], list[dict[str, Any]], float]:
        """Fallback options chain via yfinance (includes IV%, works on residential IPs)."""
        tk = yf.Ticker(sym)
        spot = 0.0
        try:
            fi = tk.fast_info
            spot = _safe_float(getattr(fi, "last_price", None) or (fi.get("lastPrice") if hasattr(fi, "get") else 0))
        except Exception:
            pass
        try:
            all_exps = list(tk.options or [])
        except Exception:
            all_exps = []
        if not all_exps:
            return [], [], spot

        selected_exps = all_exps[:4]
        raw_contracts: list[dict[str, Any]] = []
        for exp in selected_exps:
            try:
                chain = tk.option_chain(exp)
            except Exception:
                continue
            for side, df in (("CALL", chain.calls), ("PUT", chain.puts)):
                if df is None or df.empty:
                    continue
                for _, row in df.iterrows():
                    raw_contracts.append(
                        {
                            "side": side,
                            "expiration": exp,
                            "strike": _safe_float(row.get("strike")),
                            "volume": _safe_int(row.get("volume")),
                            "open_interest": _safe_int(row.get("openInterest")),
                            "last": _safe_float(row.get("lastPrice")),
                            "bid": _safe_float(row.get("bid")),
                            "ask": _safe_float(row.get("ask")),
                            "iv": _safe_float(row.get("impliedVolatility")) * 100.0,
                        }
                    )
        return selected_exps, raw_contracts, spot

    def get_options_flow(self, symbol: str, spot_price: Optional[float] = None, force_refresh: bool = False) -> dict[str, Any]:
        sym = symbol.upper().strip()
        now = time.time()
        if not force_refresh:
            with self._lock:
                cached = self._options_cache.get(sym)
                if cached and (now - cached[0]) < 300:  # 5 min cache
                    return cached[1]

        # Primary: NASDAQ official API (cloud-safe on Render!); Fallback: yfinance
        selected_exps, raw_contracts, api_spot = self._fetch_options_nasdaq(sym)
        data_source = "NASDAQ 官方期權鏈"
        if not raw_contracts:
            selected_exps, raw_contracts, api_spot = self._fetch_options_yfinance(sym)
            data_source = "Yahoo Finance 期權鏈"

        if (not spot_price or spot_price <= 0) and api_spot > 0:
            spot_price = api_spot
        if not spot_price or spot_price <= 0:
            try:
                hist = yf.Ticker(sym).history(period="5d")
                if hist is not None and not hist.empty:
                    spot_price = _safe_float(hist["Close"].iloc[-1])
            except Exception:
                spot_price = 0.0

        if not raw_contracts:
            return {
                "symbol": sym,
                "available": False,
                "reason": f"「{sym}」目前沒有可交易的公開期權鏈數據。",
                "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

        contracts: list[dict[str, Any]] = []
        call_vol_total = 0
        put_vol_total = 0
        call_oi_total = 0
        put_oi_total = 0
        call_prem_total = 0.0
        put_prem_total = 0.0
        otm_put_vol = 0
        otm_put_prem = 0.0
        atm_ivs: list[float] = []

        for item in raw_contracts:
            side = item["side"]
            exp = item["expiration"]
            strike = item["strike"]
            vol = item["volume"]
            oi = item["open_interest"]
            last_p = item["last"]
            bid = item["bid"]
            ask = item["ask"]
            iv = item["iv"]

            ref_price = round((bid + ask) / 2.0, 2) if (bid > 0 and ask > 0) else round(last_p, 2)
            est_prem = round(vol * ref_price * 100.0, 2) if (vol > 0 and ref_price > 0) else 0.0
            vol_oi = round(vol / oi, 2) if oi > 0 else (round(float(vol), 2) if vol > 0 else 0.0)

            dist_pct = ((strike - spot_price) / spot_price * 100.0) if (spot_price and spot_price > 0) else 0.0
            if abs(dist_pct) <= 2.0:
                moneyness = "ATM"
                if iv is not None and 5.0 < iv < 300.0:
                    atm_ivs.append(iv)
            elif side == "CALL":
                moneyness = "ITM" if (spot_price and strike < spot_price) else "OTM"
            else:
                moneyness = "ITM" if (spot_price and strike > spot_price) else "OTM"

            if side == "CALL":
                call_vol_total += vol
                call_oi_total += oi
                call_prem_total += est_prem
            else:
                put_vol_total += vol
                put_oi_total += oi
                put_prem_total += est_prem
                if moneyness == "OTM" and dist_pct <= -2.0:
                    otm_put_vol += vol
                    otm_put_prem += est_prem

            if vol <= 0 and oi <= 0:
                continue

            is_unusual = bool(vol >= 300 and oi > 0 and vol_oi >= 1.2) or bool(vol >= 1000 and oi == 0)
            is_whale = bool(est_prem >= 500_000)
            is_hedge = bool(side == "PUT" and moneyness == "OTM" and (est_prem >= 250_000 or vol >= 1000))

            flags = []
            if is_whale:
                flags.append("大單")
            if is_unusual:
                flags.append("異動")
            if is_hedge:
                flags.append("疑似對沖")

            contracts.append(
                {
                    "side": side,
                    "expiration": exp,
                    "strike": round(strike, 2),
                    "moneyness": moneyness,
                    "dist_pct": round(dist_pct, 1),
                    "price": ref_price,
                    "bid": round(bid, 2),
                    "ask": round(ask, 2),
                    "volume": vol,
                    "open_interest": oi,
                    "vol_oi": vol_oi,
                    "iv_pct": round(iv, 1) if (iv is not None and iv > 0) else None,
                    "est_premium_usd": est_prem,
                    "is_unusual": is_unusual,
                    "is_whale": is_whale,
                    "is_hedge": is_hedge,
                    "flags": flags,
                }
            )

        total_vol = call_vol_total + put_vol_total
        pc_vol_ratio = round(put_vol_total / call_vol_total, 2) if call_vol_total > 0 else (9.99 if put_vol_total > 0 else 0.0)
        pc_oi_ratio = round(put_oi_total / call_oi_total, 2) if call_oi_total > 0 else 0.0
        avg_atm_iv = round(sum(atm_ivs) / len(atm_ivs), 1) if atm_ivs else None

        whale_contracts = [c for c in contracts if c["is_whale"]]
        unusual_contracts = [c for c in contracts if c["is_unusual"]]
        hedge_contracts = [c for c in contracts if c["is_hedge"]]

        # Sort top views: by estimated dollar premium, by Open Interest (OI), by Volume, and by Vol/OI unusual spikes
        top_by_premium = sorted(
            [c for c in contracts if c["volume"] > 0],
            key=lambda x: (x["est_premium_usd"], x["volume"]),
            reverse=True,
        )[:20]
        top_by_oi = sorted(
            [c for c in contracts if c["open_interest"] > 0],
            key=lambda x: (x["open_interest"], x["volume"]),
            reverse=True,
        )[:20]
        top_by_vol = sorted(
            [c for c in contracts if c["volume"] > 0],
            key=lambda x: (x["volume"], x["est_premium_usd"]),
            reverse=True,
        )[:20]
        top_unusual = sorted(
            [c for c in contracts if c["volume"] >= 200],
            key=lambda x: (x["vol_oi"], x["est_premium_usd"]),
            reverse=True,
        )[:16]

        # Highest Open Interest Call (Call Wall) & Put (Put Wall)
        call_oi_sorted = sorted([c for c in contracts if c["side"] == "CALL" and c["open_interest"] > 0], key=lambda x: x["open_interest"], reverse=True)
        put_oi_sorted = sorted([c for c in contracts if c["side"] == "PUT" and c["open_interest"] > 0], key=lambda x: x["open_interest"], reverse=True)
        call_wall = call_oi_sorted[0] if call_oi_sorted else None
        put_wall = put_oi_sorted[0] if put_oi_sorted else None

        # Hedging & Sentiment Assessment
        hedging_detected = False
        hedging_level = "低"
        hedging_note = "近期價外 Put 成交未見異常集中，暫無明顯大型機構對沖跡象。"

        if (otm_put_prem >= 2_000_000 and len(hedge_contracts) >= 2) or (pc_vol_ratio >= 1.3 and otm_put_prem >= 500_000):
            hedging_detected = True
            hedging_level = "高"
            hedging_note = f"偵測到顯著價外（OTM）Put 資金保護：價外 Put 成交 {otm_put_vol:,} 張（估算權利金 ${otm_put_prem:,.0f}），共 {len(hedge_contracts)} 個疑似對沖合約，顯示機構可能正為現貨倉位建立下檔保護或押注回調。"
        elif otm_put_prem >= 500_000 or len(hedge_contracts) >= 1 or pc_vol_ratio >= 1.05:
            hedging_detected = True
            hedging_level = "中"
            hedging_note = f"出現中度價外 Put 佈局（OTM Put 估算權利金 ${otm_put_prem:,.0f}，P/C 成交量比 {pc_vol_ratio}），存在一定防守對沖氣氛。"

        if total_vol < 100:
            sentiment = "neutral"
            sentiment_title = "期權交投清淡（缺乏足夠大單參考）"
            sentiment_summary = f"近 {len(selected_exps)} 個到期日合計僅成交 {total_vol:,} 張，流動性偏低，期權訊號參考度有限。"
        elif call_prem_total >= put_prem_total * 1.5 and pc_vol_ratio <= 0.70:
            sentiment = "bullish"
            sentiment_title = "Call 買盤明顯佔優（偏多期權流向）"
            sentiment_summary = f"Call 成交 {call_vol_total:,} 張（估算金額 ${call_prem_total:,.0f}）遠高於 Put {put_vol_total:,} 張（${put_prem_total:,.0f}），P/C 比僅 {pc_vol_ratio}，共偵測到 {len(whale_contracts)} 個大單合約與 {len(unusual_contracts)} 個 Vol>OI 異動合約。"
        elif put_prem_total >= call_prem_total * 1.4 or pc_vol_ratio >= 1.2:
            sentiment = "bearish" if not hedging_detected else "hedged"
            sentiment_title = "Put 成交偏重／具明顯對沖或防守壓力"
            sentiment_summary = f"Put 成交 {put_vol_total:,} 張（估算金額 ${put_prem_total:,.0f}），P/C 成交量比達 {pc_vol_ratio}，需留意短線波動或機構避險壓力。"
        else:
            sentiment = "neutral"
            sentiment_title = "Call / Put 多空成交大致均衡"
            sentiment_summary = f"Call 成交 {call_vol_total:,} 張（${call_prem_total:,.0f}）vs Put {put_vol_total:,} 張（${put_prem_total:,.0f}），P/C 成交量比 {pc_vol_ratio}，偵測到 {len(whale_contracts)} 個大單合約與 {len(unusual_contracts)} 個異動合約。"

        # Keep a rich merged pool (up to 120 active contracts) for client-side column sorting
        all_active = sorted(
            contracts,
            key=lambda x: (x["est_premium_usd"] + x["open_interest"] * 100.0 + x["volume"] * 50.0),
            reverse=True,
        )[:120]

        res = {
            "symbol": sym,
            "available": True,
            "spot_price": round(spot_price, 2) if spot_price else None,
            "expirations_analyzed": selected_exps,
            "sentiment": sentiment,
            "sentiment_title": sentiment_title,
            "sentiment_summary": sentiment_summary,
            "hedging": {
                "detected": hedging_detected,
                "level": hedging_level,
                "note": hedging_note,
                "otm_put_volume": otm_put_vol,
                "otm_put_premium_usd": round(otm_put_prem, 2),
                "hedge_contracts_count": len(hedge_contracts),
            },
            "summary": {
                "call_volume": call_vol_total,
                "put_volume": put_vol_total,
                "total_volume": total_vol,
                "call_oi": call_oi_total,
                "put_oi": put_oi_total,
                "pc_vol_ratio": pc_vol_ratio,
                "pc_oi_ratio": pc_oi_ratio,
                "call_premium_usd": round(call_prem_total, 2),
                "put_premium_usd": round(put_prem_total, 2),
                "avg_atm_iv_pct": avg_atm_iv,
                "whale_count": len(whale_contracts),
                "unusual_count": len(unusual_contracts),
                "call_wall": {
                    "strike": call_wall["strike"],
                    "expiration": call_wall["expiration"],
                    "open_interest": call_wall["open_interest"],
                } if call_wall else None,
                "put_wall": {
                    "strike": put_wall["strike"],
                    "expiration": put_wall["expiration"],
                    "open_interest": put_wall["open_interest"],
                } if put_wall else None,
            },
            "all_contracts": all_active,
            "top_contracts": top_by_premium,
            "top_oi_contracts": top_by_oi,
            "top_vol_contracts": top_by_vol,
            "unusual_contracts": top_unusual,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with self._lock:
            self._options_cache[sym] = (now, res)
        return res
