import urllib.request as u, json, io, zipfile, datetime as dt, concurrent.futures as cf
UA={"User-Agent":"market-dashboard/1.0 (personal feed reader)"}
N="https://nsearchives.nseindia.com/"; A="https://www.nseindia.com/api/"
F="https://fred.stlouisfed.org/graph/fredgraph.csv?cosd=2026-08-01&id="
S="https://www.sebi.gov.in/"
P="https://portal.amfiindia.com/"; M="https://www.amfiindia.com/"
T={
"sebi_rss":S+"sebirss.xml","sebi_mf1":S+"sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=16&smid=0","sebi_filings":S+"filings/mutual-funds.html","sebi_mfl":S+"sebiweb/home/HomeAction.do?doListing=yes&sid=3&ssid=39&smid=0","sebi_list3":S+"sebiweb/home/HomeAction.do?doListing=yes&sid=3",
"sebi_robots":S+"robots.txt","amfi_robots":M+"robots.txt","pamfi_robots":P+"robots.txt",
"amfi_xls":P+"spages/amnov2026repo.xls","amfi_pdf":P+"spages/amnov2026repo.pdf","amfi_nfo":M+"new-fund-offer","amfi_nfo2":M+"otherdata/new-fund-offers","amfi_home":M,"nav":P+"spages/NAVAll.txt","navopen":P+"spages/NAVOpen.txt","sch":P+"DownloadSchemeData_Po.aspx?mf=0",
"amfi_aum":M+"api/average-aum-fundwise","mfapi":"https://api.mfapi.in/mf/latest",
"idx":N+"content/indices/ind_close_all_24122026.csv",
"bhav":N+"products/content/sec_bhavdata_full_24122026.csv",
"52w":N+"content/CM_52_wk_High_low_24122026.csv",
"poi":N+"content/nsccl/fao_participant_oi_24122026.csv",
"fo":N+"content/fo/BhavCopy_NSE_FO_0_0_0_20261224_F_0000.csv.zip",
"n500":N+"content/indices/ind_nifty500list.csv",
"bulk":N+"content/equities/bulk.csv","block":N+"content/equities/block.csv",
"evcal":A+"event-calendar","board":A+"corporate-board-meetings?index=equities","ca":A+"corporates-corporateActions?index=equities",
"ipo":A+"ipo-current-issue","ipoup":A+"all-upcoming-issues?category=ipo",
"bis":"https://stats.bis.org/api/v1/data/WS_CBPOL/D.IN+US+XM+GB+JP+CN+AU+CA?lastNObservations=2&format=csv",
"rbihome":"https://www.rbi.org.in/","ccil":"https://www.ccilindia.com/web/ccil/tenorwise-indicative-yields","fbil":"https://www.fbil.org.in/",
"stoxx":"https://www.stoxx.com/document/Indices/Current/HistoricalData/h_sx5e.txt",
"cu":"https://api.gold-api.com/price/HG","xpt":"https://api.gold-api.com/price/XPT","eth":"https://api.gold-api.com/price/ETH",
"fxsyms":"https://api.frankfurter.dev/v1/latest?base=USD",
"dbn_cpi":"https://api.db.nomics.world/v22/series/IMF/CPI/M.IN.PCPI_PC_CP_A_PT?observations=1",
"robots_bis":"https://stats.bis.org/robots.txt","robots_ccil":"https://www.ccilindia.com/robots.txt","robots_rbi":"https://www.rbi.org.in/robots.txt","robots_nse":"https://www.nseindia.com/robots.txt","robots_nsea":N+"robots.txt",
}
ids="T10Y2Y T10YIE DFII10 BAMLH0A0HYM2 BAMLC0A0CM SOFR DFEDTARU DFEDTARL MORTGAGE30US DTWEXBGS CPIAUCSL CPILFESL PCEPILFE UNRATE PAYEMS A191RL1Q225SBEA ICSA UMCSENT INDIRLTLT01STM INDCPIALLMINMEI INDPRINTO01GYSAM DHHNGSP PCOPPUSDM PALUMUSDM ECBDFR DEXCHUS IRSTCI01INM156N NASDAQ100".split()
for i in ids: T["F_"+i]=F+i
def one(k):
    try:
        b=u.urlopen(u.Request(T[k],headers={} if k[:2]=="F_" else UA),timeout=25).read()
        if b[:2]==b"PK":
            z=zipfile.ZipFile(io.BytesIO(b)); b=z.read(z.namelist()[0])
        t=b.decode("utf-8","replace")
        if k[:2]=="F_": L=t.strip().splitlines(); return k,"OK "+L[0]+" | "+" | ".join(L[-2:])
        if k=="rbihome":
            import re; x=re.sub(r"<script.*?</script>|<[^>]+>"," ",t,flags=re.S); x=re.sub(r"\s+"," ",x); i=x.find("Repo Rate"); return k,f"OK {len(t)} "+x[max(0,i-300):i+1800]
        if k in("sebi_mf1","sebi_mfl","sebi_filings","sebi_list3","amfi_nfo","amfi_nfo2","amfi_home"):
            import re; h=re.findall(r'href=["\']([^"\']+)["\'][^>]*>\s*([^<]{4,120})',t); h=[x for x in h if re.search("fund|nfo|filing|aum|scheme",str(x),re.I)]; return k,f"OK {len(t)} title={re.findall('<title>(.*?)</title>',t,re.S)[:1]} "+str(h[:22])[:2200]
        return k,f"OK {len(t)} "+t[:900 if k!="idx" else 1500].replace("\n"," / ")
    except Exception as e: return k,"FAIL "+str(e)[:120]
with cf.ThreadPoolExecutor(6) as p:
    for k,r in p.map(one,T): print("@@",k,r,flush=True)
