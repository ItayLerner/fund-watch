"""Lesson 7: measure Noked Watch against your own judgment, and test whether the judge catches errors.

python measure.py pick 20    -> picks 20 items for you to label (golden/to_label.json)
python measure.py score      -> compares your labels with the system's tiers
python measure.py plant 10   -> plants an error in 10 good briefs and checks whether the judge catches it
"""
import copy
import os
import random
import re
import sys

from brief import get_text, load_json, save_json
from check import agent_b, judge
from watchlist import load_watchlist

BRIEFS_FILE = "briefs.json"
LABEL_FILE = os.path.join("golden", "to_label.json")
TIERS = ["material", "worth_a_look", "noise"]


def system_tier(r):
    """What the system finally decided: the judge's tier if it ran, otherwise the item's tier."""
    return r.get("check", {}).get("final_tier", r["tier"])


# ---------- 1. Pick items for you to label ----------

def pick(n):
    results = load_json(BRIEFS_FILE, {})
    random.seed(7)                                   # same seed -> same picks, so the test is repeatable
    picks = []
    sizes = {"material": n - 2 * (n // 3), "worth_a_look": n // 3, "noise": n // 3}
    for tier in TIERS:                               # a mix of all three tiers, including noise
        pool = [r for r in results.values() if system_tier(r) == tier]
        picks += random.sample(pool, min(len(pool), sizes[tier]))
    random.shuffle(picks)
    rows = [{"id": r["item"]["id"], "company": r["item"]["company"], "source": r["item"]["source"],
             "published": r["item"]["published"], "title": r["item"]["title"], "url": r["item"]["url"],
             "my_tier": "", "my_note": ""} for r in picks[:n]]
    os.makedirs("golden", exist_ok=True)
    save_json(LABEL_FILE, rows)
    print(f"{len(rows)} items saved to {LABEL_FILE}. Fill in my_tier for each one: material, worth_a_look or noise.")


# ---------- 2. Score: your labels vs the system ----------

def score():
    results = load_json(BRIEFS_FILE, {})
    rows = [row for row in load_json(LABEL_FILE, []) if row["my_tier"] in TIERS]
    if not rows:
        print(f"No labels yet. Fill in my_tier in {LABEL_FILE} first.")
        return
    table = {mine: {sys_: 0 for sys_ in TIERS} for mine in TIERS}
    misses = []
    for row in rows:
        sys_ = system_tier(results[row["id"]])
        table[row["my_tier"]][sys_] += 1
        if sys_ != row["my_tier"]:
            misses.append((row, sys_))

    agree = len(rows) - len(misses)
    print(f"\nYou and Noked Watch agree on {agree} of {len(rows)} items ({agree / len(rows):.0%}).\n")
    print(f"{'you said':14}" + "".join(f"{'system: ' + t:22}" for t in TIERS))
    for mine in TIERS:
        print(f"{mine:14}" + "".join(f"{table[mine][t]:<22}" for t in TIERS))

    important = [row for row in rows if row["my_tier"] != "noise"]
    dropped = [row for row, sys_ in misses if row["my_tier"] != "noise" and sys_ == "noise"]
    if important:
        print(f"\nOf {len(important)} items you think matter, the system threw away {len(dropped)} as noise.")
    print("\nWhere you disagree:")
    for row, sys_ in misses:
        print(f"  you: {row['my_tier']:12} system: {sys_:12} {row['company']}: {row['title'][:60]}")


# ---------- 3. Planted errors: does the judge catch a brief that's wrong? ----------

def plant_error(brief):
    """Return a copy of the brief with one deliberate error, and what kind of error it is."""
    b = copy.deepcopy(brief)
    m = re.search(r"\d[\d,]*(?:\.\d+)?", b["summary"])
    if m and len(m.group().replace(",", "")) >= 2:
        wrong = f"{float(m.group().replace(',', '')) * 1.5:g}"
        b["summary"] = b["summary"].replace(m.group(), wrong, 1)
        return b, f"changed {m.group()} to {wrong}"
    b["summary"] += " Management also announced a NIS 500 million share buyback."
    return b, "invented a share buyback"


def plant(n):
    results = load_json(BRIEFS_FILE, {})
    companies = {c["name"]: c for c in load_watchlist()}
    good = [r for r in results.values()
            if r.get("check", {}).get("faithful") and system_tier(r) != "noise"]   # good briefs that matter
    random.seed(11)
    caught = 0
    sample = random.sample(good, min(n, len(good)))
    for k, r in enumerate(sample, 1):
        item, company = r["item"], companies[r["item"]["company"]]
        text, _ = get_text(item)
        bad_brief, what = plant_error(r["brief"])
        extraction = agent_b(item, company, text)
        bad = dict(r, brief=bad_brief)
        v = judge(item, company, text, bad, extraction, ["Routine spot check of this brief"])
        caught += not v.brief_is_faithful
        print(f"  [{k}] {'CAUGHT' if not v.brief_is_faithful else 'missed':7} ({what}) {item['title'][:55]}")
    print(f"\nThe judge caught {caught} of {len(sample)} planted errors.")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "score"
    if command == "pick":
        pick(int(sys.argv[2]) if len(sys.argv) > 2 else 20)
    elif command == "plant":
        plant(int(sys.argv[2]) if len(sys.argv) > 2 else 10)
    else:
        score()