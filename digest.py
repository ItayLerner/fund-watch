"""Lessons 5 and 10: turn briefs.json into one web page, docs/index.html: an overview, then one view per company."""
import hashlib
import html
import json
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from pydantic import BaseModel

from ask_model import ask_model
from brief import load_json
from watchlist import load_watchlist

BRIEFS_FILE = "briefs.json"
SUMMARY_FILE = "summaries.json"                     # saved summaries, so unchanged companies cost nothing
OUTPUT_FILE = os.path.join("docs", "index.html")   # GitHub Pages can publish the docs folder (Lesson 6)
DAYS = 14                                          # only show items from the last two weeks
TIER_ORDER = {"material": 0, "worth_a_look": 1, "noise": 2}
TIER_LABEL = {"material": "Material", "worth_a_look": "Worth a look", "noise": "Noise"}


# ---------- Small helpers ----------

def parse_date(text):
    """Our sources write dates differently: 'Sun, 29 Nov 2026 20:00:00 GMT' or '2026-11-29'."""
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return datetime.fromisoformat(text[:10]).replace(tzinfo=timezone.utc)


def final_tier(r):
    """The judge's tier if there was one, otherwise the brief's own tier."""
    return r.get("check", {}).get("final_tier", r["tier"])


def esc(text):
    """Escape text from the internet before putting it in our page, so it can't break or hijack it."""
    return html.escape(str(text))


def lead(group):
    """The item a story is shown by: the highest tier, and an official filing before a news article."""
    return min(group, key=lambda r: (TIER_ORDER[final_tier(r)], r["item"]["source"] == "Google News"))


def newest(group):
    """When a story last had news: the date of its most recent item."""
    return max(parse_date(r["item"]["published"]) for r in group)


def source_name(item):
    """Who published it: the newspaper for news, the filing system for filings."""
    return {"Maya": "Maya filing", "SEC EDGAR": "SEC filing"}.get(item["source"], item.get("publisher", item["source"]))


# ---------- Story grouping: one cheap AI call per company ----------

class Groups(BaseModel):
    groups: list[list[int]]         # e.g. [[0, 3], [1], [2]]: items 0 and 3 are the same story


def group_stories(company_name, items):
    """Ask the cheap model which items report the same event. Returns lists of items."""
    if len(items) < 2:
        return [items]
    titles = "\n".join(f"{n}: {r['brief']['headline']}" for n, r in enumerate(items))
    prompt = f"""These headlines are all about {company_name}. Group the ones that report the SAME event
(for example the same court ruling, the same quarterly results or the same deal), even if they are in
different languages. The company's own filing, its investor presentation and press coverage of the same quarterly results are ONE event. Different events stay in separate groups. Every number must appear exactly once.

{titles}"""
    try:
        answer = ask_model("triage", prompt, Groups)
        numbers = sorted(n for g in answer.groups for n in g)
        if numbers != list(range(len(items))):     # code checks the AI's answer before trusting it
            raise ValueError("bad grouping")
        return [[items[n] for n in g] for g in answer.groups]
    except Exception as error:
        print(f"  grouping failed for {company_name} ({error}); showing every item on its own")
        return [[r] for r in items]


# ---------- Company summary: a few sentences per company, written at build time ----------

class CompanySummary(BaseModel):
    summary: str


def summarize_company(company_name, groups, saved):
    """Sum up a company's recent stories in a few sentences. Reuses the saved one if nothing changed."""
    all_ids = sorted(r["item"]["id"] for g in groups for r in g)
    key = hashlib.sha1(("v3 " + " ".join(all_ids)).encode()).hexdigest()     # changes only when the stories change
    if saved.get(company_name, {}).get("key") == key:
        return saved[company_name]["text"]

    lines = []
    for g in groups:
        r, *others = sorted(g, key=lambda r: TIER_ORDER[final_tier(r)])
        line = (f"- [{TIER_LABEL[final_tier(r)]}, {parse_date(r['item']['published']):%d %b}] "
                f"{r['brief']['headline']}: {r['brief']['summary']}")
        if others:   # other outlets' headlines on the same event often say what the main one doesn't
            line += " Other headlines on the same event: " + "; ".join(o["item"]["title"] for o in others[:8])
        lines.append(line)
    stories = "\n".join(lines)
    prompt = f"""You write the top-of-page summary for {company_name} in an equity analyst's news digest.
Below are the recent stories, already briefed. In at most 2 terse sentences (45 words) for a professional analyst,
say what changed, most important first. No background explanations, no stating the obvious, and don't name
outlets or say a story is headline-only (the page shows sources). Use only what the stories say: no new facts, no numbers that are not in them.
Where a story is based on a headline only, don't state it more firmly than the story does. If other headlines
on the same event agree on a detail the main story leaves open (for example who won a ruling), you may use it
and say it comes from several headlines.
{stories}"""
    try:
        text = ask_model("summarizer", prompt, CompanySummary).summary
    except Exception as error:
        print(f"  summary failed for {company_name} ({error})")
        return ""
    saved[company_name] = {"key": key, "text": text}
    return text


def eval_badge(r):
    c = r.get("check")
    if c is None:
        return '<span class="badge grey">not checked</span>'
    if not c["judge_called"]:
        return '<span class="badge green">2 agents agree</span>'
    changed = f" · changed from {TIER_LABEL[r['tier']]}" if c["final_tier"] != r["tier"] else ""
    if c["faithful"]:
        return f'<span class="badge green">judge: OK{changed}</span>'
    return f'<span class="badge red">judge: flagged{changed}</span>'


def card(group):
    """One story: the highest-tier item in full, the rest as 'also covered by' links."""
    group = sorted(group, key=lambda r: (TIER_ORDER[final_tier(r)], r["item"]["source"] == "Google News"))
    r, others = group[0], group[1:]
    b, item, tier = r["brief"], r["item"], final_tier(r)
    story_id = hashlib.sha1(item["id"].encode()).hexdigest()[:12]   # short, safe id for "mark as read"

    facts = "".join(
        f'<li dir="auto">{esc(f["claim"])}<br><q dir="auto">{esc(f["quote"])}</q> '
        f'{"✓" if f.get("verified") else "<b>quote not found</b>"}</li>'
        for f in b["key_facts"])
    questions = "".join(f'<li dir="auto">{esc(q)}</li>' for q in b["questions_for_management"])
    also = "".join(f'<li><a href="{esc(o["item"]["url"])}" dir="auto">{esc(o["item"]["title"])}</a></li>'
                   for o in others)
    problems = "".join(f"<li>{esc(p)}</li>" for p in r.get("check", {}).get("problems", []))
    details = (f'<details><summary>Key facts and sources ({len(b["key_facts"])})</summary><ul>{facts}</ul></details>'
               + (f'<details><summary>Questions for management</summary><ul>{questions}</ul></details>' if questions else "")
               + (f'<details><summary>Review notes</summary><ul>{problems}</ul></details>' if problems else "")
               + (f'<details><summary>Also covered by {len(others)} more</summary><ul>{also}</ul></details>' if others else ""))

    return f"""
<article class="card {tier}" id="s{story_id}" data-id="{story_id}">
  <div class="meta">
    <span class="badge {tier}">{TIER_LABEL[tier]}</span>
    {esc(source_name(item))} · {parse_date(item['published']):%d %b} {eval_badge(r)}
    <button class="mark" onclick="toggleRead('{story_id}')">Mark read</button>
  </div>
  <h3 dir="auto"><a href="{esc(item['url'])}" target="_blank">{esc(b['headline'])}</a></h3>
  <p dir="auto">{esc(b['summary'])}</p>
  <p dir="auto" class="why">{esc(b['why_it_matters'])}</p>
  {details}
</article>"""


def headline_list(items):
    """Stories we couldn't open (paywalls): shown as plain links, with no brief written from a headline."""
    rows = "".join(f'<li><a href="{esc(r["item"]["url"])}" target="_blank" dir="auto">{esc(r["item"]["title"])}</a>'
                   f' <span class="muted">{parse_date(r["item"]["published"]):%d %b}</span></li>'
                   for r in sorted(items, key=lambda r: parse_date(r["item"]["published"]), reverse=True))
    return f'<details class="headlines"><summary>{len(items)} more headlines (full text not available)</summary><ul>{rows}</ul></details>'


def tile(company, n, groups, summary):
    """One box on the overview: the counts, the summary and the top three stories."""
    tiers = [min((final_tier(r) for r in g), key=TIER_ORDER.get) for g in groups]
    counts = " · ".join(f"{tiers.count(t)} {TIER_LABEL[t].lower()}" for t in ("material", "worth_a_look") if tiers.count(t))
    top = sorted(zip(tiers, groups), key=lambda p: newest(p[1]), reverse=True)[:3]      # most recent first
    lines = "".join(f'<li dir="auto"><span class="dot {t}"></span>'
                    f'<a href="{esc(lead(g)["item"]["url"])}" target="_blank" onclick="event.stopPropagation()">'
                    f'{esc(lead(g)["brief"]["headline"])}</a> '
                    f'<span class="muted">{esc(source_name(lead(g)["item"]))} · {parse_date(lead(g)["item"]["published"]):%d %b}</span></li>'
                    for t, g in top)
    return f"""
<div class="tile{' quiet' if not groups else ''}" onclick="pick({n})">
  <div class="tile-head"><h2>{esc(company)}</h2><span class="unread" data-company="{n}"></span></div>
  <div class="muted">{counts or "No significant news"}</div>
  <p dir="auto">{esc(summary)}</p>
  <ul class="top">{lines}</ul>
</div>"""


def company_view(company, n, groups, headlines, summary):
    """Everything for one company: the summary, the stories (material first), then the extra headlines."""
    groups = sorted(groups, key=newest, reverse=True)                     # most recent first
    cards = "".join(card(g) for g in groups) or '<p class="muted">No briefed stories in the last two weeks.</p>'
    return f"""
<section class="company" data-company="{n}" hidden>
  <h2>{esc(company)} <span class="unread" data-company="{n}"></span></h2>
  {f'<p class="summary" dir="auto">{esc(summary)}</p>' if summary else ''}
  {cards}
  {headline_list(headlines) if headlines else ''}
</section>"""


STYLE = """
[hidden] { display: none !important; }
body { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; max-width: 1100px; margin: 0 auto;
  padding: 1.5rem 1rem 4rem; color: #1d1d1f; background: #fafaf8; line-height: 1.45; }
header { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: .5rem; }
h1 { font-size: 1.4rem; margin: 0; } .muted, .sub { color: #6e6e73; font-size: .85rem; }
nav { margin: 1rem 0 1.25rem; display: flex; flex-wrap: wrap; gap: .35rem; }
nav button, .mark { font: inherit; font-size: .82rem; border: 1px solid #d2d2d7; background: white;
  border-radius: 999px; padding: .25rem .75rem; cursor: pointer; }
nav button.active { background: #1d1d1f; color: white; border-color: #1d1d1f; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 1rem; }
.tile { background: white; border: 1px solid #e5e5ea; border-radius: 12px; padding: 1rem 1.1rem; cursor: pointer; }
.tile:hover { border-color: #a1a1a6; } .tile.quiet { opacity: .6; }
.tile-head { display: flex; justify-content: space-between; align-items: baseline; }
.tile h2 { font-size: 1.05rem; margin: 0; }
.tile p { font-size: .9rem; margin: .5rem 0; display: -webkit-box; -webkit-line-clamp: 5; -webkit-box-orient: vertical; overflow: hidden; }
.top { list-style: none; padding: 0; margin: 0; font-size: .85rem; } .top li { margin: .3rem 0; }
.top a { color: inherit; } .top a:hover { text-decoration: underline; } .top .muted { font-size: .75rem; }
.dot { display: inline-block; width: .55rem; height: .55rem; border-radius: 50%; margin-right: .45rem; background: #c7c7cc; }
.dot.material { background: #c0392b; } .dot.worth_a_look { background: #d4a017; }
.unread { font-size: .75rem; color: #0a58ca; font-weight: 600; }
.company > h2 { margin: .25rem 0 .5rem; } .summary { background: white; border: 1px solid #e5e5ea;
  border-radius: 12px; padding: .8rem 1rem; }
.card { background: white; border: 1px solid #e5e5ea; border-left: 4px solid #c7c7cc; border-radius: 10px;
  padding: .75rem 1rem; margin: .8rem 0; }
.card.material { border-left-color: #c0392b; } .card.worth_a_look { border-left-color: #d4a017; }
.card.read { opacity: .45; } .meta { font-size: .8rem; color: #6e6e73; }
.mark { float: right; font-size: .75rem; } h3 { margin: .35rem 0; font-size: 1rem; } h3 a { color: inherit; }
.why { color: #3a3a3c; } details { margin: .25rem 0; font-size: .88rem; } summary { cursor: pointer; color: #515154; }
q { color: #515154; }
.badge { font-size: .7rem; padding: .08rem .4rem; border-radius: 4px; background: #eee; margin-right: .25rem; }
.badge.material { background: #c0392b; color: white; } .badge.worth_a_look { background: #d4a017; color: white; }
.badge.green { background: #e3f4e8; color: #1e7b3a; } .badge.red { background: #fbe3e1; color: #b0281a; }
.badge.grey { background: #eee; color: #555; }
"""


SCRIPT = """
// "Read" is remembered in this browser only (localStorage), so each person has their own.
let read = new Set(JSON.parse(localStorage.getItem("fund-watch-read") || "[]"));
const start = location.hash.match(/^#c(\\d+)$/);   // a link like .../#c3 opens that company
let current = start ? start[1] : "all";

function toggleRead(id) {
  read.has(id) ? read.delete(id) : read.add(id);
  localStorage.setItem("fund-watch-read", JSON.stringify([...read]));
  render();
}

function pick(company) {
  current = String(company);
  history.replaceState(null, "", current === "all" ? location.pathname : "#c" + current);
  render();
  window.scrollTo(0, 0);
}

function render() {
  document.getElementById("overview").hidden = current !== "all";
  document.querySelectorAll("section.company").forEach(sec => sec.hidden = sec.dataset.company !== current);
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("active", b.dataset.company === current));
  document.querySelectorAll(".card").forEach(card => {
    const isRead = read.has(card.dataset.id);
    card.classList.toggle("read", isRead);
    card.querySelector(".mark").textContent = isRead ? "Mark unread" : "Mark read";
  });
  document.querySelectorAll(".unread").forEach(label => {
    const cards = document.querySelectorAll(`section.company[data-company="${label.dataset.company}"] .card`);
    const n = [...cards].filter(c => !read.has(c.dataset.id)).length;
    label.textContent = n ? `${n} unread` : "";
  });
}

render();
"""


def build_page(views, tiles, noise_count):
    now = datetime.now(timezone.utc)
    companies = [c["name"] for c in load_watchlist()]
    buttons = "".join(f'<button data-company="{n}" onclick="pick({n})">{esc(c)}</button>'
                      for n, c in enumerate(companies))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fund Watch</title><style>{STYLE}</style></head>
<body>
<header><h1>Fund Watch</h1>
<span class="sub">Updated {now:%d %b %Y, %H:%M} UTC · last {DAYS} days · {noise_count} items screened out ·
public sources only, not investment advice</span></header>
<p class="sub">Tracks {len(companies)} companies across Maya, SEC EDGAR and about 230 news outlets in English and Hebrew.
Each item is screened, briefed and checked by two AI models before it appears here.</p>
<nav><button data-company="all" onclick="pick('all')">Overview</button>{buttons}</nav>
<div id="overview" class="grid">{"".join(tiles)}</div>
{"".join(views)}
<script>{SCRIPT}</script>
</body></html>"""


# ---------- The run ----------

def main():
    results = load_json(BRIEFS_FILE, {})
    cutoff = datetime.now(timezone.utc).timestamp() - DAYS * 86400
    recent = [r for r in results.values() if parse_date(r["item"]["published"]).timestamp() >= cutoff]
    briefed = [r for r in recent if "brief" in r and final_tier(r) != "noise"]
    headlines = [r for r in recent if "brief" not in r and r["tier"] != "noise"]   # couldn't read the text
    noise_count = len(recent) - len(briefed) - len(headlines)

    saved = load_json(SUMMARY_FILE, {})
    tiles, views, quiet = [], [], []
    for n, company in enumerate(load_watchlist()):
        name = company["name"]
        items = [r for r in briefed if r["item"]["company"] == name]
        extra = [r for r in headlines if r["item"]["company"] == name]
        groups = group_stories(name, items) if items else []
        summary = summarize_company(name, groups, saved) if groups else ""
        print(f"{name}: {len(items)} briefed items in {len(groups)} stories, {len(extra)} more headlines")
        views.append(company_view(name, n, groups, extra, summary))
        material = sum(1 for g in groups if any(final_tier(r) == "material" for r in g))
        (tiles if groups else quiet).append((material, len(groups), tile(name, n, groups, summary)))
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=2)

    tiles.sort(key=lambda t: (t[0], t[1]), reverse=True)        # busiest companies first, quiet ones last
    os.makedirs("docs", exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(build_page(views, [t[2] for t in tiles + quiet], noise_count))
    print(f"\n{len(briefed)} briefed items, {len(headlines)} extra headlines. Open {OUTPUT_FILE} in your browser.")


if __name__ == "__main__":
    main()