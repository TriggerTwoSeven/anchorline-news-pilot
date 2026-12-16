"""Public news + filings. Each item: id, headline, summary, url, source, tickers, published."""
from __future__ import annotations
import re, hashlib, datetime as dt
import xml.etree.ElementTree as ET
import requests

UA = {"User-Agent": "AnchorlinePilotBot/1.0 (paper-trading coursework)"}
TICKER_RE = re.compile(r"\((?:NASDAQ|Nasdaq|NYSE|NYSE American|NYSE Arca)\s*[:\-]\s*([A-Z]{1,5}(?:\.[A-Z])?)\)")
_cik_map = {}


def _id(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


def alpaca_news(broker, since_iso):
    out = []
    for n in broker.news(since_iso):
        syms = [s for s in n.get("symbols", []) if "/" not in s and "." not in s][:3]
        if not syms:
            continue
        out.append({
            "id": "alp-%s" % n["id"], "headline": n.get("headline", ""),
            "summary": (n.get("summary") or "")[:600], "url": n.get("url", ""),
            "source": "alpaca:" + (n.get("source") or "unknown").lower(),
            "tickers": syms, "published": n.get("created_at", ""),
        })
    return out


def _cik_to_ticker():
    if not _cik_map:
        j = requests.get("https://www.sec.gov/files/company_tickers.json", headers=UA, timeout=30).json()
        for v in j.values():
            _cik_map[int(v["cik_str"])] = v["ticker"]
    return _cik_map


def sec_8k():
    url = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&company=&dateb=&owner=include&start=0&count=100&output=atom"
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(r.content)
    cmap = _cik_to_ticker()
    out = []
    for e in root.findall("a:entry", ns):
        title = e.findtext("a:title", "", ns)
        m = re.search(r"\((\d{10})\)", title)
        if not m or "(Filer)" not in title:
            continue
        tk = cmap.get(int(m.group(1)))
        if not tk:
            continue
        link = e.find("a:link", ns)
        href = link.get("href") if link is not None else ""
        summ = re.sub(r"<[^>]+>", " ", e.findtext("a:summary", "", ns))
        out.append({
            "id": "sec-" + _id(href), "headline": title.split(" (")[0],
            "summary": re.sub(r"\s+", " ", summ)[:600], "url": href,
            "source": "sec:8-k", "tickers": [tk],
            "published": e.findtext("a:updated", "", ns),
        })
    return out


def rss(url, name):
    r = requests.get(url, headers=UA, timeout=30)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter("item"):
        title = it.findtext("title", "")
        desc = re.sub(r"<[^>]+>", " ", it.findtext("description", "") or "")
        tks = list(dict.fromkeys(TICKER_RE.findall(title + " " + desc)))[:3]
        if not tks:
            continue
        link = it.findtext("link", "")
        pub = it.findtext("pubDate", "")
        try:
            pub = dt.datetime.strptime(pub, "%a, %d %b %Y %H:%M:%S %Z").strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            pub = ""
        out.append({"id": "rss-" + _id(link), "headline": title, "summary": re.sub(r"\s+", " ", desc)[:600],
                    "url": link, "source": name, "tickers": tks, "published": pub})
    return out


RSS = {
    "globenewswire": ("https://www.globenewswire.com/RssFeed/orgclass/1/feedTitle/GlobeNewswire%20-%20News%20about%20Public%20Companies", "wire:globenewswire"),
    "prnewswire": ("https://www.prnewswire.com/rss/news-releases-list.rss", "wire:prnewswire"),
}


def fetch_all(broker, cfg, since_iso):
    items, errors = [], []
    for name in cfg["sources"]:
        try:
            if name == "alpaca_news":
                items += alpaca_news(broker, since_iso)
            elif name == "sec_edgar_8k":
                items += sec_8k()
            elif name in RSS:
                items += rss(*RSS[name])
        except Exception as e:  # one dead source must not stop the run
            errors.append("%s: %s" % (name, str(e)[:120]))
    seen, uniq = set(), []
    for it in items:
        if it["id"] not in seen and it["url"]:
            seen.add(it["id"]); uniq.append(it)
    return uniq, errors


KEYWORDS = ("earnings", "guidance", "raises", "acquire", "acquisition", "merger", "fda", "approval",
            "contract", "upgrade", "downgrade", "buyback", "repurchase", "record", "beats", "misses",
            "partnership", "item 2.02", "item 1.01", "item 5.02", "item 8.01")


def heuristic(it, trust):
    t = (it["headline"] + " " + it["summary"]).lower()
    return sum(k in t for k in KEYWORDS) + trust
