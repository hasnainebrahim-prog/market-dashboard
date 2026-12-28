"""Funds registered in GIFT City (IFSC), inbound and outbound, with their fund houses.
IFSCA's own list of schemes cannot be read by a program. Two open sources stand in for it:
GLEIF's register of legal entities (CC0), which holds the IFSCA registration number of each fund that has an LEI,
and the list at giftcityfunds.in, free to use with a link, for the terms of the retail funds.
manual.json adds offer dates, sizes and the funds that neither holds."""
import csv, datetime as dt, io, json, re, time, urllib.parse
from common import D, get, today
from deep import every, house

API = "https://api.gleif.org/api/v1/lei-records"
LIST = "https://giftcityfunds.in/gift-city-funds.csv"
KINDS = {"RETAIL": "Retail", "AIF3": "Category III", "AIF2": "Category II", "AIF1": "Category I"}
SHORT = {"absl": "Aditya Birla Sun Life", "parag": "PPFAS", "sbi": "SBI", "jioblackrock": "Jio BlackRock", "360": "360 ONE", "baroda": "Baroda BNP Paribas", "franklin": "Franklin Templeton", "icici": "ICICI Prudential", "iifl": "360 ONE", "ashoka": "WhiteOak Capital", "nippon": "Nippon India", "alphagrep": "AlphaGrep", "ask": "ASK"}
NOT = r"(?i)^(quant (algo|trading)|motilal oswal alternative|axis bank)"  # names that only look like a fund house's
CAPS = set("IFSC GIFT HDFC ABSL SBI DSP US ETF ITI FTSE CIO NJ IIFL AI SMC NR NX DT HBM ICICI BNP UTI LLP FOF II III IV VI VII VIII IX XI XII XIII USD EUR ONE HSBC ESOF EWON SIHL IYP EA IE RE PE LP LGT LR AIF MSCI ESG SME SPV PIM UP IQ ABC SOIC CAPU".split())
FIX = (("Jioblackrock", "JioBlackRock"), ("Midcap", "Mid Cap"), ("Large & Mid Cap", "Large & Midcap"), ("Artificial Intelligence", "AI"), ("Xtrackers", "X Trackers"), ("Giftcity", "GIFT City"), ("GIFT City Fund", "Gift City Fund"), ("Whiteoak", "WhiteOak"), ("Alphagrep", "AlphaGrep"), ("Algoquant", "AlgoQuant"), ("Valuequest", "ValueQuest"), ("Lichfl", "LICHFL"), ("Amc ", "AMC "), ("One Alts", "ONE Alts"))

def tidy(n):
    """A name in capitals, made readable."""
    n = re.sub(r"\s+", " ", n.strip())
    if n.upper() == n:
        n = re.sub(r"[A-Z]+", lambda m: m[0] if m[0] in CAPS else m[0].lower() if m[0] in ("OF", "AND") else m[0].capitalize(), n)
    for a, b in FIX:
        n = n.replace(a, b)
    return n

same = lambda n: re.sub(r"[^a-z0-9]", "", re.sub(r"\b(ifsc|gift|city|fund|funds|of|fof|trust|the|and)\b", "", n.lower().replace("midcap", "mid cap").replace("&", " and ")).replace("artificial intelligence", "ai"))

def way(n):
    """Which way the money goes, judged by the name. Blank when the name does not say."""
    if re.search(r"(?i)\bex[- ]india", n):
        return "Out"
    if re.search(r"(?i)\bindia|nifty|bharat", n):
        return "In"
    return "Out" if re.search(r"(?i)global|international|\bus\b|world|china|emerging market|nasdaq|s&p 500|developed|signature cio", n) else ""

def owner(n):
    """The mutual fund house a fund belongs to, or blank."""
    if re.search(NOT, n):
        return ""
    w = n.lower().split()[0]
    known = {r[0].lower().split()[0]: r[0] for r in D.get("amcs", {}).get("rows", [])}
    return SHORT.get(w) or known.get(w) or ""

@every(12)
def gift():
    G, began = D.setdefault("gift", {}), time.monotonic()
    old, F = {f["id"]: f for f in G.get("funds", []) if f.get("id")}, []
    for k, kind in KINDS.items():
        page, last = 1, 1
        while page <= last:
            j = json.loads(get(API + "?" + urllib.parse.urlencode({"filter[fulltext]": "IFSC/" + k, "page[size]": 100, "page[number]": page}), timeout=40))
            last, page = j["meta"]["pagination"]["lastPage"], page + 1
            for r in j["data"]:
                e, i = r["attributes"]["entity"], r["id"]
                m = re.search(r"SC/" + k + r"/20(\d\d)-\d\d/0*(\d+)", e.get("registeredAs") or "", re.I)
                if not m or e["status"] != "ACTIVE" or any(f["id"] == i for f in F):
                    continue
                n = tidy(e["legalName"]["name"])
                made = dt.datetime.fromisoformat(e["creationDate"].replace("Z", "+00:00")) + dt.timedelta(hours=5.5) if e.get("creationDate") else None
                f = dict(id=i, n=n, k=kind, reg=e["registeredAs"].strip(" ."), y=int(m[1]), no=int(m[2]), amc=owner(n), way=way(n), made=made.date().isoformat() if made else "", lei=r["attributes"]["registration"]["initialRegistrationDate"][:10], url="https://search.gleif.org/#/record/" + i)
                if old.get(i, {}).get("seen"):
                    f["seen"] = old[i]["seen"]
                elif old and i not in old:
                    f["seen"] = today.isoformat()
                if "by" in old.get(i, {}):
                    f["by"] = old[i]["by"]
                F.append(f)
    if len(F) < .7 * len(old):
        raise ValueError(f"only {len(F)} funds, had {len(old)}")
    # The manager's name, for funds that no mutual fund house runs. Asked once for each fund.
    asked = 0
    for f in F:
        if not f["amc"] and "by" not in f and asked < 100 and time.monotonic() - began < 85:
            asked += 1
            try:
                b = json.loads(get(f"{API}/{f['id']}/fund-manager", timeout=20))["data"]["attributes"]["entity"]["legalName"]["name"]
                f["by"] = tidy(re.sub(r"(?i)\s*[,(-]*\s*\b(private limited|pvt\.? ltd\.?|limited|ltd\.?|llp)\b.*", "", b))
            except Exception as e:
                if getattr(e, "code", 0) == 404:
                    f["by"] = ""
            time.sleep(.3)
    note = ""
    try:
        t = get(LIST, timeout=30).decode("utf-8-sig")
        head, body = t.split("\n", 1)
        G["checked"] = (re.search(r"checked (\d+ \w+ \d{4})", head) or ["", ""])[1]
        T = [dict(n=r["Fund"], h=r["Fund house"], way=r["Direction"][:-5].title() if r["Direction"].endswith("bound") else "", into=r["Invests in"], min=r["Minimum"], who=r["Who can invest"], ter=r["Expense ratio (TER)"], load=r["Exit load"], url=r["Fund page"], src=r["Source"]) for r in csv.DictReader(io.StringIO(body)) if r.get("Fund")]
        if len(T) > 8:
            G["terms"] = T
    except Exception as e:
        note = f", terms {e}"[:60]
    G.update(funds=F, at=today.isoformat())
    return f"ok, {len(F)} funds, {sum(bool(f['amc']) for f in F)} of fund houses, {asked} managers asked, {len(G.get('terms', []))} with terms{note}"

def join():
    """The funds of mutual fund houses and every retail fund, with their terms and what is typed in manual.json."""
    M, G = json.load(open("manual.json", encoding="utf-8")).get("gift", {}), D.get("gift", {})
    for f in G.get("funds", []):  # a fund house may run one under another name
        f["amc"] = f["amc"] or owner(f.get("by") or "-")
    rows = {same(f["n"]): dict(f) for f in G.get("funds", []) if f["amc"] or f["k"] == "Retail"}
    for x in M.get("funds", []):
        k = same(x["n"])
        rows[k] = {**rows.get(k, {}), **x, "k": x.get("k") or rows.get(k, {}).get("k", ""), "n": rows.get(k, {}).get("n") or x["n"]}
    lost = []
    for t in G.get("terms", []):
        hit = [r for k, r in rows.items() if k == same(t["n"]) or t["n"].startswith("Standard Chartered") and "signaturecio" in k]
        if not hit:
            hit = [rows.setdefault(same(t["n"]), dict(n=t["n"], k="Retail", amc=owner(t["h"]) or t["h"]))]
            lost.append(t["n"])
        for r in hit:
            r.setdefault("k", "")
            r["k"] = r["k"] or "Retail"
            r.update({k: v for k, v in t.items() if v and k in ("way", "into", "min", "who", "ter", "load", "url", "src")}, sure=1)
    out = sorted(rows.values(), key=lambda r: (r.get("start") or r.get("open") or r.get("said") or r.get("made") or ""), reverse=True)
    for r in out:
        r["amc"] = r.get("amc") or house(r["n"])
        r["way"] = r.get("way") or way(r["n"])
    G.update(rows=out, totals=M.get("totals"), tsrc=M.get("totals_src"), size=M.get("size"))
    return f"ok, {len(out)} rows" + (f", not in GLEIF: {', '.join(lost)}" if lost else "")

SOURCES = (gift, join)
