"""Figures that used to be typed in: policy rates and meeting dates, India's inflation and output, SIP money and economy headlines.
health() then says, for every part of the page, how old its data is and whether a newer figure should be out."""
import calendar, datetime as dt, json, os, re, xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
from common import D, Q, get, newer, nice, now, put, today
from deep import clean, every, num, policy_step

INDIA = ZoneInfo("Asia/Kolkata")
MONTHS = {m: i for i in range(1, 13) for m in (calendar.month_name[i], calendar.month_abbr[i])} | {"Sept": 9}
ym = lambda d: f"{d:%Y-%m}"
back = lambda d, n=1: (d.replace(day=1) - dt.timedelta(days=1)) if n == 1 else back(back(d), n - 1)  # a day in the nth month before
name = lambda d: f"{d:%B}"

# ---- Dates ----
def ist(d, hh, mm, zone):
    t = dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=ZoneInfo(zone)).astimezone(INDIA)
    return dict(d=t.date().isoformat(), t=f"{t:%H:%M}")

def workday(d):
    while d.weekday() > 4:
        d += dt.timedelta(days=1)
    return d

def fed_dates():
    t, out = clean(get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm").decode("utf-8", "replace")), []
    parts = re.split(r"(20\d\d) FOMC Meetings", t)
    for y, body in zip(parts[1::2], parts[2::2]):
        if int(y) < today.year:
            continue
        for m1, m2, a, b in re.findall(r"\b([A-Z][a-z]+)(?:/([A-Z][a-z]+))? (\d{1,2})-(\d{1,2})\b", body.split("A two-day meeting")[0]):
            if m1 in MONTHS:
                d = dt.date(int(y), MONTHS[m2 or m1], int(b))
                out.append(dict(ist(d, 14, 0, "America/New_York"), k="US", e="Fed rate decision", imp=3))
                out.append(dict(ist(d + dt.timedelta(days=21), 14, 0, "America/New_York"), k="US", e=f"Fed minutes, {name(d)} meeting", imp=2))
    return out

def ecb_dates():
    t = clean(get("https://www.ecb.europa.eu/press/calendars/mgcgc/html/index.en.html").decode("utf-8", "replace"))
    return [dict(ist(dt.date(int(y), int(m), int(d)), 14, 15, "Europe/Berlin"), k="Euro area", e="ECB rate decision", imp=3)
            for d, m, y in re.findall(r"(\d\d)/(\d\d)/(20\d\d) Governing Council of the ECB: monetary policy meeting[^/]*?\(Day 2\)", t)]

def boe_dates():
    t, out = clean(get("https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates").decode("utf-8", "replace")), []
    parts = re.split(r"(20\d\d) (?:confirmed|provisional) dates", t)
    for y, body in zip(parts[1::2], parts[2::2]):
        out += [dict(ist(dt.date(int(y), MONTHS[m], int(d)), 12, 0, "Europe/London"), k="UK", e="Bank of England rate decision", imp=2)
                for d, m in re.findall(r"Thursday (\d{1,2}) ([A-Z][a-z]+)", body) if m in MONTHS]
    return out

def boj_dates():
    t, out = clean(get("https://www.boj.or.jp/en/mopo/mpmsche_minu/index.htm").decode("utf-8", "replace")), []
    parts = re.split(r"Table : (20\d\d)", t)
    for y, body in zip(parts[1::2], parts[2::2]):
        for m1, _, m2, d in re.findall(r"([A-Z][a-z]+)\.? (\d{1,2}) \(\w+\.?\), (?:([A-Z][a-z]+)\.? )?(\d{1,2}) \(", body):
            if (m2 or m1) in MONTHS:
                out.append(dict(d=dt.date(int(y), MONTHS[m2 or m1], int(d)).isoformat(), t="", k="Japan", e="Bank of Japan rate decision", imp=3))
    return out

def us_dates():
    out = []
    for ev in get("https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics").decode("utf-8", "replace").split("BEGIN:VEVENT")[1:]:
        s, d = re.search(r"SUMMARY:(.*)", ev), re.search(r"DTSTART[^:]*:(\d{8}T\d{4})", ev)
        s = s and s[1].replace("\\", "").strip()
        m = s and re.match(r"(GDP) \((\w+) Estimate\).*?(\d\w\w Quarter)|(Personal Income) and Outlays, (\w+)", s)
        if m and d:
            t = dt.datetime.strptime(d[1], "%Y%m%dT%H%M").replace(tzinfo=dt.timezone.utc).astimezone(INDIA)
            out.append(dict(d=t.date().isoformat(), t=f"{t:%H:%M}", k="US", e=f"GDP, {m[3].lower()}, {m[2].lower()} estimate" if m[1] else f"PCE inflation, {m[5]}", imp=2))
    return out

def india_dates():
    """India's statistics come out on fixed days. A holiday can still move one, so each says "usual date"."""
    out, first = [], today.replace(day=1)
    for i in range(4):
        prev = back(first)
        rows = [(1, "", "GST collections", 2), (10, "", "Fund flows and SIP money", 2), (12, "16:00", "Consumer inflation", 3), (14, "12:00", "Wholesale inflation", 1), (28, "16:00", "Industrial production", 2)]
        for d, t, e, imp in rows:
            out.append(dict(d=workday(first.replace(day=d)).isoformat(), t=t, k="India", e=f"{e}, {name(prev)}", note="Usual date", imp=imp))
        if first.month in (2, 5, 8, 11):
            d = back((first + dt.timedelta(days=32)).replace(day=1))
            while d.weekday() > 4:
                d -= dt.timedelta(days=1)
            q = {2: "October to December", 5: "January to March", 8: "April to June", 11: "July to September"}[first.month]
            out.append(dict(d=d.isoformat(), t="16:00", k="India", e=f"GDP, {q}", note="Usual date", imp=3))
        first = (first + dt.timedelta(days=32)).replace(day=1)
    return out

@every(12)
def dates():
    A, bad = D.setdefault("dates", {}), []
    for f in (fed_dates, ecb_dates, boe_dates, boj_dates, us_dates, india_dates):
        try:
            got = [e for e in f() if today.isoformat() <= e["d"] <= (today + dt.timedelta(days=200)).isoformat()]
            if not got:
                raise RuntimeError("none ahead")
            A[f.__name__] = got
        except Exception as e:
            bad.append(f"{f.__name__} {e}"[:60])
    if bad:
        raise RuntimeError("; ".join(bad))
    return f"ok, {sum(map(len, A.values()))} dates"

# ---- Policy rates ----
@every(6)
def policy():
    t = get(f"https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/{today.year - 1}&Dateto=now&SeriesCodes=IUDBEDR&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N").decode()
    s = [(dt.datetime.strptime(a, "%d %b %Y").date(), float(b)) for a, b in re.findall(r"(\d\d \w{3} \d{4}),([\d.]+)", t)]
    if len(s) < 100:
        raise RuntimeError("Bank of England file is short")
    policy_step("Bank of England", s)
    t = clean(get("https://www.boj.or.jp/en/index.htm").decode("utf-8", "replace"))
    v = float(re.search(r"call rate to remain at around ([\d.]+) percent", t)[1])
    for p in D["policy"]:
        if p[0].startswith("Bank of Japan") and num(re.search(r"[\d.]+", p[1])[0]) != v:
            p[1], p[2] = f"{v:.2f}%", f"Was {p[1]}, changed by {nice(today)}"

def shanghai():
    k = json.loads(get("https://yunhq.sse.com.cn:32042/v1/sh1/dayk/000001?begin=-46&end=-1&period=day"))["kline"]
    s = [(dt.datetime.strptime(str(r[0]), "%Y%m%d").date(), float(r[4])) for r in k]
    if newer("Shanghai", s[-1][0]):
        put("Shanghai", s, "Shanghai Stock Exchange", "https://english.sse.com.cn/")

# ---- India's economy ----
API = "https://api.mospi.gov.in/api/"

@every(3)
def india_figures():
    """Consumer inflation and industrial output from the statistics ministry's open data."""
    A = D.setdefault("inauto", {})
    cpi, food, d = A.setdefault("cpi", {}), A.setdefault("food", {}), today
    for _ in range(12):
        d = back(d)
        if ym(d) in cpi and ym(d) in food:
            continue
        rows = json.loads(get(f"{API}cpi/getCPIData?base_year=2024&year={d.year}&month_code={d.month}&sector_code=3&Format=JSON&limit=40", timeout=40))["data"]
        for r in rows:
            if r["sector"] == "Combined" and r["state"] == "All India" and r["inflation"] and not r["class"] and r["month"] == name(d):
                if r["division"] == "CPI (General)":
                    cpi[ym(d)] = float(r["inflation"])
                elif r["group"] == "Food":
                    food[ym(d)] = float(r["inflation"])
    if not cpi:
        raise RuntimeError("no inflation figures")
    rows = [r for y in (today.year - 1, today.year) for r in json.loads(get(f"{API}iip/getIIPMonthly?year={y}&type=General&Format=JSON&limit=20"))["data"]]
    A["iip"] = {f"{r['year']}-{MONTHS[r['month']]:02d}": float(r["growth_rate"]) for r in rows if r["base_year"] == "2022-23" and r["growth_rate"]}
    return f"ok, inflation to {max(cpi)}, output to {max(A['iip'])}"

@every(3)
def sip():
    """AMFI's own page: month by month since 2016, plus SIP assets and how many SIPs opened and stopped."""
    t = clean(get("https://www.amfiindia.com/mutual-fund").decode("utf-8", "replace"))
    out = {}
    for m, y, _, opened, stopped, paying, money, assets in re.findall(r"\b([A-Z][a-z]{2,4}) ?- ?(\d\d) ([\d,.]+) ([\d,.]+) ([\d,.]+) ([\d,.]+) ([\d,]+) ([\d,]+)\b", t):
        if m in MONTHS or m[:3] in MONTHS:
            out[f"20{y}-{MONTHS.get(m) or MONTHS[m[:3]]:02d}"] = dict(money=num(money), assets=num(assets), new=num(opened), stop=num(stopped), paying=num(paying))
    if not out or not 10000 < out[max(out)]["money"] < 200000:
        raise RuntimeError("AMFI's SIP table has a new shape")
    D["sip"] = {**D.get("sip", {}), **out}
    return f"ok, {len(out)} months to {max(out)}"

# Some figures have no open data, so they are read from the headlines of established papers, with the headline as the source.
FEEDS = [("Economic Times", "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms"), ("Mint", "https://www.livemint.com/rss/economy"),
         ("BusinessLine", "https://www.thehindubusinessline.com/economy/feeder/default.rss"), ("Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms")]
# name, what the headline must say, the figure, how it is shown, sensible range
READ = [("Wholesale inflation", r"\bwpi\b|wholesale (price )?inflation", r"(-?\d{1,2}\.\d{1,2}) ?(?:%|per ?cent|pc)", "{}%", (-10, 30)),
        ("GST collected", r"\bgst (collections?|mop-up|revenues?|receipts)", r"(\d\.\d{1,2}) ?(?:lakh crore|lakh cr|trillion|l cr)", "₹{} lakh cr", (1.2, 5)),
        ("Manufacturing PMI", r"manufacturing (pmi|activity|sector growth)|factory activity|pmi manufacturing", r"\b([4-6]\d\.\d)\b", "{}", (40, 70)),
        ("Services PMI", r"services (pmi|activity|sector (growth|activity))", r"\b([4-6]\d\.\d)\b", "{}", (40, 70)),
        ("Goods trade deficit", r"(merchandise|goods)? ?trade (deficit|gap)", r"\$ ?(\d{1,2}(?:\.\d{1,2})?) ?(?:billion|bn)", "${}bn", (5, 90))]
FOREIGN = r"\b(us|u\.s\.|china|chinese|japan|uk|euro|eurozone|germany|german|american?|pakistan|with (china|us|the us|russia|eu))\b|\bstates?\b|\bfirst (half|nine)|\b(april|apr)[- ](to )?\w+|quarter|fy ?\d\d|annual|full.year|state-wise|maharashtra|karnataka|kerala|gujarat|tamil nadu"

def read_headline(h, b, d):
    """[(name, month, value text)] that a headline and its summary state plainly."""
    out, low = [], h.lower()
    if re.search(FOREIGN, low) or re.search(r"forecast|likely|expected|may |could |poll|will |target|preview|\?", low):
        return out
    for n, must, fig, shown, (lo, hi) in READ:
        m = re.search(must, low) and re.search(fig, low[re.search(must, low).start():] if n != "Goods trade deficit" else low)
        if not m:
            continue
        said = [x for x in re.findall(r"[A-Za-z]+", h + " . " + b) if x in MONTHS and x != "May" or x == "May" and re.search(r"\b(in|for|of) May\b", h + b)]
        month = dt.date(d.year - (MONTHS[said[0]] > d.month), MONTHS[said[0]], 1) if said else None
        if month and (d.replace(day=1) - month).days in range(0, 63) and lo <= float(m[1]) <= hi:
            out.append((n, ym(month), shown.format(m[1])))
    return out

def headlines():
    import email.utils
    H, ok = D.setdefault("inread", {}), 0
    for src, url in FEEDS:
        try:
            items = list(ET.fromstring(get(url)).iter("item"))
        except Exception:
            continue
        ok += 1
        for it in items:
            try:
                d = email.utils.parsedate_to_datetime((it.findtext("pubDate") or "").strip()).date()
            except (ValueError, TypeError):
                continue
            u = (it.findtext("link") or "").strip()
            for n, m, v in read_headline(clean(it.findtext("title")), clean(it.findtext("description")), d):
                if u.startswith("https://") and m >= H.get(n, {}).get("m", ""):
                    if m > H.get(n, {}).get("m", ""):
                        H[n] = dict(m=m, v=v, src=src, url=u, d=d.isoformat())
    if not ok:
        raise RuntimeError("no feed answered")
    return f"ok, {len(H)} figures read"

# ---- Put together with what is still typed in ----
def merge():
    m = json.load(open("manual.json", encoding="utf-8"))
    A, H = D.get("inauto", {}), D.get("inread", {})
    rate = {p[0]: p[1] for p in D["policy"]}
    note = {"Fed rate decision": rate.get("US Fed, funds"), "ECB rate decision": rate.get("ECB, deposit"), "Bank of England rate decision": rate.get("Bank of England"),
            "Bank of Japan rate decision": next((v for k, v in rate.items() if k.startswith("Bank of Japan")), None), "RBI policy decision": rate.get("RBI, repo")}
    E = [e for L in D.get("dates", {}).values() for e in L] + m["events"]
    D["events"] = sorted((dict(e, note=e.get("note") or (f"Rate now {note[e['e']]}" if note.get(e["e"]) else "")) for e in E if e["d"] >= today.isoformat()), key=lambda e: e["d"] + (e["t"] or "24"))
    for p in D["policy"]:
        k = {"RBI": "RBI policy", "US ": "Fed rate", "ECB": "ECB rate"}.get(p[0][:3]) or p[0].split(",")[0]
        p[3] = next((nice(dt.date.fromisoformat(e["d"])) for e in D["events"] if e["e"].startswith(k)), "Not announced")
    word = lambda k: f"{dt.date.fromisoformat(k + '-01'):%B}"
    I = m["india"]
    cpi = {k[:7]: v for k, v in I["cpi"]} | A.get("cpi", {})
    tiles = {t[0]: dict(n=t[0], v=t[1], sub=t[2], url=t[3], m=t[4], how="Typed in") for t in I["tiles"]}
    def better(n, v, sub, url, month, how):
        if month >= tiles.get(n, {}).get("m", ""):
            tiles[n] = dict(n=n, v=v, sub=sub, url=url, m=month, how=how)
    stats = "https://www.mospi.gov.in/"
    if A.get("food"):
        k = max(A["food"])
        better("Food inflation", f"{A['food'][k]:.2f}%", word(k), stats, k, "Automatic")
    if A.get("iip"):
        k = max(A["iip"])
        better("Industrial output", f"{A['iip'][k]:+.1f}%", f"{word(k)}, year on year", stats, k, "Automatic")
    for n, h in H.items():
        m0 = tiles.get(n, {}).get("m", "")
        if h["m"] > m0 or (h["m"] == m0 and h["d"] > dt.datetime.strptime(I["asof"], "%d %b %Y").date().isoformat()):
            better(n, h["v"], f"{word(h['m'])}, from a {h['src']} headline", h["url"], h["m"], "Read from a headline")
    D["india"] = dict(cpi=[[k + "-01", v] for k, v in sorted(cpi.items())][-24:], cpiurl=stats, tiles=list(tiles.values()))
    D["views"], D["viewsasof"], D["sifhouses"] = m["views"], m["viewsasof"], m["sifhouses"]
    D["commission"] = {k: v for k, v in m["commission"].items() if k != "_about"}
    S = {f"{dt.datetime.strptime(k, '%b %Y'):%Y-%m}": v for k, v in m["sip"].items()} | {k: v["money"] for k, v in D.get("sip", {}).items()}
    D["mf"] = [[f"{dt.date.fromisoformat(k + '-01'):%b %Y}", D.get("amfi", {}).get(k, {}).get("aum"), v] for k, v in sorted(S.items())][-13:]

# ---- How fresh is everything? ----
def health():
    H, t = [], today
    def add(what, latest, ok, how, note=""):
        H.append([what, latest, bool(ok), how, note])
    def month(what, k, due_day, how, lag=1, note=""):
        """A monthly figure: the month before should be out once due_day has passed, with two days of grace."""
        want = back(t, lag) if t.day > due_day + 2 else back(t, lag + 1)
        add(what, f"{dt.date.fromisoformat(k + '-01'):%b %Y}" if k else "None", bool(k) and k >= ym(want), how, note)
    def daily(what, iso, days, how, note=""):
        d = dt.date.fromisoformat(iso) if iso else None
        add(what, nice(d) if d else "None", d and (t - d).days <= days, how, note)
    slow = {"WTI crude": 10, "Brent crude": 10, "Natural gas": 10}
    D["quotes"] = [q for q in D["quotes"] if q["n"] not in ("Hang Seng", "DAX", "FTSE 100")]  # no free source allows their use
    for q in D["quotes"]:
        if q["v"] is not None and not q.get("iso"):  # figures from the first day, which nothing has refreshed since
            q["iso"] = D.get("seed", "2026-12-24")
        q["old"] = q["v"] is not None and (t - dt.date.fromisoformat(q["iso"])).days > slow.get(q["n"], 6)
    late = [q["n"] for q in D["quotes"] if q["old"]]
    add("Prices", f"{len(D['quotes']) - len(late)} of {len(D['quotes'])} current", not late, "Automatic", ("Old: " + ", ".join(late) + ". " if late else ""))
    for c, y in (("India", "RBI"), ("US", "US Treasury")):
        d = next((x["date"] for x in D["yields"] if x["c"] == c), "")
        when = dt.datetime.strptime(f"{d} {t.year}", "%d %b %Y").date() if d else None
        when = when.replace(year=t.year - 1) if when and when > t else when
        daily(f"{c} bond yields", when and when.isoformat(), 6, "Automatic", y)
    daily("Indian indices and shares", max(D.get("ix", {"": 0})), 5, "Automatic", "NSE")
    R = json.load(open("state/ranks.json")) if os.path.exists("state/ranks.json") else {}
    daily("Fund rankings", R.get("date"), 6, "Automatic", "Worked out from AMFI’s NAV files")
    F, done = D.get("funds", {}), D.get("amcs", {}).get("period", "")
    daily("Expense ratios", F.get("ter"), 8, "Automatic", f"AMFI. {F.get('matched', 0):,} schemes matched by name")
    end = dt.datetime.strptime(done.split(" - ")[-1], "%B %Y").date() if done else None
    add("Assets by house and scheme", done or "None", end and (t - end).days <= 30 + 92 + 25 and F.get("period") == done, "Automatic", "AMFI, quarterly averages")
    daily("SIF returns", D.get("sif", {}).get("date"), 6, "Automatic", "AMFI")
    daily("SIF launch dates", D.get("sif", {}).get("launchat"), 4, "Automatic", "AMFI’s scheme documents, and SIF360")
    daily("Arbitrage spreads", max(D.get("arb", {}).get("days", {}), default=None), 5, "Automatic", "Worked out from NSE’s daily files")
    G = D.get("gift", {})
    daily("GIFT City funds", G.get("at"), 4, "Automatic", "GLEIF’s register of IFSCA-registered funds")
    if G.get("totals"):
        daily("GIFT City totals", G["totals"][-1]["d"], 175, "Typed in", "IFSCA’s quarterly bulletin")
    daily("SEBI filings", max((f["d"] for f in D.get("filings", [])), default=None), 14, "Automatic")
    daily("RBI liquidity and auctions", max(D.get("liq", {}).get("days", {}), default=None), 5, "Automatic", "RBI press releases")
    daily("Scheme changes", max((n["d"] for n in D.get("notices", [])), default=None), 10, "Automatic", "Value Research, from the AMCs’ addenda")
    month("Industry flows and NFO collections", max(D.get("amfi", {}), default=None), 11, "Automatic", note="AMFI, about the 10th")
    month("SIP money", max(D.get("sip", {}), default=None), 11, "Automatic", note="AMFI, about the 10th")
    month("SIF assets and flows", max(D.get("sif", {}).get("months", {}), default=None), 13, "Automatic", note="AMFI")
    month("India consumer inflation", D["india"]["cpi"][-1][0][:7], 14, "Automatic", note="Statistics ministry, about the 12th")
    due = {"Food inflation": (14, 1), "Industrial output": (30, 1), "Wholesale inflation": (16, 1), "GST collected": (3, 1), "Manufacturing PMI": (4, 1), "Services PMI": (6, 1), "Goods trade deficit": (17, 1)}
    for x in D["india"]["tiles"]:
        dd, lag = due[x["n"]]
        month(x["n"], x["m"], dd, x["how"], lag, "" if x["how"] == "Automatic" else "No open data. A newer one is read from a newspaper headline.")
        x["old"] = not H[-1][2]
    for p in D["policy"]:
        ahead = p[3] != "Not announced"
        add(p[0], p[1], ahead, "Automatic", f"Next meeting {p[3]}" if ahead else "The next meeting date is missing")
    asof = lambda s: dt.datetime.strptime(s, "%d %b %Y").date().isoformat()
    fy = int(D["commission"]["year"][3:7])  # FY 2026-27 comes out by about November 2027
    add("Commission paid to distributors", D["commission"]["year"], t < dt.date(fy + 2, 12, 1), "Typed in", "Each house publishes it once a year, by about November.")
    daily("SIF assets by fund house", asof(D["sifhouses"]["asof"]), 45, "Typed in", "SIF360. No open monthly source.")
    old = [v["house"] for v in D["views"] if (t - dt.date.fromisoformat(v["date"])).days > 90]
    add("Fund house outlooks", f"Checked {nice(dt.date.fromisoformat(asof(D['viewsasof'])))}", not old and (t - dt.date.fromisoformat(asof(D["viewsasof"]))).days <= 35, "Typed in", "Older than 90 days: " + ", ".join(old) if old else "")
    add("US inflation and jobs dates", "Set to Dec 2027", t < dt.date(2027, 11, 15), "Typed in", "US Labor Department schedule")
    # A source that fails for more than a day shows here long before its figures look old.
    name = {"rbi": "RBI rates and yields", "liquidity": "RBI auctions", "treasury": "US yields", "stocks": "NSE shares", "costs": "expense ratios", "assets": "scheme assets", "notices": "scheme changes", "fred": "US data"}
    down = [name.get(k, k.replace("_", " ")) for k, v in D.get("fails", {}).items() if (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(v)).total_seconds() > 26 * 3600]
    add("Sources that answer", "All" if not down else f"{len(down)} failing", not down, "Automatic", "Failing for over a day: " + ", ".join(down) if down else "")
    D["health"] = H
    return f"ok, {sum(not h[2] for h in H)} of {len(H)} need attention"

SOURCES = (dates, policy, shanghai, india_figures, sip, headlines)
