"""Lesson 3: triage every new item, then write an analyst brief for the ones that matter."""
import html
import json
import os
import re
import sys
from typing import Literal

import requests
import trafilatura
from googlenewsdecoder import gnewsdecoder
from io import BytesIO
from pypdf import PdfReader
from pydantic import BaseModel

from ask_model import ask_model
from watchlist import load_watchlist

INPUT_FILE = "new_items.json"
OUTPUT_FILE = "briefs.json"
MAX_CHARS = 60000      # about 15,000 tokens; longer filings get cut, and the brief says so


# ---------- The shapes we ask Claude to answer in ----------

class Triage(BaseModel):
    tier: Literal["material", "worth_a_look", "noise"]
    reason: str                     # one sentence, tied to the thesis


class Fact(BaseModel):
    claim: str                      # e.g. "Q3 revenue rose 18% to $221M"
    quote: str                      # copied word for word from the source


class Brief(BaseModel):
    headline: str
    summary: str
    why_it_matters: str
    tier: Literal["material", "worth_a_look", "noise"]   # the final call, made by the stronger model
    verdict: Literal["positive", "negative", "neutral", "mixed"]
    key_facts: list[Fact]
    questions_for_management: list[str]


# ---------- What "important" means (from the build guide) ----------

RUBRIC = """Materiality tiers:
- material: could change the investment case or the company's value meaningfully. Examples: earnings or
  guidance surprises, M&A involving the company or a close competitor, change of control, capital raise or dilution, debt or covenant problems, credit
  rating changes, CEO or CFO change, major contracts won or lost, regulatory or court rulings, project
  milestones, dividend or buyback changes, a 5%+ holder buying or selling, any new or changed
  regulation that names or directly affects the company.
- worth_a_look: relevant context, unlikely to change the case by itself. Examples: competitor moves, sector
  news, analyst rating changes, macro that hits the sector.
- noise: nothing an investor should act on. Examples: daily price-move stories, market wraps, repeated
  stories, conference attendance, routine meeting notices, PR fluff, items not really about this company.
- Specific rules: an affirmed, unchanged credit rating is worth_a_look, not material. A routine dividend
  payment notice is noise unless the dividend amount or policy changes.
- Results or events from an earlier period that were already reported (recaps, re-reported quarters) are noise unless the item adds something new.
  
The fund holds concentrated, long-term positions in quality companies. Judge each item by
whether it affects the company's competitive advantage, management quality and capital decisions, balance
sheet and leverage, or long-term earnings power. A short-term price move on its own is noise. Flag any sign
of rising competition or rising leverage."""

STYLE = """Reader: the portfolio manager, an experienced buy-side professional. Write like an internal research note.
- Lead with the fact and the number. No preamble, no filler, no hedging boilerplate.
- Never explain basic finance or market concepts, and never state the obvious (for example, that a CEO
  leaving matters more than a mid-level manager leaving, or that a lawsuit is a risk).
- summary: at most 3 sentences. why_it_matters: at most 2 sentences, only the implication for the thesis
  (moat, management and capital allocation, balance sheet, long-term earnings power).
- Don't repeat the rubric, don't name the tier in the text, and don't write that only the headline was read
  (the page shows a label for that).
- questions_for_management: at most 2, only questions a PM would really ask. Leave the list empty if none."""


def company_context(company):
    watch_for = ", ".join(company.get("watch_for", [])) or "not written yet"
    return (f"Company: {company['name']} ({company['sector']})\n"
            f"Fund's thesis: {company.get('thesis', 'not written yet')}\n"
            f"Watch for: {watch_for}")


# ---------- Getting the text to read ----------

TEXT_CACHE = "text_cache.json"   # full texts for this run only. Never committed: the articles aren't ours
MIN_ARTICLE = 600                # a news page with less text than this is a paywall or a teaser
MAYA_HTML = "https://mayafiles.tase.co.il/rhtm/{start}-{end}/H{id}.htm"
MAYA_PDF = "https://mayafiles.tase.co.il/rpdf/{start}-{end}/P{id}-{n:02d}.pdf"   # attachments: -00, -01, ...

def html_to_text(raw):
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)   # drop code and styling
    raw = re.sub(r"<[^>]+>", " ", raw)                        # drop HTML tags
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()    # tidy the spaces


def sec_text(item):
    page = requests.get(item["url"], headers={"User-Agent": os.environ["SEC_USER_AGENT"]}, timeout=30)
    page.raise_for_status()
    return html_to_text(page.text)


def pdf_text(url):
    page = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
    page.raise_for_status()
    if not page.content.startswith(b"%PDF"):
        raise ValueError(f"not a PDF: the site sent a web page instead ({url})")
    pdf = PdfReader(BytesIO(page.content))
    return " ".join(p.extract_text() or "" for p in pdf.pages[:30])   # 30 pages is plenty for a brief


def maya_text(item):
    report_id = int(item["id"].removeprefix("maya-"))
    start = (report_id - 1) // 1000 * 1000 + 1               # Maya files reports in folders of 1,000
    url = MAYA_HTML.format(start=start, end=start + 999, id=report_id)
    page = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    page.raise_for_status()
    page.encoding = page.apparent_encoding                    # older Hebrew files use a different encoding
    text = html_to_text(page.text)                            # the form: who, when, what kind of event
    for n in range(3):                                        # the substance is usually in attached PDFs
        try:
            text += " " + pdf_text(MAYA_PDF.format(start=start, end=start + 999, id=report_id, n=n))
        except Exception:                                     # no (more) attachments: stop looking
            break
    return text


def news_text(item):
    decoded = gnewsdecoder(item["url"], interval=1)           # Google's link -> the real article's link
    if not decoded.get("decoded_url"):
        return ""
    page = trafilatura.fetch_url(decoded["decoded_url"])
    return trafilatura.extract(page) or ""                    # the article only: no menus, ads or comments


FETCHERS = {"SEC EDGAR": sec_text, "Maya": maya_text, "Google News": news_text}


def get_text(item):
    """Return (text, headline_only). Reads the full text if it can, otherwise falls back to the headline."""
    cache = load_json(TEXT_CACHE, {})
    if item["id"] not in cache:
        try:
            text = FETCHERS[item["source"]](item)
        except Exception as error:
            print(f"    couldn't read the full text ({error})")
            text = ""
        cache[item["id"]] = text[:MAX_CHARS]
        save_json(TEXT_CACHE, cache)
    text = cache[item["id"]]
    enough = MIN_ARTICLE if item["source"] == "Google News" else 1   # a short filing is still the whole filing
    if len(text) >= enough:
        return text, False
    return f"{item['title']} (published by {item['publisher']})", True


def quote_found(quote, text):
    """Code, not AI: is the quote really in the source? Spaces are ignored, nothing else."""
    squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()
    return squash(quote) in squash(text)


# ---------- The two AI steps ----------

def triage(item, company, text, headline_only):
    seen_what = "ONLY the headline" if headline_only else "the full document"
    prompt = f"""You screen news and filings for an equity analyst. You can see {seen_what}.

{RUBRIC}

{company_context(company)}

Item from {item['source']}, {item['published']}:
<source>
{text}
</source>

Choose a tier and give a one-sentence reason that refers to the thesis. If the item isn't really about
{company['name']}, it is noise."""
    return ask_model("triage", prompt, Triage)


def write_brief(item, company, text, headline_only):
    limits = ("You only have the headline: write a one-sentence summary of what it says, use the headline "
              "as the only key fact, and keep why_it_matters to one sentence." if headline_only else "")
    prompt = f"""You are a senior analyst at a long-term, concentrated equity fund, writing for the portfolio manager.

{RUBRIC}

{STYLE}

{company_context(company)}

Rules: use only facts from the source. Never invent a number. For every key fact, copy the exact supporting
sentence or phrase from the source, word for word, into "quote". {limits}
Write the brief in English. Set tier to your own final rating under the rubric. It must match what you say in why_it_matters. Keep every quote in the source's original language, exactly as written.

Item from {item['source']}, {item['published']}:
<source>
{text}
</source>"""
    return ask_model("analyst", prompt, Brief)


# ---------- The run ----------

def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main(limit):
    companies = {c["name"]: c for c in load_watchlist()}
    items = load_json(INPUT_FILE, [])
    results = load_json(OUTPUT_FILE, {})                 # id -> result, so a re-run skips done items
    todo = [it for it in items if it["id"] not in results][:limit]
    print(f"{len(todo)} items to process")

    for n, item in enumerate(todo, 1):
        company = companies[item["company"]]
        try:
            if item["source"] == "SEC EDGAR":     # SEC titles are just "6-K", so read the filing first
                text, headline_only = get_text(item)
            else:                                # other titles say enough to screen out noise cheaply
                text, headline_only = f"{item['title']} (published by {item['publisher']})", True
            t = triage(item, company, text, headline_only)
            result = {"item": item, "tier": t.tier, "reason": t.reason, "headline_only": headline_only}
            if t.tier != "noise" and headline_only:
                text, headline_only = get_text(item)          # worth reading: now fetch the full text
                result["headline_only"] = headline_only
            if t.tier != "noise" and not headline_only:       # no full text, no brief: it stays a headline
                b = write_brief(item, company, text, headline_only)
                result["brief"] = b.model_dump()
                result["triage_tier"] = t.tier      # keep Haiku's first guess, for comparison
                result["tier"] = b.tier             # Opus makes the final call
                for fact in result["brief"]["key_facts"]:
                    fact["verified"] = quote_found(fact["quote"], text)
        except Exception as error:          # one bad item shouldn't stop the run
            print(f"  [{n}] failed: {item['title'][:60]} ({error})")
            continue
        results[item["id"]] = result
        save_json(OUTPUT_FILE, results)                  # save as we go, so nothing is lost
        print(f"  [{n}] {result['tier']:12} {item['company']}: {item['title'][:70]}")

    tiers = [r["tier"] for r in results.values()]
    print(f"\nDone. material {tiers.count('material')}, worth a look {tiers.count('worth_a_look')}, "
          f"noise {tiers.count('noise')}. Saved to {OUTPUT_FILE}")


if __name__ == "__main__":
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else 10   # python brief.py 50 -> process 50 items
    main(limit)