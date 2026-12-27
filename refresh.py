"""Refresh site/data.json from free public sources. Standard library only, no keys.
Each source is independent: if one fails, its last good values (and their dates) stay."""
import csv, datetime as dt, email.utils, html, io, json, re, sys, urllib.request, xml.etree.ElementTree as ET

PATH = "site/data.json"
UA = {"User-Agent": "market-dashboard/1.0 (personal feed reader)"}
now = dt.datetime.now(dt.timezone.utc)
D = json.load(open(PATH, encoding="utf-8"))
Q = {q["n"]: q for q in D["quotes"]}
status = {}

def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
        return r.read()

def nice(d):
    return f"{d.day} {d:%b}"

def put(name, series, src, url):
    """series: [(date, value)] oldest first. Sets last, day and week change."""
    if name not in Q or not series:
        return
    d, v = series[-1]
    prev = series[-2][1] if len(series) > 1 else None
    week = next((x for t, x in reversed(series) if (d - t).days >= 7), None)
    pct = lambda a: round((v / a - 1) * 100, 2) if a else None
    Q[name].update(v=v, d=pct(prev), w=pct(week), date=nice(d), iso=d.isoformat(), src=src, url=url)

def newer(name, d):
    return d.isoformat() >= Q.get(name, {}).get("iso", D.get("seed", "2026-12-24"))

def fx():
    start = (now - dt.timedelta(days=35)).date()
    j = json.loads(get(f"https://api.frankfurter.dev/v1/{start}..?base=USD&symbols=INR,EUR,GBP,JPY"))
    days = sorted(j["rates"].items())
    day = lambda k: dt.date.fromisoformat(k)
    for name, c, inv in [("USD/INR", "INR", 0), ("EUR/USD", "EUR", 1), ("GBP/USD", "GBP", 1), ("USD/JPY", "JPY", 0)]:
        put(name, [(day(k), 1 / r[c] if inv else r[c]) for k, r in days], "ECB rates, Frankfurter", "https://frankfurter.dev")
    D["inr"] = [[k[5:], r["INR"]] for k, r in days]

def fred():
    start = (now - dt.timedelta(days=30)).date()
    ids = {"SP500": "S&P 500", "DJIA": "Dow Jones", "NASDAQCOM": "Nasdaq", "VIXCLS": "VIX", "NIKKEI225": "Nikkei 225",
           "DCOILBRENTEU": "Brent crude", "DCOILWTICO": "WTI crude", "DGS3MO": "3M", "DGS2": "2Y", "DGS5": "5Y", "DGS10": "10Y", "DGS30": "30Y"}
    done = 0
    for sid, name in ids.items():
        try:
            rows = list(csv.reader(io.StringIO(get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}&cosd={start}").decode())))[1:]
            s = [(dt.date.fromisoformat(a), float(b)) for a, b in rows if b not in (".", "")]
            url = f"https://fred.stlouisfed.org/series/{sid}"
            if sid.startswith("DGS"):
                D["yields"] = [y for y in D["yields"] if not (y["c"] == "US" and y["n"] == name)] + [
                    dict(n=name, v=s[-1][1], bp=round((s[-1][1] - s[-2][1]) * 100, 1), c="US", src="FRED", url=url)]
            elif newer(name, s[-1][0]):
                put(name, s, "FRED", url)
            done += 1
        except Exception as e:
            print("  fred", sid, e)
    if not done:
        raise RuntimeError("no series")

def nse():
    names = {"Nifty 50": "Nifty 50", "Nifty Bank": "Bank Nifty", "NIFTY Midcap 150": "Midcap 150", "NIFTY Smallcap 250": "Smallcap 250", "India VIX": "India VIX"}
    names = {k.lower(): v for k, v in names.items()}
    day, err = (now + dt.timedelta(hours=5.5)).date(), None
    for back in range(6):
        d = day - dt.timedelta(days=back)
        try:
            text = get(f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv").decode("utf-8-sig")
        except Exception as e:
            err = e
            continue
        for r in csv.DictReader(io.StringIO(text)):
            n = names.get(r["Index Name"].strip().lower())
            if n and newer(n, d):
                Q[n].update(v=float(r["Closing Index Value"]), d=float(r["Change(%)"]), w=None, date=nice(d), iso=d.isoformat(), src="NSE", url="https://www.nseindia.com/all-reports")
        return
    raise err

def metals():
    for sym, name in [("XAU", "Gold"), ("XAG", "Silver"), ("BTC", "Bitcoin")]:
        v = float(json.loads(get(f"https://api.gold-api.com/price/{sym}"))["price"])
        hist = D.setdefault("hist", {}).setdefault(name, {})
        hist[now.date().isoformat()] = v
        for k in sorted(hist)[:-12]:
            del hist[k]
        put(name, [(dt.date.fromisoformat(k), x) for k, x in sorted(hist.items())], "gold-api.com", "https://gold-api.com")

FEEDS = [("RBI", "https://www.rbi.org.in/pressreleases_rss.xml", "Rates & bonds"),
         ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_monetary.xml", "Rates & bonds"),
         ("ECB", "https://www.ecb.europa.eu/rss/press.html", "Rates & bonds"),
         ("SEBI", "https://www.sebi.gov.in/sebirss.xml", "Mutual funds"),
         ("Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "India"),
         ("Economic Times", "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms", "India"),
         ("Mint", "https://www.livemint.com/rss/markets", "India"),
         ("Mint", "https://www.livemint.com/rss/economy", "India"),
         ("BusinessLine", "https://www.thehindubusinessline.com/markets/feeder/default.rss", "India"),
         ("CNBC", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258", "US & global"),
         ("CNBC", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", "US & global"),
         ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", "US & global"),
         ("Guardian", "https://www.theguardian.com/business/economics/rss", "US & global"),
         ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "World")]
RATES = r"repo rate|rate (hike|cut|rise|decision|hold)|interest rates?|\bmpc\b|\bfomc\b|federal reserve|\bfed\b|\becb\b|bank of (japan|england)|monetary policy|bond|yield|treasur(y|ies)|g-sec|gilt|inflation|\bcpi\b|\bwpi\b|liquidity"
FUNDS = r"mutual fund|\bsip\b|\bamfi\b|\bnfo\b|\bamc\b|fund house|asset management"
COMM = r"crude|\boil\b|brent|opec|\bgold\b|silver|copper|rupee|dollar index|forex|bitcoin|natural gas"
BIG = r"\brbi\b.*(rate|repo|policy|liquidity)|\bmpc\b|\bfomc\b|fed (raises|cuts|holds|minutes|hikes)|rate (hike|cut|decision)|sensex|nifty|\bgdp\b|\bcpi\b|inflation|tariff|sanction|ceasefire|opec|budget|crash|plunge|surge|record (high|low)|\bfiis?\b|\bsebi\b"
MKT = r"oil|trade|econom|tariff|sanction|market|war|attack|ceasefire|election|china|opec|bank|energy|export"
JUNK = r"horoscope|stocks? to (buy|watch)|share price (target|today|live)|target price|multibagger|buy or sell|live updates|photos?:|quiz|recipe|cricket|football|celebrit|auction of|money market operations|penalty on|week ahead for your|personal finance|how to"
clean = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()
words = lambda s: {w for w in re.findall(r"[a-z0-9]{3,}", s.lower())} - {"the", "and", "for", "with", "from", "after", "says", "that", "amid", "over"}

def parse(xml, src, tag):
    out = []
    for it in [e for e in ET.fromstring(xml).iter() if e.tag.split("}")[-1] in ("item", "entry")][:40]:
        f = {}
        for c in it:
            f.setdefault(c.tag.split("}")[-1], c.text or c.get("href") or "")
        h, u = clean(f.get("title")), (f.get("link") or "").strip().replace("http://", "https://", 1)
        when = f.get("pubDate") or f.get("date") or f.get("published") or f.get("updated") or ""
        try:
            t = email.utils.parsedate_to_datetime(when)
        except Exception:
            try:
                t = dt.datetime.fromisoformat(when.strip().replace("Z", "+00:00"))
            except Exception:
                continue
        t = t.replace(tzinfo=t.tzinfo or dt.timezone(dt.timedelta(hours=5.5)))
        if not h or not u.startswith("https://") or t > now + dt.timedelta(hours=1):
            continue
        b = clean(f.get("description") or f.get("summary"))
        b = b if len(b) <= 320 else b[:320].rsplit(" ", 1)[0] + "…"
        low = h.lower()
        if re.search(JUNK, low) or (tag == "World" and not re.search(MKT, low)):
            continue
        g = "Mutual funds" if re.search(FUNDS, low) else "Rates & bonds" if re.search(RATES, low) else "Commodities & FX" if re.search(COMM, low) else "US & global" if tag == "World" else tag
        if tag == "Mutual funds" and g == tag and not re.search(FUNDS, low):
            g = "India"
        out.append(dict(tag=g, h=h, b="" if b == h else b, src=src, url=u, t=t))
    return out

def news():
    items, seen, keep, count = [], set(), [], {}
    for src, url, tag in FEEDS:
        try:
            got = parse(get(url), src, tag)
            items += got
            status[f"{src} {tag}"] = len(got)
        except Exception as e:
            status[f"{src} {tag}"] = str(e)[:80]
    items = [i for i in items if (now - i["t"]).days < (7 if i["tag"] in ("Rates & bonds", "Mutual funds") else 3)]
    if len(items) < 8:
        raise RuntimeError("too few stories")
    for i in items:
        w = words(i["h"])
        i["w"] = w
        i["echo"] = sum(1 for j in items if j["src"] != i["src"] and len(w & words(j["h"])) >= 4)
        official = i["src"] in ("RBI", "Federal Reserve", "ECB", "SEBI")
        age = (now - i["t"]).total_seconds() / 3600
        i["score"] = 3 * bool(re.search(BIG, i["h"].lower())) + min(i["echo"], 3) + 1.5 * official + (i["tag"] in ("India", "Rates & bonds")) - age / 18
    for i in sorted(items, key=lambda x: -x["score"]):
        if i["url"] in seen or count.get(i["tag"], 0) >= 12 or any(len(i["w"] & k["w"]) >= max(3, .5 * min(len(i["w"]), len(k["w"]))) for k in keep):
            continue
        seen.add(i["url"])
        count[i["tag"]] = count.get(i["tag"], 0) + 1
        keep.append(i)
    D["news"] = [dict(imp=3 if n < 4 else 2 if n < 12 else 1, tag=i["tag"], date=i["t"].astimezone(dt.timezone(dt.timedelta(hours=5.5))).isoformat(timespec="minutes"),
                      h=i["h"], b=i["b"], why="", src=i["src"], url=i["url"]) for n, i in enumerate(keep)]
    # The headline line follows the news once code writes it, so it can never go stale.
    D["lead"] = keep[0]["h"]
    D.pop("leadAt", None)

if __name__ == "__main__":
    for f in (fx, fred, nse, metals, news):
        try:
            f()
            status[f.__name__] = "ok"
        except Exception as e:
            status[f.__name__] = f"failed: {e}"[:120]
    for k, v in status.items():
        print(f"{k}: {v}")
    if all(str(status[f]).startswith("failed") for f in ("fx", "fred", "nse", "metals", "news")):
        sys.exit("every source failed; data.json left as it was")
    D["at"] = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    json.dump(D, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
