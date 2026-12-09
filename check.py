"""Lesson 4: a second, independent AI checks every brief; a judge settles disagreements."""
import csv
import os
import re
import sys
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel

from ask_model import ask_model
from brief import Fact, RUBRIC, get_text, load_json, save_json, quote_found
from watchlist import load_watchlist

BRIEFS_FILE = "briefs.json"
LOG_FILE = "eval_log.csv"


# ---------- Agent B: a different model with a different, narrower job ----------

class Extraction(BaseModel):
    tier: Literal["material", "worth_a_look", "noise"]
    key_facts: list[Fact]           # facts and numbers only, no opinions


def agent_b(item, company, text):
    prompt = f"""You are a fact-checker. You did not write any brief. Read the source and:
1. Choose a materiality tier for {company['name']} using the rubric below.
2. List the facts and numbers an investor would need, each with a word-for-word quote from the source.
No opinions, no interpretation, nothing that is not in the source.

{RUBRIC}

Item from {item['source']}, {item['published']}:
<source>
{text}
</source>"""
    return ask_model("agent_b", prompt, Extraction)


# ---------- Code checks: no AI, just comparisons ----------

def numbers_in(text):
    """All numbers in a text, without thousands separators: '$2,622M' -> {'2622'}."""
    found = re.findall(r"\d[\d,]*(?:\.\d+)?", text)
    return {n.replace(",", "").rstrip(".") for n in found if len(n.replace(",", "")) >= 2}

def matches_rounded(n, source_numbers):
    """True if n is a source number written in other units and rounded: '3.83' matches '3825600'."""
    decimals = len(n.split(".")[1]) if "." in n else 0
    tolerance = 0.5 * 10 ** -decimals + 1e-9
    for s in source_numbers:
        for power in (-9, -6, -3, 0, 3, 6, 9):      # billions, millions, thousands and back
            if abs(float(s) * 10 ** power - float(n)) <= tolerance:
                return True
    return False

def code_checks(brief, extraction, source_text, published):
    """Return a list of problems the code can find on its own."""
    problems = []
    for fact in brief["key_facts"]:
        if not fact["verified"]:
            problems.append(f"Agent A quote not found in source: {fact['quote'][:80]}")
    a_text = " ".join([brief["headline"], brief["summary"]] + [f["claim"] for f in brief["key_facts"]])
    source_numbers = numbers_in(source_text + " " + published)
    for n in sorted(numbers_in(a_text) - source_numbers):
        if not matches_rounded(n, source_numbers):
            problems.append(f"Number in brief not found in source: {n}")
    for fact in extraction.key_facts:
        if not quote_found(fact.quote, source_text):
            problems.append(f"Agent B quote not found in source: {fact.quote[:80]}")
    return problems


# ---------- The judge: only called when something disagrees ----------

class Verdict(BaseModel):
    final_tier: Literal["material", "worth_a_look", "noise"]
    brief_is_faithful: bool         # does every claim in the brief match the source?
    problems: list[str]             # concrete errors in the brief, empty if none
    explanation: str


def judge(item, company, text, result, extraction, issues):
    prompt = f"""You are the judge in a two-analyst review for a long-term equity fund. Two independent agents read the
same source and disagreed, or a code check failed. Decide using ONLY the source.

{RUBRIC}

Company: {company['name']}. Thesis: {company.get('thesis', '')}

Agent A tier: {result['tier']}. Agent A brief: {result['brief']}

Agent B tier: {extraction.tier}. Agent B facts: {[f.model_dump() for f in extraction.key_facts]}

Issues found: {issues}

<source>
{text}
</source>

Choose the correct tier, say whether Agent A's brief is faithful to the source, and list any concrete
errors in it (wrong numbers, claims not in the source, important facts misstated). A different but
equivalent wording of a number (2.6 billion vs 2,622 million) is not an error."""
    return ask_model("judge", prompt, Verdict)


# ---------- The run ----------

def log_row(row):
    new_file = not os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row))
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def main(limit):
    companies = {c["name"]: c for c in load_watchlist()}
    results = load_json(BRIEFS_FILE, {})
    todo = [r for r in results.values() if "brief" in r and "check" not in r][:limit]
    print(f"{len(todo)} briefs to check")

    for n, r in enumerate(todo, 1):
        item, company = r["item"], companies[r["item"]["company"]]
        try:
            text, _ = get_text(item)
            extraction = agent_b(item, company, text)
            issues = code_checks(r["brief"], extraction, text, item["published"])
            if extraction.tier != r["tier"]:
                issues.append(f"Tier disagreement: A said {r['tier']}, B said {extraction.tier}")
            check = {"agent_b_tier": extraction.tier, "issues": issues, "judge_called": bool(issues)}
            if issues:
                v = judge(item, company, text, r, extraction, issues)
                check.update(final_tier=v.final_tier, faithful=v.brief_is_faithful,
                             problems=v.problems, explanation=v.explanation)
            else:
                check.update(final_tier=r["tier"], faithful=True, problems=[], explanation="A and B agree")
        except Exception as error:
            print(f"  [{n}] failed: {item['title'][:60]} ({error})")
            continue
        r["check"] = check
        save_json(BRIEFS_FILE, results)
        log_row({"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                 "company": item["company"], "source": item["source"], "title": item["title"][:100],
                 "tier_a": r["tier"], "tier_b": extraction.tier, "issues": len(issues),
                 "judge_called": check["judge_called"], "final_tier": check["final_tier"],
                 "faithful": check["faithful"]})
        mark = "agree" if not issues else ("judge: OK" if check["faithful"] else "judge: FLAGGED")
        print(f"  [{n}] {mark:15} {item['company']}: {item['title'][:60]}")

    checked = [r["check"] for r in results.values() if "check" in r]
    if checked:
        agree = sum(not c["judge_called"] for c in checked)
        flagged = sum(not c["faithful"] for c in checked)
        print(f"\n{len(checked)} briefs checked. A and B agreed on {agree} ({agree / len(checked):.0%}). "
              f"Judge called {len(checked) - agree} times, flagged {flagged} briefs as not faithful.")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)