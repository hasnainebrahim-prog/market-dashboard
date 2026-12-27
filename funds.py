"""Scheme performance and specialised investment funds, both from AMFI's published NAVs.
Rankings go to site/ranks.json, which the page loads only when it is needed. Month-end NAVs are kept in state/navs.json."""
import datetime as dt, json, os, re, statistics as st
from concurrent.futures import ThreadPoolExecutor
from common import D, get, today
from deep import clean, every, house

NAVS, RANKS = "state/navs.json", "site/ranks.json"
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
        return ("Debt" if "Debt" in m[1] else m[1]), SAME.get(name, name)

def universe():
    """Regular plan, growth option: what a distributor's client holds, after costs."""
    cat, amc, out = None, "", {}
    for line in get("https://portal.amfiindia.com/spages/NAVAll.txt", timeout=60).decode("utf-8", "replace").splitlines():
        p = [x.strip() for x in line.split(";")]
        if len(p) == 1 and p[0]:
            if re.match(r"(Open|Close|Interval)", p[0]):
                cat = category(p[0])
            else:
                amc = p[0].replace(" Mutual Fund", "")
        elif cat and len(p) == 8 and "regular" in p[4].lower() and "growth" in p[5].lower() and "direct" not in (p[3] + p[5]).lower() and "segregated" not in p[3].lower():
            try:
                nav, d = float(p[6]), day(p[7])
            except ValueError:
                continue
            if nav > 0 and d >= today - dt.timedelta(days=7):
                name = re.sub(r"\s*\((erstwhile|formerly).*?\)", "", clean(p[3]), flags=re.I)
                out[p[0]] = dict(n=name, amc=amc, g=cat[0], c=cat[1], nav=nav, d=d)
    if len(out) < 800:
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
    cats = {}
    for k, u in U.items():
        cats.setdefault((u["g"], u["c"]), []).append(k)
    out = []
    for (g, c), ks in cats.items():
        # One-year returns ending in each of the last 37 months, against the category's median.
        roll = {k: [M[i][k] / M[i - 12][k] - 1 if k in M[i] and k in M[i - 12] else None for i in range(12, 49)] for k in ks}
        mid = [st.median(v) if len(v := [roll[k][i] for k in ks if roll[k][i] is not None]) >= 4 else None for i in range(37)]
        seen = {}
        for k in ks:
            u = U[k]
            r = [None if k not in base[p] else round(((u["nav"] / base[p][k]) ** (1 / y) - 1) * 100, 2) for p, y in (("3m", 1), ("6m", 1), ("1y", 1), ("3y", 3), ("5y", 5))]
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

KNOWN = lambda: {r[0] for r in D.get("amcs", {}).get("rows", [])}

SOURCES = (performance,)
