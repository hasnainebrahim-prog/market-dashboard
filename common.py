"""Shared by refresh.py and deep.py: the data being built, fetching, and small helpers."""
import csv, datetime as dt, io, json, urllib.request, zipfile

PATH = "site/data.json"
UA = {"User-Agent": "market-dashboard/1.0 (personal feed reader)"}
now = dt.datetime.now(dt.timezone.utc)
today = (now + dt.timedelta(hours=5.5)).date()  # the date in India
D = json.load(open(PATH, encoding="utf-8"))
Q = {q["n"]: q for q in D["quotes"]}

def add_quote(g, n, dp, live, unit=""):
    """A quote that the starting data does not hold yet."""
    if n not in Q:
        Q[n] = dict(g=g, n=n, v=None, d=None, w=None, date="", src="", url="", live=live, dp=dp, unit=unit)
        last = max((i for i, q in enumerate(D["quotes"]) if q["g"] == g), default=len(D["quotes"]) - 1)
        D["quotes"].insert(last + 1, Q[n])

def get(url, headers=UA, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return r.read()

def nice(d):
    return f"{d.day} {d:%b}"

def put(name, series, src, url):
    """series: [(date, value)] oldest first. Sets last, day and week change."""
    if name not in Q or not series:
        return
    if len(series) > 5:
        D.setdefault("spark", {})[name] = [round(x, 4) for _, x in series[-45:]]
    d, v = series[-1]
    prev = series[-2][1] if len(series) > 1 else None
    monday = d - dt.timedelta(days=d.weekday())
    week = next((x for t, x in reversed(series) if t < monday), None)  # change since last week's close
    pct = lambda a: round((v / a - 1) * 100, 2) if a else None
    Q[name].update(v=round(v, 4), d=pct(prev), w=pct(week), date=nice(d), iso=d.isoformat(), src=src, url=url)

def newer(name, d):
    return Q.get(name, {"v": 0})["v"] is None or d.isoformat() >= Q.get(name, {}).get("iso", D.get("seed", "2026-12-24"))

def fred_csv(ids, start):
    """{id: [(date, value)]} from FRED, oldest first."""
    # FRED stalls on a custom User-Agent, so this one call uses Python's own.
    raw = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(ids)}&cosd={start}", {})
    if raw[:2] == b"PK":  # series with different calendars come back as a zip, one file per calendar
        z = zipfile.ZipFile(io.BytesIO(raw))
        texts = [z.read(n).decode() for n in z.namelist() if n.endswith(".csv")]
    else:
        texts = [raw.decode()]
    data = {k: [] for k in ids}
    for r in (r for t in texts for r in csv.DictReader(io.StringIO(t)) if r.get("observation_date")):
        d = dt.date.fromisoformat(r["observation_date"])
        if d >= start:
            for k in ids:
                if r.get(k) not in (None, "", "."):
                    data[k].append((d, float(r[k])))
    return data
