import runpy,json
runpy.run_path("refresh.py",run_name="__main__")
D=json.load(open("site/data.json"));print("LEAD",D["lead"]);print("FLOW",D["flows"]);print("YLD",[(y["c"],y["n"],y["v"],y["bp"]) for y in D["yields"]])
for n in D["news"]:print("NEWS",n["imp"],n["tag"],n["date"][5:16],n["src"],"|",n["h"][:95])
for q in D["quotes"]:print("QUOTE",q["n"],q["v"],q["d"],q["w"],q["date"],q["src"])
