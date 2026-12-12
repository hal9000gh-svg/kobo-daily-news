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

def filter_speech_paragraphs(raw_text):
    res = []
    for line in raw_text.split('\n'):
        p = line.strip()
        if len(p) >= 12:
            for pat in NOISE_PATTERNS:
                p = re.sub(pat, '', p).strip()
            if len(p) >= 12:
                res.append(p)
    return res

def fetch_feed(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as r:
        return feedparser.parse(r.read())

def fetch_full_article(article_url, fallback_summary):
    try:
        downloaded = trafilatura.fetch_url(article_url)
        if downloaded:
            txt = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
            if txt and len(txt) > len(fallback_summary):
                ps = [f"<p style='line-height:1.75;margin-bottom:1em'>{html.escape(p.strip())}</p>" for p in txt.split('\n') if p.strip()]
                return "".join(ps), txt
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
    epub_url = f"https://{gh}/{rp}/releases/latest/download/DailyNews.epub?v={stamp}"
    mp3_url = f"https://{gh}/{rp}/releases/latest/download/DailyNews.mp3?v={stamp}"
    navs = "".join([f'<a href="#sec-{i}" class="pill">{html.escape(s)}</a>' for i, (s, _) in enumerate(web_sections_data)])
    secs = []
    for i, (s, arts) in enumerate(web_sections_data):
        cards = "".join([f'<details class="card"><summary><div class="t">{html.escape(t)}</div><div class="m">{html.escape(d)} · 點擊展開全文 ▾</div></summary><div class="b">{b}<div class="ft"><a href="{html.escape(l)}" target="_blank">原文連結 ↗</a></div></div></details>' for t, d, b, l in arts])
        secs.append(f'<section id="sec-{i}"><h2>{html.escape(s)}</h2>{cards}</section>')
    css = 'body{font-family:-apple-system,sans-serif;background:#f8f9fa;color:#1a1a1a;margin:0;line-height:1.6}.box{max-width:760px;margin:0 auto;padding:24px 16px 80px}header{text-align:center;padding-bottom:20px;border-bottom:2px solid #111;margin-bottom:16px}h1{font-size:26px;margin:0 0 6px}.sub{font-size:13px;color:#666;margin-bottom:16px}.btns{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}.btn{padding:10px 18px;font-size:15px;font-weight:600;border-radius:8px;text-decoration:none;cursor:pointer;border:2px solid #111}.b1{background:#111;color:#fff}.b2{background:#fff;color:#111}.nav{display:flex;gap:8px;overflow-x:auto;padding:8px 0 14px;border-bottom:1px solid #ddd}.pill{white-space:nowrap;padding:5px 12px;background:#fff;border:1px solid #ddd;border-radius:16px;font-size:13px;color:#111;text-decoration:none}h2{font-size:19px;border-left:4px solid #111;padding-left:10px;margin:22px 0 12px}.card{background:#fff;border:1px solid #e2e8f0;border-radius:10px;margin-bottom:10px;padding:12px 16px}.card summary{list-style:none;cursor:pointer}.card summary::-webkit-details-marker{display:none}.t{font-size:17px;font-weight:700;margin-bottom:4px}.m{font-size:12px;color:#666}.b{margin-top:12px;padding-top:12px;border-top:1px solid #eee;font-size:16px}.ft{margin-top:10px;text-align:right}.ft a{font-size:12px;color:#666}.top{position:fixed;bottom:20px;right:20px;background:#111;color:#fff;padding:8px 14px;border-radius:20px;font-size:13px;text-decoration:none}'
    js = 'let ex=false;function tg(){ex=!ex;document.querySelectorAll("details.card").forEach(d=>d.open=ex);document.getElementById("tb").innerText=ex?"全部收合":"全部展開";}'
    page = f'<!DOCTYPE html><html lang="zh-Hant"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><meta http-equiv="Cache-Control" content="no-cache"><title>每日早報 ({today_str})</title><style>{css}</style></head><body id="top"><div class="box"><header><h1>每日早報 ({today_str})</h1><div class="sub">最新編譯：{update_time_str} · 已自動過濾 {total_deduped} 則重複報導</div><div class="btns"><a href="{epub_url}" class="btn b1">下載電子書 (EPUB)</a><a href="{mp3_url}" class="btn b2">收聽語音 (MP3)</a><button id="tb" onclick="tg()" class="btn b2">全部展開</button></div></header><nav class="nav">{navs}</nav><main>{"".join(secs)}</main></div><a href="#top" class="top">↑ 頂部</a><script>{js}</script></body></html>'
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
            if not t or "1970" in d or not l:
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
        toc.append((epub.Section(src), tuple(src_arts)))
        web_data.append((src, web_arts))
    book.toc, book.spine = tuple(toc), ["nav"] + chapters
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    epub.write_epub("DailyNews.epub", book, {})
    audio_lines.append("以上是今天的所有重點新聞播報，感謝您的收聽，祝您有美好的一天！")
    asyncio.run(generate_audio("\n\n".join(audio_lines)))
    generate_podcast_rss(highlights)
    generate_web_page(web_data, dedup)

if __name__ == "__main__":
    create_epub_and_audio()


