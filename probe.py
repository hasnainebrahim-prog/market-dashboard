import urllib.request as u, json, re, io, csv, subprocess, sys
UA={"User-Agent":"market-dashboard/1.0 (personal feed reader)"}
def g(x,h=UA): return u.urlopen(u.Request(x,headers=h),timeout=25).read()
def sec(name,f):
    print("@@",name,flush=True)
    try: f()
    except Exception as e: print("  FAIL",repr(e)[:200],flush=True)
P="https://portal.amfiindia.com/"; M="https://www.amfiindia.com/"
import xlrd
def xls():
    b=xlrd.open_workbook(file_contents=g(P+"spages/amnov2026repo.xls")); s=b.sheet_by_index(0); print(b.sheet_names())
    for r in range(s.nrows):
        v=[(f"{c:.2f}" if isinstance(c,float) else str(c).replace("\n"," ")[:46]) for c in s.row_values(r)]
        if any(v): print(r,"|".join(v))
sec("xls",xls)
def prev():
    for m in ["oct2026","jul2026","apr2026","jan2026","dec2025"]:
        for e in ["xls"]:
            try: print(m,e,len(g(P+f"spages/am{m}repo.{e}")))
            except Exception as x: print(m,e,x)
sec("prev",prev)
def nfo():
    for q in ["","?Scheme_Id=","?Scheme_Id=1"]:
        try: print(q,g(M+"api/new-fund-offer"+q).decode()[:900])
        except Exception as x: print(q,x)
    t=g(M+"new-fund-offer").decode("utf-8","replace"); x=t.replace("\\",""); i=x.find("Axis Mutual Fund"); print(re.sub(r"\s+"," ",re.sub("<[^>]+>"," | ",x[i-200:i+9000]))[:2500])
    for m in list(re.finditer("Scheme_Id|scheme_id|SchemeName",x))[:2]: print("D",x[m.start()-200:m.start()+900])
sec("nfo",nfo)
def notes():
    t=g(M+"").decode("utf-8","replace").replace("\\",""); print(set(re.findall(r'[^"\s]*AMFI_Monthly_Note[^"\s]*',t)))
    for p in ["research-information/amfi-monthly","mutual-fund/amfi-monthly","amfi-monthly-note","otherdata/mf-sip","mutual-fund/sip"]:
        try: y=g(M+p).decode("utf-8","replace").replace("\\",""); print(p,len(y),list(set(re.findall(r'[^"\s]*(?:Monthly_Note|SIP)[^"\s]*\.(?:pdf|xlsx?)',y)))[:4])
        except Exception as x: print(p,x)
sec("notes",notes)
def ev():
    J=json.loads(g("https://www.nseindia.com/api/event-calendar")); from collections import Counter
    print(len(J),Counter(x["purpose"] for x in J).most_common(8))
sec("ev",ev)
