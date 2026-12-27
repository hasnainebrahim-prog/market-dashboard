"""What fund houses change in their schemes: managers, exit loads, names, mergers, minimum amounts.
AMCs publish these in addenda on some 50 separate sites, many of which refuse automatic readers.
Value Research reads the addenda and lists them in one place, so each entry links to its note."""
import datetime as dt, html, json, re, time
from common import D, get, today
from deep import clean, every, house

SITE = "https://www.valueresearchonline.com/stories/"
KEEP, PAGES, PER_RUN = 90, 14, 50
SKIP = r"income distribution|\bidcw\b|dividend|\bnfo\b|new fund offer|launch|unit split|segregated"
KINDS = [("Fund manager", r"fund manag|manager change|co-manager"), ("Exit load", r"exit load"), ("Merger", r"merge"), ("Name", r"name (?:change|revis)|change in (?:the )?(?:scheme )?name|renam|scheme name"),
         ("Minimum amount", r"minimum|sip amount|instal"), ("Open or shut", r"suspen|resum|discontinu|subscription|restrict|limit|wind|matur|reopen"), ("Strategy", r"benchmark|fundamental|objective|asset allocation|attribute|categor|strateg|risk")]

def cells(table):
    """Rows of an HTML table, with merged cells filled in."""
    rows, held = [], {}
    for tr in re.findall(r"<tr.*?</tr>", table, re.S | re.I):
        row, c = [], 0
        for attrs, body in re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S | re.I):
            while held.get(c, [0])[0]:
                held[c][0] -= 1
                row.append(held[c][1])
                c += 1
            text = clean(body)
            span = re.search(r'rowspan="?(\d+)', attrs, re.I)
            if span and int(span[1]) > 1:
                held[c] = [int(span[1]) - 1, text]
            row.append(text)
            c += 1
        while held.get(c, [0])[0]:
            held[c][0] -= 1
            row.append(held[c][1])
            c += 1
        if any(row):
            rows.append(row)
    return rows

def people(s):
    s = re.sub(r"\([^)]*\)|\b(?:Mr|Ms|Mrs|Dr|CFA)\b\.?", " ", s)
    return {re.sub(r"\s+", " ", p).strip(" .") for p in re.split(r",|&|;|\band\b", s) if len(p.strip()) > 2 and not re.match(r"\s*(nil|na|none)\s*$", p, re.I)}

def article(n):
    page = get(n["url"], timeout=30).decode("utf-8", "replace")
    body = next((j["articleBody"] for j in (loads(x) for x in re.findall(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', page, re.S)) if j and j.get("articleBody")), "")
    if not body:
        raise ValueError("no text")
    first = clean(html.unescape(re.split(r"\n\s*\n", body.strip())[0]))
    n["b"] = first[:280]
    m = re.search(r"(?:effect(?:ive)?|from)(?: from| on)? ((?:[A-Z][a-z]+ \d{1,2}|\d{1,2} [A-Z][a-z]+),? \d{4})", first)
    if m:
        for f in ("%B %d %Y", "%d %B %Y"):
            try:
                n["eff"] = dt.datetime.strptime(m[1].replace(",", ""), f).date().isoformat()
            except ValueError:
                pass
    tables = [t for t in (cells(x) for x in re.findall(r"<table.*?</table>", page, re.S | re.I)) if len(t) > 1 and len(t[0]) > 1 and re.search(r"scheme|fund|existing|current", " ".join(t[0]), re.I)]
    if tables:
        head, *rows = tables[0]
        n["cols"], n["rows"] = head[:4], [r[:4] for r in rows if len(r) == len(head)][:60]
        n["count"] = len({r[0] for r in rows})
        if n["k"] == "Fund manager" and len(head) == 3:
            for r in n["rows"]:
                a, z = people(r[1]), people(r[2])
                r.append([sorted(z - a), sorted(a - z)])
    m = re.match(r"(?:The )?(.{2,45}?) (?:Mutual Fund|MF|AMC)\b", first)
    name = m[1] if m else n["rows"][0][0] if n.get("rows") else ""
    if name:
        n["amc"] = house(name)

def loads(s):
    try:
        j = json.loads(s, strict=False)
        return j if isinstance(j, dict) else None
    except ValueError:
        return None

@every(1)
def notices():
    have = {n["id"]: n for n in D.get("notices", [])}
    since, full = (today - dt.timedelta(days=KEEP)).isoformat(), bool(have) and D.get("noticesfull")
    for p in range(1, 3 if full else PAGES + 1):
        page = html.unescape(get(SITE + "type/1/fund-news/" + (f"page/{p}/" if p > 1 else ""), timeout=30).decode("utf-8", "replace"))
        got = re.findall(r'"story_id":"(\d+)","slug":"([^"]+)","story_headline":"([^"]*)".*?"story_date":"(\d{4}-\d\d-\d\d)', page, re.S)
        if not got:
            raise RuntimeError("the list has a new shape")
        for i, slug, h, d in got:
            h = clean(json.loads(f'"{h}"', strict=False))
            if i in have or d < since or re.search(SKIP, h, re.I):
                continue
            have[i] = dict(id=i, h=h, d=d, k=next((k for k, rx in KINDS if re.search(rx, h, re.I)), "Other"), url=f"{SITE}{i}/{slug}/", seen=today.isoformat())
        if min(g[3] for g in got) < since:
            break
        time.sleep(0.5)
    bad = 0
    for n in [n for n in sorted(have.values(), key=lambda n: n["d"], reverse=True) if "b" not in n and n.get("tries", 0) < 5][:PER_RUN]:
        try:
            article(n)
        except Exception as e:
            bad += 1
            n["tries"] = n.get("tries", 0) + 1
        time.sleep(0.4)
    D["notices"] = sorted((n for n in have.values() if n["d"] >= since), key=lambda n: (n["d"], n["id"]), reverse=True)
    left = sum("b" not in n for n in D["notices"])
    D["noticesfull"] = not left
    D["noticesat"] = today.isoformat()
    return f"ok, {len(D['notices'])} held, {left} without text"

SOURCES = (notices,)
