import feedparser
from ebooklib import epub
from datetime import datetime, timezone, timedelta
import html
import re

# 設定澳門/香港時區 (UTC+8)
tz = timezone(timedelta(hours=8))
today_str = datetime.now(tz).strftime("%Y-%m-%d")

# 你想訂閱的新聞 RSS 清單 (可隨時自行增減)
FEEDS = [
    ("BBC 中文網", "https://bbci.co.uk" + "/zhongwen/trad/rss.xml"),
    ("UDN 聯合新聞網 - 要聞", "https://udn.com" + "/rssfeed/news/2/6638?ch=news"),
    ("UDN 聯合新聞網 - 國際", "https://udn.com" + "/rssfeed/news/2/7225?ch=news"),
    ("UDN 聯合新聞網 - 科技", "https://udn.com" + "/rssfeed/news/2/7226?ch=news"),
]

def clean_html(raw_html):
    # 移除多餘的圖片與 HTML 標籤，保持電子紙版面乾淨
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html)
    return html.unescape(cleantext).strip()

def create_epub():
    book = epub.EpubBook()
    book.set_identifier(f"kobo-daily-{today_str}")
    book.set_title(f"每日早報 ({today_str})")
    book.set_language("zh-TW")
    book.add_author("Auto News Bot")

    chapters = []
    toc = []

    # 製作首頁封面摘要
    intro = epub.EpubHtml(title="今日導讀", file_name="intro.xhtml", lang="zh-TW")
    intro.content = f"<h1>每日早報</h1><p>日期：{today_str}</p><p>自動為 Kobo Clara BW 編譯生成。</p>"
    book.add_item(intro)
    chapters.append(intro)

    for idx, (source_name, url) in enumerate(FEEDS):
        feed = feedparser.parse(url)
        if not feed.entries:
            continue

        c = epub.EpubHtml(title=source_name, file_name=f"chap_{idx}.xhtml", lang="zh-TW")
        content_html = f"<h1>{source_name}</h1>"

        # 每個頻道抓取最新 12 則新聞
        for entry in feed.entries[:12]:
            title = clean_html(entry.get("title", "無標題"))
            summary = clean_html(entry.get("summary", entry.get("description", "")))
            pub_date = entry.get("published", "")
            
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

    # 固定檔名，讓 Kobo 每天自動覆蓋更新，不佔空間
    epub.write_epub("DailyNews.epub", book, {})
    print("EPUB 生成成功！")

if __name__ == "__main__":
    create_epub()
