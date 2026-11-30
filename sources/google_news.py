"""Source plug-in: Google News search feeds, in Hebrew and English."""
import urllib.parse
import feedparser

FEEDS = {
    "en": "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en",
    "he": "https://news.google.com/rss/search?q={query}&hl=he&gl=IL&ceid=IL:he",
}
MAX_PER_SEARCH = 20   # newest items only, so one busy company can't flood the digest


def is_hebrew(text):
    """True if the text contains any Hebrew letter."""
    return any("֐" <= ch <= "׿" for ch in text)


def fetch(company):
    """Return recent news items for one company, as a list of dictionaries."""
    items = []
    for term in company["search_terms"]:
        language = "he" if is_hebrew(term) else "en"
        query = urllib.parse.quote(f'"{term}" when:7d')   # exact phrase, last 7 days
        feed = feedparser.parse(FEEDS[language].format(query=query))
        for entry in feed.entries[:MAX_PER_SEARCH]:
            items.append({
                "id": entry.link,                      # the link is unique, so it works as an id
                "company": company["name"],
                "source": "Google News",
                "publisher": entry.get("source", {}).get("title", ""),
                "title": entry.title,
                "url": entry.link,
                "published": entry.get("published", ""),
                "language": language,
            })
    return items