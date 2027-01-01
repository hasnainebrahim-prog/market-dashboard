"""RBI money market operations: banking liquidity, repo and reverse repo auctions, bond sales and purchases.
Everything is read from RBI's press releases. Older ones are filled in a few at a time, newest first."""
import re, datetime as dt, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from common import D, get, today
from deep import clean, num
import urllib.request
from common import UA

URL = "https://web.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx"
KEEP, PER_RUN, MONTHS = 190, 150, 12  # days kept, releases read in one run, months looked back at the start
BUDGET = 75  # seconds for one run: RBI's site can be slow, and the rest can wait for the next run
N = r"(-?[\d,]+(?:\.\d+)?)"
DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"
WANT = [("mmo", r"^Money Market Operations as on"), ("result", r"^Result of the .*(VRR|Variable Rate)"), ("call", r"^RBI to conduct .*(VRR|Variable Rate)"),
        ("bond", r"^Detailed Result: OMO|^Result.*(OMO|Open Market).*Auction"), ("plan", r"RBI announces OMO|inject liquidity|absorb liquidity|Buy/Sell Swap auction$|Sell/Buy Swap auction$"),
        ("swap", r"^Result of the USD/INR")]

def when(s):
    for f in ("%B %d, %Y", "%b %d, %Y"):
        try:
            return dt.datetime.strptime(s, f).date().isoformat()
        except ValueError:
            pass

def titles(page):
    out = {}
    for i, t in re.findall(r"prid=(\d+)[^>]*>(.*?)</a>", page, re.S):
        t = clean(t)
        k = next((k for k, rx in WANT if re.search(rx, t, re.I)), None)
        if k:
            out[i] = [k, t]
    return out

def archive(page, year, month):
    """The list of one month, as RBI's own month buttons fetch it."""
    form = {k: v for k, v in re.findall(r'<input[^>]+name="(__\w+)"[^>]*value="([^"]*)"', page)}
    body = urllib.parse.urlencode({**form, "hdnYear": year, "hdnMonth": month, "UsrFontCntr$txtSearch": "", "UsrFontCntr$btn": ""}).encode()
    with urllib.request.urlopen(urllib.request.Request(URL, body, UA), timeout=60) as r:
        return r.read().decode("utf-8", "replace")

def read(i):
    t = clean(re.sub(r"<(script|style).*?</\1>", " ", get(f"{URL}?prid={i}", timeout=30).decode("utf-8", "replace"), flags=re.S)).replace("-->", " ")
    t = re.sub(r"\s+", " ", t)
    a = t.index("Date :")
    end = t.find("Press Release: 20", a)
    return t[a:end if end > 0 else a + 6000]

def number(rx, t):
    m = re.search(rx, t)
    return num(m[1]) if m else None

def money(L, title, t):
    day = when(re.search(DATE, title)[1])
    net = number(r"F\. Net liquidity injected \(outstanding including today's operations\) \[[^\]]*\]\s*\*?\s*" + N, t.replace("’", "'"))
    if net is None:
        raise ValueError("no net liquidity")
    rate = lambda k: number(k + r"\s+[\d,]+\.\d+\s+(\d+\.\d+)", t)
    ops = t[t.find("I. Today"):t.find("5. Net liquidity injected from today")]
    row = r"[A-Z][a-z]{2}, (\d\d/\d\d/\d{4}) (\d+) [A-Z][a-z]{2}, (\d\d/\d\d/\d{4}) " + N + r" (\d+\.\d+)"
    total = lambda a, b: round(sum(num(m[3]) for m in re.findall(row, ops[ops.find(a):ops.find(b) if b else None])), 2)
    L["days"][day] = [round(-net), rate(r"\(I\+II\+III\+IV\)"), rate("Call Money"), rate("Triparty Repo"), total("4. SDF", None), total("3. MSF", "4. SDF"), number(r"Surplus Cash Balance.*?\d{4} " + N, t)]
    m = re.search(r"I\. Net durable liquidity \[[^\]]*\] as on " + DATE + r"\s+" + N, t)
    if m:
        L["durable"][when(m[1])] = round(num(m[2]))
    if day == max(L["days"]):  # auctions whose money has still to be returned
        iso = lambda s: "-".join(s.split("/")[::-1])
        out = []
        for part, kind in ((ops, 0), (t[t.find("II. Outstanding Operations"):t.find("D. Standing Liquidity")], 0)):
            cut, rev, stop = part.find("(a) Repo"), part.find("(b) Reverse Repo"), part.find("3. MSF")
            for k, s in (("VRR", part[cut:rev]), ("VRRR", part[rev:stop])):
                out += [[k, iso(m[0]), int(m[1]), iso(m[2]), round(num(m[3])), float(m[4])] for m in re.findall(row, s)]
        L["out"] = sorted(out, key=lambda r: r[3])

def result(L, title, t, i):
    kind = "VRRR" if re.search(r"VRRR|Reverse", title) else "VRR"
    amount = lambda k: number(k + r"\s*(?:\(in ₹ crore\))?\s*" + N, t)
    r = dict(k=kind, d=when(re.search(DATE, title)[1]), t=int(number(r"Tenor\s+" + N, t)), n=amount("Notified Amount"), b=amount(r"Total amount of (?:bids|offers) received"),
             a=amount(r"Amount (?:allotted|accepted)"), c=number(r"Cut off Rate \(%\)\s+" + N, t), id=i)
    if r["a"] is None:
        raise ValueError("no amount")
    L["ops"][i] = r

def call(L, title, t, i):
    kind = "VRRR" if re.search(r"VRRR|Reverse", title) else "VRR"
    m = re.search(N + r" (\d+) (\d{1,2}[:.]\d\d ?(?:[AP]M|Noon) to \d{1,2}[:.]\d\d ?(?:[AP]M|Noon)) " + DATE, t)
    d = re.search(DATE, title) or re.search(r"auction on [A-Z][a-z]+, " + DATE, t)
    L["calls"][i] = dict(k=kind, d=when(d[1]), t=int(m[2]), n=num(m[1]), w=m[3], back=when(m[4]), id=i)

def bond(L, title, t, i):
    buy = bool(re.search("purchase", title + t[:400], re.I))
    d = re.search(r"([A-Z][a-z]{2,8} \d{1,2}, \d{4})", title)
    crore = lambda k: number(k + r"[^:₹]*:?\s*₹\s?" + N, t)
    r = dict(k="Purchase" if buy else "Sale", d=when(d[1]), n=crore(r"Aggregate Amount \(Face value\) notified"), b=crore(r"Total amount (?:bid|offered)"), a=crore(r"Total amount accepted"), id=i, rows=[])
    if r["a"] is None:
        raise ValueError("no amount")
    names = re.findall(r"\d+\.\d+% (?:GS|GOI [A-Za-z]+) \d{4}", t)
    row = lambda k: re.findall(r"NIL|NA|[\d,]+(?:\.\d+)?", (re.search(k + r"((?: (?:NIL|NA|-|[\d,]+(?:\.\d+)?))+)", t) or [0, ""])[1])
    got, cut = row(r"accepted by RBI \(₹ in crore\)"), row(r"Cut off yield \(%\)")
    if len(names) == len(got) == len(cut):
        r["rows"] = [[n, num(a) if a[0].isdigit() else 0, num(c) if c[0].isdigit() else None] for n, a, c in zip(names, got, cut)]
    L["bonds"][i] = r

def swap(L, title, t, i):
    L["bonds"][i] = dict(k="Dollar swap, " + ("buy/sell" if "Buy/Sell" in title else "sell/buy"), d=when(re.search(DATE, title)[1]), usd=1, n=number(r"notified \(USD billion\) " + N, t), b=number(r"bid by participants \(USD billion\) " + N, t),
                         a=number(r"accepted \(USD billion\) " + N, t), id=i, rows=[])

def plan(L, title, t, i):
    amount = re.search(r"(?:₹\s?[\d,]+ crore|USD \d+ billion)", t)
    days = [when(x) for x in re.findall(DATE, t)]
    L["plans"][i] = dict(h=title, d=days[0] if days else None, on=max((x for x in days[1:] if x), default=None), n=amount[0] if amount else "", id=i)

def liquidity():
    L = D.setdefault("liq", dict(days={}, durable={}, out=[], ops={}, calls={}, bonds={}, plans={}, wait={}, had=[], months=[]))
    began = time.monotonic()
    late = lambda: time.monotonic() - began > BUDGET
    had, page = set(L["had"]), get(URL, timeout=30).decode("utf-8", "replace")
    found = titles(page)
    if not found:
        raise RuntimeError("RBI's list of releases has a new shape")
    first = today.replace(day=1)
    for back in range(MONTHS):
        y, m = divmod(first.year * 12 + first.month - 1 - back, 12)
        key = f"{y}-{m + 1:02d}"
        if key not in L["months"] and not late():
            old = titles(archive(page, y, m + 1))
            if old:
                if back > KEEP // 31:  # further back only the rare ones: bond sales, purchases and dollar swaps
                    old = {i: v for i, v in old.items() if v[0] in ("bond", "swap")}
                found.update(old)
                L["months"].append(key)
    for i, (k, t) in found.items():
        if i not in had and i not in L["wait"]:
            L["wait"][i] = [k, t, 0]
    todo = sorted(L["wait"], key=lambda i: (L["wait"][i][0] != "bond", -int(i)))[:PER_RUN]
    def load(i):
        try:
            return i, read(i)
        except Exception:
            return i, None
    bad = []
    with ThreadPoolExecutor(3) as pool:
        for i, t in (x for at in range(0, len(todo), 9) if not late() for x in pool.map(load, todo[at:at + 9])):
            kind, title, tries = L["wait"][i]
            try:
                if not t:
                    raise ValueError("not loaded")
                money(L, title, t) if kind == "mmo" else {"result": result, "call": call, "bond": bond, "swap": swap, "plan": plan}[kind](L, title, t, i)
            except Exception as e:
                bad.append(f"{i} {kind} {e}"[:60])
                L["wait"][i][2] = tries + 1
                if tries < 4:
                    continue
            had.add(i)
            del L["wait"][i]
    since = (today - dt.timedelta(days=KEEP)).isoformat()
    L["days"] = {d: v for d, v in sorted(L["days"].items()) if d >= since}
    for k in ("ops", "calls", "plans"):
        L[k] = {i: r for i, r in L[k].items() if (r.get("d") or "9") >= since}
    done = {(r["k"], r["d"], r["t"]) for r in L["ops"].values()}
    L["calls"] = {i: r for i, r in L["calls"].items() if r["d"] >= today.isoformat() and (r["k"], r["d"], r["t"]) not in done}
    L["had"] = sorted(had, key=int)[-1500:]
    if not L["days"]:
        raise RuntimeError("no figures read: " + "; ".join(bad[:3]))
    return f"ok, to {max(L['days'])}, {len(L['days'])} days, {len(L['ops'])} auctions, {len(L['bonds'])} bond and swap, {len(L['wait'])} waiting" + (f", bad: {'; '.join(bad[:4])}" if bad else "")

SOURCES = (liquidity,)
