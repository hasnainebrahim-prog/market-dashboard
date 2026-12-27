import urllib.request as u, json, re, io, csv, datetime as dt, subprocess, sys, concurrent.futures as cf
UA={"User-Agent":"market-dashboard/1.0 (personal feed reader)"}
def g(x,h=UA): return u.urlopen(u.Request(x,headers=h),timeout=25).read()
def sec(name,f):
    print("@@",name,flush=True)
    try: f()
    except Exception as e: print("  FAIL",repr(e)[:200],flush=True)
P="https://portal.amfiindia.com/"; M="https://www.amfiindia.com/"
def xls():
    subprocess.run([sys.executable,"-m","pip","-q","install","xlrd"],check=True); import xlrd
    s=xlrd.open_workbook(file_contents=g(P+"spages/amnov2026repo.xls")).sheet_by_index(0)
    for r in range(s.nrows):
        v=[str(c)[:42] for c in s.row_values(r) if c!=""]
        if v: print("  ",r,"|".join(v))
sec("xls",xls)
def sch():
    R=list(csv.reader(io.StringIO(g(P+"DownloadSchemeData_Po.aspx?mf=0").decode("utf-8","replace"))))
    print("  ",R[0]); 
    def d(x):
        for f in("%d-%b-%Y","%d-%m-%Y","%d/%m/%Y"):
            try: return dt.datetime.strptime(x.strip(),f).date()
            except: pass
    rec=sorted([(str(d(r[7])),str(d(r[8])),r[0],r[2],r[3],r[4]) for r in R[1:] if len(r)>8 and d(r[7]) and d(r[7])>dt.date(2026,11,25)])
    print("  ",len(rec)); [print("  ",x) for x in rec[-60:]]
sec("sch",sch)
def aum():
    for q in ["?fy_id=1","?fyId=1","?fyId=1&periodId=2&strType=Typewise&MF_ID=0","?strType=Categorywise&fyId=1&periodId=1&MF_ID=0","?fyId=1&strType=Fundwise"]:
        try: print("  ",q,g(M+"api/average-aum-fundwise"+q).decode()[:700])
        except Exception as e: print("  ",q,e)
sec("aum",aum)
def pages():
    t=g(M+"new-fund-offer").decode("utf-8","replace"); i=[m.start() for m in re.finditer("NFO|New Fund Offer",t)]
    print("  ",len(i)); [print("  ..",re.sub(r"\s+"," ",re.sub("<[^>]+>"," ",t[k-80:k+260]))) for k in i[:6]]
    js=set(re.findall(r'src="(/_next/[^"]+\.js)"',t)); api=set()
    def f(j):
        try: return set(re.findall(r'["\'`](/?api/[A-Za-z0-9_/\-?=&${}.]+)',g(M+j[1:]).decode("utf-8","replace")))
        except Exception: return set()
    with cf.ThreadPoolExecutor(8) as p:
        for a in p.map(f,js): api|=a
    print("  apis",len(js),sorted(api))
    x=re.sub(r"\\","",t); [print("  data",x[m.start()-100:m.start()+500]) for m in list(re.finditer(r"(?i)(launch|open)_?date",x))[:3]]
sec("nfo page",pages)
def sebi():
    t=g("https://www.sebi.gov.in/sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=39&smid=0").decode("utf-8","replace")
    i=t.find("filings/mutual-funds/dec-2026"); print("  ",t[i-700:i+900]); print("  n",len(re.findall("filings/mutual-funds/[a-z]{3}-2026",t)))
sec("sebi",sebi)
def poi(): print(g("https://nsearchives.nseindia.com/content/nsccl/fao_participant_oi_24122026.csv").decode())
sec("poi",poi)
def feeds():
    for x in ["https://www.moneycontrol.com/rss/mfnews.xml","https://www.business-standard.com/rss/markets/mutual-fund-10611.rss","https://cafemutual.com/rss","https://www.financialexpress.com/money/mutual-funds/feed/","https://www.livemint.com/rss/money","https://www.livemint.com/rss/mutual-funds","https://economictimes.indiatimes.com/mf/rssfeeds/359241701.cms","https://economictimes.indiatimes.com/mf/mf-news/rssfeeds/1107225967.cms","https://www.thehindubusinessline.com/portfolio/mutual-funds/feeder/default.rss","https://www.thehindubusinessline.com/markets/mutual-funds/feeder/default.rss","https://www.etmoney.com/rss","https://www.angelone.in/news/rss.xml","https://www.financialexpress.com/market/feed/","https://www.moneycontrol.com/robots.txt","https://www.financialexpress.com/robots.txt","https://www.business-standard.com/robots.txt"]:
        try:
            t=g(x).decode("utf-8","replace"); T=re.findall(r"<title>(.*?)</title>",t,re.S); print("  ",x,len(T),[re.sub(r"<!\[CDATA\[|\]\]>","",a).strip()[:90] for a in T[1:9]] if "robots" not in x else t[:500].replace("\n","/"), re.findall("<pubDate>(.*?)</pubDate>",t)[:1])
        except Exception as e: print("  ",x,str(e)[:90])
sec("feeds",feeds)
def rbi():
    t=g("https://www.rbi.org.in/").decode("utf-8","replace"); i=t.find("Government Securities Market"); print(re.sub(r"\s+"," ",t[i-200:i+2500]))
sec("rbi",rbi)
def bis():
    for x in ["https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.IN+US+XM+GB+JP+CN?lastNObservations=1&format=csv","https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN+US+XM+GB+JP+CN/all?lastNObservations=1&format=csv"]:
        try: print(g(x,{**UA,"Accept":"*/*"}).decode()[:1500])
        except Exception as e: print("  ",e)
sec("bis",bis)
def dbn():
    j=json.loads(g("https://api.db.nomics.world/v22/series/IMF/CPI/M.IN.PCPI_PC_CP_A_PT?observations=1&metadata=0")); s=j["series"]["docs"][0]; print(s["period"][-3:],s["value"][-3:])
sec("dbn",dbn)
def cp():
    for x in ["https://api.mospi.gov.in/api/cpi/getCPIIndex?base_year=2024&year=2026&month_code=11&limit=3","https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv"]:
        try: print(x,g(x).decode()[-300:])
        except Exception as e: print("  ",x,e)
sec("cp",cp)
