"""Arbitrage spreads: the gap between stock futures and share prices, worked out from NSE's end-of-day files.
Arbitrage funds buy a share and sell its future, so this gap is what they can lock in. Both prices are
the average over the day: closing prices of the two markets are not set at the same moment, and their gap jumps about. Older days are filled in over several runs."""
import csv, datetime as dt, io, json, os, time, urllib.error, zipfile
from concurrent.futures import ThreadPoolExecutor
from common import D, get, today
from deep import NSE, num

HELD, DAYS, BUDGET = "state/spreads.json", 290, 75  # trading days kept, seconds for one run

def fetch(url):
    """NSE refuses a request now and then, so try three times."""
    for wait in (2, 5, None):
        try:
            return get(url, timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 404 or wait is None:
                raise
            time.sleep(wait)

def one_day(d):
    """Spreads of one trading day, weighted by the value of open positions."""
    z = zipfile.ZipFile(io.BytesIO(fetch(f"{NSE}content/fo/BhavCopy_NSE_FO_0_0_0_{d:%Y%m%d}_F_0000.csv.zip")))
    cash = {}
    for r in csv.DictReader(io.StringIO(fetch(f"{NSE}products/content/sec_bhavdata_full_{d:%d%m%Y}.csv").decode("utf-8", "replace"))):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if r.get("SERIES") == "EQ":
            cash[r["SYMBOL"]] = num(r["AVG_PRICE"])
    S, every, nifty = {}, {}, None
    for r in csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0]), "utf-8")):
        spot = cash.get(r["TckrSymb"])
        if r["FinInstrmTp"] in ("STF", "IDF"):  # open positions in all futures, for the market-wide rollover
            every[r["XpryDt"]] = every.get(r["XpryDt"], 0) + (num(r["OpnIntrst"]) or 0) * (num(r["SttlmPric"]) or 0) / 1e7
        if r["FinInstrmTp"] == "IDF" and r["TckrSymb"] == "NIFTY":
            nifty = num(r["UndrlygPric"])
        if r["FinInstrmTp"] == "STF" and spot:
            settle, oi, lots, lot = (num(r[k]) or 0 for k in ("SttlmPric", "OpnIntrst", "TtlTradgVol", "NewBrdLotQty"))
            fut = num(r["TtlTrfVal"]) / lots / lot if lots and lot else None  # the day's average price; none if it did not trade
            S.setdefault(r["TckrSymb"], {})[r["XpryDt"]] = (fut, spot, oi, oi * settle / 1e7, (settle / num(r["UndrlygPric"]) - 1) * 100 if num(r["UndrlygPric"]) else None)
    exp = sorted({x for v in S.values() for x in v})
    if len(S) < 100 or len(exp) < 2:
        raise RuntimeError("futures file has a new shape")
    def mean(rows):
        w = sum(r[1] for r in rows)
        return round(sum(r[0] * r[1] for r in rows) / w, 3) if w else None
    def gap(x, base):
        """Only stocks whose future costs more than the share count. A fund does not sell a future at a discount: it leaves that stock."""
        rows = []
        for s, v in S.items():
            if x in v and v[x][0] and v[x][2] and (base is None or base in v and v[base][0]):
                under = v[x][1] if base is None else v[base][0]
                g = (v[x][0] / under - 1) * 100
                if abs(g) < 6:  # a wider gap is a split, a merger or a stale price
                    rows.append((g, v[x][3], s))
        return mean([r for r in rows if r[0] > 0]), rows
    near, rows = gap(exp[0], None)
    nxt, more = gap(exp[1], None)
    roll, rolls = gap(exp[1], exp[0])
    under = sum(r[1] for r in rolls if r[0] <= 0) / (sum(r[1] for r in rolls) or 1) * 100
    # The next month at closing prices, as fund houses quote it on expiry day.
    at_close = mean([(v[exp[1]][4], v[exp[1]][3]) for v in S.values() if exp[1] in v and v[exp[1]][4] and 0 < v[exp[1]][4] < 6])
    value = [round(sum(v[x][3] for v in S.values() if x in v)) for x in exp[:3]]
    left = lambda x: (dt.date.fromisoformat(x) - d).days
    use, x = (rows, exp[0]) if left(exp[0]) >= 7 else (more, exp[1])
    big = sorted((r for r in use if r[1] >= 300), key=lambda r: r[0])
    who = {}
    for r in csv.DictReader(io.StringIO("\n".join(fetch(f"{NSE}content/nsccl/fao_participant_oi_{d:%d%m%Y}.csv").decode("utf-8", "replace").splitlines()[1:]))):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if r.get("Client Type") in ("Client", "DII", "FII", "Pro"):
            who[r["Client Type"]] = [int(num(r["Future Stock Long"])), int(num(r["Future Stock Short"]))]
    row = dict(e=exp[:2], near=near, next=nxt, roll=roll, oi=value, who=who, n=len(rows), close=at_close, under=round(under), nifty=nifty, all=[round(every.get(x, 0)) for x in sorted(every)[:3]])
    return row, dict(x=x, days=left(x), wide=[[r[2], round(r[0], 2), round(r[1])] for r in big[::-1][:10]], thin=[[r[2], round(r[0], 2), round(r[1])] for r in big[:10]])

def spreads():
    H = json.load(open(HELD)) if os.path.exists(HELD) else {"days": {}, "shut": []}
    A = D.setdefault("arb", {})
    began, got, d, bad = time.monotonic(), 0, max(dt.date.fromisoformat(k) for k in D["ix"]), 0
    last, count, want = d, 0, []
    while count < DAYS and (last - d).days < DAYS * 2:
        k = d.isoformat()
        if d.weekday() < 5 and k not in H["shut"]:
            count += 1
            if k not in H["days"]:
                want.append(d)
        d -= dt.timedelta(days=1)
    def attempt(d):
        if time.monotonic() - began > BUDGET:
            return d, None
        try:
            return d, one_day(d)
        except urllib.error.HTTPError as e:
            return d, e.code
    with ThreadPoolExecutor(3) as pool:
        for d, x in pool.map(attempt, want):
            if x == 404 and (last - d).days > 1:
                H["shut"].append(d.isoformat())
            elif isinstance(x, int):
                bad += 1
            elif x:
                got += 1
                H["days"][d.isoformat()] = x[0]
                if d == last:
                    A["stocks"] = x[1]
    H["days"] = dict(sorted(H["days"].items())[-DAYS:])
    H["shut"] = [k for k in H["shut"] if k >= min(H["days"], default="0")]
    os.makedirs("state", exist_ok=True)
    json.dump(H, open(HELD, "w"), separators=(",", ":"))
    A["days"] = H["days"]
    # What funds got as they moved from one contract to the next: the last five trading days before each expiry.
    A["expiry"] = []
    ds, last_nifty = sorted(H["days"]), None
    for x in sorted({H["days"][k]["e"][0] for k in ds}):
        w = [k for k in ds if H["days"][k]["e"][0] == x][-5:]
        r = [H["days"][k]["roll"] for k in w if H["days"][k]["roll"] is not None]
        if x in H["days"] and len(w) == 5 and r:
            z = H["days"][x]
            nxt = z["e"][1]
            A["expiry"].append(dict(x=x, to=nxt, roll=round(sum(r) / len(r), 3), days=(dt.date.fromisoformat(nxt) - dt.date.fromisoformat(x)).days,
                                    moved=round(sum(z["oi"][1:]) / sum(z["oi"]) * 100), all=round(sum(z["all"][1:]) / sum(z["all"]) * 100), oi=sum(z["oi"][1:]), close=z["close"], under=z["under"],
                                    nifty=round((z["nifty"] / last_nifty - 1) * 100, 2) if last_nifty and z["nifty"] else None, who=z["who"]))
            last_nifty = z["nifty"]
    return f"ok, {len(H['days'])} days, {got} fetched, {len(A['expiry'])} expiries" + (f", {bad} refused" if bad else "")

SOURCES = (spreads,)
