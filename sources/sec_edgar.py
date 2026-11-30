"""Source plug-in: SEC EDGAR filings, for companies listed in the US."""
import os
import requests

US_EXCHANGES = {"NASDAQ", "NYSE"}
FORMS = {"10-K", "10-Q", "8-K", "20-F", "6-K"}   # annual, quarterly and event reports
MAX_FILINGS = 10


def headers():
    # SEC asks every script to say who it is. The email comes from .env, never from the code.
    return {"User-Agent": os.environ["SEC_USER_AGENT"]}


_cik_cache = {}

def find_cik(ticker):
    """Look up the SEC's id number (CIK) for a US ticker such as NVMI."""
    if not _cik_cache:
        data = requests.get("https://www.sec.gov/files/company_tickers.json",
                            headers=headers(), timeout=30).json()
        for row in data.values():
            _cik_cache[row["ticker"]] = row["cik_str"]
    return _cik_cache.get(ticker)


def fetch(company):
    """Return recent SEC filings for one company (empty list if it isn't US-listed)."""
    us = [ex for ex in company["listed_on"] if ex in US_EXCHANGES]
    if not us:
        return []
    ticker = company["symbols"][us[0]]
    cik = find_cik(ticker)
    if cik is None:
        print(f"  SEC: no CIK found for {ticker}")
        return []

    url = f"https://data.sec.gov/submissions/CIK{cik:010d}.json"
    recent = requests.get(url, headers=headers(), timeout=30).json()["filings"]["recent"]

    items = []
    for i in range(len(recent["form"])):
        form = recent["form"][i]
        if form not in FORMS:
            continue
        accession = recent["accessionNumber"][i]
        doc = recent["primaryDocument"][i]
        description = recent["primaryDocDescription"][i]
        title = f"{form}: {description}" if description and description != form else form
        items.append({
            "id": accession,                           # SEC's own unique filing number
            "company": company["name"],
            "source": "SEC EDGAR",
            "publisher": "SEC",
            "title": title,
            "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{doc}",
            "published": recent["filingDate"][i],
            "language": "en",
        })
        if len(items) == MAX_FILINGS:
            break
    return items