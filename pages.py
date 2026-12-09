"""
Standalone SEO & Publisher-Content Pages for usstockscan.com
Provides rich, original Traditional Chinese educational guides, FAQ, About, Privacy Policy,
and Legal Disclaimer pages so both readers and Google AdSense / Search crawlers receive
high-value publisher content across clean crawlable URLs.
"""

from typing import Optional

NAV_LINKS = [
    ("/", "市場總覽"),
    ("/screener", "美股篩選器"),
    ("/guide/vcp", "VCP 指南"),
    ("/guide/stage-analysis", "Stage 階段"),
    ("/guide/ema-rs", "EMA 與 RS"),
    ("/guide/insider-options", "高管與期權"),
    ("/faq", "常見問題"),
    ("/about", "關於與聯絡"),
]


def _render_layout(
    *,
    title: str,
    description: str,
    canonical_path: str,
    body_html: str,
    adsense_client_id: str = "",
    google_verification: str = "",
    site_url: str = "https://usstockscan.com",
) -> str:
    canonical = f"{site_url.rstrip('/')}{canonical_path}"
    extra_head = []
    if google_verification:
        extra_head.append(f'  <meta name="google-site-verification" content="{google_verification}" />')
    if adsense_client_id:
        extra_head.append(
            f'  <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={adsense_client_id}" crossorigin="anonymous"></script>'
        )
    extra_head_str = "\n".join(extra_head)

    nav_html = "".join(
        f'<a href="{href}" class="nav-link{" nav-active" if href == canonical_path else ""}">{label}</a>'
        for href, label in NAV_LINKS
    )

    return f"""<!DOCTYPE html>
<html lang="zh-Hant" data-theme="light">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg?v=2" />
  <link rel="icon" type="image/png" sizes="180x180" href="/favicon.png?v=2" />
  <link rel="icon" href="/favicon.ico?v=2" sizes="any" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2" />
  <title>{title} · USStockScan 美股即時篩選器</title>
  <meta name="description" content="{description}" />
  <meta name="robots" content="index, follow" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{title} · USStockScan" />
  <meta property="og:description" content="{description}" />
  <meta property="og:url" content="{canonical}" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <script>
    (function() {{
      try {{
        var saved = localStorage.getItem('uss_theme');
        if (saved === 'dark' || saved === 'light') {{
          document.documentElement.setAttribute('data-theme', saved);
        }}
      }} catch (e) {{}}
    }})();
  </script>
{extra_head_str}
  <style>
    :root,
    [data-theme="light"] {{
      color-scheme: light;
      --bg: #f5f6f8;
      --surface: #ffffff;
      --surface-2: #f0f2f5;
      --border: #e1e5eb;
      --border-strong: #c8cfd9;
      --ink: #111418;
      --ink-2: #3c4553;
      --muted: #667080;
      --accent: #0f4c81;
      --accent-hover: #0b3a63;
      --accent-soft: #edf4fa;
      --accent-border: #b8d3eb;
      --warn: #a65207;
      --warn-bg: #fef7ea;
      --warn-border: #efd39d;
      --table-head: #f8f9fb;
      --shadow-sm: 0 1px 2px rgba(17, 20, 24, 0.04);
    }}
    [data-theme="dark"] {{
      color-scheme: dark;
      --bg: #0e1013;
      --surface: #15181d;
      --surface-2: #1c2027;
      --border: #262b34;
      --border-strong: #38404d;
      --ink: #eef0f3;
      --ink-2: #cbd3df;
      --muted: #949fae;
      --accent: #4d94db;
      --accent-hover: #3b82c9;
      --accent-soft: rgba(77, 148, 219, 0.14);
      --accent-border: rgba(77, 148, 219, 0.38);
      --warn: #f59e0b;
      --warn-bg: rgba(245, 158, 11, 0.12);
      --warn-border: rgba(245, 158, 11, 0.30);
      --table-head: #191d24;
      --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.28);
    }}
    * {{ box-sizing: border-box; }}
    .theme-switching, .theme-switching * {{ transition: none !important; }}
    body {{
      margin: 0;
      font-family: "Inter", "Noto Sans TC", -apple-system, BlinkMacSystemFont, "PingFang HK", "Microsoft JhengHei", sans-serif;
      background: var(--bg);
      color: var(--ink);
      font-size: 15px;
      line-height: 1.8;
      -webkit-font-smoothing: antialiased;
    }}
    a {{ color: var(--accent); text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .site-header {{
      position: sticky;
      top: 0;
      z-index: 50;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }}
    .nav-inner {{
      max-width: 1120px;
      margin: 0 auto;
      padding: 0 20px;
      min-height: 52px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .brand {{
      display: inline-flex;
      align-items: center;
      gap: 9px;
      text-decoration: none;
      color: var(--ink);
    }}
    .brand:hover {{ text-decoration: none; }}
    .brand-mark {{
      width: 24px;
      height: 24px;
      border-radius: 4px;
      background: var(--ink);
      color: var(--surface);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-family: "JetBrains Mono", monospace;
      font-weight: 700;
      font-size: 12px;
    }}
    .brand-name {{ font-weight: 700; font-size: 15px; letter-spacing: -0.02em; }}
    .nav-links {{ display: flex; flex-wrap: wrap; gap: 2px; }}
    .nav-link {{
      color: var(--ink-2);
      text-decoration: none;
      padding: 6px 10px;
      border-radius: 4px;
      font-size: 13px;
      font-weight: 500;
      transition: color 0.14s ease, background-color 0.14s ease;
    }}
    .nav-link:hover {{ color: var(--ink); background: var(--surface-2); text-decoration: none; }}
    .nav-link.nav-active {{ color: var(--accent); font-weight: 600; background: var(--accent-soft); }}
    .theme-btn {{
      display: inline-flex; align-items: center; gap: 6px;
      background: var(--surface); border: 1px solid var(--border-strong); color: var(--ink-2);
      padding: 5px 10px; border-radius: 4px; cursor: pointer; font-size: 12px; font-weight: 500;
      font-family: inherit;
    }}
    .theme-btn:hover {{ border-color: var(--ink); color: var(--ink); background: var(--surface-2); }}
    .wrap {{
      max-width: 880px;
      margin: 0 auto;
      padding: 28px 20px 56px;
    }}
    .article-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 32px 36px;
      box-shadow: var(--shadow-sm);
    }}
    @media (max-width: 640px) {{
      .article-card {{ padding: 22px 18px; }}
    }}
    h1 {{
      margin: 0 0 10px;
      font-size: 26px;
      line-height: 1.3;
      letter-spacing: -0.02em;
      color: var(--ink);
      text-wrap: balance;
    }}
    .lead {{
      color: var(--muted);
      font-size: 15px;
      margin: 0 0 24px;
      padding-bottom: 18px;
      border-bottom: 1px solid var(--border);
    }}
    h2 {{
      margin: 28px 0 12px;
      font-size: 18px;
      color: var(--ink);
      padding-bottom: 6px;
      border-bottom: 1px solid var(--border);
    }}
    h3 {{ margin: 22px 0 8px; font-size: 15.5px; color: var(--ink); }}
    p {{ margin: 0 0 14px; color: var(--ink-2); max-width: 72ch; }}
    ul, ol {{ margin: 0 0 16px; padding-left: 22px; color: var(--ink-2); max-width: 72ch; }}
    li {{ margin-bottom: 8px; }}
    code {{
      font-family: "JetBrains Mono", ui-monospace, monospace;
      font-size: 13px;
      background: var(--surface-2);
      border: 1px solid var(--border);
      padding: 2px 6px;
      border-radius: 4px;
      color: var(--ink);
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 16px 0 20px;
      font-size: 13.5px;
      border: 1px solid var(--border);
    }}
    th, td {{
      border-bottom: 1px solid var(--border);
      padding: 10px 12px;
      text-align: left;
      vertical-align: top;
    }}
    th {{ background: var(--table-head); color: var(--ink); font-weight: 600; font-size: 12.5px; }}
    td {{ color: var(--ink-2); }}
    .callout {{
      background: var(--accent-soft);
      border: 1px solid var(--accent-border);
      border-left: 3px solid var(--accent);
      padding: 14px 16px;
      border-radius: 4px;
      margin: 18px 0;
      color: var(--ink);
    }}
    .callout-warn {{
      background: var(--warn-bg);
      border: 1px solid var(--warn-border);
      border-left: 3px solid var(--warn);
      padding: 14px 16px;
      border-radius: 4px;
      margin: 18px 0;
      color: var(--ink);
    }}
    .cta-box {{
      margin-top: 28px;
      padding: 18px 20px;
      background: var(--surface-2);
      border: 1px solid var(--border-strong);
      border-radius: 6px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .btn-primary {{
      background: var(--accent);
      color: #ffffff;
      text-decoration: none;
      padding: 8px 15px;
      border-radius: 5px;
      font-weight: 600;
      font-size: 13.5px;
      display: inline-block;
    }}
    .btn-primary:hover {{ background: var(--accent-hover); color: #ffffff; text-decoration: none; }}
    footer {{
      max-width: 880px;
      margin: 18px auto 0;
      padding: 18px 20px 36px;
      border-top: 1px solid var(--border);
      color: var(--muted);
      font-size: 12.5px;
    }}
    .f-links {{ display: flex; flex-wrap: wrap; gap: 14px; margin-bottom: 10px; }}
    .f-links a {{ color: var(--ink-2); text-decoration: none; font-weight: 500; }}
    .f-links a:hover {{ color: var(--accent); text-decoration: underline; }}
  </style>
</head>
<body>
  <header class="site-header">
    <div class="nav-inner">
      <a class="brand" href="/">
        <span class="brand-mark" aria-hidden="true">US</span>
        <span class="brand-name">USStockScan</span>
      </a>
      <nav class="nav-links" aria-label="主導覽列">{nav_html}</nav>
      <button id="themeToggleBtn" class="theme-btn" type="button" onclick="toggleTheme()" aria-label="切換深淺色主題">深色模式</button>
    </div>
  </header>
  <main class="wrap">
    <article class="article-card">
      {body_html}
    </article>
  </main>
  <footer>
    <div class="f-links">
      <a href="/">即時篩選器</a>
      <a href="/guide/vcp">VCP 指南</a>
      <a href="/guide/stage-analysis">Stage 階段</a>
      <a href="/guide/ema-rs">EMA 與 RS</a>
      <a href="/guide/insider-options">高管與期權</a>
      <a href="/faq">常見問題 FAQ</a>
      <a href="/about">關於與聯絡</a>
      <a href="/disclaimer">免責聲明</a>
      <a href="/privacy">私隱政策</a>
    </div>
    <div>© 2026 USStockScan 美股即時篩選器。純技術指標量化研究與教育工具，非投資建議（Not Financial Advice）。</div>
  </footer>
  <script>
    function syncThemeBtn() {{
      var t = document.documentElement.getAttribute('data-theme') || 'light';
      var b = document.getElementById('themeToggleBtn');
      if (b) b.textContent = t === 'dark' ? '淺色模式' : '深色模式';
    }}
    function toggleTheme() {{
      var cur = document.documentElement.getAttribute('data-theme') || 'light';
      var next = cur === 'dark' ? 'light' : 'dark';
      document.documentElement.classList.add('theme-switching');
      document.documentElement.setAttribute('data-theme', next);
      try {{ localStorage.setItem('uss_theme', next); }} catch (e) {{}}
      syncThemeBtn();
      void document.documentElement.offsetHeight;
      requestAnimationFrame(function() {{ document.documentElement.classList.remove('theme-switching'); }});
    }}
    syncThemeBtn();
  </script>
</body>
</html>"""


PAGES: dict[str, dict[str, str]] = {
    "/guide/vcp": {
        "title": "VCP 波動收縮型態完整教學：如何識別樞紐點、縮量與止損位",
        "description": "深入解析 Mark Minervini 的 VCP（Volatility Contraction Pattern）波動收縮型態，包含收縮次數、成交量乾涸（Dry-up）、樞紐點突破條件及風險控管原則。",
        "body": """
<h1>VCP 波動收縮型態完整教學</h1>
<p class="lead">深入解析兩屆全美投資冠軍 Mark Minervini 的核心選股結構：如何透過價格波幅逐段收窄與成交量乾涸，尋找低風險、高盈虧比的美股突破機會。</p>

<h2>一、什麼是 VCP（Volatility Contraction Pattern）？</h2>
<p>VCP 中文稱為「波動收縮型態」，是 Mark Minervini 在《超級績效》（Trade Like a Stock Market Wizard）中系統化整理出的主力吸籌結構。當一隻處於 <strong>Stage 2 上升趨勢</strong>的強勢股經歷一波上漲後，市場上的獲利盤與套牢盤會引發回調整理。</p>
<p>如果在整理過程中，機構資金持續逢低承接浮動籌碼，股價的每一次回調幅度就會<strong>從左到右逐步收窄</strong>——例如第一次回撤 25%（T1）、第二次回撤 12%（T2）、第三次回撤僅 5%（T3）。這種「波幅不斷壓縮」的現象，代表市場上願意賣出的籌碼幾乎被吸收殆盡，只需相對較小的買盤便能推動股價向上突破。</p>

<h2>二、標準 VCP 的四大核心量化要素</h2>
<table>
  <thead>
    <tr><th>評估維度</th><th>理想標準</th><th>市場意義</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>前置趨勢</strong></td><td>處於 Stage 2 上升期，股價高於上升中的 50/150/200 日線</td><td>確保順勢交易，只與大資金同向</td></tr>
    <tr><td><strong>收縮次數與深度</strong></td><td>2 至 4 段收縮（T1 通常 10%–35%，末段收窄至 ≤ 8%–10%）</td><td>波幅逐次遞減，證明上方賣壓持續耗盡</td></tr>
    <tr><td><strong>成交量乾涸（Dry-up）</strong></td><td>末段整理近 10 日均量低於 50 日均量（Dry-up &lt; 0.85x）</td><td>賣方枯竭，籌碼高度鎖定</td></tr>
    <tr><td><strong>放量突破樞紐點</strong></td><td>股價突破末段阻力高點（Pivot），當日成交量 ≥ 1.5x 50 日均量</td><td>確認機構主動買盤進場點火</td></tr>
  </tbody>
</table>

<h2>三、樞紐點（Pivot Point）與止損風險控管</h2>
<p>VCP 最大的優勢並非「預測股價一定會漲」，而是提供<strong>極為清晰的止損界線</strong>：</p>
<ul>
  <li><strong>買入觸發點（Pivot）</strong>：一般設於最後一段最窄收縮區的阻力高點。在價格帶量突破樞紐點之前，屬於「Pre-breakout 觀察期」，切忌過早搶跑承擔盤整時間成本。</li>
  <li><strong>止損參考位（Stop-Loss）</strong>：通常設於最後一段收縮區的低點下方 1%–2%。由於末段收縮幅度窄（例如 5%–8%），單筆交易的最大停損風險可嚴格控制在 <strong>5%–8%</strong> 以內。</li>
  <li><strong>拒絕追高（Avoid Extended）</strong>：若股價已大幅脫離樞紐點超過 5% 以上，風險回報比將顯著惡化，應改列觀察等待下一次回測或新底部形成。</li>
</ul>

<h2>四、常見 VCP 誤區與避坑清單</h2>
<ol>
  <li><strong>在 Stage 4 下跌趨勢中尋找 VCP</strong>：VCP 只在 Stage 2 多頭市場有效。下跌趨勢中的橫盤收窄往往只是「下跌中繼」，向下破底的風險極高。</li>
  <li><strong>末段波幅反而擴大（Wide &amp; Loose）</strong>：如果 T2 比 T1 更深（例如 12% → 20%），代表籌碼分歧加劇而非收斂，不屬於有效 VCP。</li>
  <li><strong>忽略財報日期</strong>：臨近季度業績公佈前重倉介入突破股，容易承受無法執行止損的跳空風險。</li>
</ol>

<div class="callout-warn">
  <strong>合規聲明：</strong>本文內容僅為技術分析方法論教育與研究整理，不構成任何證券買賣建議。投資涉及風險，決策前請自行評估並諮詢持牌顧問。
</div>

<div class="cta-box">
  <div><strong>立即實戰篩選：</strong>使用免費工具即時掃描全美主板 VCP、Focus List 與樞紐點距離。</div>
  <a class="btn-primary" href="/">前往美股即時篩選器</a>
</div>
""",
    },
    "/guide/stage-analysis": {
        "title": "Stan Weinstein Stage 1–4 四階段週期分析完整指南",
        "description": "學習 Stan Weinstein 與 Mark Minervini 的股票四階段週期理論：築底期（Stage 1）、上升期（Stage 2）、築頂期（Stage 3）與下跌期（Stage 4），避開熊市反彈陷阱。",
        "body": """
<h1>Stan Weinstein Stage 1–4 四階段週期分析指南</h1>
<p class="lead">每一隻美股在其生命週期中，都會反覆經歷四個階段。學會辨識股票目前身處 Stage 1、2、3 還是 4，是趨勢交易者避開深套、專注主升浪的第一道防線。</p>

<h2>一、四階段核心定義與操作原則</h2>
<table>
  <thead>
    <tr><th>階段</th><th>名稱</th><th>30 週（150 日）均線特徵</th><th>交易原則</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>Stage 1</strong></td><td>築底吸籌期（Accumulation）</td><td>經歷下跌後由下行轉為走平，股價在均線上下窄幅橫盤</td><td>列入觀察名單，等待放量向上突破，切勿過早重倉耗時間</td></tr>
    <tr><td><strong>Stage 2</strong></td><td>上升期（Advancing）</td><td>均線明顯向上傾斜，股價穩居上升的 50 / 150 / 200 日線上方</td><td><strong>唯一適合做多買入的階段</strong>，配合 VCP 或杯柄型態部署</td></tr>
    <tr><td><strong>Stage 3</strong></td><td>築頂派發期（Distribution）</td><td>大幅上漲後均線再度走平，波動加劇、高位放量滯漲</td><td>停止開立新多倉，已有持股宜收緊移動止盈防範轉弱</td></tr>
    <tr><td><strong>Stage 4</strong></td><td>下跌期（Declining）</td><td>均線向下傾斜，股價受壓於下行均線下方，一浪低於一浪</td><td><strong>嚴禁做多與盲目抄底</strong>，所有急彈皆視為熊市反彈風險</td></tr>
  </tbody>
</table>

<h2>二、如何區分「真正的 Stage 1B 築底」與「Stage 4 熊市反彈」？</h2>
<p>許多新手看到跌深股突然連續大漲並站上短期均線，便誤以為已經見底反轉。但在 Stan Weinstein 的嚴格標準中，<strong>長期均線的斜率</strong>才是關鍵分水嶺：</p>
<ul>
  <li><strong>Stage 4 熊市反彈陷阱</strong>：即使股價短線急拉，但 150 日線與 200 日線仍處於<strong>陡峭下行</strong>狀態（例如單月斜率低於 -2%），且 50 日線仍遠低於 200 日線。此時上方累積了大量解套賣壓，急彈後極易再度破底。</li>
  <li><strong>健康 Stage 1B 轉強</strong>：必須先經過數月橫盤消化套牢籌碼，讓 150 日線與 200 日線真正<strong>停止下跌並開始走平</strong>，再配合成交量放大突破箱體頂部，才算真正跨入 Stage 2 門檻。</li>
</ul>

<h2>三、Mark Minervini Stage 2 趨勢模板（7 項量化標準）</h2>
<p>USStockScan 篩選器在判斷 Stage 2 時，直接採用 Minervini 經典趨勢模板進行量化打分：</p>
<ol>
  <li>現價高於 150 日移動平均線及 200 日移動平均線。</li>
  <li>150 日線高於 200 日線（中長期均線多頭排列）。</li>
  <li>200 日線至少持續上升 1 個月以上（至少 22 個交易日）。</li>
  <li>50 日線高於 150 日線與 200 日線，且現價站穩 50 日線上方。</li>
  <li>現價至少高於 52 週低點 25% 以上。</li>
  <li>現價距離 52 週高點在 25% 以內（越貼近新高越佳）。</li>
  <li>相對強弱指數（RS）高於 70，強勢領漲股通常達 85–99。</li>
</ol>

<div class="cta-box">
  <div><strong>一秒檢測任何美股處於 Stage 幾：</strong>輸入任意美股代號即可取得四階段自動診斷報告。</div>
  <a class="btn-primary" href="/">立即使用單股體檢工具</a>
</div>
""",
    },
    "/guide/ema-rs": {
        "title": "EMA 多頭排列（9/21/50/200/240）與 RS 相對強弱指數詳解",
        "description": "了解為何趨勢交易者重視 9 > 21 > 50 > 200 > 240 EMA 完美多頭排列，以及如何利用 Minervini 加權 RS 強弱指數篩選全市場前 10% 領漲美股。",
        "body": """
<h1>EMA 多頭排列與 RS 相對強弱指數詳解</h1>
<p class="lead">結合短中長期指數移動平均線（EMA）與加權相對強弱指數（RS），能協助交易者迅速區分「市場領袖股」與「落後股」。</p>

<h2>一、為何觀察 9 / 21 / 50 / 200 / 240 EMA？</h2>
<p>與簡單移動平均線（SMA）相比，<strong>指數移動平均線（EMA）</strong>賦予近期收市價更高權重，對趨勢轉折與短線動能反應更靈敏。五條均線分別代表不同週期的市場共識成本：</p>
<ul>
  <li><strong>9 EMA（極短線動能）</strong>：反映超強勢股的短線加速軌跡，強勢主升段股價常沿著 9 EMA 推進。</li>
  <li><strong>21 EMA（波段防守線）</strong>：約等於一個月的交易日，是機構資金進行波段加倉與回踩支撐的核心參考線。</li>
  <li><strong>50 EMA（中期趨勢線）</strong>：機構投資者最常關注的中期生命線，突破後回測不破 50 EMA 往往代表上升結構完好。</li>
  <li><strong>200 EMA 與 240 EMA（年線／牛熊分界）</strong>：200 日約為 40 週，240 日約為一整年交易日。當 <strong>200 EMA &gt; 240 EMA</strong> 時，代表長期年線已正式翻揚進入結構性牛市。</li>
</ul>

<div class="callout">
  <strong>完美多頭排列公式：</strong> <code>9 EMA &gt; 21 EMA &gt; 50 EMA &gt; 200 EMA &gt; 240 EMA</code>。<br />
  當五條均線由短至長依序向上發散，代表短、中、長線所有持倉投資者幾乎全數處於獲利狀態，上方解套阻力極輕。
</div>

<h2>二、RS 相對強弱指數（Relative Strength）如何計算？</h2>
<p>請注意：此處的 <strong>RS（相對強弱）</strong>並非震盪指標 RSI，而是比較個股相對於大盤基準 <strong>S&amp;P 500（SPY）</strong>的超額回報表現。USStockScan 採用 Minervini 經典加權法，對近期表現給予更高權重：</p>
<ul>
  <li><strong>最近 3 個月（63 交易日）相對回報</strong>：權重 <strong>40%</strong></li>
  <li><strong>最近 6 個月（126 交易日）相對回報</strong>：權重 <strong>20%</strong></li>
  <li><strong>最近 9 個月（189 交易日）相對回報</strong>：權重 <strong>20%</strong></li>
  <li><strong>最近 12 個月（252 交易日）相對回報</strong>：權重 <strong>20%</strong></li>
</ul>
<p>當加權超額回報達到 <strong>+20% 以上</strong>時，RS 評級達 <strong>90+</strong>（全市場前 10% 領漲梯隊）；達到 <strong>+30% 以上</strong>為 <strong>95+</strong>；達到 <strong>+50% 以上</strong>則達頂級 <strong>99</strong>。歷史統計顯示，大牛股在主升段啟動前，幾乎都已具備高 RS 強弱表現。</p>

<div class="cta-box">
  <div><strong>自由組合篩選：</strong>支援獨立勾選每組 EMA 條件與 RS ≥ 90，並可隨時設為「不限」跳過。</div>
  <a class="btn-primary" href="/">前往篩選器體驗</a>
</div>
""",
    },
    "/guide/insider-options": {
        "title": "SEC Form 4 高管買賣與期權異動／對沖判讀指南",
        "description": "了解如何閱讀美國證監會（SEC EDGAR）Form 4 內部人交易申報（Code P 公開買入 vs Code S 賣出），以及如何透過 Put/Call 比、Vol/OI 異動與價外 Put 判斷機構對沖與大單資金動向。",
        "body": """
<h1>SEC Form 4 高管買賣與期權異動／對沖判讀指南</h1>
<p class="lead">結合基本面籌碼（美國證監會內部人真金白銀申報）與衍生品市場動向（期權大單、Vol/OI 異動與價外 Put 對沖），能幫助交易者在技術型態之外多一層機構視角。</p>

<h2>一、如何解讀美國證監會（SEC）Form 4 內部人交易？</h2>
<p>根據美國證券法規，上市公司執行長（CEO）、財務長（CFO）、董事及持股 10% 以上大股東在買賣自家公司股票後，必須於 <strong>2 個工作日內</strong>向美國證監會（SEC EDGAR）提交 <strong>Form 4</strong> 文件。解讀時最關鍵的是區分交易代碼（Transaction Code）：</p>
<ul>
  <li><strong>Code P（公開市場買入 Open Market Purchase）</strong>：高管從公開市場自掏腰包買入自家股票。傳奇基金經理 Peter Lynch 曾說過：「高管賣股可能有許多理由，但買股往往只有一個理由——他們認為股價被低估。」特別是多名高管在相近時期同步出現 Code P 買入時，訊號更具參考價值。</li>
  <li><strong>Code S（公開市場賣出 Open Market Sale）</strong>：需留意許多美股高管會預先簽署 <strong>10b5-1 定期減持計劃</strong>套現支付生活費或分散資產，因此單筆賣出未必等於看壞公司；但若高位出現多位核心高管密集大額減持，同時股價跌破關鍵均線進入 Stage 3，便須提高警覺。</li>
  <li><strong>Code M / A / F（行權、股權激勵與扣稅）</strong>：屬於薪酬制度下的期權行權、限制性股票發放或自動扣稅，<strong>不代表高管主動看多或看空</strong>，USStockScan 已自動將其與公開市場買賣分開統計。</li>
</ul>

<h2>二、如何從期權成交看出「異動」、「大單」與「機構對沖」？</h2>
<table>
  <thead>
    <tr><th>觀察指標</th><th>量化特徵</th><th>市場解讀</th></tr>
  </thead>
  <tbody>
    <tr><td><strong>大單合約（Whale Flow）</strong></td><td>單一合約估算成交權利金 ≥ $500,000 美元</td><td>反映機構或大戶資金集中押注特定到期日與行使價。</td></tr>
    <tr><td><strong>成交異動（Vol &gt; OI）</strong></td><td>當日成交量超過現有未平倉量（Vol/OI ≥ 1.2x 且成交 ≥ 300 張）</td><td>代表極高機率為<strong>當日全新開倉</strong>的異常資金部位，而非舊倉平倉。</td></tr>
    <tr><td><strong>疑似機構對沖（Hedging）</strong></td><td>價外（OTM）Put 出現大額權利金或高 P/C 比（≥ 1.15）</td><td>當強勢股處於 Stage 2 上升趨勢但價外 Put 放量，常見於機構為現貨多倉購買「保險」防範短線回調或財報波動。</td></tr>
  </tbody>
</table>

<div class="callout-warn">
  <strong>數據與風險說明：</strong>本網站之期權分析基於公開期權鏈快照（成交量 × 中間價 × 100）進行大額估算，並非交易所逐筆買賣盤方向（OPRA Tape），大額買單與賣單皆計入總成交量；SEC 數據則直接取自美國證監會官方公開申報文件。所有資料僅供研究參考，不構成投資建議。
</div>

<div class="cta-box">
  <div><strong>立即查詢任何美股的高管買賣與期權大單：</strong>輸入代號一秒切換「技術體檢 / SEC 高管 / 期權異動」三大視角。</div>
  <a class="btn-primary" href="/">前往美股即時篩選器</a>
</div>
""",
    },
    "/faq": {
        "title": "常見問題 FAQ",
        "description": "關於 USStockScan 美股即時篩選器的常見問題：數據來源、更新頻率、為何排除 OTC 場外交易、VCP 評分解讀與免費使用說明。",
        "body": """
<h1>常見問題 FAQ</h1>
<p class="lead">整理使用者在操作美股篩選器與解讀 VCP / Stage 1–4 指標時最常遇到的疑問。</p>

<h3>1. 本網站的股票數據從何而來？多久更新一次？</h3>
<p>股票池清單來自美國主流交易所公開數據（涵蓋 NYSE、NASDAQ、AMEX 主板，自動排除 OTC 場外交易粉單股），日線價格與均線數據透過公開行情接口計算。公開模式下，伺服器每 30 分鐘於背景自動更新一次共享市場快取，確保訪客能秒速篩選；單股體檢則支援即時刷新最新報價。</p>

<h3>2. 為什麼要排除 OTC 場外交易股票？</h3>
<p>OTC（場外交易／粉單）股票通常缺乏嚴格財報審計、流動性極低且點差寬大，技術圖形容易被單一資金操縱，不適合套用 Minervini VCP 或 Stage 2 機構趨勢模型，因此本工具預設只篩選美國主要交易所主板上市股票。</p>

<h3>3. 為什麼我在列表找不到某隻小型股？</h3>
<p>主列表預設按市值由大至小掃描前 200 至 1,500 隻股票，且可能受您選擇的股價、市值、RS 或 Stage 條件過濾。若您想查詢<strong>任何一隻美股</strong>，請直接使用網頁頂部的<strong>「任意美股即時體檢」</strong>搜尋框輸入代號，系統會即時抓取 2 年數據並自動給出完整的 Stage 1–4、EMA 與交易條件對比報告。</p>

<h3>4. 體檢顯示「適合部署交易」就代表一定會上漲嗎？</h3>
<p><strong>絕對不是。</strong>「適合部署交易」僅代表該股票在當下滿足特定數學技術條件（例如處於 Stage 2、均線多頭、RS 強勢與止損可控）。任何技術型態都有失敗機率，進場前仍須自行確認業績日期、大盤氣氛與個人風險承受度，並嚴格執行止損。</p>

<h3>5. 這個工具需要註冊或付費嗎？</h3>
<p>本網站目前完全免費開放使用，無需註冊帳號或登入即可自由篩選、查看互動 K 線圖及匯出 CSV 報表。</p>
""",
    },
    "/about": {
        "title": "關於 USStockScan 與聯絡方式",
        "description": "了解 USStockScan 美股即時篩選器的開發理念、技術架構、免責原則與問題回饋聯絡方式。",
        "body": """
<h1>關於 USStockScan 美股即時篩選器</h1>
<p class="lead">致力於為華語美股投資研究者提供透明、免登入、客觀量化的趨勢與型態篩選工具。</p>

<h2>開發理念</h2>
<p>許多美股趨勢交易者每天收市後都需要花費大量時間逐一檢查移動平均線排列、計算相對強弱（RS）、辨識 Stage 1–4 階段與 VCP 波動收縮結構。USStockScan 的初衷是將 Mark Minervini 與 Stan Weinstein 的經典量化規則自動化，協助投資者在數十秒內完成初篩與客觀體檢，把寶貴時間留給圖表覆核與基本面研究。</p>

<h2>核心技術特色</h2>
<ul>
  <li><strong>純數學規則量化引擎</strong>：所有 Stage 1–4 階段判定、VCP 收縮深度、樞紐點、止損距離、RS 加權分數與 9/21/50/200/240 EMA 均由公開透明的量化演算法計算，不帶主觀情緒。</li>
  <li><strong>全美主板個股即時體檢</strong>：除了全市場掃描外，亦支援輸入任何美國主要交易所上市代號進行即時診斷與互動 K 線檢視。</li>
  <li><strong>高度自訂與彈性跳過</strong>：每項選股條件均提供「不限（跳過）」選項，方便不同風格交易者按自身策略微調。</li>
</ul>

<h2>聯絡與建議回饋</h2>
<p>如您在使用過程中發現數據異常、系統錯誤，或希望建議新增其他技術指標（例如 RSI、MACD、成交量異動等），歡迎透過以下方式聯絡網站維護團隊：</p>
<ul>
  <li>電子郵件：<a href="mailto:contact@usstockscan.com">contact@usstockscan.com</a></li>
  <li>專案意見回饋：請於來信註明股票代號或截圖，以便我們快速跟進修正。</li>
</ul>
""",
    },
    "/disclaimer": {
        "title": "合規免責聲明（Disclaimer）",
        "description": "USStockScan 美股即時篩選器之完整法律免責聲明：純技術指標量化工具，非投資建議（Not Financial Advice）。",
        "body": """
<h1>合規免責聲明（Disclaimer / Not Financial Advice）</h1>
<p class="lead">使用本網站前，請詳閱以下重要法律與風險聲明。</p>

<h2>1. 純技術指標量化工具，非投資建議</h2>
<p>USStockScan（usstockscan.com）所提供的所有美股篩選清單、VCP 波動收縮評分、Stage 1–4 階段判斷、EMA 均線排列、RS 相對強弱指數、樞紐點（Pivot）、止損參考價位及單股體檢標籤，均由自動化演算法根據公開歷史市場價格計算而成。</p>
<p>本網站全部內容僅供<strong>學術研究、數據統計與教育參考用途</strong>，並不構成任何形式的投資建議、證券買賣邀約、投資顧問意見或獲利保證。系統顯示的「適合部署」、「暫列觀察」或「不符合」等字眼，僅反映該股票是否符合預設數學指標條件，並非針對閣下個人財務狀況作出的買賣推薦。</p>

<h2>2. 市場數據準確性與延遲聲明</h2>
<p>本網站引用的市場價格、成交量、市值與板塊分類均來自第三方公開資料來源，可能存在報價延遲、除權除息調整誤差、數據缺失或服務中斷。在作出任何實際交易決定前，閣下應透過持牌券商平台自行核實最新即時報價、公司財報日程及基本面資料。</p>

<h2>3. 投資風險自負</h2>
<p>股票及金融市場交易涉及高度風險，過往表現或技術型態並不代表未來走勢，投資可能導致部分或全部本金損失。本網站及其開發營運者不對閣下因使用或依賴本網站資訊而產生的任何直接、間接或衍生損失承擔任何法律責任。</p>
""",
    },
    "/privacy": {
        "title": "私隱政策（Privacy Policy）",
        "description": "USStockScan 的私隱權保護政策，包含資料處理原則、Google AdSense 廣告 Cookie 說明與使用者選擇權。",
        "body": """
<h1>私隱政策（Privacy Policy）</h1>
<p class="lead">最後更新日期：2026 年 12 月 6 日</p>

<h2>1. 個人資料收集說明</h2>
<p>USStockScan（https://usstockscan.com）無需註冊帳號即可免費使用。我們不會主動要求或收集閣下的真實姓名、身份證號碼、電話或銀行帳戶等個人敏感資料。伺服器僅會短暫記錄匿名連線 IP 位址，用於系統安全防護及防止惡意高頻請求（Rate Limiting）。</p>

<h2>2. Google AdSense 廣告與第三方 Cookie</h2>
<p>本網站使用 Google AdSense 及其他第三方廣告合作夥伴放送廣告以維持伺服器營運。Google 等第三方供應商可能會使用 Cookie 或類似技術，根據閣下過往造訪本網站或其他網際網路網站的紀錄，向閣下放送相關廣告。</p>
<ul>
  <li>Google 使用廣告 Cookie 後，Google 及其合作夥伴便能根據閣下造訪本網站與其他網站的紀錄放送個人化廣告。</li>
  <li>閣下可隨時前往 <a href="https://www.google.com/settings/ads" target="_blank" rel="noopener">Google 廣告設定（Ads Settings）</a> 選擇停用個人化廣告。</li>
  <li>閣下亦可前往 <a href="https://www.aboutads.info/choices/" target="_blank" rel="noopener">aboutads.info</a> 管理第三方供應商的個人化廣告 Cookie。</li>
</ul>

<h2>3. 外部網站連結</h2>
<p>本網站提供前往 Finviz 等第三方圖表或資訊網站的外部連結。該等外部網站並非由本網站營運，其私隱政策與內容均不受本網站控制，建議閣下瀏覽前查閱對方之私隱條款。</p>

<h2>4. 政策更新與聯絡</h2>
<p>我們可能會因應法規或服務調整不定期更新本私隱政策，更新版本將直接發佈於本頁面。如有疑問，請聯絡 <a href="mailto:contact@usstockscan.com">contact@usstockscan.com</a>。</p>
""",
    },
}


def render_page(
    path: str,
    *,
    adsense_client_id: str = "",
    google_verification: str = "",
    site_url: str = "https://usstockscan.com",
) -> Optional[str]:
    meta = PAGES.get(path)
    if not meta:
        return None
    return _render_layout(
        title=meta["title"],
        description=meta["description"],
        canonical_path=path,
        body_html=meta["body"],
        adsense_client_id=adsense_client_id,
        google_verification=google_verification,
        site_url=site_url,
    )
