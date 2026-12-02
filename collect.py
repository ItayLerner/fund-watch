"""Lesson 2: collect new news items and filings for every company on the watchlist."""
import json
import os
from dotenv import load_dotenv

from watchlist import load_watchlist
from sources import google_news, sec_edgar, maya

load_dotenv()

# Each source is a plug-in with the same shape: fetch(company) -> list of items.
# Adding a source later (Maya, a paid news feed) means writing one file and adding it here.
SOURCES = [google_news, sec_edgar, maya]
SEEN_FILE = "seen.json"
OUTPUT_FILE = "new_items.json"


def load_seen():
    """Ids of every item we've already collected, so nothing repeats."""
    if not os.path.exists(SEEN_FILE):
        return set()
    with open(SEEN_FILE, encoding="utf-8") as f:
        return set(json.load(f))


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)   # ensure_ascii=False keeps Hebrew readable


def collect():
    seen = load_seen()
    new_items = []
    for company in load_watchlist():
        for source in SOURCES:
            try:
                items = source.fetch(company)
            except Exception as error:          # one broken source shouldn't stop the whole run
                print(f"  {source.__name__} failed for {company['name']}: {error}")
                continue
            for item in items:
                if item["id"] not in seen:
                    seen.add(item["id"])
                    new_items.append(item)
        count = sum(1 for it in new_items if it["company"] == company["name"])
        print(f"{company['name']}: {count} new")

    # Keep items from earlier runs that haven't been briefed yet (for example if a run hit its cap).
    leftovers = []
    if os.path.exists(OUTPUT_FILE) and os.path.exists("briefs.json"):
        with open(OUTPUT_FILE, encoding="utf-8") as f, open("briefs.json", encoding="utf-8") as g:
            briefed = json.load(g)
            leftovers = [it for it in json.load(f) if it["id"] not in briefed]

    save_json(OUTPUT_FILE, leftovers + new_items)
    save_json(SEEN_FILE, sorted(seen))
    print(f"\n{len(new_items)} new items, plus {len(leftovers)} waiting from earlier runs, saved to {OUTPUT_FILE}")


if __name__ == "__main__":
    collect()