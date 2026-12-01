"""Source plug-in: Maya, the Tel Aviv Stock Exchange's company reports site."""
import requests

API_URL = "https://maya.tase.co.il/api/v1/reports/companies"
REPORT_URL = "https://maya.tase.co.il/he/reports/{id}"   # check this format by opening one link
MAX_REPORTS = 10
HEADERS = {"User-Agent": "noked-watch/0.1 (personal project)",
           "Accept": "application/json"}


def fetch(company):
    """Return recent Maya reports for one company (empty list if it has no maya_id)."""
    maya_id = company.get("maya_id")
    if maya_id is None:
        return []

    response = requests.post(API_URL,
                             json={"companyId": maya_id, "limit": MAX_REPORTS, "offset": 0},
                             headers=HEADERS, timeout=30)
    response.raise_for_status()   # stop with a clear error if Maya says no (for example 403)

    items = []
    for report in response.json():
        items.append({
            "id": f"maya-{report['id']}",          # prefix so it can never clash with other sources
            "company": company["name"],
            "source": "Maya",
            "publisher": "TASE",
            "title": report["title"],
            "url": REPORT_URL.format(id=report["id"]),
            "published": report["publishDate"][:10],   # keep just the date, like SEC
            "language": "he",
        })
    return items