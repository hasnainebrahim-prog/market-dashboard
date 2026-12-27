import urllib.request as u, json, re, xlrd
UA={"User-Agent":"market-dashboard/1.0 (personal feed reader)"}
def g(x,h=UA): return u.urlopen(u.Request(x,headers=h),timeout=25).read()
b=xlrd.open_workbook(file_contents=g("https://portal.amfiindia.com/spages/amnov2026repo.xls"))
print("@@ start")
s=b.sheet_by_index(1)
for r in range(s.nrows):
    v=[str(c).replace("\n"," ")[:160] for c in s.row_values(r)]
    if any(v): print(r,"|".join(v))
s=b.sheet_by_index(0)
for r in range(106,s.nrows): print(r,str(s.row_values(r)[0:3])[:900])
print(g("https://www.amfiindia.com/api/new-fund-offer?Scheme_Id=14675").decode()[:1800])
t=g("https://www.amfiindia.com/research-information/amfi-monthly").decode("utf-8","replace").replace("\\","")
print(sorted(set(re.findall(r'[^"\s<>]*uploads/[^"<>]{0,120}?\.(?:pdf|xlsx?)',t)))[:25]); print([t[m.start()-150:m.start()+250] for m in list(re.finditer("November 2026|Nov-2026|Nov 2026",t))[:3]])
for q in ["1&fyId=1&periodId=1"]:
  for p in ["average-aum-schemewise","aum-schemewise","average-aum-fundwise"]:
    try: print(p,g(f"https://www.amfiindia.com/api/{p}?strType=Categorywise&fyId=1&periodId=1&MF_ID=9").decode()[:500])
    except Exception as e: print(p,e)
