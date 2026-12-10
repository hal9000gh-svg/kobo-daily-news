import feedparser
from ebooklib import epub
from datetime import datetime, timezone, timedelta
import html
import re
import urllib.request

# 設定澳門/香港時區 (UTC+8)
tz = timezone(timedelta(hours=8))
today_str = datetime.now(tz).strftime("%Y-%m-%d")

# 穩定可用的繁體中文新聞 RSS 清單
FEEDS = [
    ("BBC 中文網", "https://bbci.co.uk" + "/zhongwen/trad/rss.xml"),
    ("聯合新聞網 - 要聞", "https://udn.com" + "/rssfeed/news/2/6638?ch=news"),
    ("聯合新聞網 - 全球", "https://udn.com" + "/rssfeed/news/2/7225?ch=news"),
    ("聯合新聞網 - 數位科技", "https://udn.com" + "/rssfeed/news/2/7226?ch=news"),
    ("自由時報 - 國際", "https://ltn.com.tw" + "/rss/world.xml"),
    ("自由時報 - 科技", "https://ltn.com.tw" + "/rss/3c.xml"),
    ("中央社 - 國際", "https://feedburner.com" + "/rsscna/intworld"),
    ("中央社 - 科技", "https://feedburner.com" + "/rsscna/technology"),
]

def clean_html(raw_html):
    if not raw_html:
        return ""
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html)
    return html.unescape(cleantext).strip()

def fetch_feed(url):
    # 偽裝成一般瀏覽器請求，避免被新聞網站阻擋爬蟲
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return feedparser.parse(response.read())

def create_epub():
    book = epub.EpubBook()
    book.set_identifier(f"kobo-daily-{today_str}")
    book.set_title(f"每日早報 ({today_str})")
    book.set_language("zh-TW")
    book.add_author("Auto News Bot")

    chapters = []
    toc = []

    intro = epub.EpubHtml(title="今日導讀", file_name="intro.xhtml", lang="zh-TW")
    intro.content = f"<h1>每日早報</h1><p>日期：{today_str}</p><p>自動為 Kobo Clara BW 編譯生成。</p>"
    book.add_item(intro)
    chapters.append(intro)

    for idx, (source_name, url) in enumerate(FEEDS):
        try:
            feed = fetch_feed(url)
        except Exception as e:
            print(f"抓取失敗 {source_name}: {e}")
            continue

        valid_items = []
        for entry in feed.entries[:15]:
            title = clean_html(entry.get("title", ""))
            summary = clean_html(entry.get("summary", entry.get("description", "")))
            pub_date = entry.get("published", "")
            
            # 過濾掉沒有標題或 1970 預設空時間的無效資料
            if not title or "1970" in pub_date:
                continue
            valid_items.append((title, pub_date, summary))

        if not valid_items:
            continue

        c = epub.EpubHtml(title=source_name, file_name=f"chap_{idx}.xhtml", lang="zh-TW")
        content_html = f"<h1>{source_name}</h1>"

        for title, pub_date, summary in valid_items[:12]:
            content_html += f"""
            <div style="margin-bottom: 1.5em; border-bottom: 1px solid #ccc; padding-bottom: 0.8em;">
                <h2 style="font-size: 1.1em; margin-bottom: 0.3em;">{title}</h2>
                <p style="font-size: 0.8em; color: #555; margin-top: 0;">{pub_date}</p>
                <p style="line-height: 1.6;">{summary}</p>
            </div>
            """

        c.content = content_html
        book.add_item(c)
        chapters.append(c)
        toc.append(c)

    book.toc = tuple(toc)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + chapters

    epub.write_epub("DailyNews.epub", book, {})
    print("EPUB 生成成功！")

if __name__ == "__main__":
    create_epub()
