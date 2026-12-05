# 公開網站上線與 Google AdSense 指南

本專案已經完全獨立打包（所有 VCP / Stage 1–4 計算模組均置於 `vcp_core/`，無需任何 AI Token 或付費 API），可直接部署至 **Render**、**Railway**、**Fly.io** 或任何支援 Docker 嘅雲端伺服器。

---

## 一、最快上線方式（Render / Railway，約 5 分鐘）

1. **上傳程式碼到 GitHub**：
   - 將成個 `us-vcp-screener` 資料夾推上一個 GitHub Repository（建議設為 Private 或 Public 皆可）。
2. **建立雲端服務**：
   - 登入 [Render](https://render.com) 或 [Railway](https://railway.app) → 選擇 **Deploy from GitHub** → 揀你嘅 repo。
   - 平台會自動偵測 `Dockerfile` 並建置。
3. **設定環境變數（Environment Variables）**：
   - `PUBLIC_MODE=1`（開啟公開網站模式＋防濫用限流）
   - `SCAN_INTERVAL_MINUTES=30`（伺服器每 30 分鐘背景統一更新全美股共享快取，訪客秒開唔會撞爆 Yahoo 限流）
   - `DEFAULT_SCAN_SIZE=500`
4. **上線測試**：
   - 部署完成後會獲得一個網址（例如 `https://your-vcp-screener.onrender.com`），打開 `/health` 見到 `{"ok": true}` 即代表成功。

---

## 二、掛載 Google AdSense 廣告增加收益

1. **準備自訂域名（Custom Domain）**：
   - Google AdSense 需要你有自己嘅域名（例如 `yourscreener.com`，年費約 \$10 美金，可喺 Cloudflare Registrar / Namecheap 買），並喺 Render / Railway 後台綁定該域名。
2. **申請 Google AdSense**：
   - 前往 [Google AdSense](https://www.google.com/adsense/) 提交你嘅域名。
   - 本網站已內置 Google 審核必備元素：**合規免責聲明（Disclaimer）**、**私隱政策（含 AdSense Cookie 條款）**、**原創 VCP / Stage 1–4 教學內容**，以及自動生成嘅 `/ads.txt`。
3. **填入環境變數即自動啟用廣告**：
   - 取得 `ca-pub-XXXXXXXXXXXXXXXX` 同兩個廣告單元 Slot ID 後，直接填入雲端環境變數：
     - `ADSENSE_CLIENT_ID=ca-pub-XXXXXXXXXXXXXXXX`
     - `ADSENSE_SLOT_TOP=你的頂部廣告SlotID`
     - `ADSENSE_SLOT_BOTTOM=你的底部廣告SlotID`
   - 重啟服務後，網頁頂部、底部廣告位同 `https://你個域名/ads.txt` 就會自動生效！

---

## 三、重要風險提示
- **Yahoo Finance 免費數據限制**：公開模式下我們已透過「每 30 分鐘背景統一預掃＋15 分鐘單股共享快取＋每 IP 每分鐘 15 次限流」大幅降低被封風險；但當網站流量做大或產生商業廣告收入後，建議切換至合規商業行情 API（如 Polygon.io / FMP / Tiingo）。
- **零 AI Token 消耗**：全站純 Python 量化計算，無論幾多訪客使用，永遠 **0 AI Token**。
