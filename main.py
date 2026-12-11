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

# 設定澳門/香港時區 (UTC+8)
tz = timezone(timedelta(hours=8))
now_dt = datetime.now(tz)
today_str = now_dt.strftime("%Y-%m-%d")

# 台灣國語女聲 + 專業新聞播報語速 (+12%)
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
                paragraphs = [f"<p style='line-height: 1.7; margin-bottom: 1em; text-indent: 2em;'>{html.escape(p.strip())}</p>" 
                              for p in full_text.split('\n') if p.strip()]
                return "".join(paragraphs), full_text
    except Exception as e:
        print(f"全文提取略過 ({article_url}): {e}")
    
    return f"<p style='line-height: 1.7;'>{html.escape(fallback_summary)}</p>", fallback_summary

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
    
    # Apple Podcasts 必備的標準 XML 命名空間與封面圖網址
    itunes_ns = "http://www.itunes." + "com/dtds/podcast-1.0.dtd"
    atom_ns = "http://www.w3." + "org/2005/Atom"
    cover_url = "https://placehold." + "co/1400x1400/111111/FFFFFF/png?text=Daily+News"
    
    mp3_url = f"https://{gh_domain}/{repo_path}/releases/latest/download/DailyNews.mp3?v={stamp}"
    site_url = f"https://{pages_domain}/kobo-daily-news/"
    feed_url = f"https://{pages_domain}/kobo-daily-news/podcast.xml"
    
    desc_text = "今日重點頭條：\n" + "\n".join(episode_summary_list)

    rss_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:itunes="{itunes_ns}" xmlns:atom="{atom_ns}">
  <channel>
    <title>Kobo 每日早報電台</title>
    <link>{site_url}</link>
    <atom:link href="{feed_url}" rel="self" type="application/rss+xml"/>
    <language>zh-tw</language>
    <itunes:author>Auto News Bot</itunes:author>
    <description>每天早上自動編譯的專屬繁體中文新聞廣播電台。</description>
    <itunes:image href="{cover_url}"/>
    <itunes:category text="News"/>
    <itunes:explicit>false</itunes:explicit>
    <item>
      <title>每日早報 ({today_str})</title>
      <description><![CDATA[{desc_text}]]></description>
      <pubDate>{pub_date_rfc}</pubDate>
      <guid isPermaLink="false">kobo-daily-news-{today_str}-{stamp}</guid>
      <enclosure url="{mp3_url}" length="{mp3_size}" type="audio/mpeg"/>
    </item>
  </channel>
</rss>
"""
    with open("podcast.xml", "w", encoding="utf-8") as f:
        f.write(rss_content)
    print("符合 Apple Podcasts 規範的 podcast.xml 生成成功！")

def create_epub_and_audio():
    book = epub.EpubBook()
    book.set_identifier(f"kobo-daily-{today_str}")
    book.set_title(f"每日早報 ({today_str})")
    book.set_language("zh-TW")
    book.add_author("Auto News Bot")

    chapters = []
    toc = []
    audio_lines = [f"早安！今天是 {today_str}，歡迎收聽您的專屬新聞早報。"]
    episode_highlights = []

    intro = epub.EpubHtml(title="今日導讀", file_name="intro.xhtml", lang="zh-TW")
    intro.content = f"<h1>每日早報（全文版）</h1><p>日期：{today_str}</p><p>自動為 Kobo Clara BW 深度編譯生成。</p>"
    book.add_item(intro)
    chapters.append(intro)

    for idx, (source_name, url) in enumerate(FEEDS):
        try:
            feed = fetch_feed(url)
        except Exception as e:
            print(f"抓取失敗 {source_name}: {e}")
            continue

        valid_items = []
        for entry in feed.entries[:12]:
            title = clean_html(entry.get("title", ""))
            summary = clean_html(entry.get("summary", entry.get("description", "")))
            pub_date = entry.get("published", "")
            link = entry.get("link", "")
            
            if not title or "1970" in pub_date or not link:
                continue
            valid_items.append((title, pub_date, summary, link))

        if not valid_items:
            continue

        source_articles = []
        audio_lines.append(f"接下來為您播報 {source_name} 的重點新聞。")

        for a_idx, (title, pub_date, summary, link) in enumerate(valid_items[:8]):
            full_body_html, raw_full_text = fetch_full_article(link, summary)
            
            art_page = epub.EpubHtml(title=title, file_name=f"art_{idx}_{a_idx}.xhtml", lang="zh-TW")
            art_page.content = f"""
            <p style="font-size: 0.85em; color: #555; margin-bottom: 0.2em;">【{source_name}】</p>
            <h1 style="font-size: 1.3em; margin-top: 0; margin-bottom: 0.4em; line-height: 1.3;">{html.escape(title)}</h1>
            <p style="font-size: 0.8em; color: #666; border-bottom: 1px solid #ccc; padding-bottom: 0.6em; margin-bottom: 1.2em;">{html.escape(pub_date)}</p>
            {full_body_html}
            """
            book.add_item(art_page)
            chapters.append(art_page)
            source_articles.append(art_page)

            if a_idx < 3:
                clean_paras = filter_speech_paragraphs(raw_full_text)
                speech_body = " ".join(clean_paras[:5])
                if not speech_body:
                    speech_body = summary
                audio_lines.append(f"第{a_idx+1}則：{title}。{speech_body}")
                episode_highlights.append(f"• [{source_name}] {title}")

        toc.append((epub.Section(source_name), tuple(source_articles)))

    book.toc = tuple(toc)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters

    epub.write_epub("DailyNews.epub", book, {})
    print("全文版 EPUB 生成成功！")

    audio_lines.append("以上是今天的所有重點新聞播報，感謝您的收聽，祝您有美好的一天！")
    full_script = "\n\n".join(audio_lines)
    asyncio.run(generate_audio(full_script))
    generate_podcast_rss(episode_highlights)

if __name__ == "__main__":
    create_epub_and_audio()
