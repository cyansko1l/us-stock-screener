#!/usr/bin/env python3
"""
US Stock VCP Real-Time Web Screener
Run: python app.py [--port 8765] [--no-browser]
"""

import argparse
import csv
import io
import json
import os
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from market_hub import get_market_calendar, get_market_heatmap, get_market_news, get_sector_pulse
from pages import PAGES, render_page
from screener_engine import SECTORS, ScreenerManager
from sec_options import SecOptionsAnalyzer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

ADSENSE_CLIENT_ID = os.environ.get("ADSENSE_CLIENT_ID", "").strip()
ADSENSE_SLOT_TOP = os.environ.get("ADSENSE_SLOT_TOP", "").strip()
ADSENSE_SLOT_BOTTOM = os.environ.get("ADSENSE_SLOT_BOTTOM", "").strip()
GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()
SITE_URL = os.environ.get("SITE_URL", "").strip().rstrip("/")
PUBLIC_MODE = os.environ.get("PUBLIC_MODE", "0").strip() in ("1", "true", "yes")
AUTO_SCAN = os.environ.get("AUTO_SCAN", "0").strip() in ("1", "true", "yes")
SCAN_INTERVAL_MINUTES = int(os.environ.get("SCAN_INTERVAL_MINUTES", "30" if AUTO_SCAN else "0"))
DEFAULT_SCAN_SIZE = int(os.environ.get("DEFAULT_SCAN_SIZE", "500"))

MANAGER = ScreenerManager()
SEC_OPT = SecOptionsAnalyzer()


class ScreenerHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # Quiet clean logs
        pass

    def _send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, filepath: str, content_type: str) -> None:
        if not os.path.isfile(filepath):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        with open(filepath, "rb") as f:
            raw = f.read()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(raw)

    def _client_ip(self) -> str:
        xff = self.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
        return self.client_address[0] if self.client_address else "unknown"

    def _base_url(self) -> str:
        if SITE_URL:
            return SITE_URL
        proto = self.headers.get("X-Forwarded-Proto", "https")
        host = self.headers.get("Host", "127.0.0.1:8765")
        return f"{proto}://{host}"

    def _send_text(self, text: str, content_type: str = "text/plain; charset=utf-8") -> None:
        raw = text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/health":
            self._send_json({"ok": True, "public_mode": PUBLIC_MODE})
            return

        if path == "/robots.txt":
            base = self._base_url()
            self._send_text(f"User-agent: *\nAllow: /\nDisallow: /api/\nSitemap: {base}/sitemap.xml\n")
            return

        if path == "/sitemap.xml":
            base = self._base_url()
            urls = [f"  <url><loc>{base}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>"]
            for p in PAGES.keys():
                prio = "0.8" if p.startswith("/guide/") or p == "/faq" else "0.5"
                urls.append(f"  <url><loc>{base}{p}</loc><changefreq>weekly</changefreq><priority>{prio}</priority></url>")
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                + "\n".join(urls)
                + "\n</urlset>\n"
            )
            self._send_text(xml, "application/xml; charset=utf-8")
            return

        if path in PAGES:
            html = render_page(
                path,
                adsense_client_id=ADSENSE_CLIENT_ID,
                google_verification=GOOGLE_SITE_VERIFICATION,
                site_url=self._base_url(),
            )
            if html:
                self._send_text(html, "text/html; charset=utf-8")
                return

        if path == "/ads.txt":
            if ADSENSE_CLIENT_ID:
                pub = ADSENSE_CLIENT_ID.replace("ca-", "")
                self._send_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")
                return
            self.send_error(HTTPStatus.NOT_FOUND, "ads.txt not configured")
            return

        if path in ("/", "/index.html", "/screener", "/checkup"):
            filepath = os.path.join(STATIC_DIR, "index.html")
            if not os.path.isfile(filepath):
                self.send_error(HTTPStatus.NOT_FOUND, "File not found")
                return
            with open(filepath, "r", encoding="utf-8") as f:
                html = f.read()
            extra_head = []
            if GOOGLE_SITE_VERIFICATION:
                extra_head.append(
                    f'  <meta name="google-site-verification" content="{GOOGLE_SITE_VERIFICATION}" />'
                )
            if ADSENSE_CLIENT_ID:
                extra_head.append(
                    f'  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE_CLIENT_ID}" crossorigin="anonymous"></script>'
                )
            if extra_head:
                html = html.replace("</head>", "\n".join(extra_head) + "\n</head>", 1)
            raw = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(raw)
            return

        if path in ("/favicon.svg", "/favicon.ico", "/favicon.png", "/apple-touch-icon.png"):
            fname = "favicon.png" if path == "/apple-touch-icon.png" else path.lstrip("/")
            mime = (
                "image/svg+xml"
                if fname.endswith(".svg")
                else ("image/x-icon" if fname.endswith(".ico") else "image/png")
            )
            fpath = os.path.join(STATIC_DIR, fname)
            if os.path.exists(fpath):
                with open(fpath, "rb") as f:
                    raw = f.read()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(raw)
                return

        if path == "/api/meta":
            self._send_json(
                {
                    "sectors": SECTORS,
                    "public_mode": PUBLIC_MODE,
                    "adsense": {
                        "client_id": ADSENSE_CLIENT_ID,
                        "slot_top": ADSENSE_SLOT_TOP,
                        "slot_bottom": ADSENSE_SLOT_BOTTOM,
                    },
                }
            )
            return

        if path == "/api/suggest":
            q = qs.get("q", [""])[0]
            try:
                self._send_json({"suggestions": MANAGER.search_tickers(q, limit=8)})
            except Exception:
                self._send_json({"suggestions": []})
            return

        if path == "/api/indices":
            try:
                self._send_json({"indices": MANAGER.get_market_indices()})
            except Exception as e:
                self._send_json({"indices": [], "error": str(e)})
            return

        if path == "/api/market/news":
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                self._send_json(get_market_news(force_refresh=force))
            except Exception as e:
                self._send_json({"zh": [], "en": [], "error": str(e)}, status=500)
            return

        if path == "/api/market/calendar":
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                self._send_json(get_market_calendar(force_refresh=force))
            except Exception as e:
                self._send_json({"days": [], "economic": {}, "earnings": {}, "error": str(e)}, status=500)
            return

        if path == "/api/market/sectors":
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                self._send_json(get_sector_pulse(force_refresh=force))
            except Exception as e:
                self._send_json({"sectors": [], "error": str(e)}, status=500)
            return

        if path == "/api/market/heatmap":
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                self._send_json(get_market_heatmap(force_refresh=force))
            except Exception as e:
                self._send_json({"sectors": [], "stock_count": 0, "error": str(e)}, status=500)
            return

        if path == "/api/scan/status":
            self._send_json(MANAGER.get_status())
            return

        if path.startswith("/api/insiders/"):
            sym = path.split("/api/insiders/", 1)[1].strip("/")
            if not sym:
                self._send_json({"error": "請輸入美股代號"}, status=400)
                return
            if not MANAGER.check_rate_limit(self._client_ip(), max_per_min=20):
                self._send_json({"error": "查詢過於頻繁，請稍候 1 分鐘再試。"}, status=429)
                return
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                data = SEC_OPT.get_sec_insiders(sym, max_filings=12, force_refresh=force)
                self._send_json(data)
            except Exception as e:
                self._send_json({"error": f"取得 SEC Form 4 數據失敗：{e}"}, status=500)
            return

        if path.startswith("/api/options/"):
            sym = path.split("/api/options/", 1)[1].strip("/")
            if not sym:
                self._send_json({"error": "請輸入美股代號"}, status=400)
                return
            if not MANAGER.check_rate_limit(self._client_ip(), max_per_min=20):
                self._send_json({"error": "查詢過於頻繁，請稍候 1 分鐘再試。"}, status=429)
                return
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            spot = None
            if "spot" in qs:
                try:
                    spot = float(qs["spot"][0])
                except Exception:
                    spot = None
            try:
                data = SEC_OPT.get_options_flow(sym, spot_price=spot, force_refresh=force)
                self._send_json(data)
            except Exception as e:
                self._send_json({"error": f"取得期權鏈數據失敗：{e}"}, status=500)
            return

        if path.startswith("/api/analyze/"):
            sym = path.split("/api/analyze/", 1)[1].strip("/")
            if not sym:
                self._send_json({"error": "請輸入美股代號"}, status=400)
                return
            if not MANAGER.check_rate_limit(self._client_ip(), max_per_min=15):
                self._send_json({"error": "查詢過於頻繁，請稍候 1 分鐘再試。"}, status=429)
                return
            force = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
            try:
                data = MANAGER.analyze_single_ticker(sym, force_refresh=force)
                self._send_json(data)
            except ValueError as e:
                self._send_json({"error": str(e)}, status=404)
            except Exception as e:
                self._send_json({"error": f"分析失敗：{e}"}, status=500)
            return

        if path.startswith("/api/chart/"):
            sym = path.split("/api/chart/", 1)[1].strip("/")
            if not sym:
                self._send_json({"error": "Missing symbol"}, status=400)
                return
            try:
                data = MANAGER.get_chart_data(sym)
                self._send_json(data)
            except Exception as e:
                self._send_json({"error": str(e)}, status=500)
            return

        if path == "/api/export.csv":
            state = MANAGER.get_status()
            rows = state.get("results", [])
            buf = io.StringIO()
            fieldnames = [
                "symbol", "company_name", "sector", "price", "market_cap_b",
                "avg_vol_m", "dollar_vol_m", "rs_rank", "weighted_rs",
                "stage", "stage_label", "stage2_passed", "trend_score", "composite_score", "rating",
                "execution_state", "valid_vcp", "focus", "setup_type",
                "pivot_price", "dist_to_pivot_pct", "stop_price", "risk_pct",
                "dry_up_ratio", "breakout_today", "pct_from_52w_high",
                "ema9", "ema21", "ema50", "ema200", "ema240", "ema_perfect_bull",
            ]
            writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
            raw = ("\ufeff" + buf.getvalue()).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="vcp_screener_results.csv"')
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/scan/start":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b"{}"
            try:
                params = json.loads(body.decode("utf-8"))
            except Exception:
                params = {}
            started = MANAGER.start_scan(params)
            if not started:
                self._send_json({"started": False, "message": "已有掃描正在進行中"}, status=409)
                return
            self._send_json({"started": True})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def main() -> None:
    default_port = int(os.environ.get("PORT", "8765"))
    default_host = os.environ.get("HOST", "0.0.0.0" if PUBLIC_MODE or os.environ.get("PORT") else "127.0.0.1")

    parser = argparse.ArgumentParser(description="US Stock VCP Web Screener")
    parser.add_argument("--host", default=default_host, help="Bind host")
    parser.add_argument("--port", type=int, default=default_port, help="Port")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    if AUTO_SCAN and SCAN_INTERVAL_MINUTES > 0:
        MANAGER.start_background_scheduler(
            interval_minutes=SCAN_INTERVAL_MINUTES,
            default_size=DEFAULT_SCAN_SIZE,
        )

    server = ThreadingHTTPServer((args.host, args.port), ScreenerHTTPHandler)
    url = f"http://{'127.0.0.1' if args.host == '0.0.0.0' else args.host}:{args.port}"
    print(f"=== US VCP Stock Screener Web UI ===")
    print(f"Running at: {url} (public_mode={PUBLIC_MODE}, auto_scan={SCAN_INTERVAL_MINUTES}m)")
    print("Press Ctrl+C to stop.")

    if not args.no_browser and not PUBLIC_MODE and not os.environ.get("PORT"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
