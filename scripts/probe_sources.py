"""一次性探测（第二轮）：新数据源细节。结果写入 probe_out/，探测完删除。"""
import datetime as dt
import io
import json
import os
import re
import ssl
import traceback

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36",
      "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
OUT = "probe_out"
os.makedirs(OUT, exist_ok=True)
REPORT = []
today = dt.date.today()


def save(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(text)


def get(key, url, full=False, n=4000, note=None, **kw):
    try:
        r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=40, **kw)
        if r.encoding and r.encoding.lower() == "iso-8859-1":
            r.encoding = r.apparent_encoding
        REPORT.append(f"{key}\t{r.status_code}\t{len(r.content)}\t{r.headers.get('content-type', '')}\t{note or url}")
        t = r.text
        save(key + ".txt", t if full else t[:n])
        return r
    except Exception as e:  # noqa: BLE001
        REPORT.append(f"{key}\tERR\t{type(e).__name__} {str(e)[:150]}\t\t{note or url}")
        return None


def step(name, fn):
    try:
        fn()
    except Exception:  # noqa: BLE001
        REPORT.append(f"{name}\tEXC")
        save(name + "_err.txt", traceback.format_exc())


# ---------- 港交所：按股票查公告 ----------
def hkex():
    L = requests.get("https://www1.hkexnews.hk/ncms/script/eds/activestock_sehk_c.json", headers=UA, timeout=40).json()
    sid = {x["c"]: x["i"] for x in L}
    out = {}
    for c in ("00700", "03690", "01024", "09988"):
        d0 = (today - dt.timedelta(days=120)).strftime("%Y%m%d")
        u = ("https://www1.hkexnews.hk/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK"
             f"&stockId={sid[c]}&documentType=-1&fromDate={d0}&toDate={today:%Y%m%d}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=500&lang=zh")
        r = requests.get(u, headers=UA, timeout=40).json()
        rows = json.loads(r["result"]) if r.get("result") else []
        out[c] = rows
        REPORT.append(f"hkex_{c}\t{len(rows)}")
    save("hkex_bystock.json", json.dumps(out, ensure_ascii=False, indent=0))
    # 一份翌日披露报表
    nd = [x for x in out["00700"] if "翌日" in x.get("LONG_TEXT", "")]
    if nd:
        f = nd[0]
        r = requests.get("https://www1.hkexnews.hk" + f["FILE_LINK"], headers=UA, timeout=60)
        REPORT.append(f"nddr_file\t{r.status_code}\t{len(r.content)}\t{f['FILE_TYPE']}\t{f['FILE_LINK']}")
        if f["FILE_TYPE"].upper() == "PDF":
            from pypdf import PdfReader
            txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
            save("nddr_text.txt", txt)
        else:
            save("nddr_text.txt", r.text)


# ---------- 权益披露 ----------
def di():
    sd = (today - dt.timedelta(days=90)).strftime("%d/%m/%Y")
    ed = today.strftime("%d/%m/%Y")
    for c in ("700", "1024"):
        r = get(f"di_corp_{c}", f"https://di.hkex.com.hk/di/NSSrchCorpList.aspx?sa1=cl&scsd={sd}&sced={ed}&sc={c}&src=MAIN&lang=ZH", full=True)
        m = re.search(r'href="(NSAllFormList\.aspx[^"]+)"', r.text)
        if m:
            u = "https://di.hkex.com.hk/di/" + m.group(1).replace("&amp;", "&")
            get(f"di_forms_{c}", u, full=True)


# ---------- 新闻出版署 / 邮政局 ----------
def nppa():
    r = get("nppa_domestic", "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/gcwlyxspxx/", full=True)
    links = re.findall(r'href="([^"]+\.html?)"[^>]*>([^<]{2,80})', r.text)
    save("nppa_links.txt", "\n".join(f"{a}\t{b.strip()}" for a, b in links))
    for a, b in links:
        if "批准" in b or "审批" in b or "网络游戏" in b:
            u = requests.compat.urljoin(r.url, a)
            get("nppa_detail", u, full=True)
            break
    get("nppa_import", "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/jkwlyxspxx/", full=True)


def spb():
    r = get("spb_list", "https://www.spb.gov.cn/gjyzj/c100276/common_list.shtml", full=True)
    links = re.findall(r'href="([^"]+)"[^>]*>([^<]{2,80})', r.text)
    save("spb_links.txt", "\n".join(f"{a}\t{b.strip()}" for a, b in links))
    for a, b in links:
        if "快递" in b or "邮政行业" in b:
            get("spb_detail", requests.compat.urljoin(r.url, a), full=True)
            break


# ---------- 统计局目录与发布日程 ----------
def nbs_tree():
    from akshare.macro import macro_china_nbs as M
    root = M._get_nbs_root_id(1, "monthData")
    lines = []

    def walk(pid, depth, path):
        for n in M._get_nbs_tree(pid, 1, "monthData"):
            name = n.get("name") or n.get("_name")
            lines.append("  " * depth + str(name) + ("" if depth else f"   keys={list(n.keys())}"))
            p = path + [name]
            if depth < 3 and any(w in "".join(p) for w in ("工业", "国内贸易", "运输", "邮电", "邮政")):
                if n.get("isParent", True) and not n.get("isLeaf", False):
                    try:
                        walk(n["_id"], depth + 1, p)
                    except Exception as e:  # noqa: BLE001
                        lines.append("  " * (depth + 1) + f"ERR {type(e).__name__}")

    walk(root, 0, [])
    save("nbs_tree.txt", "\n".join(lines))
    REPORT.append(f"nbs_tree\tOK\t{len(lines)}")


def nbs_cal():
    get("nbs_http", "http://www.stats.gov.cn/sj/fbjh/", full=True)
    try:
        ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT@SECLEVEL=1")
        ctx.options |= 0x4  # OP_LEGACY_SERVER_CONNECT
        import urllib.request
        req = urllib.request.Request("https://www.stats.gov.cn/sj/fbjh/", headers=UA)
        b = urllib.request.urlopen(req, context=ctx, timeout=40).read()
        save("nbs_fbjh_legacy.txt", b.decode("utf-8", "ignore"))
        REPORT.append(f"nbs_fbjh_legacy\tOK\t{len(b)}")
    except Exception as e:  # noqa: BLE001
        REPORT.append(f"nbs_fbjh_legacy\tERR\t{type(e).__name__} {str(e)[:150]}")
    try:
        from curl_cffi import requests as cr
        r = cr.get("https://www.stats.gov.cn/sj/fbjh/", impersonate="chrome", timeout=40)
        save("nbs_fbjh_cffi.txt", r.text)
        REPORT.append(f"nbs_fbjh_cffi\t{r.status_code}\t{len(r.content)}")
    except Exception as e:  # noqa: BLE001
        REPORT.append(f"nbs_fbjh_cffi\tERR\t{type(e).__name__} {str(e)[:150]}")


# ---------- FRED 发布日程（不打印 URL） ----------
def fred_rel():
    key = os.environ.get("FRED_API_KEY")
    if not key:
        REPORT.append("fred_rel\tNOKEY")
        return
    res = {}
    for rid, nm in ((10, "CPI"), (50, "非农"), (53, "GDP"), (54, "PCE"), (46, "PPI"), (9, "零售")):
        r = requests.get("https://api.stlouisfed.org/fred/release/dates", params={
            "release_id": rid, "api_key": key, "file_type": "json", "realtime_start": "2026-11-01", "realtime_end": "2027-12-31",
            "include_release_dates_with_no_data": "true", "sort_order": "asc", "limit": 100}, timeout=40)
        ds = [x["date"] for x in r.json().get("release_dates", [])] if r.ok else []
        res[nm] = ds
        REPORT.append(f"fred_rel_{nm}\t{r.status_code}\t{len(ds)}")
    save("fred_rel.json", json.dumps(res, ensure_ascii=False))


# ---------- 其他 ----------
def misc():
    get("fed_fomc", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", full=True)
    get("finmind_2330", "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockMonthRevenue&data_id=2330&start_date=2023-01-01", n=3000)
    get("twse_mops_alt", "https://mopsov.twse.com.tw/server-java/FileDownLoad?step=9&functionName=show_file2&fileName=t21sc03_115_10.csv", n=500)
    r = get("openrouter_rank", "https://openrouter.ai/rankings", full=True)


for nm, fn in (("hkex", hkex), ("di", di), ("nppa", nppa), ("spb", spb), ("nbs_tree", nbs_tree), ("nbs_cal", nbs_cal),
               ("fred_rel", fred_rel), ("misc", misc)):
    step(nm, fn)

save("REPORT.tsv", "\n".join(REPORT))
print("\n".join(r.split("\t")[0] + " " + r.split("\t")[1] for r in REPORT))
