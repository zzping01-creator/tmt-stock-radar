"""临时探测：港交所沽空 / 日报、证监会淡仓、沪深交易所两融。只打印公开数据的结构。"""
import re, io, datetime as dt, requests, traceback
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def show(name, fn):
    print(f"\n===== {name}")
    try: fn()
    except Exception: traceback.print_exc()
def txt(u):
    r = requests.get(u, headers=UA, timeout=40); print("status", r.status_code, "len", len(r.content), r.headers.get("content-type"))
    return r
def ashtmain():
    r = txt("https://www.hkex.com.hk/eng/stat/smstat/ssturnover/ncms/ASHTMAIN.HTM")
    t = re.sub(r"<[^>]+>", " ", r.text).splitlines(); t=[x for x in t if x.strip()]
    print("\n".join(t[:25])); print("....."); print("\n".join(t[-25:]))
def dayquot():
    for d in ["d261215e.htm", "d261212e.htm", "d260615e.htm", "d251215e.htm"]:
        r = txt("https://www.hkex.com.hk/eng/stat/smstat/dayquot/" + d)
        if r.status_code != 200: continue
        t = re.sub(r"<[^>]+>", " ", r.text).splitlines()
        if d != "d261215e.htm" and d != "d261212e.htm": continue
        print("\n".join(t[:60]))
        for kw in ["SHORT SELLING", "TOTAL", "Turnover", "TURNOVER"]:
            idx = [i for i, x in enumerate(t) if kw in x][:6]
            for i in idx:
                print(f"--- [{kw} @ {i}]"); print("\n".join(t[max(0,i-3):i+8]))
        q = [i for i,x in enumerate(t) if re.match(r"^\s*\*?\s*700\s", x)]
        for i in q[:3]: print("--- 700"); print("\n".join(t[i-2:i+4]))
        break
def sfc():
    base = dt.date(2026, 12, 11)
    for k in range(4):
        d = base - dt.timedelta(days=7*k)
        for lang in ["EN"]:
            u = f"https://www.sfc.hk/-/media/{lang}/pdf/spr/{d:%Y/%m/%d}/Short_Position_Reporting_Aggregated_Data_{d:%Y%m%d}.csv"
            r = txt(u)
            if r.status_code == 200:
                print(r.text[:600]); return
def sse():
    r = requests.get("https://query.sse.com.cn/marketdata/tradedata/queryMargin.do", headers={**UA, "Referer": "https://www.sse.com.cn/"},
        params={"isPagination":"true","beginDate":"20261201","endDate":"20261215","tabType":"","stockCode":"","pageHelp.pageSize":"5000","pageHelp.pageNo":"1","pageHelp.beginPage":"1","pageHelp.cacheSize":"1","pageHelp.endPage":"5"}, timeout=30)
    print("status", r.status_code); j=r.json(); print((j.get("result") or [])[:2])
    import akshare as ak
    d = ak.stock_margin_detail_sse(date="20261212"); print("sse detail", d.shape); print(d.head(3).to_string())
def szse():
    import akshare as ak
    d = ak.stock_margin_szse(date="20261212"); print(d.to_string())
    d = ak.stock_margin_detail_szse(date="20261212"); print("szse detail", d.shape); print(d.head(3).to_string())
def jin10():
    import akshare as ak
    d = ak.stock_margin_szse_js(); print(d.shape); print(d.tail(3).to_string())
for n, f in [("ASHTMAIN", ashtmain), ("dayquot", dayquot), ("SFC", sfc), ("SSE", sse), ("SZSE", szse), ("jin10", jin10)]:
    show(n, f)
