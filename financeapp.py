from flask import Flask, render_template
import feedparser
from transformers import pipeline
import urllib.parse
import threading
import time
import re
import requests
from bs4 import BeautifulSoup

app = Flask(__name__)

# ----- Initialize summarizer -----
summarizer = pipeline("summarization", model="sshleifer/distilbart-cnn-12-6", device=-1)

# ----- In-memory cache -----
news_cache = {}
cache_time = 10 * 60  # 10 minutes

# ----- Categories -----
categories = {
    "Stocks": "stocks site:cnbctv18.com OR site:moneycontrol.com OR site:timesofindia.indiatimes.com",
    "Marketing": "marketing site:cnbctv18.com OR site:moneycontrol.com OR site:timesofindia.indiatimes.com",
    "Economy": "economy site:cnbctv18.com OR site:moneycontrol.com OR site:timesofindia.indiatimes.com",
    "Finance": "finance site:cnbctv18.com OR site:moneycontrol.com OR site:timesofindia.indiatimes.com",
    "ImportsExports": "imports exports site:cnbctv18.com OR site:moneycontrol.com OR site:timesofindia.indiatimes.com"
}

# ----- Extract full article text -----
def fetch_article_text(url):
    try:
        resp = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(resp.text, "html.parser")
        # Take all paragraph text
        paragraphs = [p.get_text() for p in soup.find_all("p")]
        text = " ".join(paragraphs)
        return text.strip()
    except Exception as e:
        print(f"[ERROR] Failed to fetch article content from {url}: {e}")
        return ""

# ----- Summarize text -----
def summarize_text(text, bullets_count=7):
    if not text:
        return ["(No summary available)"]

    # Clean up
    text = re.sub(r'<a href="https://news.*?>', '', text)

    # Split into chunks
    max_chunk = 500
    chunks = [text[i:i + max_chunk] for i in range(0, len(text), max_chunk)]
    summary = []

    for chunk in chunks:
        try:
            max_len = max(30, min(len(chunk.split()), 100))
            min_len = max(10, max_len // 3)
            result = summarizer(chunk, max_length=max_len, min_length=min_len, do_sample=False)
            summary.append(result[0]['summary_text'])
        except Exception as e:
            print(f"[ERROR] Summarization failed: {e}")
            summary.append("(Error in summarization)")

    # Split into bullets
    all_sentences = []
    for point in summary:
        parts = [p.strip() for p in point.split(". ") if p.strip()]
        for p in parts:
            if p not in all_sentences:
                all_sentences.append(p)

    return all_sentences[:bullets_count]

# ----- Fetch and summarize news -----
def fetch_and_summarize(category: str, query: str, limit: int = 3, bullets_per_item: int = 10):
    print(f"[INFO] Fetching {category} news...")
    encoded_query = urllib.parse.quote_plus(query)
    feed_url = f"https://news.google.com/rss/search?q={encoded_query}&hl=en-IN&gl=IN&ceid=IN:en"
    feed = feedparser.parse(feed_url)

    news_items = []
    for entry in feed.entries[:limit]:
        title = entry.title
        published = entry.published if "published" in entry else ""
        source = entry.source.get('title', '') if 'source' in entry else ''

        # Try to fetch real article text
        link = entry.link
        content = fetch_article_text(link)

        # fallback if nothing
        if not content:
            content = entry.get("summary", "") or entry.get("title", "")

        bullets = summarize_text(content, bullets_count=bullets_per_item)
        if source:
            bullets.insert(0, f"Source: {source}")

        news_items.append({
            "title": title,
            "published": published,
            "bullets": bullets
        })

    news_cache[category] = news_items
    print(f"[INFO] {category} news updated ({len(news_items)} items)")

# ----- Background thread -----
def update_news_loop():
    while True:
        for category, query in categories.items():
            try:
                fetch_and_summarize(category, query, limit=3, bullets_per_item=10)
            except Exception as e:
                print(f"[ERROR] Updating {category}: {e}")
        time.sleep(cache_time)

# Start background thread
threading.Thread(target=update_news_loop, daemon=True).start()

# ----- Flask route -----
@app.route("/")
def home():
    return render_template("index.html", news=news_cache)

# ----- Run app -----
if __name__ == "__main__":
    app.run(debug=True)
