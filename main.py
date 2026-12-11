import feedparser
from ebooklib import epub
from datetime import datetime, timezone, timedelta
import html
import re
import urllib.request
import trafilatura
import asyncio
import edge_tts

# 設定澳門/香港時區 (UTC+8)
tz = timezone(timedelta(hours=8))
today_str = datetime.now(tz).strftime("%Y-%m-%d")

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

# 過濾網頁雜訊的關鍵字清單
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
    # 將文章切分為自然段落，剔除過短的按鈕字眼與網頁雜訊
    clean_paragraphs = []
    for line in raw_text.split('\n'):
        p = line.strip()
        if not p or len(p) < 12:
            continue
        # 移除行內的圖片圖說與閱讀時間標記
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

def create_epub_and_audio():
    book = epub.EpubBook()
    book.set_identifier(f"kobo-daily-{today_str}")
    book.set_title(f"每日早報 ({today_str})")
    book.set_language("zh-TW")
    book.add_author("Auto News Bot")

    chapters = []
    toc = []
    audio_lines = [f"早安！今天是 {today_str}，歡迎收聽您的專屬新聞早報。"]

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

            # 每個頻道挑選前 3 則頭條，完整保留前 5 個乾淨段落（約 500~700 字），確保講完完整重點！
            if a_idx < 3:
                clean_paras = filter_speech_paragraphs(raw_full_text)
                speech_body = " ".join(clean_paras[:5])
                if not speech_body:
                    speech_body = summary
                audio_lines.append(f"第{a_idx+1}則：{title}。{speech_body}")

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

if __name__ == "__main__":
    create_epub_and_audio()
