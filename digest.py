"""Lesson 5: turn briefs.json into one readable web page, docs/index.html."""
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


# ---------- Story grouping: one cheap AI call per company ----------

class Groups(BaseModel):
    groups: list[list[int]]         # e.g. [[0, 3], [1], [2]]: items 0 and 3 are the same story


def group_stories(company_name, items):
    """Ask the cheap model which items report the same event. Returns lists of items."""
    if len(items) < 2:
        return [items]
    titles = "\n".join(f"{n}: {r['item']['title']}" for n, r in enumerate(items))
    prompt = f"""These headlines are all about {company_name}. Group the ones that report the SAME event
(for example the same court ruling, the same quarterly results or the same deal), even if they are in
different languages. Different events stay in separate groups. Every number must appear exactly once.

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


# ---------- Building the HTML ----------

# ---------- Company summary: a few sentences per company, written at build time ----------

class CompanySummary(BaseModel):
    summary: str


def summarize_company(company_name, groups, saved):
    """Sum up a company's recent stories in a few sentences. Reuses the saved one if nothing changed."""
    all_ids = sorted(r["item"]["id"] for g in groups for r in g)
    key = hashlib.sha1(("v2 " + " ".join(all_ids)).encode()).hexdigest()     # changes only when the stories change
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
Below are the recent stories, already briefed. In 2 to 4 terse sentences for a professional analyst, say what changed, most important first. No background
explanations and no stating the obvious. Use only what the stories say: no new facts, no numbers that are not in them.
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

    return f"""
<article class="card {tier}" id="s{story_id}" data-id="{story_id}" data-company="{esc(item['company'])}">
  <div class="meta">
    <button class="mark" onclick="toggleRead('{story_id}')">Mark read</button>
    <span class="badge {tier}">{TIER_LABEL[tier]}</span> {eval_badge(r)}
    <b>{esc(item['company'])}</b> · {esc(item['source'])} · {parse_date(item['published']):%d %b %Y}
    {"· headline only" if r.get("headline_only") else ""}
  </div>
  <h3 dir="auto"><a href="{esc(item['url'])}">{esc(b['headline'])}</a></h3>
  <p dir="auto">{esc(b['summary'])}</p>
  <p dir="auto"><b>Why it matters:</b> {esc(b['why_it_matters'])}</p>
  <details><summary>Key facts and quotes ({len(b['key_facts'])})</summary><ul>{facts}</ul></details>
  <details><summary>Questions for management</summary><ul>{questions}</ul></details>
  {f'<details><summary>Judge notes</summary><ul>{problems}</ul></details>' if problems else ''}
  {f'<details><summary>Also covered by {len(others)} more</summary><ul>{also}</ul></details>' if others else ''}
</article>"""


STYLE = """
body { font-family: system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #222; }
h1 { margin-bottom: 0; } .sub { color: #666; margin-top: .3rem; }
.card { border: 1px solid #ddd; border-left: 6px solid #bbb; border-radius: 8px; padding: .8rem 1rem; margin: 1rem 0; }
.card.material { border-left-color: #c0392b; } .card.worth_a_look { border-left-color: #e0a100; }
.meta { font-size: .85rem; color: #555; } h3 { margin: .4rem 0; } h3 a { color: inherit; }
.badge { font-size: .75rem; padding: .1rem .45rem; border-radius: 4px; background: #eee; }
.badge.material { background: #c0392b; color: white; } .badge.worth_a_look { background: #e0a100; color: white; }
.badge.green { background: #e3f4e8; color: #1e7b3a; } .badge.red { background: #fbe3e1; color: #b0281a; }
details { margin: .3rem 0; } summary { cursor: pointer; color: #444; } q { color: #555; }
.filter button, .mark { font: inherit; font-size: .85rem; border: 1px solid #ccc; background: white;
  border-radius: 6px; padding: .2rem .6rem; margin: .15rem; cursor: pointer; }
.filter button.active { background: #222; color: white; border-color: #222; }
.mark { float: right; } .card.read { opacity: .45; }
#whatsnew { background: #f6f6f3; border-radius: 8px; padding: .5rem 1rem; }
#whatsnew li { margin: .3rem 0; }
"""


SCRIPT = """
// "Read" is remembered in this browser only (localStorage), so each person has their own.
let read = new Set(JSON.parse(localStorage.getItem("fund-watch-read") || "[]"));
let current = "all";

function toggleRead(id) {
  read.has(id) ? read.delete(id) : read.add(id);
  localStorage.setItem("fund-watch-read", JSON.stringify([...read]));
  render();
}

function pick(company) {
  current = company;
  render();
}

function render() {
  const unread = [];
  document.querySelectorAll(".card").forEach(card => {
    const show = current === "all" || card.dataset.company === current;
    const isRead = read.has(card.dataset.id);
    card.hidden = !show;
    card.classList.toggle("read", isRead);
    card.querySelector(".mark").textContent = isRead ? "Mark unread" : "Mark read";
    if (show && !isRead) unread.push(card);
  });
  document.querySelectorAll("section").forEach(sec => {
    const n = [...sec.querySelectorAll(".card")].filter(c => !c.hidden).length;
    sec.hidden = n === 0;
    sec.querySelector(".count").textContent = n;
  });
  document.querySelectorAll(".filter button").forEach(b =>
    b.classList.toggle("active", b.dataset.company === current));

  // What's new: one line per unread story for the chosen company, material first.
  const box = document.getElementById("whatsnew");
  box.hidden = current === "all";
  box.innerHTML = "";
  const title = document.createElement("h2");
  title.textContent = `What's new for ${current}`;
  box.append(title);
  const summary = document.createElement("p");
  summary.textContent = SUMMARIES[current] || "";
  box.append(summary);
  const listTitle = document.createElement("b");
  listTitle.textContent = `${unread.length} unread:`;
  box.append(listTitle);
  const list = document.createElement("ul");
  unread.forEach(card => {
    const li = document.createElement("li");
    const link = document.createElement("a");
    link.href = "#" + card.id;
    link.textContent = card.querySelector("h3").textContent;   // textContent is always safe
    li.append(card.querySelector(".badge").textContent + ": ", link);
    list.append(li);
  });
  box.append(unread.length ? list : "Nothing new. You've read everything for this company.");
}

render();
"""


def build_page(sections, counts, noise_count, summaries):
    now = datetime.now(timezone.utc)
    summaries_js = json.dumps(summaries).replace("</", "<\\/")   # "<\/" stops a summary from closing the script
    companies = [c["name"] for c in load_watchlist()]
    buttons = "".join(f'<button data-company="{esc(c)}" onclick="pick(this.dataset.company)">{esc(c)}</button>'
                      for c in companies)
    body = "".join(f'<section><h2>{TIER_LABEL[tier]} (<span class="count">{counts[tier]}</span>)</h2>'
                   + "".join(cards) + "</section>"
                   for tier, cards in sections.items() if cards)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fund Watch</title><style>{STYLE}</style></head>
<body>
<h1>Fund Watch</h1>
<p class="sub">Updated {now:%d %b %Y, %H:%M} UTC · last {DAYS} days · {noise_count} items screened out as noise ·
a personal project built on public sources, not investment advice</p>
<div class="filter"><button data-company="all" onclick="pick('all')">All companies</button>{buttons}</div>
<div id="whatsnew" hidden></div>
{body}
<script>const SUMMARIES = {summaries_js};{SCRIPT}</script>
</body></html>"""


# ---------- The run ----------

def main():
    results = load_json(BRIEFS_FILE, {})
    cutoff = datetime.now(timezone.utc).timestamp() - DAYS * 86400
    recent = [r for r in results.values() if parse_date(r["item"]["published"]).timestamp() >= cutoff]
    shown = [r for r in recent if "brief" in r and final_tier(r) != "noise"]
    noise_count = len(recent) - len(shown)

    stories, summaries = [], {}
    saved = load_json(SUMMARY_FILE, {})
    for company in load_watchlist():
        items = [r for r in shown if r["item"]["company"] == company["name"]]
        if items:
            print(f"{company['name']}: {len(items)} items")
            groups = group_stories(company["name"], items)
            stories += groups
            summaries[company["name"]] = summarize_company(company["name"], groups, saved)
    with open(SUMMARY_FILE, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=2)

    sections = {"material": [], "worth_a_look": []}
    counts = {"material": 0, "worth_a_look": 0}
    stories.sort(key=lambda g: max(parse_date(r["item"]["published"]) for r in g), reverse=True)
    for group in stories:
        tier = min((final_tier(r) for r in group), key=TIER_ORDER.get)
        sections[tier].append(card(group))
        counts[tier] += 1

    os.makedirs("docs", exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(build_page(sections, counts, noise_count, summaries))
    print(f"\n{len(shown)} items in {len(stories)} stories. Open {OUTPUT_FILE} in your browser.")


if __name__ == "__main__":
    main()