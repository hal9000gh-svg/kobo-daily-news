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
    r'閱讀時間[：:\s]*\d+\s*分鐘',
    r'預計閱讀時間.*',
    r'圖像來源[，,：:].*',
    r'圖像加註文字[，,：:].*',
    r'Skip\s+.*?\s+and\s+continue\s+reading',
    r'延伸閱讀[：:].*',
    r'相關報導[：:].*',
    r'更多新聞[：:].*',
    r'訂閱.*?電子報.*',
    r'▲.*',
    r'▼.*',
    r'（圖／.*?）',
    r'\(圖／.*?\)',
]

def clean_html(raw_html):
    if not raw_html:
        return ""
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html)
    return html.unescape(cleantext).strip()

def normalize_title(title):
    return re.sub(r'[^\w\u4e00-\u9fff]', '', title)

def is_duplicate_title(new_title, seen_titles, threshold=0.55):
    norm_new = normalize_title(new_title)
    if not norm_new:
        return True
    for seen in seen_titles:
        ratio = SequenceMatcher(None, norm_new, seen).ratio()
        if ratio >= threshold:
            return True
        if len(norm_new) >= 8:
            for i in range(len(norm_new) - 7):
                if norm_new[i:i+8] in seen:
                    return True
    return False

def filter_speech_paragraphs(raw_text):
    clean_paragraphs = []
    for line in raw_text.split('\n'):
        p = line.strip()
        if not p or len(p) < 12:
            continue
        for pattern in NOISE_PATTERNS:
            p = re.sub(pattern, '', p).strip()
        if len(p) >= 12:
            clean_paragraphs.append(p)
    return clean_paragraphs

def fetch_feed(url):
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return feedparser.parse(response.read())

def fetch_full_article(article_url, fallback_summary):
    try:
        downloaded = trafilatura.fetch_url(article_url)
        if downloaded:
            full_text = trafilatura.extract(downloaded, include_comments=False, include_tables=False)
            if full_text and len(full_text) > len(fallback_summary):
                paragraphs = [f"<p style='line-height: 1.75; margin-bottom: 1em;'>{html.escape(p.strip())}</p>" 
                              for p in full_text.split('\n') if p.strip()]
                return "".join(paragraphs), full_text
    except Exception as e:
        print(f"全文提取略過 ({article_url}): {e}")
    
    return f"<p style='line-height: 1.75;'>{html.escape(fallback_summary)}</p>", fallback_summary

async def generate_audio(script_text):
    print("開始生成台灣女聲語音早報 MP3...")
    communicate = edge_tts.Communicate(script_text, VOICE, rate=RATE)
    await communicate.save("DailyNews.mp3")
    print("語音早報 MP3 生成成功！")

def generate_podcast_rss(episode_summary_list):
    mp3_size = os.path.getsize("DailyNews.mp3") if os.path.exists("DailyNews.mp3") else 1000000
    pub_date_rfc = format_datetime(now_dt)
    stamp = int(now_dt.timestamp())
    
    gh_domain = "github." + "com"
    pages_domain = "hal9000gh-svg." + "github.io"
    repo_path = "hal9000gh-svg/kobo-daily-news"
    
    itunes_ns = "http://www.itunes." + "com/dtds/podcast-1.0.dtd"
    atom_ns = "http://www.w3." + "org/2005/Atom"
    cover_url = "https://placehold." + "co/1400x1400/111111/FFFFFF/png?text=Daily+News"
    
    mp3_url = f"https://{gh_domain}/{repo_path}/releases/latest/download/DailyNews.mp3?v={stamp}"
    site_url = f"https://{pages_domain}/kobo-daily-news/"
    feed_url = f"https://{pages_domain}/kobo-daily-news/podcast.xml"
    
    desc_text = "今日重點頭條（已自動過濾重複報導）：\n" + "\n".join(episode_summary_list)

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<rss version="2.0" xmlns:itunes="{itunes_ns}" xmlns:atom="{atom_ns}">',
        '  <channel>',
        '    <title>Kobo 每日早報電台</title>',
        f'    <link>{site_url}</link>',
        f'    <atom:link href="{feed_url}" rel="self" type="application/rss+xml"/>',
        '    <language>zh-tw</language>',
        '    <itunes:author>Auto News Bot</itunes:author>',
        '    <description>每天早上自動編譯的專屬繁體中文新聞廣播電台。</description>',
        f'    <itunes:image href="{cover_url}"/>',
        '    <itunes:category text="News"/>',
        '    <itunes:explicit>false</itunes:explicit>',
        '    <item>',
        f'      <title>每日早報 ({today_str})</title>',
        f'      <description><![CDATA[{desc_text}]]></description>',
        f'      <pubDate>{pub_date_rfc}</pubDate>',
        f'      <guid isPermaLink="false">kobo-daily-news-{today_str}-{stamp}</guid>',
        f'      <enclosure url="{mp3_url}" length="{mp3_size}" type="audio/mpeg"/>',
        '    </item>',
        '  </channel>',
        '</rss>'
    ]
    with open("podcast.xml", "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("Podcast RSS 生成成功！")

def generate_web_page(web_sections_data, total_deduped):
    stamp = int(now_dt.timestamp())
    gh_domain = "github." + "com"
    repo_path = "hal9000gh-svg/kobo-daily-news"
    epub_url = f"https://{gh_domain}/{repo_path}/releases/latest/download/DailyNews.epub?v={stamp}"
    mp3_url = f"https://{gh_domain}/{repo_path}/releases/latest/download/DailyNews.mp3?v={stamp}"

    nav_links = []
    sections = []

    for sec_idx, (source_name, articles) in enumerate(web_sections_data):
        sec_id = f"sec-{sec_idx}"
        nav_links.append(f'<a href="#{sec_id}" class="nav-pill">{html.escape(source_name)}</a>')
        
        cards = []
        for title, pub_date, full_body_html, link in articles:
            cards.append(
                f'<details class="article-card">'
                f'<summary><div class="art-title">{html.escape(title)}</div>'
                f'<div class="art-meta">{html.escape(pub_date)} · 點擊展開全文 ▾</div></summary>'
                f'<div class="art-body">{full_body_html}'
                f'<div class="art-footer"><a href="{html.escape(link)}" target="_blank" rel="noopener">查看原始網頁報導 ↗</a></div>'
                f'</div></details>'
            )
        sections.append(
            f'<section id="{sec_id}" class="news-section">'
            f'<h2 class="section-title">{html.escape(source_name)}</h2>'
            + "\n".join(cards) + '</section>'
        )

    css_text = (
        ':root{--bg:#f8f9fa;--card:#fff;--text:#1a1a1a;--muted:#666;--border:#e2e8f0;--accent:#111}'
        '*{box-sizing:border-box}'
        'body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans TC",sans-serif;background:var(--bg);color:var(--text);margin:0;line-height:1.6}'
        '.container{max-width:760px;margin:0 auto;padding:28px 18px 80px}'
        'header{text-align:center;padding-bottom:24px;border-bottom:2px solid var(--accent);margin-bottom:20px}'
        'h1{font-size:28px;margin:0 0 8px}'
        '.update-time{font-size:14px;color:var(--muted);margin-bottom:20px}'
        '.btn-group{display:flex;gap:10px;justify-content:center;flex-wrap:wrap}'
        '.btn{display:inline-block;padding:11px 20px;font-size:15px;font-weight:600;border-radius:8px;text-decoration:none;cursor:pointer}'
        '.btn-primary{background:var(--accent);color:#fff;border:2px solid var(--accent)}'
        '.btn-secondary{background:#fff;color:var(--accent);border:2px solid var(--accent)}'
        '.nav-bar{display:flex;gap:8px;overflow-x:auto;padding:10px 0 16px;margin-bottom:12px;border-bottom:1px solid var(--border)}'
        '.nav-pill{white-space:nowrap;padding:6px 14px;background:#fff;border:1px solid var(--border);border-radius:20px;font-size:14px;color:var(--text);text-decoration:none}'
        '.nav-pill:hover{background:var(--accent);color:#fff}'
        '.section-title{font-size:20px;border-left:4px solid var(--accent);padding-left:10px;margin:24px 0 14px}'
        '.article-card{background:var(--card);border:1px solid var(--border);border-radius:10px;margin-bottom:12px;padding:14px 18px}'
        '.article-card summary{list-style:none;cursor:pointer}'
        '.article-card summary::-webkit-details-marker{display:none}'
        '.art-title{font-size:18px;font-weight:700;margin-bottom:6px}'
        '.art-meta{font-size:13px;color:var(--muted)}'
        '.art-body{margin-top:14px;padding-top:14px;border-top:1px solid var(--border);font-size:16px}'
        '.art-footer{margin-top:14px;text-align:right}'
        '.art-footer a{font-size:13px;color:var(--muted)}'
        '.back-top{position:fixed;bottom:22px;right:22px;background:var(--accent);color:#fff;padding:10px 15px;border-radius:24px;font-size:14px;text-decoration:none}'
    )

    js_text = (
        'let expanded=false;'
        'function toggleAll(){'
        'expanded=!expanded;'
        'document.querySelectorAll("details.article-card").forEach(d=>d.open=expanded);'
        'document.getElementById("toggle-btn").innerText=expanded?"全部收合":"全部展開";'
        '}'
    )

    page_parts = [
        '<!DOCTYPE html><html lang="zh-Hant"><head>',
        '<meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">',
