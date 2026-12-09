import json, re
import requests, trafilatura
from urllib.parse import urljoin
from googlenewsdecoder import gnewsdecoder

url = "https://mayafiles.tase.co.il/rhtm/1785001-1786000/H1785266.htm"
page = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
links = re.findall(r'href=["\']?([^"\'\s>]+?\.pdf)', page.text, flags=re.I)
print("MAYA links found:", links)
for link in links:
    pdf_url = urljoin(url, link)
    r = requests.get(pdf_url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
    print(" ", pdf_url, r.status_code, r.headers.get("content-type"), r.content[:60])

with open("briefs.json", encoding="utf-8") as f:
    news = [r["item"] for r in json.load(f).values() if r["item"]["source"] == "Google News"][-3:]
for item in news:
    decoded = gnewsdecoder(item["url"], interval=1)
    print("\nNEWS", item["title"][:50], "\n  decoder:", decoded)
    if decoded.get("decoded_url"):
        html = trafilatura.fetch_url(decoded["decoded_url"])
        print("  downloaded:", html is not None, "| article length:", len(trafilatura.extract(html) or "") if html else 0)