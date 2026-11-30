import json

def load_watchlist(path="watchlist.json"):
    """Read the watchlist file and return the list of companies."""
    with open(path, encoding="utf-8") as f:   # utf-8 so Hebrew reads correctly
        data = json.load(f)                     # turns JSON text into Python lists and dicts
    return data["companies"]

def describe(company):
    listings = ", ".join(company["listed_on"])
    return f"{company['name']} ({company['sector']}), listed on {listings}"

def by_sector(companies):
    groups = {}                        # step 1: empty dictionary
    for company in companies:          # step 2: one company at a time
        sector = company["sector"]
        if sector not in groups:       # step 3: new sector? start an empty list
            groups[sector] = []
        groups[sector].append(company["name"])   # step 4: add the name
    return groups                      # step 5

if __name__ == "__main__":
    companies = load_watchlist()
    print(f"Watching {len(companies)} companies:")
    for c in companies:
        print("-", describe(c))
        print("    search terms:", " | ".join(c["search_terms"]))

    us_listed = [c["name"] for c in companies if "NASDAQ" in c["listed_on"] or "NYSE" in c["listed_on"]]
    print("US-listed, so we can pull SEC filings:", ", ".join(us_listed))
    print()
    for sector, names in by_sector(companies).items():
        print(f"{sector}: {', '.join(names)}")