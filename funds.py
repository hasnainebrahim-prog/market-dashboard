"""Scheme performance and specialised investment funds, both from AMFI's published NAVs.
Rankings go to site/ranks.json, which the page loads only when it is needed. state/ keeps them and the month-end NAVs between runs."""
import csv, datetime as dt, io, json, os, re, shutil, statistics as st
from concurrent.futures import ThreadPoolExecutor
from common import D, get, today
from deep import clean, every, house

NAVS, RANKS, MOVES = "state/navs2.json", "state/ranks.json", "state/moves.json"
HISTORY = "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={0:%d-%b-%Y}&todt={0:%d-%b-%Y}"
day = lambda s: dt.datetime.strptime(s.strip(), "%d-%b-%Y").date()

# AMFI is moving schemes to new category names, so both the old and the new name lead to one.
SAME = {"Sectoral/ Thematic": "Sectoral & Thematic", "Sectoral": "Sectoral & Thematic", "Thematic": "Sectoral & Thematic", "ELSS- Tax Saver": "ELSS",
        "Ultra Short Duration": "Ultra Short Term", "Low Duration": "Ultra Short to Short Term", "Short Duration": "Short Term", "Medium Duration": "Medium Term",
        "Medium to Long Duration": "Medium to Long Term", "Long Duration": "Long Term", "Dynamic Bond": "Dynamic Term", "Banking and PSU": "Banking and PSU Debt",
        "Dynamic Asset Allocation or Balanced Advantage": "Balanced Advantage", "Balanced Advantage Fund/ Dynamic Asset Allocation": "Balanced Advantage"}

def category(line):
    m = re.match(r"Open Ended Schemes\s*\(\s*(Equity|Hybrid|Debt|Income/Debt Oriented) Schemes? - (.+?)\s*\)$", line)
    if m:
        name = re.sub(r"\s+Fund$", "", m[2].strip())
        group = "Debt" if "Debt" in m[1] else m[1]
        return group, "Sectoral Debt" if group == "Debt" and name == "Sectoral" else SAME.get(name, name)

KEEP = {"UTI", "SBI", "DSP", "LIC", "MF", "ITI", "PSU", "BNP", "HSBC", "PGIM", "ELSS", "JM", "AI", "ESG", "HDFC", "ICICI", "NJ", "MNC", "PSE", "BFSI", "IT"}

def tidy(n):
    """Scheme names without old names in brackets, and not in capitals."""
    n = re.sub(r"\s*\(\s*(erstwhile|formerly|earlier|[^)]*segregated).*?\)", "", clean(n), flags=re.I)
    if n.count("Fund") == 0 and sum(ch.isupper() for ch in n) > len(n) * .5:
        return " ".join(w if w in KEEP else w.lower() if w in ("OF", "AND") else w.capitalize() for w in n.split())
    return re.sub(r"^(BANDHAN|AXIS|TRUSTMF|BARODA)\b", lambda m: m[1].capitalize(), n)

def plan_names():
    """Scheme code to full NAV name, such as "X Midcap Fund-Regular Plan-Growth Option". The NAV file leaves the plan and option blank for some houses, or wrong."""
    rows = csv.reader(io.StringIO(get("https://portal.amfiindia.com/DownloadSchemeData_Po.aspx?mf=0", timeout=60).decode("utf-8", "replace")))
    out = {r[1].strip(): clean(r[5]) for r in rows if len(r) > 8}
    if len(out) < 5000:
        raise RuntimeError("AMFI's scheme file is short")
    return out

OLD_PLAN = r"discontinued|defunct|retail|institutional|\beco\b|plan [bc]\b|\bpf\b|provident|fixed period"  # closed to new money, or not for the public
OTHER = r"direct|idcw|dividend|bonus|unclaimed|segregated|payout|\bsg ?\d"

def universe():
    """Regular plan, growth option: what a distributor's client holds, after costs. One row a scheme."""
    full, cat, amc, found, at = plan_names(), None, "", {}, {}
    for line in get("https://portal.amfiindia.com/spages/NAVAll.txt", timeout=60).decode("utf-8", "replace").splitlines():
        p = [x.strip() for x in line.split(";")]
        if len(p) == 1 and p[0]:
            if re.match(r"(Open|Close|Interval)", p[0]):
                cat = category(p[0])
            else:
                amc = p[0].replace(" Mutual Fund", "")
        elif cat and len(p) == 8:
            try:
                nav, d = float(p[6]), day(p[7])
            except ValueError:
                continue
            if nav <= 0 or d < today - dt.timedelta(days=7):
                continue
            name = tidy(p[3])
            at.setdefault(name.lower(), (name, cat))
            long = full.get(p[0], "").lower()
            rest = long.replace(re.sub(r"\s*\(.*?\)", "", p[3]).strip().lower(), " ", 1).replace("dividend yield", " ")  # a scheme's own name may hold words such as Dividend Yield
            plan, option = p[4].lower() or rest, p[5].lower() or rest
            if re.search(OTHER, f"{plan} {option} {rest}") or not re.search("growth|cumulative", option):
                continue
            found.setdefault((amc, name), []).append((bool(re.search(OLD_PLAN, f"{plan} {option} {rest}")), "regular" in rest, p[0], nav, d, long, cat))
    out = {}
    for (amc, name), rows in found.items():
        for old, _, code, nav, d, long, cat in sorted(rows):
            own = at.get(re.split(r"\s*-\s*", long)[0])
            if own and own[0].lower() != name.lower():  # AMFI has filed another scheme's plan here
                out[code] = dict(n=own[0], amc=amc, g=own[1][0], c=own[1][1], nav=nav, d=d)
        code, nav, d, cat = next(((r[2], r[3], r[4], r[6]) for r in sorted(rows) if r[2] not in out), (None,) * 4)
        if code:
            out[code] = dict(n=name, amc=amc, g=cat[0], c=cat[1], nav=nav, d=d)
    names = {u["c"] for u in out.values() if u["g"] == "Debt"}
    for u in out.values():  # a debt fund's name must hold its category, so a misfiled one shows
        if u["g"] == "Debt" and not u["c"].startswith("10-year"):
            said = [c for c in names if u["n"].lower().endswith(f" {c} fund".lower())]
            u["c"] = max(said, key=len) if said else u["c"]
    if len(out) < 900:
        raise RuntimeError(f"only {len(out)} schemes in AMFI's NAV file")
    return out

def navs_on(d, codes, equity):
    """NAVs on a date, or on the last trading day before it."""
    for back in range(6):
        x = d - dt.timedelta(days=back)
        if x.weekday() > 4:
            continue
        got = {}
        for line in get(HISTORY.format(x), timeout=90).decode("utf-8", "replace").splitlines():
            p = line.split(";")
            if len(p) == 8 and p[0] in codes:
                try:
                    if float(p[6]) > 0:
                        got[p[0]] = float(p[6])
                except ValueError:
                    pass
        if len(equity & got.keys()) >= 100:
            return got
    raise RuntimeError(f"no NAVs near {d}")

def years_back(d, y):
    return d.replace(year=d.year - y, day=min(d.day, 28) if d.month == 2 else d.day)

@every(12)
def performance():
    U = universe()
    codes, equity = set(U), {k for k, u in U.items() if u["g"] == "Equity"}
    last = max(u["d"] for k, u in U.items() if k in equity)
    ends, e = [], last.replace(day=1) - dt.timedelta(days=1)
    for _ in range(49):  # four years: three years of one-year rolling returns
        ends.append(e)
        e = e.replace(day=1) - dt.timedelta(days=1)
    ends.reverse()
    held = json.load(open(NAVS)) if os.path.exists(NAVS) else {}
    held = {k: v for k, v in held.items() if k in {x.isoformat() for x in ends}}
    starts = {"3m": last - dt.timedelta(days=91), "6m": last - dt.timedelta(days=182), "1y": years_back(last, 1), "3y": years_back(last, 3), "5y": years_back(last, 5)}
    need = [x for x in ends if x.isoformat() not in held]
    with ThreadPoolExecutor(3) as pool:
        base = dict(zip(starts, pool.map(lambda d: navs_on(d, codes, equity), starts.values())))
        for x, v in zip(need, pool.map(lambda d: navs_on(d, codes, equity), need)):
            held[x.isoformat()] = v
    os.makedirs("state", exist_ok=True)
    json.dump(held, open(NAVS, "w"), separators=(",", ":"))
    M = [held[x.isoformat()] for x in ends]
    same_day = navs_on(last, codes, equity)  # liquid funds also publish at weekends, so take every NAV of one day
    cats = {}
    for k, u in U.items():
        cats.setdefault((u["g"], u["c"]), []).append(k)
    moves(U, cats, last, same_day, base, codes, equity)
    out = []
    for (g, c), ks in cats.items():
        # One-year returns ending in each of the last 37 months, against the category's median.
        roll = {k: [M[i][k] / M[i - 12][k] - 1 if k in M[i] and k in M[i - 12] else None for i in range(12, 49)] for k in ks}
        mid = [st.median(v) if len(v := [roll[k][i] for k in ks if roll[k][i] is not None]) >= 4 else None for i in range(37)]
        seen = {}
        for k in ks:
            u = U[k]
            r = [None if k not in base[p] else round(((same_day.get(k, u["nav"]) / base[p][k]) ** (1 / y) - 1) * 100, 2) for p, y in (("3m", 1), ("6m", 1), ("1y", 1), ("3y", 3), ("5y", 5))]
            w = [(a, b) for a, b in zip(roll[k], mid) if a is not None and b is not None]
            ahead = round(sum(a > b for a, b in w) / len(w) * 100) if len(w) >= 24 else None
            path = [m.get(k) for m in M[-37:]]
            vol = fall = None
            if all(path):
                vol = round(st.stdev(b / a - 1 for a, b in zip(path, path[1:])) * 12 ** .5 * 100, 1)
                top, fall = path[0], 0
                for v in path:
                    top = max(top, v)
                    fall = min(fall, v / top - 1)
                fall = round(fall * 100, 1)
            row = [u["n"], house(u["n"]) if u["amc"] not in KNOWN() else u["amc"], *r, ahead, vol, fall]
            old = seen.get((u["amc"], u["n"].lower()))
            if not old or sum(x is not None for x in row) > sum(x is not None for x in old):
                seen[(u["amc"], u["n"].lower())] = row
        out.append([g, c, list(seen.values())])
    order = ["Equity", "Hybrid", "Debt"]
    out.sort(key=lambda x: (order.index(x[0]), -len(x[2])))
    json.dump(dict(date=last.isoformat(), cats=out), open(RANKS, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    return f"ok, {sum(len(x[2]) for x in out)} schemes in {len(out)} categories, {len(need)} months fetched"

def positions(now_navs, base, cats):
    """Place in its category over 1, 3 and 5 years for each fund. base: {years: navs}"""
    out = {}
    for ks in cats.values():
        for i, y in enumerate((1, 3, 5)):
            r = sorted((k for k in ks if k in now_navs and k in base[y]), key=lambda k: -now_navs[k] / base[y][k])
            for n, k in enumerate(r, 1):
                out.setdefault(k, [None] * 3)[i] = n
    return out

def moves(U, cats, last, same_day, starts, codes, equity):
    """Places on earlier days, so that the page can show who climbed and who fell. Goes to site/moves.json."""
    old = json.load(open(MOVES)) if os.path.exists(MOVES) else {}
    at = {d: dict(zip(old["code"], v)) for d, v in old.get("at", {}).items()}
    like = {k: v for k, v in cats.items() if "Sectoral" not in k[1]}
    at[last.isoformat()] = positions(same_day, {y: starts[f"{y}y"] for y in (1, 3, 5)}, like)
    for days in (7, 30):  # fill in the first weeks
        x = last - dt.timedelta(days=days)
        if not any(abs((dt.date.fromisoformat(d) - x).days) <= 3 for d in at):
            at[x.isoformat()] = positions(navs_on(x, codes, equity), {y: navs_on(years_back(x, y), codes, equity) for y in (1, 3, 5)}, like)
    keep = sorted(at)[-8:] + [d for d in sorted(at)[:-8] if (last - dt.date.fromisoformat(d)).days <= 40 and dt.date.fromisoformat(d).weekday() == last.weekday()]
    near30 = min(at, key=lambda d: abs((last - dt.date.fromisoformat(d)).days - 30))
    ks = [k for v in like.values() for k in v]
    json.dump(dict(code=ks, name=[U[k]["n"] for k in ks], amc=[U[k]["amc"] for k in ks], cat=[U[k]["c"] for k in ks], at={d: [at[d].get(k) for k in ks] for d in sorted({*keep, near30})}),
              open(MOVES, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

KNOWN = lambda: {r[0] for r in D.get("amcs", {}).get("rows", [])}

# ---- Specialised investment funds (SIFs) ----
BRANDS = {"H-SIF": "HDFC", "Altiva": "Edelweiss", "iSIF": "ICICI Prudential", "Magnum": "SBI", "qsif": "quant", "Infinity": "Kotak Mahindra", "RedHex": "HSBC", "Titanium": "Tata", "Apex": "Aditya Birla Sun Life",
          "Dyna": "360 ONE", "Summit": "Invesco", "Prism": "Jio BlackRock", "Platinum": "Mirae Asset", "Arudha": "Bandhan", "Select": "Sundaram", "Sapphire": "Franklin Templeton",
          "Diviniti": "ITI", "MSIF": "Mahindra Manulife", "Arthaya": "Union", "WSIF": "The Wealth Company", "Eminence": "AlphaGrep"}

def sif_month(y, m):
    import xlrd
    b = xlrd.open_workbook(file_contents=get(f"https://portal.amfiindia.com/spages/sif_am{dt.date(y, m, 1):%b}{y}repo.xls".replace("am" + f"{dt.date(y, m, 1):%b}", "am" + f"{dt.date(y, m, 1):%b}".lower())))
    s, group, cats, total = b.sheet_by_index(0), "", [], None
    for r in range(s.nrows):
        v = s.row_values(r)
        name = clean(str(v[1] or v[0]))
        low = (str(v[0]) + " " + str(v[1])).lower()
        nums = v[2:8]
        if not all(isinstance(x, float) for x in nums):
            if "oriented" in low or "hybrid investment" in low:
                group = "Equity" if "equity" in low else "Debt" if "debt" in low else "Hybrid"
        elif "grand total" in low:
            total = nums
        elif "sub total" not in low and nums[0]:
            cats.append([group, name.replace(" Long-Short Fund", ""), int(nums[0]), int(nums[1]), round(nums[4], 1), round(nums[5])])  # group, name, strategies, folios, net flow, assets
    if not total:
        raise RuntimeError("SIF report has a new shape")
    new, n = [], b.sheet_by_index(1)
    for r in range(n.nrows):  # the first few reports list new strategies without amounts for each
        v = n.row_values(r)
        if len(v) == 4 and isinstance(v[3], float) and v[1] and v[2] == 1:
            name, said = re.match(r"([^(]+)(.*)", clean(v[1])).groups()
            amc = next((a for b, a in BRANDS.items() if b.lower() in name.lower()), "")
            if said and amc.split()[0].lower() not in said.lower():
                continue  # AMFI printed another house beside this name, so the amount may not be its own
            new.append([name.strip(), clean(v[0]).replace(" Long-Short Fund", ""), round(v[3])])
    return dict(aum=round(total[5]), net=round(total[4], 1), folios=int(total[1]), n=int(total[0]), cats=cats, new=new)

@every(6)
def sifs():
    """Specialised investment funds: AMFI's monthly report since October 2025, and returns from daily NAVs."""
    S = D.setdefault("sif", {})
    M, y, m, bad = S.setdefault("months", {}), today.year, today.month, 0
    while (y, m) > (2025, 10):
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
        if f"{y}-{m:02d}" not in M:
            try:
                M[f"{y}-{m:02d}"] = sif_month(y, m)
            except Exception:  # a month that is not out yet, or an odd file
                bad += 1
    api = "https://www.amfiindia.com/api/"
    live = [x for t in json.loads(get(api + "sif-latest-nav"))["data"] for c in t["categories"] for g in c["groups"] for x in g["schemes"]]
    live = [x for x in live if "regular" in x["Plan"].lower() and "growth" in x["Option"].lower()]
    last = max(day(x["Date"]) for x in live)
    def on(d):
        for back in range(6):
            t = json.loads(get(f"{api}sif-nav-history?query_type=all_for_date&from_date={d - dt.timedelta(days=back)}", timeout=40))
            got = {n["SD_ID"]: float(n["hNAV_Amt"]) for f in t.get("data", []) for s in f["schemes"] for n in s["navs"] if n["hNAV_Amt"]}
            if len(got) >= 8:
                return got
        return {}
    past = [on(last - dt.timedelta(days=n)) for n in (30, 91, 182)] + [on(years_back(last, 1))]
    rows = []
    for x in live:
        nav, k = float(x["NetAssetValue"]), x["Sd_Id"]
        amc = next((a for b, a in BRANDS.items() if x["SIFName"].lower().startswith(b.lower())), x["SIFName"])
        name = re.sub(r"\s*-?\s*(Regular|Growth).*$", "", clean(x["NavName"]), flags=re.I)
        if name.isupper():
            name = " ".join(w if w.endswith("SIF") else "Ex-Top" if w == "EX-TOP" else w.title() for w in name.split())
        base = next((b for b in (10, 100, 1000) if .5 < nav / b < 2.5), None)
        rows.append([name, amc, clean(x["category"]).split(" - ")[-1].replace(" Fund", ""), nav, *[round((nav / p[k] - 1) * 100, 2) if k in p else None for p in past], round((nav / base - 1) * 100, 2) if base else None])
    S.update(date=last.isoformat(), rows=rows)
    return f"ok, {len(M)} months, {len(rows)} strategies" + (f", {bad} months not read" if bad else "")

def rankings():
    """Publish the rankings at every run, though they are worked out only twice a day."""
    if not (os.path.exists(RANKS) and os.path.exists(MOVES)):
        D.setdefault("ran", {}).pop("performance", None)
    try:
        return performance()
    finally:
        for f in (RANKS, MOVES):
            if os.path.exists(f):
                shutil.copy(f, "site/")

SOURCES = (rankings, sifs)
