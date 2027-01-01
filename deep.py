"""The fuller sources: fund industry (AMFI, SEBI), Indian market depth (NSE), RBI rates and US economic data.
Slow or once-a-day files are fetched only when a newer one is due. The dates sit in D["ran"]."""
import csv, datetime as dt, html, io, json, re, urllib.error, zipfile, email.utils, xml.etree.ElementTree as ET
from common import D, Q, fred_csv, get, newer, nice, now, put, today

IST = dt.timezone(dt.timedelta(hours=5.5))
clean = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(s or "")))).strip()
num = lambda x: float(str(x).replace(",", "") or 0)

def every(hours):
    """Run a source at most once in this many hours. A failed run is tried again next time."""
    def wrap(f):
        def g():
            ran = D.setdefault("ran", {})
            last = ran.get(f.__name__)
            if last and now - dt.datetime.fromisoformat(last) < dt.timedelta(hours=hours, minutes=-10):
                return "not due"
            note = f()
            ran[f.__name__] = now.isoformat()
            return note
        g.__name__ = f.__name__
        return g
    return wrap

# ---- Fund industry ----
if len(D.get("amcs", {}).get("rows", [])) < 30:  # a half-filed quarter: read again now
    D.setdefault("ran", {}).pop("fund_houses", None)
GROUPS = [("debt schemes", "Debt"), ("debt oriented", "Debt"), ("equity schemes", "Equity"), ("equity oriented", "Equity"), ("hybrid schemes", "Hybrid"), ("life cycle", "Life cycle"), ("solution oriented", "Solution"),
          ("index funds", "Index funds"), ("exchange traded", "ETFs"), ("overseas fund", "Overseas FoF"), ("other schemes", "Other"), ("close", "Closed-ended"), ("interval", "Closed-ended")]

def month_file(y, m):
    import xlrd
    b = xlrd.open_workbook(file_contents=get(f"https://portal.amfiindia.com/spages/am{dt.date(y, m, 1):%b}{y}repo.xls".replace(f"am{dt.date(y, m, 1):%b}", f"am{dt.date(y, m, 1):%b}".lower())))
    s, group, closed, cats, total = b.sheet_by_index(0), None, False, [], None
    for r in range(s.nrows):
        v = s.row_values(r)
        name, vals = clean(str(v[1])), v[2:8]
        low = name.lower()
        if not name or low.startswith(("*", "#")):
            continue
        if not all(isinstance(x, float) for x in vals):
            if re.match(r"(close|interval)", low):
                closed = True
            if not closed and not isinstance(vals[2], float):
                group = next((g for k, g in GROUPS if k in low), group)
            continue
        if low.startswith("grand total"):
            total = [round(x, 2) for x in vals]
        elif not low.startswith(("sub total", "total", "fund of funds scheme (domestic)")):
            # Before August 2026 AMFI put index funds, ETFs and overseas funds in one "Other" group.
            g = "Closed-ended" if closed else group if group != "Other" else "ETFs" if "etf" in low else "Overseas FoF" if "overseas" in low else "Index funds"
            cats.append([g, name, round(vals[4], 1), round(vals[5]), int(vals[1]), round(vals[2])])  # group, name, net flow, assets, folios, sales
    nfo, kind, cat = [], None, ""
    n = b.sheet_by_index(1)
    for r in range(n.nrows):
        c, name, k, amt = (n.row_values(r) + [""] * 4)[:4]
        c, name = clean(str(c)), clean(str(name))
        if c and not isinstance(amt, float) and re.search(r"schemes|funds?|etfs", c.lower()) and "ended" not in c.lower():
            kind = c
        if c and name:
            cat = c
        if name and isinstance(amt, float) and not re.match(r"(sub |grand )?total", (c + name).lower()):
            nfo.append([name, cat, round(amt)])
    if not total or len(cats) < 25:
        raise RuntimeError("AMFI file has a new shape")
    return dict(aum=total[5], net=total[4], folios=total[1], cats=cats, nfo=nfo)

@every(6)
def amfi_month():
    """Thirteen months of AMFI's monthly report: flows, assets and what each new fund collected."""
    M, got, bad = D.setdefault("amfi", {}), 0, []
    y, m = today.year, today.month
    for _ in range(13):
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        k = f"{y}-{m:02d}"
        if k in M:
            continue
        try:
            M[k] = month_file(y, m)
            got += 1
        except Exception as e:
            bad.append(f"{k} {e}"[:60])
    for k in sorted(M)[:-13]:
        del M[k]
    if not M:
        raise RuntimeError("; ".join(bad))
    if any(not b.startswith(f"{(today.replace(day=1) - dt.timedelta(days=1)):%Y-%m}") for b in bad):
        raise RuntimeError(f"{len(M)} months held, missing " + "; ".join(bad)[:80])
    return f"ok, {got} new, {len(M)} held"

@every(12)
def fund_houses():
    """Average assets by fund house, latest quarter against the one before, in ₹ crore."""
    api = "https://www.amfiindia.com/api/average-aum-fundwise"
    periods = []
    for fy in json.loads(get(api))["data"][:2]:
        for p in json.loads(get(f"{api}?fyId={fy['id']}"))["data"]["periods"]:
            periods.append((fy["id"], p["id"], p["period"]))
    quarters = [p for p in periods if "-" in p[2]][:3]
    def one(fy, pid):
        j = json.loads(get(f"{api}?strType=Categorywise&fyId={fy}&periodId={pid}&MF_ID=0"))
        return {r["MutualFundName"].strip(): round(num(r["averageAUM"]["average_aum_excluding_domestic_including_overseas"]) / 100) for r in j["data"] if "total" not in r["MutualFundName"].lower()}
    parts = [(one(*q[:2]), q[2]) for q in quarters]
    # Houses file over several days, so a new quarter counts only once nearly all are in.
    full = lambda x, y: len(x) >= max(30, .9 * len(y)) and sum(x.values()) >= .8 * sum(y.values())
    i = 0 if full(parts[0][0], parts[1][0]) else 1
    (a, now_), (b, was) = parts[i], parts[i + 1]
    if len(a) < 30:
        raise RuntimeError("too few fund houses")
    D["amcs"] = dict(period=now_, before=was, rows=sorted(([k.replace(" Mutual Fund", ""), v, b.get(k)] for k, v in a.items() if v), key=lambda r: -r[1]))

def house(name):
    """The fund house that a scheme name starts with."""
    flat, first = name.lower().replace(" ", ""), name.split()[0]
    known = sorted((r[0] for r in D.get("amcs", {}).get("rows", [])), key=len, reverse=True)
    same = [k for k in known if k.lower().split()[0] == first.lower()]
    return next((k for k in known if flat.startswith(k.lower().replace(" ", ""))), None) or (same[0] if len(same) == 1 else "PPFAS" if first.lower() == "parag" else first if len(first) < 5 or not first.isupper() else first.title())

def nfos():
    """Open, coming and recent new funds, from AMFI."""
    old = {n["n"]: n for n in D.get("nfos", [])}
    base, ran = "https://www.amfiindia.com/api/new-fund-offer", D.setdefault("ran", {})
    note = ""
    live = [s for g in json.loads(get(base))["NewFundOffer"] for s in g["items"]]
    names = set()
    for s in live:
        n = clean(s["SchemeName"])
        names.add(n)
        if old.get(n, {}).get("goal") is None:
            x = json.loads(get(f"{base}?Scheme_Id={s['Scheme_Id']}"))["NewFundOffer"][0]["items"][0]
            goal = clean(x["ObjectiveofScheme"])
            old[n] = dict(n=n, amc=house(n), cat=clean(x["SchemeCategory"]).split(" - ")[-1], open=(x["NewFundLaunchDate"] or "")[:10], close=(x["NewFundOfferClosureDate"] or "")[:10],
                          min=clean(x["MinimumSubscriptionAmount"])[:160], goal=goal[:420] + ("…" if len(goal) > 420 else ""), url=x["infoDocumentUrl"])
        old[n]["live"] = True
    for n, x in old.items():
        x["live"] = n in names
    if ran.get("schemes", "") < today.isoformat():  # one large file a day
        def day(x):
            for f in ("%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y"):
                try:
                    return dt.datetime.strptime(x.strip(), f).date().isoformat()
                except ValueError:
                    pass
            return ""
        since = (today - dt.timedelta(days=60)).isoformat()
        try:
            for r in csv.reader(io.StringIO(get("https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0", timeout=60).decode("utf-8", "replace"))):
                if len(r) > 8 and day(r[7]) >= since:
                    n = clean(r[2])
                    x = old.setdefault(n, dict(n=n, amc=house(n), cat=clean(r[4]).split(" - ")[-1], open=day(r[7]), close=day(r[8]), min="", url="", live=n in names))
                    x["close"] = x["close"] or day(r[8])
            ran["schemes"] = today.isoformat()
        except OSError as e:
            note = f", scheme file {e}"[:60]  # the open funds above still count
    old_day = (today - dt.timedelta(days=75)).isoformat()
    D["nfos"] = sorted((x for x in old.values() if x["live"] or x["open"] >= old_day), key=lambda x: x["open"], reverse=True)
    return f"ok, {len(live)} open, {len(D['nfos'])} held{note}"

def filings():
    """Draft scheme documents filed with SEBI. The list is kept, as SEBI shows only the newest 25."""
    t = get("https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=39&smid=0").decode("utf-8", "replace")
    rows = re.findall(r"<td>\s*([A-Z][a-z]{2} \d{1,2}, \d{4})\s*</td>\s*<td>\s*<a href=\"(https://www\.sebi\.gov\.in/filings/mutual-funds/[^\"]+)\"[^>]*>(.*?)</a>", t, re.S)
    if not rows:
        raise RuntimeError("no rows on SEBI's page")
    have = {f["url"]: f for f in D.get("filings", [])}
    for d, u, h in rows:
        n = clean(h)
        n = n.title() if n.isupper() else n
        have[u] = dict({"seen": have[u].get("seen", "")} if u in have else {"seen": today.isoformat()}, d=dt.datetime.strptime(d, "%b %d, %Y").date().isoformat(), n=n, url=u, amc=house(n))
    D["filings"] = sorted(have.values(), key=lambda f: f["d"], reverse=True)[:120]
    return f"ok, {len(D['filings'])} held"

FUND_FEEDS = [("Economic Times", "https://economictimes.indiatimes.com/mf/mf-news/rssfeeds/1107225967.cms"),
              ("Economic Times", "https://economictimes.indiatimes.com/mf/rssfeeds/359241701.cms"),
              ("BusinessLine", "https://www.thehindubusinessline.com/portfolio/mutual-funds/feeder/default.rss"),
              ("SEBI", "https://www.sebi.gov.in/sebirss.xml")]
KINDS = [("Collections", r"(\bnfos?\b|new fund|fund offer|maiden).*(collect|garner|mobilis|mobiliz|raises?\b|crore)|(collects?|garners?|mobili[sz]es?|raises?) (rs|₹|over|nearly).*\b(nfo|fund offer)"),
         ("Filings", r"draft (document|papers|offer)|files? (for|draft|with sebi)|sebi (nod|approval|clears)"),
         ("Launches", r"\bnfos?\b|launch|new fund|unveils|to open|opens for"),
         ("People", r"\bappoint|resign|steps down|quits|joins|\bceo\b|\bcio\b|fund manager (change|exit)"),
         ("Rules", r"\bsebi\b|\bamfi\b.*(rule|norm|guideline)|expense ratio|\bter\b|regulation|circular|exit load"),
         ("Flows", r"inflows?|outflows?|\baum\b|\bsips?\b.*(record|crore|lakh|stoppage|account)|folios?|net (sales|flows)|assets under|investor base")]
ADVICE = r"should you|should i|top \d+|best |which |how (to|much)|\d+ .*funds? (deliver|offer|with|give|lost?e|turn|that)|among \d+|portfolio\?|year-old|retire|calculator|annualised|\d+-year|do you own|have you invested|recommend|worst|to invest|\bcan a\b|help you|portfolio|samvat|life insurance|check timeline"

def fund_news():
    """Industry news kept for 60 days and sorted by what it is about. Fund-picking advice is left out."""
    have = {n["url"]: n for n in D.get("fundnews", [])}
    ok = 0
    for src, url in FUND_FEEDS:
        try:
            root = ET.fromstring(get(url))
        except Exception:
            continue
        ok += 1
        for it in root.iter("item"):
            h, u, when, b = clean(it.findtext("title")), (it.findtext("link") or "").strip(), (it.findtext("pubDate") or "").strip(), clean(it.findtext("description"))
            low = h.lower()
            try:
                t = email.utils.parsedate_to_datetime(when) if src != "SEBI" else dt.datetime.strptime(when, "%d %b, %Y %z")
            except (ValueError, TypeError):
                continue
            t = t if t.tzinfo else t.replace(tzinfo=IST)
            if not u.startswith("https://") or u in have or (src == "SEBI" and not re.search(r"mutual fund|\bamc\b|asset management|specialised investment|portfolio manage", low)) or (src == "SEBI" and re.search(r"in the matter|order|recovery|advice against", low)):
                continue
            kind = next((k for k, rx in KINDS if re.search(rx, low)), "Rules" if src == "SEBI" else None)
            if not kind or (re.search(ADVICE, low) and kind not in ("Collections", "Filings")):
                continue
            have[u] = dict(k=kind, h=h, b="" if b == h else b[:300], src=src, url=u, d=t.astimezone(IST).date().isoformat())
    if not ok:
        raise RuntimeError("no feed answered")
    since = (today - dt.timedelta(days=60)).isoformat()
    D["fundnews"] = sorted((n for n in have.values() if n["d"] >= since), key=lambda n: n["d"], reverse=True)[:80]
    return f"ok, {len(D['fundnews'])} held"

# ---- Indian market depth ----
NSE = "https://nsearchives.nseindia.com/"
INDEX = ["Nifty 50", "Nifty Next 50", "Nifty 500", "NIFTY Midcap 150", "NIFTY Smallcap 250", "Nifty Bank", "Nifty Auto", "Nifty Energy", "Nifty Financial Services", "Nifty FMCG", "Nifty IT", "Nifty Media", "Nifty Metal",
         "Nifty Pharma", "Nifty Private Bank", "Nifty PSU Bank", "Nifty Realty", "Nifty Healthcare Index", "Nifty Consumer Durables", "Nifty Oil & Gas", "Nifty Infrastructure", "Nifty India Defence", "Nifty Capital Markets", "India VIX"]
FIND = {n.lower(): n for n in INDEX}

def rows_of(url):
    return csv.DictReader(io.StringIO(get(url).decode("utf-8-sig", "replace")), skipinitialspace=True)

def indices():
    """Closes and valuations of the main and sector indices, 45 trading days back."""
    H = D.setdefault("ix", {})
    shut, got = D.setdefault("shut", []), 0
    for back in range(66):
        d = today - dt.timedelta(days=back)
        k = d.isoformat()
        if d.weekday() > 4 or k in H or k in shut or (back == 0 and (now + dt.timedelta(hours=5.5)).hour < 16):
            continue
        try:
            got += 1
            H[k] = {FIND[r["Index Name"].strip().lower()]: [num(r["Closing Index Value"]), num(r["P/E"].replace("-", "")), num(r["P/B"].replace("-", "")), num(r["Div Yield"].replace("-", ""))]
                    for r in rows_of(f"{NSE}content/indices/ind_close_all_{d:%d%m%Y}.csv") if r["Index Name"].strip().lower() in FIND}
        except urllib.error.HTTPError:
            if back > 2:
                shut.append(k)  # a holiday
    for k in sorted(H)[:-45]:
        del H[k]
    D["shut"] = shut[-30:]
    for name, n in [("Nifty 50", "Nifty 50"), ("Bank Nifty", "Nifty Bank"), ("Midcap 150", "NIFTY Midcap 150"), ("Smallcap 250", "NIFTY Smallcap 250"), ("India VIX", "India VIX")]:
        D.setdefault("spark", {})[name] = [H[k][n][0] for k in sorted(H) if n in H[k]]
    return f"ok, {got} fetched, {len(H)} days"

def stocks():
    """Breadth, movers, new highs and lows, deals, options and who holds index futures, for the last trading day."""
    d = dt.date.fromisoformat(max(D["ix"]))
    if D.get("mkt", {}).get("iso") == d.isoformat():
        return "not due"
    n500 = {r["Symbol"]: r["Company Name"] for r in rows_of(NSE + "content/indices/ind_nifty500list.csv")}
    n50 = [r["Symbol"] for r in rows_of(NSE + "content/indices/ind_nifty50list.csv")]
    eq = {}
    for r in rows_of(f"{NSE}products/content/sec_bhavdata_full_{d:%d%m%Y}.csv"):
        if r["SERIES"].strip() == "EQ":
            c, p = num(r["CLOSE_PRICE"]), num(r["PREV_CLOSE"])
            if p:
                eq[r["SYMBOL"].strip()] = (c, round((c / p - 1) * 100, 2), round(num(r["TURNOVER_LACS"]) / 100), num(r["HIGH_PRICE"]), num(r["LOW_PRICE"]))
    if len(eq) < 1000:
        raise RuntimeError("price file is short")
    big = sorted(((s, *eq[s]) for s in n500 if s in eq), key=lambda x: x[2])
    row = lambda x: [x[0], n500[x[0]], x[1], x[2], x[3]]
    M = dict(iso=d.isoformat(), date=nice(d), up=sum(v[1] > 0 for v in eq.values()), down=sum(v[1] < 0 for v in eq.values()), flat=sum(v[1] == 0 for v in eq.values()),
             gain=[row(x) for x in big[::-1][:10]], lose=[row(x) for x in big[:10]], active=[row(x) for x in sorted(big, key=lambda x: -x[3])[:10]],
             heat=[[s, n500.get(s, s), *eq[s][:2]] for s in n50 if s in eq], turnover=sum(v[2] for v in eq.values()))
    try:
        t = get(f"{NSE}content/CM_52_wk_High_low_{d:%d%m%Y}.csv").decode("utf-8", "replace")
        # The file holds the range up to the day before, so a new high is a day's high at or above it.
        val = lambda x: float(x.replace(",", "")) if re.match(r"\s*[\d.,]+$", x) else None
        W = [(r["SYMBOL"], val(r["Adjusted_52_Week_High"]), val(r["Adjusted_52_Week_Low"])) for r in csv.DictReader(io.StringIO(t[t.index('"SYMBOL"'):])) if r["SERIES"] == "EQ" and r["SYMBOL"] in eq]
        M["high"], M["low"] = [s for s, h, _ in W if h and eq[s][3] >= h], [s for s, _, l in W if l and eq[s][4] <= l]
        M["highs"], M["lows"] = len(M["high"]), len(M["low"])
        M["high"], M["low"] = [s for s in M["high"] if s in n500][:30], [s for s in M["low"] if s in n500][:30]
    except Exception as e:
        M["note52"] = str(e)[:60]
    firm = r"\b(ltd|limited|fund|llp|capital|bank|trust|insurance|securities|pvt|plc|inc|lp|l p|investments?|partners|amc|mutual)\b"
    net = {}
    for f in ("block", "bulk"):
        for r in rows_of(f"{NSE}content/equities/{f}.csv"):
            who = r.get("Client Name") or ""
            if re.search(firm, who.lower()):  # firms only, no private persons
                v = num(r["Quantity Traded"]) * num(r["Trade Price / Wght. Avg. Price"]) / 1e7
                x = net.setdefault((r["Date"].title(), r["Security Name"].strip(), who.strip()), [0, 0])
                x[r["Buy/Sell"].strip().upper() != "BUY"] += v
    # A firm that buys and sells the same shares on one day is trading, not taking a stake.
    M["deals"] = sorted(([d_, sec, who, round(b - c, 1)] for (d_, sec, who), (b, c) in net.items() if abs(b - c) > 0.2 * max(b, c)), key=lambda x: -abs(x[3]))[:14]
    poi = list(csv.reader(io.StringIO(get(f"{NSE}content/nsccl/fao_participant_oi_{d:%d%m%Y}.csv").decode().strip())))
    M["poi"] = [[r[0], int(r[1]), int(r[2])] for r in poi if r and r[0] in ("Client", "DII", "FII", "Pro")]
    z = zipfile.ZipFile(io.BytesIO(get(f"{NSE}content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip")))
    O = {}
    for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8")):
        if r["FinInstrmTp"] == "IDO" and r["TckrSymb"] in ("NIFTY", "BANKNIFTY"):
            o = O.setdefault(r["TckrSymb"], dict(spot=num(r["UndrlygPric"]), all={"CE": 0, "PE": 0}, by={}))
            q = num(r["OpnIntrst"])
            o["all"][r["OptnTp"]] += q
            o["by"].setdefault(r["XpryDt"], {}).setdefault(num(r["StrkPric"]), {"CE": 0, "PE": 0})[r["OptnTp"]] += q
    M["opt"] = []
    for s, o in sorted(O.items(), reverse=True):
        x = min(k for k in o["by"] if k > d.isoformat())
        B = o["by"][x]
        pain = min(B, key=lambda k: sum(v["CE"] * max(k - j, 0) + v["PE"] * max(j - k, 0) for j, v in B.items()))
        step = 100 if s == "NIFTY" else 500
        near = [[int(k), round(v["CE"] / 1e5, 1), round(v["PE"] / 1e5, 1)] for k, v in sorted(B.items()) if abs(k / o["spot"] - 1) < 0.04 and k % step == 0]
        M["opt"].append(dict(n="Nifty" if s == "NIFTY" else "Bank Nifty", spot=o["spot"], exp=x, pcr=round(o["all"]["PE"] / (o["all"]["CE"] or 1), 2), pain=pain, near=near))
    D["mkt"] = M

@every(3)
def company_dates():
    """Results, corporate actions and public issues."""
    api = "https://www.nseindia.com/api/"
    iso = lambda s: dt.datetime.strptime(s, "%d-%b-%Y").date().isoformat()
    ev = [[iso(e["date"]), e["symbol"], e["company"], e["purpose"]] for e in json.loads(get(api + "event-calendar"))]
    ca = [[iso(e["exDate"]), e["symbol"], e["comp"], clean(e["subject"])] for e in json.loads(get(api + "corporates-corporateActions?index=equities")) if e["series"] in ("EQ", "BE") and e["exDate"] != "-"]
    ip = {}
    for u in ("ipo-current-issue", "all-upcoming-issues?category=ipo"):
        for e in json.loads(get(api + u)):
            ip[e["symbol"]] = [iso(e["issueStartDate"]), iso(e["issueEndDate"]), e["companyName"], clean(e.get("issuePrice")), e.get("series") or "", e.get("status") or ""]
    t = today.isoformat()
    D["corp"] = dict(results=sorted(e for e in ev if e[0] >= t and "Results" in e[3])[:80], actions=sorted(e for e in ca if e[0] >= t)[:40], ipo=sorted(e for e in ip.values() if e[1] >= t)[:30])

# ---- Rates and the economy ----
def track(name, day, value):
    h = D.setdefault("hist", {}).setdefault(name, {})
    h[day.isoformat()] = value
    for k in sorted(h)[:-45]:
        del h[k]
    return [(dt.date.fromisoformat(k), v) for k, v in sorted(h.items())]

def policy_step(who, series, fmt="{:.2f}%"):
    """A policy rate and its last change, from its daily history."""
    steps = [(d, b - a) for (_, a), (d, b) in zip(series, series[1:]) if b != a]
    for p in D["policy"]:
        if p[0] == who:
            p[1] = fmt.format(series[-1][1])
            if steps:
                d, x = steps[-1]
                p[2] = f"{'Raised' if x > 0 else 'Cut'} {abs(x):.2f}, in effect from {nice(d)}{'' if d.year == today.year else f' {d.year}'}"

def set_policy(who, rate):
    for p in D["policy"]:
        if p[0] == who and p[1] != rate:
            p[2] = f"Was {p[1]}, changed by {nice(today)}"
            p[1] = rate

@every(2)
def rbi():
    """Policy rates, government bond yields and the Sensex from the front page of RBI's classic site, one working day behind.
    RBI opened a new site on 1 January 2027. Its front page then gave figures under that date which did not match the day's closes, so it is not used."""
    raw = get("https://web.rbi.org.in/").decode("utf-8", "replace")
    t = clean(re.sub(r"<!--.*?-->|<script.*?</script>", " ", raw, flags=re.S))
    t = t[t.index("Policy Repo Rate"):]
    pick = lambda k: (re.search(re.escape(k) + r"\s*:\s*([\d.]+)%", t) or [None, None])[1]
    D["rbi"] = {k: float(pick(k)) for k in ("Policy Repo Rate", "Standing Deposit Facility Rate", "Marginal Standing Facility Rate", "Bank Rate", "CRR", "SLR") if pick(k)}
    set_policy("RBI, repo", f"{D['rbi']['Policy Repo Rate']:.2f}%")
    g = t[t.index("Government Securities Market"):t.index("Capital Market")]
    day = dt.datetime.strptime(re.search(r"# as on\s+([A-Z][a-z]+ \d+, \d{4})", g)[1], "%B %d, %Y").date()
    bonds = [(int(y), float(v)) for y, v in re.findall(r"GS (\d{4})\s*:\s*([\d.]+)%", g)]
    if len(bonds) < 3:
        raise RuntimeError("RBI bond table has a new shape")
    url, out = "https://web.rbi.org.in/", []
    bill = re.search(r"91 day T-bills\s*:\s*([\d.]+)%", g)
    pairs = ([(0.25, "3M", float(bill[1]))] if bill else []) + [(y - day.year, f"{y - day.year}Y", v) for y, v in bonds]
    for yrs, n, v in pairs:
        s = track("IN " + n, day, v)
        out.append(dict(n=n, v=round(v, 2), bp=round((v - s[-2][1]) * 100, 1) if len(s) > 1 else None, c="India", date=nice(day), src="RBI", url=url))
    D["yields"] = out + [y for y in D["yields"] if y["c"] != "India"]
    m = re.search(r"Sensex\s*:\s*([\d.,]+)", t)
    c = re.search(r"Capital Market.*?as on\s+([A-Z][a-z]+ \d+, \d{4})", t)
    if m and c:
        d = dt.datetime.strptime(c[1], "%B %d, %Y").date()
        s = track("Sensex", d, num(m[1]))
        if newer("Sensex", d) and len(s) > 1:
            put("Sensex", s, "RBI", url)

US = [("CPILFESL", "Core inflation", "yoy"), ("CPIAUCSL", "Consumer inflation", "yoy"), ("PCEPILFE", "Core PCE inflation", "yoy"), ("UNRATE", "Unemployment rate", ""), ("PAYEMS", "Jobs added, thousands", "diff"),
      ("A191RL1Q225SBEA", "GDP growth, annualised", ""), ("ICSA", "Weekly jobless claims", ""), ("UMCSENT", "Consumer sentiment", ""),
      ("T10Y2Y", "10Y minus 2Y yield", ""), ("DFII10", "10Y real yield", ""), ("T10YIE", "10Y expected inflation", ""), ("BAMLH0A0HYM2", "High-yield bond spread", ""), ("BAMLC0A0CM", "Investment-grade spread", ""),
      ("SOFR", "Overnight rate, SOFR", ""), ("MORTGAGE30US", "30-year mortgage rate", ""), ("DTWEXBGS", "Broad dollar index", "")]

@every(3)
def us_economy():
    ids, start = [i for i, _, _ in US] + ["DFEDTARU", "DFEDTARL", "ECBDFR"], today - dt.timedelta(days=1200)
    data = {k: v for n in range(0, len(ids), 8) for k, v in fred_csv(ids[n:n + 8], start).items()}  # FRED returns 12 series at most
    out = []
    for i, name, how in US:
        s = data[i]
        if how == "yoy":
            by = dict(s)
            s = [(d, round((v / by[d.replace(year=d.year - 1)] - 1) * 100, 2)) for d, v in s if d.replace(year=d.year - 1) in by]
        elif how == "diff":
            s = [(b[0], round(b[1] - a[1])) for a, b in zip(s, s[1:])]
        if not s:
            continue
        gap = (s[-1][0] - s[0][0]).days / max(len(s) - 1, 1)
        s = s[-24:] if gap > 20 else s[-52:] if gap > 5 else s[-250:][::-1][::5][::-1]
        out.append(dict(n=name, kind="monthly" if gap > 20 else "daily", pts=[[d.isoformat(), v] for d, v in s], url=f"https://fred.stlouisfed.org/series/{i}"))
    if len(out) < 10:
        raise RuntimeError("too few series")
    D["usecon"] = out
    lo, hi, e = data["DFEDTARL"], data["DFEDTARU"], data["ECBDFR"]
    if lo and hi:
        policy_step("US Fed, funds", hi, f"{lo[-1][1]:.2f} to {{:.2f}}%")
    if e:
        policy_step("ECB, deposit", e)

SOURCES = (fund_houses, amfi_month, nfos, filings, fund_news, indices, stocks, company_dates, rbi, us_economy)
