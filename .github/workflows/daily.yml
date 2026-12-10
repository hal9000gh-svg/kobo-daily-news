name: Daily Kobo News

on:
  schedule:
    - cron: '0 23 * * *'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  build-news:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Install dependencies
        run: pip install feedparser ebooklib trafilatura

      - name: Generate EPUB
        run: python main.py

      - name: Create simple download page
        run: |
          DOMAIN="github.com"
          REPO="hal9000gh-svg/kobo-daily-news"
          FILE="releases/latest/download/DailyNews.epub"
          cat << EOF > index.html
          <!DOCTYPE html>
          <html lang="zh-Hant">
          <head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0"><title>Kobo 每日早報</title></head>
          <body style="font-family: sans-serif; text-align: center; padding-top: 80px;">
            <h1 style="font-size: 28px;">Kobo 每日早報</h1>
            <p style="font-size: 18px; color: #555; margin-bottom: 40px;">每天早上 07:00 自動更新</p>
            <a href="https://${DOMAIN}/${REPO}/${FILE}" style="display: inline-block; padding: 20px 36px; font-size: 24px; background: #000; color: #fff; text-decoration: none; border-radius: 8px;">下載今日早報</a>
          </body>
          </html>
          EOF

      - name: Commit index.html
        run: |
          git config --local user.email "action@github.com"
          git config --local user.name "GitHub Action"
          git add index.html
          git commit -m "Update download page" || exit 0
          git push

      - name: Publish to GitHub Release
        uses: softprops/action-gh-release@v2
        with:
          tag_name: latest-news
          name: 今日早報 (自動更新)
          files: DailyNews.epub
          make_latest: true
