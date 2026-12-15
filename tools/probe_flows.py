"""临时探测（第二轮）。只打印公开数据的结构。"""
import re, requests, traceback
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
def show(name, fn):
    print(f"\n===== {name}")
    try: fn()
    except Exception: traceback.print_exc()
def sfc():
    for u in ["https://www.sfc.hk/-/media/EN/pdf/spr/2026/12/04/Short_Position_Reporting_Aggregated_Data_20261204.csv",
              "https://www.sfc.hk/-/media/EN/pdf/spr/2025/06/06/Short_Position_Reporting_Aggregated_Data_20250606.csv"]:
        r = requests.get(u, headers=UA, timeout=40); print(r.status_code, r.headers.get("content-type"), len(r.content)); print(r.text[:500])
    r = requests.get("https://www.sfc.hk/en/Regulatory-functions/Market/Short-position-reporting/Aggregated-reportable-short-positions-of-specified-shares/Latest-CSV", headers=UA, timeout=40, allow_redirects=True)
    print("latest", r.status_code, r.url, r.headers.get("content-type"), r.text[:200])
def rng():
    u = "https://www.hkex.com.hk/eng/stat/smstat/dayquot/d261214e.htm"
    h = requests.head(u, headers=UA, timeout=30); print("head", h.status_code, h.headers.get("content-length"), h.headers.get("accept-ranges"))
    r = requests.get(u, headers={**UA, "Range": "bytes=-1200000"}, timeout=60); print("range", r.status_code, len(r.content), r.headers.get("content-range"))
    t = r.text; i = t.find("SHORT SELLING TURNOVER - DAILY REPORT"); print("found at", i)
    j = t.find("Total market turnover"); print(t[j-1500:j+400] if j > 0 else "no total")
    k = [m.start() for m in re.finditer(r"\n\s+700 ", t)]; print([t[x:x+130] for x in k[:3]])
    # older date
    r = requests.get("https://www.hkex.com.hk/eng/stat/smstat/dayquot/d251215e.htm", headers={**UA, "Range": "bytes=-1200000"}, timeout=60); print("old", r.status_code, len(r.content), "SHORT SELLING TURNOVER - DAILY REPORT" in r.text)
def sse():
    import akshare as ak
    d = ak.stock_margin_detail_sse(date="20261214"); print("sse detail", d.shape); print(d.head(3).to_string())
def em():
    for rep, extra in [("RPTA_RZRQ_LSHJ", ""), ("RPTA_RZRQ_LSDB", ""), ("RPTA_WEB_RZRQ_GGMX", "&filter=(DATE='2026-12-14')"), ("RPTA_WEB_BKJYMX", "&filter=(TRADE_DATE='2026-12-14')")]:
        u = f"https://datacenter-web.eastmoney.com/api/data/v1/get?reportName={rep}&columns=ALL&source=WEB&client=WEB&pageSize=3&pageNumber=1{extra}"
        try:
            j = requests.get(u, headers=UA, timeout=30).json(); res = j.get("result") or {}
            print(rep, j.get("success"), j.get("message"), res.get("count"), (res.get("data") or [])[:2])
        except Exception as e: print(rep, "ERR", e)
for n, f in [("SFC", sfc), ("RANGE", rng), ("SSE", sse), ("EM", em)]:
    show(n, f)
