# 美股 VCP 即時篩選器（US VCP Web Screener）

本機網頁版美股即時篩選工具，串接 `vcp-screener` 技能嘅 Mark Minervini Stage 2 趨勢模板與 VCP 型態引擎，並透過 `yfinance` 免費抓取美股即時收市數據（無需付費 API Key）。

## 快速啟動
1. 雙擊 `start.bat`，或於 PowerShell 執行：
   ```powershell
   python app.py --port 8765
   ```
2. 瀏覽器會自動開啟 `http://127.0.0.1:8765`。

## 主要功能
- **自訂掃描門檻**：板塊（全美 / Technology / Healthcare 等）、最低股價、最低市值（\$B）、最低 50 日均量。
- **即時二次過濾（零等待）**：RS 強弱指數滑桿（0–99）、止損風險上限、縮量比 Dry-up 上限、型態分類標籤（嚴格 VCP / Focus List / Setup 觀察名單 / 今日放量突破）。
- **內置互動 K 線圖**：點擊清單任何一隻股票，即時顯示 3M / 6M 日線蠟燭圖、MA50/150/200、樞紐點（Pivot）、止損位（Stop）及 50 日均量線。
- **一鍵睇圖與匯出**：支援一鍵開啟 Finviz 批量圖表及匯出 CSV 報表。
