"""Refresh site/data.json from free public sources. Standard library only, no keys.
Each source is independent: if one fails, its last good values (and their dates) stay."""
import csv, datetime as dt, email.utils, html, io, json, re, sys, urllib.error, urllib.request, xml.etree.ElementTree as ET, zipfile

PATH = "site/data.json"
UA = {"User-Agent": "market-dashboard/1.0 (personal feed reader)"}
now = dt.datetime.now(dt.timezone.utc)
D = json.load(open(PATH, encoding="utf-8"))
Q = {q["n"]: q for q in D["quotes"]}
status = {}

def get(url, headers=UA):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=15) as r:
        return r.read()

def nice(d):
    return f"{d.day} {d:%b}"

def put(name, series, src, url):
    """series: [(date, value)] oldest first. Sets last, day and week change."""
    if name not in Q or not series:
        return
    d, v = series[-1]
    prev = series[-2][1] if len(series) > 1 else None
    monday = d - dt.timedelta(days=d.weekday())
    week = next((x for t, x in reversed(series) if t < monday), None)  # change since last week's close
    pct = lambda a: round((v / a - 1) * 100, 2) if a else None
    Q[name].update(v=round(v, 4), d=pct(prev), w=pct(week), date=nice(d), iso=d.isoformat(), src=src, url=url)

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
    ids = {"SP500": "S&P 500", "DJIA": "Dow Jones", "NASDAQCOM": "Nasdaq", "VIXCLS": "VIX", "NIKKEI225": "Nikkei 225", "DCOILBRENTEU": "Brent crude", "DCOILWTICO": "WTI crude"}
    # FRED stalls on a custom User-Agent, so this one call uses Python's own.
    raw = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(ids)}&cosd={start}", {})
    if raw[:2] == b"PK":  # series with different calendars come back as a zip, one file per calendar
        z = zipfile.ZipFile(io.BytesIO(raw))
        texts = [z.read(n).decode() for n in z.namelist() if n.endswith(".csv")]
    else:
        texts = [raw.decode()]
    rows = [r for t in texts for r in csv.DictReader(io.StringIO(t)) if r.get("observation_date")]
    data = {k: [] for k in ids}
    for r in rows:
        d = dt.date.fromisoformat(r["observation_date"])
        if d >= start:
            for k in ids:
                if r.get(k) not in (None, "", "."):
                    data[k].append((d, float(r[k])))
    for k, name in ids.items():
        if data[k] and newer(name, data[k][-1][0]):
            put(name, data[k], "FRED", f"https://fred.stlouisfed.org/series/{k}")

def cboe():
    for sym, name in [("SPX", "S&P 500"), ("VIX", "VIX")]:
        url = f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{sym}_History.csv"
        rows = [r.split(",") for r in get(url).decode().strip().splitlines()[-15:]]
        s = [(dt.datetime.strptime(r[0], "%m/%d/%Y").date(), float(r[-1])) for r in rows]
        if newer(name, s[-1][0]):
            put(name, s, "Cboe", "https://www.cboe.com/us/indices/")

def treasury():
    base = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    rows = []
    for y in (now.year, now.year - 1):  # early January needs last year's file for the change
        if len(rows) < 2:
            rows += csv.DictReader(io.StringIO(get(f"{base}daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv").decode()))
    new = [dict(n=n, v=float(rows[0][c]), bp=round((float(rows[0][c]) - float(rows[1][c])) * 100, 1), c="US", date=dt.datetime.strptime(rows[0]["Date"], "%m/%d/%Y").strftime("%-d %b"), src="US Treasury", url=base + "TextView?type=daily_treasury_yield_curve")
           for n, c in [("3M", "3 Mo"), ("2Y", "2 Yr"), ("5Y", "5 Yr"), ("10Y", "10 Yr"), ("30Y", "30 Yr")]]
    D["yields"] = [y for y in D["yields"] if y["c"] != "US"] + new

def flows():
    r = {x["category"][:3]: x for x in json.loads(get("https://www.nseindia.com/api/fiidiiTradeReact"))}
    d = nice(dt.datetime.strptime(r["DII"]["date"], "%d-%b-%Y"))
    D["flows"] = ([f for f in D["flows"] if f[0] != d] + [[d, float(r["FII"]["netValue"]), float(r["DII"]["netValue"])]])[-5:]

def nse():
    names = {"Nifty 50": "Nifty 50", "Nifty Bank": "Bank Nifty", "NIFTY Midcap 150": "Midcap 150", "NIFTY Smallcap 250": "Smallcap 250", "India VIX": "India VIX"}
    names = {k.lower(): v for k, v in names.items()}
    def closes(day, tries):
        err = None
        for back in range(tries):
            d = day - dt.timedelta(days=back)
            try:
                text = get(f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d:%d%m%Y}.csv").decode("utf-8-sig")
            except urllib.error.HTTPError as e:  # no file on a holiday
                err = e
                continue
            return d, {names[r["Index Name"].strip().lower()]: r for r in csv.DictReader(io.StringIO(text)) if r["Index Name"].strip().lower() in names}
        raise err
    d, last = closes((now + dt.timedelta(hours=5.5)).date(), 7)
    _, prev = closes(d - dt.timedelta(days=d.weekday() + 3), 5)
    for n, r in last.items():
        if newer(n, d):
            v, p = float(r["Closing Index Value"]), prev.get(n)
            Q[n].update(v=v, d=float(r["Change(%)"]), w=round((v / float(p["Closing Index Value"]) - 1) * 100, 2) if p else None, date=nice(d), iso=d.isoformat(), src="NSE", url="https://www.nseindia.com/all-reports")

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
         ("Economic Times", "https://economictimes.indiatimes.com/mf/rssfeeds/359241701.cms", "Mutual funds"),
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
ABROAD = r"wall street|nikkei|us (stock )?markets?\b|us stocks|\btrump\b|em stocks|asian (stocks|markets|shares)|european (stocks|shares)|s&p 500|nasdaq"
RATES = r"repo rate|rate (hike|cut|rise|decision|hold)|interest rates?|\bmpc\b|\bfomc\b|federal reserve|\bfed\b|\becb\b|\bboj\b|bank of (japan|england)|monetary policy|\bbonds?\b|bond yields?|treasury yields?|treasuries|g-secs?|\bgilts?\b|inflation|\bcpi\b|\bwpi\b|\bpce\b|banking (system )?liquidity|\brbi\b"
FUNDS = r"mutual funds?|\bsips?\b|\bamfi\b|\bnfos?\b|\bamcs?\b|fund house|equity funds?|debt funds?|\betfs?\b"
COMM = r"crude|\boil\b|brent|opec|gold (price|demand|import|reserve|rebound|rise|fall|steady)|\bgold\b.*(ounce|\$)|silver price|copper|\brupee\b|dollar index|forex|bitcoin|natural gas|hormuz"
BIG = r"\brbi\b.*(rate|repo|policy|liquidity|bulletin)|\bmpc\b|\bfomc\b|\bfed\b|rate (hike|cut|decision)|sensex|nifty (ends|falls|rises|drops|jumps|slips|closes)|\bgdp\b|\bcpi\b|inflation|tariffs?|sanctions?|ceasefire|hormuz|\bopec\b|trade (deal|truce|pact)|\bfta\b|\bfpis?\b|\bfiis?\b|union budget|forex reserves|wall street|s&p 500|bond yields?|fiscal deficit"
MKT = r"\b(oil|trade|econom\w*|tariffs?|sanctions?|markets?|ceasefire|china|opec|banks?|energy|exports?|hormuz|inflation|jobs|stocks|chips?|fed|recession|debt|tankers?)\b"
JUNK = r"horoscope|stocks? (to|for)\b|penny stocks?|share price|target price|price target|multibagger|buy or sell|prediction|live updates|photos?:|quiz|recipe|cricket|football|pickleball|auction|money market operations|penalty|personal finance|how to|dividend|gold rate|recruitment|do you own|experts? (say|see|pick|forecast|decode)|could outperform|check |top \d+|\d+ (stocks|shares|others|things)|best |worst |vs\.? |statistical supplement|reserve money|scheme for|gmp|draft papers|opinion|what it means for you|in the matter of|appeal no|order in respect|recovery|outlook 20\d\d|20\d\d outlook|may rebound|these \d+|\d+ (other|equity|international|experts|ways|mutual)|among \d+|year-old|annualised|planning your|richest|have you invested|top play|in 20\d\d, says"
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
                try:  # SEBI writes "24 Dec, 2026 +0530"
                    t = dt.datetime.strptime(when.strip(), "%d %b, %Y %z")
                except ValueError:
                    continue
        t = t.replace(tzinfo=t.tzinfo or dt.timezone(dt.timedelta(hours=5.5)))
        if not h or not u.startswith("https://") or t > now + dt.timedelta(hours=1):
            continue
        b = clean(f.get("description") or f.get("summary"))
        b = b if len(b) <= 320 else b[:320].rsplit(" ", 1)[0] + "…"
        low = h.lower()
        if re.search(JUNK, low) or (tag in ("World", "US & global") and not re.search(MKT, low)):
            continue
        g = "Mutual funds" if re.search(FUNDS, low) else "Rates & bonds" if re.search(RATES, low) else "Commodities & FX" if re.search(COMM, low) else "US & global" if tag == "World" or (tag == "India" and re.search(ABROAD, low)) else tag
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
    items = [i for i in items if (now - i["t"]).days < {"Mutual funds": 14, "Rates & bonds": 7, "US & global": 5}.get(i["tag"], 3)]
    if len(items) < 8:
        raise RuntimeError("too few stories")
    for i in items:
        w = words(i["h"])
        i["w"] = w
        i["echo"] = sum(1 for j in items if j["src"] != i["src"] and len(w & words(j["h"])) >= 4)
        official = i["src"] in ("RBI", "Federal Reserve", "ECB", "SEBI")
        age = (now - i["t"]).total_seconds() / 3600
        i["score"] = 3 * bool(re.search(BIG, i["h"].lower())) + min(i["echo"], 3) + 1.5 * official - age / 24
    for i in sorted(items, key=lambda x: -x["score"]):
        if i["url"] in seen or count.get(i["tag"], 0) >= 12 or any(len(i["w"] & k["w"]) >= max(3, .5 * min(len(i["w"]), len(k["w"]))) for k in keep):
            continue
        seen.add(i["url"])
        count[i["tag"]] = count.get(i["tag"], 0) + 1
        keep.append(i)
    # Top list: a fixed mix, India and rates first, at most three from one publisher.
    room, pubs, top = {"India": 3, "Rates & bonds": 3, "US & global": 2, "Commodities & FX": 1, "Mutual funds": 1}, {}, []
    for i in keep:
        if room[i["tag"]] and pubs.get(i["src"], 0) < 3:
            room[i["tag"]] -= 1
            pubs[i["src"]] = pubs.get(i["src"], 0) + 1
            top.append(i)
    order = top + [i for i in keep if i not in top]
    D["news"] = [dict(imp=3 if n < 3 else 2 if n < len(top) else 1, tag=i["tag"], date=i["t"].astimezone(dt.timezone(dt.timedelta(hours=5.5))).isoformat(timespec="minutes"),
                      h=i["h"], b=i["b"], why="", src=i["src"], url=i["url"]) for n, i in enumerate(order)]

def lead():
    """The line at the top of the page, built from the numbers so it cannot go stale."""
    def move(n, label):
        d = Q[n]["d"]
        return f"{label} {'up' if d > 0 else 'down'} {abs(d):.1f}%" if d else f"{label} flat"
    ist = (now + dt.timedelta(hours=5.5)).strftime("%Y-%m-%d %H:%M")
    e = next((e for e in sorted(D["events"], key=lambda e: e["d"] + e["t"]) if e["imp"] > 2 and f"{e['d']} {e['t'] or '23:59'}" >= ist), None)
    D["lead"] = f"{move('Nifty 50', 'Nifty')}, {move('S&P 500', 'S&P 500')}. Rupee {Q['USD/INR']['v']:.2f} to the dollar." + (
        f" Next big event: {e['e']} ({e['k']}), {nice(dt.date.fromisoformat(e['d']))}." if e else "")
    D.pop("leadAt", None)

SOURCES = (fx, fred, cboe, treasury, nse, flows, metals, news)
if __name__ == "__main__":
    for f in SOURCES:
        try:
            f()
            status[f.__name__] = "ok"
        except Exception as e:
            status[f.__name__] = f"failed: {e}"[:120]
    for k, v in status.items():
        print(f"{k}: {v}")
    if all(str(status[f]).startswith("failed") for f in (s.__name__ for s in SOURCES)):
        sys.exit("every source failed; data.json left as it was")
    lead()
    D["at"] = now.isoformat(timespec="seconds").replace("+00:00", "Z")
    for y in D["yields"]:
        if y["c"] == "India":
            y.setdefault("date", "24 Dec")  # typed in by hand: no free source has been found
    json.dump(D, open(PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # A small file for the iPhone widget. Its rows hold about 85 letters, so longer headlines stay on the page.
    ist = (now + dt.timedelta(hours=5.5)).strftime("%Y-%m-%d %H:%M")
    pick = ["Nifty 50", "Sensex", "S&P 500", "USD/INR", "Brent crude", "Gold", "Nasdaq", "Bank Nifty"]
    W = dict(at=D["at"],
             quotes=[{k: Q[n].get(k) for k in ("n", "g", "v", "d", "date", "dp", "unit", "live")} for n in pick],
             yields=[dict(c=y["c"], v=y["v"], date=y.get("date", ""), url=y["url"]) for y in D["yields"] if y["n"] == "10Y"],
             news=[{k: n[k] for k in ("h", "src", "url", "date")} for n in D["news"] if len(n["h"]) <= 85][:10],
             next=[{k: e[k] for k in ("d", "t", "k", "e")} for e in sorted(D["events"], key=lambda e: e["d"] + e["t"]) if f"{e['d']} {e['t'] or '23:59'}" >= ist and e["imp"] > 1][:12])
    json.dump(W, open("site/widget.json", "w", encoding="utf-8"), ensure_ascii=False)
