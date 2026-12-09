"""Lesson 9: send recent briefs back through the pipeline, so they get the full text and the new style."""
import sys
from datetime import datetime, timezone

from brief import load_json, save_json
from digest import final_tier, parse_date

days = int(sys.argv[1]) if len(sys.argv) > 1 else 7        # python rebrief.py 14 -> the last two weeks
results = load_json("briefs.json", {})
items = load_json("new_items.json", [])
cutoff = datetime.now(timezone.utc).timestamp() - days * 86400

redo = [key for key, r in results.items()
        if "brief" in r and final_tier(r) != "noise"
        and parse_date(r["item"]["published"]).timestamp() >= cutoff]
waiting = {it["id"] for it in items}
for key in redo:
    if key not in waiting:
        items.append(results[key]["item"])   # back in the queue: collect.py keeps unbriefed items
    del results[key]                         # forget the old brief, so brief.py writes a new one

save_json("briefs.json", results)
save_json("new_items.json", items)
print(f"{len(redo)} briefs from the last {days} days sent back for a rewrite. "
      f"Commit and push now; each workflow run rewrites up to 100.")
