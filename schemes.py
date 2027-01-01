"""Assets and expense ratios of every scheme, both from AMFI. Goes to site/funds.json, which the page loads only when it is needed.
Assets are quarterly averages. Expense ratios are daily, in one spreadsheet a month for the whole industry."""
import datetime as dt, io, json, os, re, shutil, urllib.parse
from common import D, get, today
from deep import clean, every
from funds import SAME, tidy

API, ASSETS, COSTS, OUT = "https://www.amfiindia.com/api/", "state/assets.json", "state/costs.json", "state/funds.json"
PASSIVE = {"index": "Index funds", "etf": "ETFs", "metal": "Gold and silver ETFs", "dom": "Fund of funds, domestic", "abroad": "Fund of funds, overseas"}

def category(s):
    """AMFI files schemes under old and new category names. Both lead to one [group, name]."""
    low = s.lower()
    if "fof" in low or "fund of funds" in low:
        return ["Passive and FoF", PASSIVE["abroad" if "overseas" in low else "dom"]]
    if "etf" in low or "exchange traded" in low:
        return ["Passive and FoF", PASSIVE["metal" if re.search("gold|silver", low) else "etf"]]
    if "index fund" in low:
        return ["Passive and FoF", PASSIVE["index"]]
    m = re.match(r"(Equity|Hybrid|Debt|Income/Debt Oriented) Schemes?\W* - (.+)$", clean(s))
    if m:
        n = re.sub(r"\s+Fund$", "", m[2].strip())
        g = "Debt" if "Debt" in m[1] else m[1]
        return [g, "Sectoral Debt" if g == "Debt" and n == "Sectoral" else SAME.get(n, n)]
    return ["Other", "Life cycle" if "life cycle" in low else "Children and retirement" if "solution" in low or "retire" in low or "child" in low else "Closed-end and other"]

short = lambda n: n.replace(" Mutual Fund", "").strip()
key = lambda n: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(fund|scheme|mutual|the|plan|an open ended.*)\b", " ", re.sub(r"fund of funds?( scheme)?|\bfofs?\b", " zfof ", re.sub(r"\(.*?(erstwhile|formerly|earlier).*?\)", "", n.lower()).replace("&", " and ").replace("midcap", "mid cap").replace("smallcap", "small cap").replace("largecap", "large cap"))))

def fetch(url, timeout=60):
    """AMFI can be slow, so a second try."""
    try:
        return get(url, timeout=timeout)
    except OSError:
        return get(url, timeout=timeout * 2)

@every(20)
def load():
    """Average assets of each scheme in the last complete quarter and the one before."""
    want = [D["amcs"]["period"], D["amcs"]["before"]]  # fund_houses() has checked that these are complete
    base, found = API + "average-aum-schemewise?strType=Categorywise&MF_ID=0", {}
    for fy in json.loads(fetch(base))["data"][:2]:
        for p in json.loads(fetch(f"{base}&fyId={fy['id']}"))["data"]["periods"]:
            found.setdefault(p["period"], (fy["id"], p["id"]))
    old = json.load(open(ASSETS)) if os.path.exists(ASSETS) else {}
    if old.get("periods") == want:
        return "ok, same quarter"
    names, amc = {}, ""
    for line in get("https://portal.amfiindia.com/spages/NAVAll.txt", timeout=60).decode("utf-8", "replace").splitlines():
        p = line.split(";")
        if len(p) == 1 and p[0].strip() and not re.match(r"(Open|Close|Interval)", p[0]):
            amc = short(p[0])
        elif len(p) == 8:
            names[p[0].strip()] = (amc, tidy(p[3]))
    S = {}
    for i, w in enumerate(want):
        fy, pid = found[w]
        for r in json.loads(fetch(f"{base}&fyId={fy}&periodId={pid}", timeout=90))["data"]:
            for s in r["schemes"]:
                a = s["AverageAumForTheMonth"]
                v = (a["ExcludingFundOfFundsDomesticButIncludingFundOfFundsOverseas"] + a["FundOfFundsDomestic"]) / 100
                h, n = names.get(str(s["AMFI_Code"])) or (short(r["Mfname"]), tidy(re.split(r"\s*-\s*(?=direct|regular|growth|idcw|dividend|retail|institutional|plan)", s["SchemeNAVName"], flags=re.I)[0]))
                x = S.setdefault((h, n.lower()), dict(n=n, h=h, c=category(r["SchemeCat_Desc"]), v=[0, 0]))
                x["v"][i] += v
                if i == 0:
                    x["c"] = category(r["SchemeCat_Desc"])
    if sum(x["v"][0] for x in S.values()) < .8 * sum(x["v"][1] for x in S.values()):
        raise RuntimeError(f"{want[0]} is not complete yet")
    rows = [[x["n"], x["h"], *x["c"], round(x["v"][0], 1), round(x["v"][1], 1)] for x in S.values() if max(x["v"]) > 0]
    if len(rows) < 1500:
        raise RuntimeError(f"only {len(rows)} schemes")
    json.dump(dict(periods=want, rows=rows), open(ASSETS, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return f"ok, {len(rows)} schemes, {want[0]}"

def assets():
    """Read again at once when the quarter in use has changed."""
    have = json.load(open(ASSETS))["periods"] if os.path.exists(ASSETS) else None
    if have != [D["amcs"]["period"], D["amcs"]["before"]]:
        D.setdefault("ran", {}).pop("load", None)
    return load()

@every(20)
def costs():
    """Expense ratio of each scheme on its latest day, and each change of a base ratio. Brokerage and taxes move daily, so changes are judged on the base ratio."""
    import openpyxl
    C = json.load(open(COSTS)) if os.path.exists(COSTS) else dict(now={}, moves=[])
    first = today.replace(day=1)
    read = 0
    for m in ([first - dt.timedelta(days=1)] if today.day < 9 or not C["now"] else []) + [today]:  # houses file with a few days' delay
        q = urllib.parse.urlencode(dict(MF_ID="All", Month=f"{m:%m-%Y}", strCat=-1, strType=-1, excel="true"))
        W = openpyxl.load_workbook(io.BytesIO(get(API + "populate-te-rdata-revised?" + q, timeout=150)), read_only=True).active
        for r in sorted((r for r in W.iter_rows(min_row=2, values_only=True) if r and r[0] and hasattr(r[4], "date")), key=lambda r: r[4]):
            k, d = f"{r[0]}", r[4].date().isoformat()
            num = [round(float(x or 0), 2) for x in (r[5], r[9], r[10], r[14])]  # regular base, regular total, direct base, direct total
            o = C["now"].get(k)
            read += 1
            if o and d <= o["d"]:
                continue
            if o:
                for i, plan in ((0, "Regular"), (2, "Direct")):
                    if num[i] and o["t"][i] and abs(num[i] - o["t"][i]) >= .05:
                        C["moves"].append([d, clean(r[1]), plan, o["t"][i], num[i], k])
            C["now"][k] = dict(n=clean(r[1]), d=d, t=num)
    C["now"] = {k: v for k, v in C["now"].items() if v["d"] >= (today - dt.timedelta(days=60)).isoformat()}
    C["moves"] = sorted({tuple(m) for m in C["moves"] if m[0] >= (today - dt.timedelta(days=100)).isoformat()}, reverse=True)
    if len(C["now"]) < 1500:
        raise RuntimeError(f"only {len(C['now'])} schemes")
    json.dump(C, open(COSTS, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return f"ok, {len(C['now'])} schemes, {read} rows, {len(C['moves'])} changes"

def publish():
    """Join assets and costs by scheme name."""
    A = json.load(open(ASSETS))
    C = json.load(open(COSTS)) if os.path.exists(COSTS) else dict(now={}, moves=[])
    T, rows, hit = {}, [], set()
    for k, v in C["now"].items():
        T.setdefault(key(v["n"]), []).append((v["d"], k))
    for n, h, g, c, a, b in A["rows"]:
        t = max(T.get(key(n), []), default=None)
        if t:
            hit.add(t[1])
        rows.append([n, h, g, c, a, b, *((x or None for x in C["now"][t[1]]["t"]) if t else ())])  # ETFs have no direct plan
    who = {key(r[0]): r for r in rows}
    net = {}  # first and last ratio of the period, so that a cut which is taken back does not show
    for d, n, p, x, y, _ in sorted(C["moves"]):
        m = net.setdefault((n, p), [d, n, p, x, y])
        m[0], m[4] = d, y
    M = [[d, *(who[key(n)][:2] if key(n) in who else (n, "")), p, x, y] for d, n, p, x, y in net.values() if abs(x - y) >= .05]
    M.sort(key=lambda m: (m[0], abs(m[4] - m[5])), reverse=True)
    days = [v["d"] for v in C["now"].values() if v["d"] <= today.isoformat()]
    day = max(set(days), key=days.count) if days else ""
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    new = dict(period=A["periods"][0], before=A["periods"][1], ter=day, since=min((m[0] for m in C["moves"]), default=day), rows=rows, moves=M)
    if new != old:
        json.dump(new, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    shutil.copy(OUT, "site/")
    D["funds"] = dict(period=A["periods"][0], ter=day, n=len(rows), matched=len(hit),
                      moves=[m for m in M if m[0] >= (today - dt.timedelta(days=7)).isoformat()][:12])
    return f"ok, {len(rows)} schemes, {len(hit)} of {len(C['now'])} expense ratios matched"

SOURCES = (assets, costs, publish)
