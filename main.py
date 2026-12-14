import feedparser
from ebooklib import epub
from datetime import datetime, timezone, timedelta
import html
import re
import urllib.request
import trafilatura
import asyncio
import edge_tts
import os
import shutil
from email.utils import format_datetime
from difflib import SequenceMatcher

tz = timezone(timedelta(hours=8))
now_dt = datetime.now(tz)
today_str = now_dt.strftime("%Y-%m-%d")
update_time_str = now_dt.strftime("%Y-%m-%d %H:%M")

VOICE = "zh-TW-HsiaoChenNeural"
RATE = "+12%"

H = "https://"
D_BBC = "feeds." + "bbci.co.uk"
D_UDN = "udn." + "com"
D_LTN = "news." + "ltn.com.tw"
D_CNA = "feeds." + "feedburner.com"

FEEDS = [
    ("BBC 中文網", f"{H}{D_BBC}/zhongwen/trad/rss.xml"),
    ("聯合新聞網 - 要聞", f"{H}{D_UDN}/rssfeed/news/2/6638?ch=news"),
    ("聯合新聞網 - 全球", f"{H}{D_UDN}/rssfeed/news/2/7225?ch=news"),
    ("聯合新聞網 - 數位科技", f"{H}{D_UDN}/rssfeed/news/2/7226?ch=news"),
    ("自由時報 - 國際", f"{H}{D_LTN}/rss/world.xml"),
    ("自由時報 - 科技", f"{H}{D_LTN}/rss/3c.xml"),
    ("中央社 - 國際", f"{H}{D_CNA}/rsscna/intworld"),
    ("中央社 - 科技", f"{H}{D_CNA}/rsscna/technology"),
]

NOISE_PATTERNS = [
    r'閱讀時間[：:\s]*\d+\s*分鐘', r'預計閱讀時間.*', r'圖像來源[，,：:].*',
    r'圖像加註文字[，,：:].*', r'Skip\s+.*?\s+and\s+continue\s+reading',
    r'延伸閱讀[：:].*', r'相關報導[：:].*', r'更多新聞[：:].*',
    r'訂閱.*?電子報.*', r'▲.*', r'▼.*', r'（圖／.*?）', r'\(圖／.*?\)',
]

EXACT_NOISE_LINES = {
    "限制級", "讀者留言", "相關新聞", "國際今日熱門", "今日熱門",
    "看更多！請加入自由時報粉絲團", "不用抽 不用搶 現在用APP看新聞 保證天天中獎",
    "點我下載APP", "按我看活動辦法", "為達最佳瀏覽效果，建議使用 Chrome、Firefox 或 Microsoft Edge 的瀏覽器。"
}

BLOCKED_KEYWORDS = [
    "需滿18歲 方可瀏覽", "電腦網路內容分級處理辦法", "台灣網站分級推廣基金會"
]

VIDEO_ONLY_KEYWORDS = [
    "自由說新聞", "自由追新聞", "更多內容 請見影片", "請見影片", "快訂閱YouTube", "開啟小鈴鐺", "影音》"
]

def is_video_news(text, url=""):
    if any(v in url.lower() for v in ["/video/", "youtube.com", "youtu.be"]):
        return True
    return any(k in text for k in VIDEO_ONLY_KEYWORDS)

def clean_html(raw_html):
    if not raw_html:
        return ""
    return html.unescape(re.sub('<.*?>', '', raw_html)).strip()

def normalize_title(title):
    return re.sub(r'[^\w\u4e00-\u9fff]', '', title)

def is_duplicate_title(new_title, seen_titles, threshold=0.55):
    norm_new = normalize_title(new_title)
    if not norm_new:
        return True
    for seen in seen_titles:
        if SequenceMatcher(None, norm_new, seen).ratio() >= threshold:
            return True
        if len(norm_new) >= 8:
            for i in range(len(norm_new) - 7):
                if norm_new[i:i+8] in seen:
                    return True
    return False

def clean_article_lines(raw_text, min_len=2):
    res = []
    for line in raw_text.split('\n'):
        p = line.strip()
        if not p or p in EXACT_NOISE_LINES or "建議使用 Chrome" in p or "加入自由時報粉絲團" in p:
            continue
        for pat in NOISE_PATTERNS:
            p = re.sub(pat, '', p).strip()
        if len(p) >= min_len:
            res.append(p)
    return res

def filter_speech_paragraphs(raw_text):
    return [p for p in clean_article_lines(raw_text, min_len=12)]

def fetch_feed(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return feedparser.parse(r.read())

def download_with_cookies(url):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
        'Cookie': 'ltn_adult=1; adult=1; over18=1',
        'Referer': 'https://news.ltn.com.tw/'
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode('utf-8', errors='ignore')

def fetch_full_article(article_url, fallback_summary):
    try:
        downloaded = download_with_cookies(article_url)
        if downloaded:
            txt = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
            if txt and not any(k in txt for k in BLOCKED_KEYWORDS):
                clean_ps = clean_article_lines(txt, min_len=4)
                cleaned_txt = "\n".join(clean_ps)
                if len(cleaned_txt) > len(fallback_summary) and len(clean_ps) >= 2:
                    ps = [f"<p style='line-height:1.75;margin-bottom:1em'>{html.escape(p)}</p>" for p in clean_ps]
                    return "".join(ps), cleaned_txt
    except Exception as e:
        print(f"略過全文: {e}")
    return f"<p style='line-height:1.75'>{html.escape(fallback_summary)}</p>", fallback_summary

async def generate_audio(script_text):
    await edge_tts.Communicate(script_text, VOICE, rate=RATE).save("DailyNews.mp3")

def generate_podcast_rss(episode_summary_list):
    mp3_size = os.path.getsize("DailyNews.mp3") if os.path.exists("DailyNews.mp3") else 1000000
    stamp = int(now_dt.timestamp())
    gh, pg, rp = "github." + "com", "hal9000gh-svg." + "github.io", "hal9000gh-svg/kobo-daily-news"
    ns1, ns2 = "http://www.itunes." + "com/dtds/podcast-1.0.dtd", "http://www.w3." + "org/2005/Atom"
    cov = "https://placehold." + "co/1400x1400/111111/FFFFFF/png?text=Daily+News"
    mp3_url = f"https://{gh}/{rp}/releases/latest/download/DailyNews.mp3?v={stamp}"
    site_url, feed_url = f"https://{pg}/kobo-daily-news/", f"https://{pg}/kobo-daily-news/podcast.xml"
    desc = "今日重點頭條（已過濾重複報導）：\n" + "\n".join(episode_summary_list)
    xml = f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:itunes="{ns1}" xmlns:atom="{ns2}">\n<channel>\n<title>Kobo 每日早報電台</title>\n<link>{site_url}</link>\n<atom:link href="{feed_url}" rel="self" type="application/rss+xml"/>\n<language>zh-tw</language>\n<itunes:author>Auto News Bot</itunes:author>\n<description>每天早上自動編譯的繁體中文新聞廣播。</description>\n<itunes:image href="{cov}"/>\n<itunes:category text="News"/>\n<itunes:explicit>false</itunes:explicit>\n<item>\n<title>每日早報 ({today_str})</title>\n<description><![CDATA[{desc}]]></description>\n<pubDate>{format_datetime(now_dt)}</pubDate>\n<guid isPermaLink="false">kobo-{today_str}-{stamp}</guid>\n<enclosure url="{mp3_url}" length="{mp3_size}" type="audio/mpeg"/>\n</item>\n</channel>\n</rss>'
    with open("podcast.xml", "w", encoding="utf-8") as f:
        f.write(xml)

def generate_web_page(web_sections_data, total_deduped):
    stamp = int(now_dt.timestamp())
    gh, rp = "github." + "com", "hal9000gh-svg/kobo-daily-news"
    api_base = "api." + "github.com"
    epub_url = f"https://{gh}/{rp}/releases/latest/download/DailyNews.epub?v={stamp}"
    mp3_url = f"https://{gh}/{rp}/releases/latest/download/DailyNews.mp3?v={stamp}"
    side_items, secs = [], []
    for i, (s, arts) in enumerate(web_sections_data):
        side_items.append(f'<div class="s-grp">{html.escape(s)}</div>')
        cards = []
        for j, (t, d, b, l) in enumerate(arts):
            aid = f"art-{i}-{j}"
            side_items.append(f'<a href="#{aid}" class="s-link" onclick="openArt(\'{aid}\')">{html.escape(t)}</a>')
            cards.append(f'<details id="{aid}" class="card"><summary><div class="t">{html.escape(t)}</div><div class="m">{html.escape(d)} · 點擊展開全文 ▾</div></summary><div class="b">{b}<div class="ft"><a href="{html.escape(l)}" target="_blank">原文連結 ↗</a></div></div></details>')
        cards_html = "".join(cards)
        secs.append(f'<section id="sec-{i}"><h2>{html.escape(s)}</h2>{cards_html}</section>')
    side_html = "".join(side_items)
    secs_html = "".join(secs)
    css = ':root{color-scheme:light;--bg:#f8f9fa;--card:#fff;--text:#1a1a1a;--muted:#666;--border:#e2e8f0;--accent:#111;--sb-thumb:#cbd5e1;--fs:16px}body.dark{color-scheme:dark;--bg:#121212;--card:#1e1e1e;--text:#e4e4e7;--muted:#a1a1aa;--border:#2e2e32;--accent:#f4f4f5;--sb-thumb:#3f3f46}*{box-sizing:border-box}body{font-family:-apple-system,sans-serif;background:var(--bg);color:var(--text);margin:0;line-height:1.6;transition:0.2s}.topbar{position:sticky;top:0;z-index:100;background:var(--card);border-bottom:1px solid var(--border);padding:8px 16px;display:flex;justify-content:space-between;align-items:center}.tb-title{font-weight:700;font-size:14px}.tools{display:flex;gap:8px}.tbtn{background:var(--bg);color:var(--text);border:1px solid var(--border);padding:5px 10px;border-radius:6px;font-size:13px;cursor:pointer}.m-menu{display:none}.layout{display:flex;max-width:1240px;margin:0 auto}.sidebar{width:290px;flex-shrink:0;position:sticky;top:47px;height:calc(100vh - 47px);overflow-y:auto;border-right:1px solid var(--border);padding:14px 12px 60px;background:var(--bg);scrollbar-width:thin;scrollbar-color:var(--sb-thumb) transparent}.sidebar::-webkit-scrollbar{width:6px}.sidebar::-webkit-scrollbar-track{background:transparent}.sidebar::-webkit-scrollbar-thumb{background:var(--sb-thumb);border-radius:3px}.s-grp{font-size:12px;font-weight:700;color:var(--muted);margin:14px 0 6px;padding-left:6px}.s-grp:first-child{margin-top:0}.s-link{display:block;font-size:13px;color:var(--text);text-decoration:none;padding:6px 8px;border-radius:6px;line-height:1.4;margin-bottom:2px;border-left:2px solid transparent}.s-link:hover,.s-link.act{background:var(--card);border-left-color:var(--accent);font-weight:600}.main-wrap{flex:1;min-width:0;padding:20px 24px 80px;max-width:820px;margin:0 auto}header{text-align:center;padding-bottom:18px;border-bottom:2px solid var(--accent);margin-bottom:16px}h1{font-size:25px;margin:0 0 6px}.sub{font-size:13px;color:var(--muted);margin-bottom:14px}.btns{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}.btn{padding:9px 14px;font-size:13px;font-weight:600;border-radius:8px;text-decoration:none;cursor:pointer;border:2px solid var(--accent)}.b1{background:var(--accent);color:var(--bg)}.b2{background:var(--card);color:var(--text)}h2{font-size:19px;border-left:4px solid var(--accent);padding-left:10px;margin:22px 0 12px}.card{background:var(--card);border:1px solid var(--border);border-radius:10px;margin-bottom:10px;padding:12px 16px;scroll-margin-top:60px}.card summary{list-style:none;cursor:pointer}.card summary::-webkit-details-marker{display:none}.t{font-size:calc(var(--fs) + 1px);font-weight:700;margin-bottom:4px}.m{font-size:12px;color:var(--muted)}.b{margin-top:12px;padding-top:12px;border-top:1px solid var(--border);font-size:var(--fs)}.ft{margin-top:10px;text-align:right}.ft a{font-size:12px;color:var(--muted)}.top{position:fixed;bottom:20px;right:20px;background:var(--accent);color:var(--bg);padding:8px 14px;border-radius:20px;font-size:13px;text-decoration:none}@media(max-width:860px){.m-menu{display:inline-block}.sidebar{position:fixed;left:-300px;top:47px;width:280px;z-index:99;transition:0.25s;box-shadow:4px 0 12px rgba(0,0,0,0.15)}.sidebar.open{left:0}.main-wrap{padding:16px 14px 80px}}'
    js = f'let ex=false,fs=parseInt(localStorage.getItem("fs")||"16");document.documentElement.style.setProperty("--fs",fs+"px");if(localStorage.getItem("dk")==="1")document.body.classList.add("dark");function tg(){{ex=!ex;document.querySelectorAll("details.card").forEach(d=>d.open=ex);document.getElementById("tb").innerText=ex?"全部收合":"全部展開";}}function dk(){{document.body.classList.toggle("dark");localStorage.setItem("dk",document.body.classList.contains("dark")?"1":"0");}}function chFs(d){{fs=Math.min(24,Math.max(14,fs+d));document.documentElement.style.setProperty("--fs",fs+"px");localStorage.setItem("fs",fs);}}function openArt(id){{const el=document.getElementById(id);if(el)el.open=true;document.querySelectorAll(".s-link").forEach(a=>a.classList.remove("act"));const cur=document.querySelector(`.s-link[href="#${{id}}"]`);if(cur)cur.classList.add("act");document.getElementById("sb").classList.remove("open");}}async function runGh(){{let tk=localStorage.getItem("gh_tk");if(!tk){{tk=prompt("請貼上您的 GitHub Token（僅儲存在本機瀏覽器，設定一次即可）：");if(!tk)return;localStorage.setItem("gh_tk",tk.trim());}}const btn=document.getElementById("rb");btn.innerText="觸發更新中...";btn.disabled=true;try{{const r=await fetch("https://{api_base}/repos/{rp}/actions/workflows/daily.yml/dispatches",{{method:"POST",headers:{{"Authorization":"Bearer "+tk,"Accept":"application/vnd.github+json"}},body:JSON.stringify({{ref:"main"}})}});if(r.status===204){{let sec=65;const iv=setInterval(()=>{{btn.innerText=`雲端編譯中 (${{sec}}s)...`;sec--;if(sec<0){{clearInterval(iv);location.reload(true);}}}},1000);}}else{{localStorage.removeItem("gh_tk");alert("觸發失敗（狀態碼："+r.status+"），請確認 Token 權限後再點一次重試。");btn.innerText="↻ 立即重刷早報";btn.disabled=false;}}}}catch(e){{alert("網路錯誤："+e);btn.innerText="↻ 立即重刷早報";btn.disabled=false;}}}}'
    page = f'<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><meta http-equiv="Cache-Control" content="no-cache"><title>每日早報 ({today_str})</title><style>{css}</style></head><body id="top"><div class="topbar"><div style="display:flex;align-items:center;gap:8px"><button class="tbtn m-menu" onclick="document.getElementById(\'sb\').classList.toggle(\'open\')">☰ 目錄</button><span class="tb-title">📰 每日早報 ({today_str})</span></div><div class="tools"><button class="tbtn" onclick="chFs(-2)">A-</button><button class="tbtn" onclick="chFs(2)">A+</button><button class="tbtn" onclick="dk()">🌓 深淺模式</button></div></div><div class="layout"><aside id="sb" class="sidebar">{side_html}</aside><div class="main-wrap"><header><h1>每日早報 ({today_str})</h1><div class="sub">最新編譯：{update_time_str} · 已自動過濾 {total_deduped} 則重複報導</div><div class="btns"><a href="{epub_url}" class="btn b1">下載電子書 (EPUB)</a><a href="{mp3_url}" class="btn b2">收聽語音 (MP3)</a><button id="tb" onclick="tg()" class="btn b2">全部展開</button><button id="rb" onclick="runGh()" class="btn b2">↻ 立即重刷早報</button></div></header><main>{secs_html}</main></div></div><a href="#top" class="top">↑ 頂部</a><script>{js}</script></body></html>'
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(page)

def create_epub_and_audio():
    book = epub.EpubBook()
    book.set_identifier(f"kobo-daily-{today_str}")
    book.set_title(f"每日早報 ({today_str})")
    book.set_language("zh-TW")
    book.add_author("Auto News Bot")
    chapters, toc, web_data, seen, dedup = [], [], [], [], 0
    audio_lines = [f"早安！今天是 {today_str}，歡迎收聽您的專屬新聞早報。"]
    highlights = []
    intro = epub.EpubHtml(title="今日導讀", file_name="intro.xhtml", lang="zh-TW")
    intro.content = f"<h1>每日早報（全文版）</h1><p>日期：{today_str}</p><p>已開啟智慧標題去重。</p>"
    book.add_item(intro)
    chapters.append(intro)
    for idx, (src, url) in enumerate(FEEDS):
        try:
            feed = fetch_feed(url)
        except Exception:
            continue
        items = []
        for e in feed.entries[:16]:
            t, s, d, l = clean_html(e.get("title", "")), clean_html(e.get("summary", e.get("description", ""))), e.get("published", ""), e.get("link", "")
            if not t or "1970" in d or not l or is_video_news(t + s, l):
                continue
            if is_duplicate_title(t, seen):
                dedup += 1
                continue
            seen.append(normalize_title(t))
            items.append((t, d, s, l))
        if not items:
            continue
        src_arts, web_arts = [], []
        audio_lines.append(f"接下來為您播報 {src} 的重點新聞。")
        for a_idx, (t, d, s, l) in enumerate(items[:8]):
            b_html, raw_txt = fetch_full_article(l, s)
            if is_video_news(raw_txt, l):
                continue
            ap = epub.EpubHtml(title=t, file_name=f"art_{idx}_{a_idx}.xhtml", lang="zh-TW")
            ap.content = f'<p style="font-size:0.85em;color:#555">【{src}】</p><h1 style="font-size:1.3em">{html.escape(t)}</h1><p style="font-size:0.8em;color:#666;border-bottom:1px solid #ccc;padding-bottom:0.6em">{html.escape(d)}</p>{b_html}'
            book.add_item(ap)
            chapters.append(ap)
            src_arts.append(ap)
            web_arts.append((t, d, b_html, l))
            if a_idx < 3:
                sp = " ".join(filter_speech_paragraphs(raw_txt)[:5]) or s
                audio_lines.append(f"第{a_idx+1}則：{t}。{sp}")
                highlights.append(f"• [{src}] {t}")
        if src_arts:
            toc.append((epub.Section(src), tuple(src_arts)))
            web_data.append((src, web_arts))
    book.toc, book.spine = tuple(toc), ["nav"] + chapters
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    epub.write_epub("DailyNews.epub", book, {})
    shutil.copy("DailyNews.epub", "DailyNews.kepub.epub")
    audio_lines.append("以上是今天的所有重點新聞播報，感謝您的收聽，祝您有美好的一天！")
    asyncio.run(generate_audio("\n\n".join(audio_lines)))
    generate_podcast_rss(highlights)
    generate_web_page(web_data, dedup)

if __name__ == "__main__":
    create_epub_and_audio()
