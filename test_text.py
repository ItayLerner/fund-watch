"""Lesson 9 test: can we read the full text? No AI calls; the only file it writes is text_cache.json."""
from dotenv import load_dotenv

from brief import get_text, load_json

load_dotenv()
results = load_json("briefs.json", {})
by_source = {}
for r in results.values():
    by_source.setdefault(r["item"]["source"], []).append(r["item"])

for source, items in by_source.items():
    for item in items[-4:]:                       # the 4 newest items from each source
        text, headline_only = get_text(item)
        status = "HEADLINE ONLY" if headline_only else f"{len(text):,} characters"
        print(f"{source:12} {status:18} {item['title'][:60]}")
        if not headline_only:
            print(f"{'':31}{text[:120]}")