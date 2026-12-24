"""一次性核对用：港交所披露易 公告清单、业绩公告 / 派息表格 / 月报表 / 董事会通告 / 翌日披露报表 → data/probe/（只在分支上，不进 main）"""
import gzip, io, json, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
import pandas as pd, yaml
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import events_hk as E
from pypdf import PdfReader
OUT = E.DATA / "probe"; OUT.mkdir(exist_ok=True)
cfg = yaml.safe_load((E.ROOT / "config.yaml").read_text())
st = {str(s["hk_code"]).zfill(5): s for s in cfg["stocks"] if s.get("hk_code")}
ids = E.stock_ids()
def lst(hk):
    out = {}
    t = E.TODAY
    for k in range(5):  # 每段 6 个月，回到约 2.5 年前
        d1, d0 = t - timedelta(days=183*k), t - timedelta(days=183*(k+1))
        u = (f"{E.HKEX}/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK&stockId={ids[hk]}"
             f"&documentType=-1&fromDate={d0:%Y%m%d}&toDate={d1:%Y%m%d}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=1000&lang=en")
        r = E.get(u)
        res = r.json().get("result") if r else None
        for x in (json.loads(res) if res and res != "null" else []):
            out[x["NEWS_ID"]] = {"id": x["NEWS_ID"], "dt": datetime.strptime(x["DATE_TIME"], "%d/%m/%Y %H:%M").strftime("%Y-%m-%d %H:%M"),
                "cat": E.mask(E.clean(x.get("LONG_TEXT"))), "title": E.mask(E.clean(x.get("TITLE"))), "link": E.HKEX + x["FILE_LINK"], "ftype": x.get("FILE_TYPE", "")}
        time.sleep(.2)
    return hk, sorted(out.values(), key=lambda a: a["dt"], reverse=True)
with ThreadPoolExecutor(4) as ex: ann = dict(ex.map(lst, [h for h in st if h in ids]))
gzip.open(OUT / "ann.json.gz", "wt").write(json.dumps(ann, ensure_ascii=False))
print("公告", sum(map(len, ann.values())), flush=True)
def txt(a, cap):
    if a["ftype"].upper() != "PDF": 
        r = E.get(a["link"]); return E.MASK.sub("某中资机构", E.text_of(r.text))[:cap] if r else None
    r = E.get(a["link"], timeout=90)
    if not r: return None
    try:
        s = ""
        for p in PdfReader(io.BytesIO(r.content)).pages:
            s += (p.extract_text() or "") + "\n"
            if len(s) > cap: break
        return E.MASK.sub("某中资机构", s[:cap])
    except Exception: return None
y1, y2 = (E.TODAY - timedelta(days=460)).isoformat(), (E.TODAY - timedelta(days=800)).isoformat()
jobs = []
for hk, l in ann.items():
    n = 0
    for a in l:
        c = a["cat"]; k = None
        if re.search(r"(Quarterly|Interim|Final) Results", c) and a["dt"] >= y1: k, cap = "res", 130000
        elif re.search(r"Announcement Form", c) and a["dt"] >= y2: k, cap = "div", 5000
        elif re.search(r"Date of Board Meeting", c) and a["dt"] >= y1: k, cap = "bm", 3500
        elif "Monthly Return" in c:
            n += 1
            if n in (1, 2, 12, 13): k, cap = "mr", 12000
        if k: jobs.append((k, hk, a, cap))
print("待下载", pd.Series([j[0] for j in jobs]).value_counts().to_dict(), flush=True)
def do(j): return j, txt(j[2], j[3])
docs = {}
with ThreadPoolExecutor(5) as ex:
    for (k, hk, a, _), t in ex.map(do, jobs): docs.setdefault(k, []).append({"hk": hk, **a, "text": t})
for k, v in docs.items():
    gzip.open(OUT / f"{k}.json.gz", "wt").write(json.dumps(v, ensure_ascii=False)); print(k, len(v), "失败", sum(1 for x in v if not x["text"]), flush=True)
# 回购 400 天
nd = [(hk, a) for hk, l in ann.items() for a in l if "Next Day Disclosure" in a["cat"] and re.search(r"buy\s*-?\s*back|repurchase", a["cat"], re.I) and a["dt"] >= (E.TODAY - timedelta(days=400)).isoformat()]
print("翌日披露", len(nd), flush=True)
def bb(x):
    hk, a = x; t = txt(a, 60000)
    try: return hk, a, (E.parse_buyback_en(t) if t else None), t
    except Exception: return hk, a, None, t
rows, bad = [], []
with ThreadPoolExecutor(6) as ex:
    for hk, a, p, t in ex.map(bb, nd):
        if p is None or p[0] is None: bad.append({"hk": hk, **a, "text": (t or "")[:6000]}); continue
        for r in p[0] or [{"date": a["dt"][:10], "shares": 0, "high": None, "low": None, "amount": 0, "ccy": ""}]:
            rows.append({"hk": hk, "news_id": a["id"], **r, "issued": p[1], "mandate_pct": p[2]})
pd.DataFrame(rows).to_csv(OUT / "bb.csv", index=False); (OUT / "bb_bad.json").write_text(json.dumps(bad, ensure_ascii=False)); print("回购行", len(rows), "失败", len(bad))
# Yahoo：拆分后股数、财务 EPS、分红（全部自选股）
import yfinance as yf
yo = {}
for s in cfg["stocks"]:
    for c in {s["code"], s.get("consensus_code") or s["code"]}:
        try:
            t = yf.Ticker(c); i = t.info or {}
            q, a, bs = t.quarterly_income_stmt, t.income_stmt, t.quarterly_balance_sheet
            g = lambda df, n: {str(k)[:10]: E.num(v) for k, v in df.loc[n].items()} if n in df.index else {}
            yo[c] = {"info": {k: i.get(k) for k in ("sharesOutstanding", "impliedSharesOutstanding", "floatShares", "marketCap", "trailingEps", "forwardEps", "netIncomeToCommon", "currency", "financialCurrency", "currentPrice", "dividendRate", "trailingAnnualDividendRate", "exDividendDate")},
                "q": {n: g(q, n) for n in ("Diluted EPS", "Basic EPS", "Net Income Common Stockholders", "Total Revenue")}, "a": {n: g(a, n) for n in ("Diluted EPS", "Net Income Common Stockholders", "Total Revenue")},
                "bs": {n: g(bs, n) for n in ("Ordinary Shares Number", "Share Issued", "Treasury Shares Number")},
                "div": {str(k)[:10]: float(v) for k, v in t.dividends.items() if str(k)[:4] >= "2024"}, "splits": {str(k)[:10]: float(v) for k, v in t.splits.items()}}
        except Exception as e: print("Yahoo 失败", c, type(e).__name__)
(OUT / "yahoo.json").write_text(json.dumps(yo, default=str)); print("yahoo", len(yo))
