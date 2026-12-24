#!/usr/bin/env python3
"""
港股公司事件（自选股中的港股）：回购、董事 / 大股东增减持、重要公告  →  data/hk_events.json

来源（均为公开数据）：
  港交所披露易 titleSearchServlet（按股票查公告）        公告列表
  港交所披露易 翌日披露报表 PDF（"股份購回"类）           每日回购股数、金额、价格
  港交所权益披露 di.hkex.com.hk（NSAllFormList）          董事 / 大股东权益变动申报
缓存：data/mkt/hk_ann.json（公告）、data/mkt/hk_buyback.csv（回购逐日）、data/mkt/hk_di.json（权益披露）
日志只打印数量和日期。
"""
import io
import json
import os
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import pandas as pd
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hkex_facts  # noqa: E402
from modules_ext import MASK  # noqa: E402  页面不显示的机构名

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36"}
HKEX = "https://www1.hkexnews.hk"
FX_HKD = hkex_facts.fx_hkd()  # 回购金额统一折成港元（最近一周汇率）
DI = "https://di.hkex.com.hk/di/"
WARN = []
TODAY = datetime.now(HKT).date()
DEBUG = Path(os.environ["DEBUG_DIR"]) if os.environ.get("DEBUG_DIR") else None
if DEBUG:
    DEBUG.mkdir(parents=True, exist_ok=True)


def warn(m):
    WARN.append(m)
    print("  ! " + m, flush=True)


def now_str():
    return datetime.now(HKT).strftime("%Y-%m-%d %H:%M")


def mask(s):
    return "某中资机构" if MASK.search(s or "") else (s or "")


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def write_json(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def get(url, tries=3, **kw):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=kw.pop("timeout", 40), **kw)
            if r.status_code == 200:
                return r
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2 + 3 * i)
    return None


def num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except Exception:  # noqa: BLE001
        return None


# ============================================================ 公告
# 披露易的分类（LONG_TEXT）→ 页面上的类型；不在名单里的公告不展示
ANN_TYPES = [
    ("配售与发行", r"根據一般性授權發行股份|配售|供股|可換股|發行股份|認股權證"),
    ("回购计划", r"公告及通告.*股份購回|購回授權|回購"),
    ("业绩", r"季度業績|中期業績|末期業績|年度業績|盈利警告|盈利預告|業績"),
    ("交易与重组", r"須予披露的交易|主要交易|關連交易|非常重大|收購|分拆|合併|私有化|要約"),
    ("股权激励", r"股份計劃|股份獎勵|購股權"),
    ("董事与管理层", r"董事名單|更換董事|更換行政總裁|董事會組成|董事委任|辭任"),
    ("派息", r"股息|分派|派息"),
    ("停复牌", r"停牌|復牌|短暫停止買賣"),
    ("监管与诉讼", r"監管|訴訟|調查|制裁"),
]
SKIP = r"月報表|債券及結構性產品|委任代表表格|展示文件|交易所買賣基金|公司資料報表|憲章文件|ESG|環境、社會及管治"


def ann_type(cat, title):
    if re.search(SKIP, cat):
        return None
    if "翌日披露報表" in cat:
        return "回购" if "股份購回" in cat else None
    for name, pat in ANN_TYPES:
        if re.search(pat, cat) or re.search(pat, title):
            return name
    return "其他" if cat.startswith("公告及通告") else None


def stock_ids():
    r = get("https://www1.hkexnews.hk/ncms/script/eds/activestock_sehk_c.json", timeout=60)
    return {x["c"]: x["i"] for x in r.json()} if r else {}


def fetch_ann(sid, d0, lang="zh"):
    u = (f"{HKEX}/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK&stockId={sid}"
         f"&documentType=-1&fromDate={d0:%Y%m%d}&toDate={TODAY:%Y%m%d}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=1000&lang={lang}")
    r = get(u)
    if not r:
        return None
    res = r.json().get("result")
    return json.loads(res) if res and res != "null" else []


def text_of(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def clean(t):
    return re.sub(r"\s+", " ", unescape(re.sub(r"<br\s*/?>", " / ", t or ""))).strip()


# ============================================================ 回购（翌日披露报表 PDF）
EN_MON = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September",
                                       "October", "November", "December"], 1)}


def en_date(s):
    m = re.search(r"(\d{1,2}) (January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})", s)
    if m:
        return f"{m.group(3)}-{EN_MON[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s) or re.search(r"(\d{2})/(\d{2})/(\d{4})", s)
    if m and len(m.group(1)) == 4:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def parse_buyback_en(txt):
    """英文版翌日披露报表的"A. Repurchase report"：逐个交易日取股数、最高 / 最低价、金额。"""
    i = txt.find("A. Repurchase report")
    if i < 0:
        i = txt.find("Repurchase report")
    seg = txt[i:i + 12000] if i >= 0 else ""
    seg = re.split(r"B\. Additional information|Total number (?:of )?shares\s*repurchased", seg)[0]
    D = r"(\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4})"
    parts = re.split(D, seg)
    rows = []
    for k in range(1, len(parts) - 1, 2):
        chunk = parts[k + 1]
        ms = re.search(r"([\d,]{2,})\s*Share\(s\)", chunk) or re.search(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{3,})(?![\d.,])", chunk)
        if not ms:
            continue
        rest = chunk[ms.end():]
        nums = [num(x) for x in re.findall(r"(?<![\w.])(\d[\d,]*\.?\d*)(?![\w])", rest)]
        nums = [x for x in nums if x is not None]
        cm = re.search(r"\b(HKD|USD|RMB|CNY)\b", rest)
        if len(nums) < 2:
            continue
        hi, lo, amt = (nums[-3], nums[-2], nums[-1]) if len(nums) >= 3 else (nums[-2], nums[-2], nums[-1])
        rows.append({"date": en_date(parts[k]), "shares": num(ms.group(1)), "high": hi, "low": lo, "amount": amt,
                     "ccy": cm.group(1) if cm else "HKD"})
    rows = [r for r in rows if r["date"] and r["shares"] and r["amount"] and r["amount"] >= r["shares"] * 0.01]
    full = txt[i:i + 20000] if i >= 0 else ""
    if not rows:
        mt = re.search(r"Total number (?:of )?shares\s*repurchased\s*([\d,]+)", full)
        ma = re.search(r"(?:Grand total paid|Aggregate price paid)\s*\$?\s*(?:(HKD|USD|RMB|CNY)\s*)?([\d,]+\.?\d*)\s*(HKD|USD|RMB|CNY)?", full)
        md = re.search(D, seg)
        if mt and ma and md and num(mt.group(1)):
            rows.append({"date": en_date(md.group(1)), "shares": num(mt.group(1)), "high": None, "low": None,
                         "amount": num(ma.group(2)), "ccy": ma.group(1) or ma.group(3) or "HKD"})
    ms = re.search(r"Number of issued shares \(excluding treasury shares\) as of today\s*([\d,]+)", txt)
    mp = re.search(r"4\.\s*As a % of the number of issued shares[^\n]*\n\s*([\d.]+)\s*%", txt)
    if not rows and re.search(r"Total number (?:of )?shares\s*repurchased\s*[1-9]", full):
        rows = None
    return rows, (num(ms.group(1)) if ms else None), (num(mp.group(1)) if mp else None)


def parse_buyback(pdf_bytes):
    """返回 [{date, shares, high, low, amount, ccy}] 和公司已发行股份数。"""
    from pypdf import PdfReader
    txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_bytes)).pages)
    return parse_buyback_text(txt)


def parse_buyback_text(txt):
    """返回 (rows, issued, mandate_pct)；有"購回報告"但没解析出行时 rows=None（下次重试）。"""
    rows = []
    i = txt.find("購回報告")
    seg = txt[i:i + 6000] if i >= 0 else ""
    seg = seg.split("B. 在本交易所")[0]
    for m in re.finditer(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*([^\d]{0,20}?)\s*([\d,]+)\s*股\s*([\d.,]+)\s*([A-Z]{3})\s*([\d.,]+)\s*[A-Z]{3}\s*([\d.,]+)\s*([A-Z]{3})", seg):
        rows.append({"date": f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}", "shares": num(m.group(5)),
                     "high": num(m.group(6)), "low": num(m.group(8)), "amount": num(m.group(9)), "ccy": m.group(10)})
    if not rows:  # 只有合计行时
        mt = re.search(r"合共購回股份總數\s*([\d,]+)\s*股", seg)
        ma = re.search(r"合共付出的價格總額\s*\(元\)\s*([\d.,]+)\s*([A-Z]{3})", seg)
        md = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", seg)
        if mt and ma and md:
            rows.append({"date": f"{md.group(1)}-{int(md.group(2)):02d}-{int(md.group(3)):02d}", "shares": num(mt.group(1)),
                         "high": None, "low": None, "amount": num(ma.group(1)), "ccy": ma.group(2)})
    if not rows and DEBUG:
        (DEBUG / f"bb_{abs(hash(txt)) % 10**8}.txt").write_text(txt[:8000], encoding="utf-8")
    if not rows and i >= 0 and re.search(r"合共購回股份總數\s*[1-9]", seg):
        rows = None
    ms = re.search(r"截至本日已發行股份數目（不包括庫存股份）\s*([\d,]+)\s*股", txt)
    mp = re.search(r"佔購回授權的決議獲通過當日的已發行股份（不包括庫存股份）數目的百分比\s*([\d.]+)\s*%", txt)
    return rows, (num(ms.group(1)) if ms else None), (num(mp.group(1)) if mp else None)


# ============================================================ 权益披露
FIRM = re.compile(r"BlackRock|UBS|JPMorgan|J\.P\. Morgan|Morgan Stanley|Citigroup|Goldman|HSBC|Credit Suisse|BNP|Barclays|Vanguard|"
                  r"Bank|Securities|State Street|Société|Societe|Deutsche|Nomura|Mizuho|Capital Group|Fidelity|FMR|Invesco|"
                  r"Norges|Schroders|Templeton|Allianz|Prudential|Temasek|GIC|Merrill|銀行|證券|基金", re.I)


def di_code_map():
    """权益披露“作出披露的原因”代码表（缓存）。"""
    p = MKT / "di_codes.json"
    old = load_json(p, {})
    if old.get("_date", "") >= (TODAY - timedelta(days=60)).isoformat() and len(old) > 20:
        return old
    out = {"_date": TODAY.isoformat()}
    for ft in ("CS", "DA", "IS"):
        r = get(f"{DI}NSStdCode.aspx?ft={ft}&lang=ZH&hideBanner=1")
        if not r:
            continue
        r.encoding = "utf-8"
        t = text_of(r.text)
        for code, desc in re.findall(r"(?<!\d)(\d{4}) (你[^0-9]{2,80}?)(?= \d{3,5} | *$)", t):
            out.setdefault(code, desc.strip().rstrip("：:")[:60])
    if len(out) > 20:
        write_json(p, out)
        return out
    return old


def direction(code):
    c = str(code)[:2]
    return {"10": "增持", "11": "买入", "12": "卖出", "13": "借贷/其他", "14": "其他", "15": "其他"}.get(c, "其他")


def fetch_di(hk, d0):
    sd, ed = d0.strftime("%d/%m/%Y"), TODAY.strftime("%d/%m/%Y")
    r = get(f"{DI}NSSrchCorpList.aspx?sa1=cl&scsd={sd}&sced={ed}&sc={int(hk)}&src=MAIN&lang=ZH")
    if not r:
        return None
    m = re.search(r'href="(NSAllFormList\.aspx[^"]+)"', r.text)
    if not m:
        return []
    out, url, pg = [], DI + unescape(m.group(1)), 1
    while url and pg <= 10:
        r = get(url)
        if not r:
            break
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
            cells = [clean(re.sub("<[^>]+>", " ", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(cells) < 8 or not re.match(r"^[A-Z]{2}\d{8}E\d+", cells[0]):
                continue
            code = re.match(r"(\d{4})", cells[2])
            ls = "S" if "(S)" in cells[2] else ("P" if "(P)" in cells[2] else "L")
            dd = re.match(r"(\d{2})/(\d{2})/(\d{4})", cells[7])
            sh = re.match(r"([\d,]+)", cells[3])
            pct = re.match(r"([\d.]+)\(L\)", cells[6])
            out.append({"id": cells[0], "who": mask(cells[1]), "code": code.group(1) if code else "", "ls": ls,
                        "shares": num(sh.group(1)) if sh else None, "avg": num(re.sub(r"[^\d.]", "", cells[4].split("(")[0]) or "x"),
                        "pct_after": num(pct.group(1)) if pct else None,
                        "date": f"{dd.group(3)}-{dd.group(2)}-{dd.group(1)}" if dd else "",
                        "kind": "董事/高管" if cells[0][:1] == "D" else ("机构" if FIRM.search(cells[1]) else "大股东")})
        nxt = re.search(r'href="([^"]*NSAllFormList\.aspx[^"]*pg=%d[^"]*)"' % (pg + 1), r.text)
        url = (DI + unescape(nxt.group(1)).lstrip("/").replace("di/", "", 1)) if nxt else None
        pg += 1
    return out


# ============================================================ 主程序
def main():
    t0 = time.time()
    print("== 港股公司事件", flush=True)
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    opt = cfg.get("hk_events") or {}
    stocks = [s for s in cfg["stocks"] if s.get("hk_code")]
    MKT.mkdir(parents=True, exist_ok=True)

    # ---------- 公告 ----------
    ann = load_json(MKT / "hk_ann.json", {})
    ids = stock_ids()
    n_new = 0
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        if hk not in ids:
            warn(f"{s['name']} 不在披露易股票名单")
            continue
        have = ann.get(hk, [])
        d0 = TODAY - timedelta(days=int(opt.get("backfill_days", 180)) if not have else 21)
        rows = fetch_ann(ids[hk], d0)
        if rows is None:
            warn(f"{s['name']} 公告取数失败")
            continue
        seen = {x["id"] for x in have}
        for x in rows:
            if x["NEWS_ID"] in seen:
                continue
            cat, title = clean(x.get("LONG_TEXT")), clean(x.get("TITLE"))
            dt = datetime.strptime(x["DATE_TIME"], "%d/%m/%Y %H:%M")
            have.append({"id": x["NEWS_ID"], "dt": dt.strftime("%Y-%m-%d %H:%M"), "cat": mask(cat), "title": mask(title),
                         "link": HKEX + x["FILE_LINK"], "ftype": x.get("FILE_TYPE", ""), "type": ann_type(cat, title)})
            n_new += 1
        keep = (TODAY - timedelta(days=400)).isoformat()
        ann[hk] = sorted([a for a in have if a["dt"] >= keep], key=lambda a: a["dt"], reverse=True)
        time.sleep(0.3)
    write_json(MKT / "hk_ann.json", ann)
    print(f"  公告：新增 {n_new} 条", flush=True)

    # ---------- 回购（解析新的翌日披露报表） ----------
    bp = MKT / "hk_buyback.csv"
    bb = pd.read_csv(bp, dtype={"hk": str, "news_id": str}) if bp.exists() else pd.DataFrame(
        columns=["hk", "news_id", "date", "shares", "high", "low", "amount", "ccy", "issued", "mandate_pct"])
    done = set(bb["news_id"].astype(str))
    # 中文版 PDF 多用嵌入字体、提取不出文字，回购改读英文版：另按英文查一次"翌日披露报表 - 股份购回"
    en = load_json(MKT / "hk_bb_en.json", {})
    en_all = {}  # 全部英文公告 → hkex_facts（业绩日、派息表格、月报表）
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        if hk not in ids:
            continue
        have = en.get(hk, [])
        d0 = TODAY - timedelta(days=int(opt.get("backfill_days", 180)) if not have else 21)
        rows = fetch_ann(ids[hk], d0, lang="en")
        if rows is None:
            continue
        seen = {x["id"] for x in have}
        en_all[hk] = [{"id": x["NEWS_ID"], "dt": datetime.strptime(x["DATE_TIME"], "%d/%m/%Y %H:%M").strftime("%Y-%m-%d %H:%M"),
                       "cat": mask(clean(x.get("LONG_TEXT"))), "title": mask(clean(x.get("TITLE"))), "link": HKEX + x["FILE_LINK"]}
                      for x in rows if str(x.get("FILE_TYPE", "")).upper() == "PDF"]
        for x in rows:
            cat = clean(x.get("LONG_TEXT"))
            if x["NEWS_ID"] in seen or "Next Day Disclosure" not in cat or not re.search(r"buy\s*-?\s*back|repurchase", cat, re.I):
                continue
            dt = datetime.strptime(x["DATE_TIME"], "%d/%m/%Y %H:%M")
            have.append({"id": x["NEWS_ID"], "dt": dt.strftime("%Y-%m-%d %H:%M"), "link": HKEX + x["FILE_LINK"], "ftype": x.get("FILE_TYPE", ""),
                         "lang": "en", "type": "回购"})
        en[hk] = [a for a in have if a["dt"] >= (TODAY - timedelta(days=400)).isoformat()]
        time.sleep(0.2)
    write_json(MKT / "hk_bb_en.json", en)
    try:
        import earnings_cal
        facts = hkex_facts.update(en_all, lambda u: get(u, timeout=60))
        earnings_cal.sync_dates(cfg, facts, TODAY)
        earnings_cal.build(cfg, light=True)
    except Exception as e:  # noqa: BLE001
        warn(f"披露易事实 / 业绩日历更新失败：{type(e).__name__}")
    todo = [(hk, a) for hk, lst in en.items() for a in lst if a["id"] not in done and a["ftype"].upper() == "PDF"]
    todo.sort(key=lambda x: x[1]["dt"], reverse=True)
    cap = int(opt.get("pdf_per_run", 150))
    new_rows, fails = [], 0
    for hk, a in todo[:cap]:
        r = get(a["link"], timeout=60)
        if not r:
            fails += 1
            continue
        try:
            from pypdf import PdfReader
            txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
            if DEBUG and len(list(DEBUG.glob("en_*"))) < 12:
                (DEBUG / f"en_{a['id']}.txt").write_text(txt[:12000], encoding="utf-8")
            rows, issued, mpct = parse_buyback_en(txt) if a.get("lang") == "en" else parse_buyback_text(txt)
        except Exception:  # noqa: BLE001
            fails += 1
            continue
        if rows is None:  # 有回购但格式没解析出来：不记录，下次重试
            fails += 1
            continue
        if not rows:  # 只有注销等其他变动：记一条空行，避免反复下载
            new_rows.append({"hk": hk, "news_id": a["id"], "date": a["dt"][:10], "shares": 0, "high": None, "low": None,
                             "amount": 0, "ccy": "", "issued": issued, "mandate_pct": mpct})
        for x in rows:
            new_rows.append({"hk": hk, "news_id": a["id"], **x, "issued": issued, "mandate_pct": mpct})
    if new_rows:
        bb = pd.concat([bb, pd.DataFrame(new_rows)], ignore_index=True)
    bb = bb[bb["date"].astype(str) >= (TODAY - timedelta(days=400)).isoformat()]
    bb.to_csv(bp, index=False)
    print(f"  回购：待解析 {len(todo)} 份，本次解析 {min(len(todo), cap) - fails} 份，失败 {fails} 份，剩余 {max(0, len(todo) - cap)} 份", flush=True)

    # ---------- 权益披露 ----------
    di = load_json(MKT / "hk_di.json", {})
    codes = di_code_map()
    n_di = 0
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        have = di.get(hk, [])
        d0 = TODAY - timedelta(days=365 if not have else 45)
        rows = fetch_di(hk, d0)
        if rows is None:
            warn(f"{s['name']} 权益披露取数失败")
            continue
        m = {x["id"]: x for x in have}
        for x in rows:
            if x["id"] not in m:
                n_di += 1
            m[x["id"]] = x
        keep = (TODAY - timedelta(days=400)).isoformat()
        di[hk] = sorted([x for x in m.values() if x["date"] >= keep], key=lambda x: x["date"], reverse=True)
        time.sleep(0.3)
    write_json(MKT / "hk_di.json", di)
    print(f"  权益披露：新增 {n_di} 条", flush=True)

    # ---------- 汇总 ----------
    px = {}
    for s in stocks:
        p = DATA / "prices" / f"{s['code']}.csv"
        if p.exists():
            try:
                d = pd.read_csv(p)
                px[s["code"]] = float(d["close"].iloc[-1])
            except Exception:  # noqa: BLE001
                pass
    bbv = hkex_facts.clean_buybacks(bb)
    bbv["date"] = bbv["date"].astype(str)
    bbv["amt_hkd"] = bbv["amount"] * bbv["ccy"].map(lambda c: FX_HKD.get(str(c).upper(), 1.0))
    out_stocks, daily = [], {}
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        b = bbv[bbv["hk"].astype(str).str.zfill(5) == hk].drop_duplicates(["date", "shares", "amount"]).sort_values("date")

        def win(n):
            x = b[b["date"] >= (TODAY - timedelta(days=n)).isoformat()]
            return x["amt_hkd"].sum(), x["shares"].sum(), x["date"].nunique()
        a5, s5, d5 = win(7)
        a30, s30, d30 = win(30)
        a90, s90, d90 = win(90)
        issued = b["issued"].dropna().iloc[-1] if b["issued"].notna().any() else None
        mcap = issued * px[s["code"]] if issued and s["code"] in px else None
        ccy = b["ccy"].dropna().iloc[-1] if len(b) and b["ccy"].notna().any() else "HKD"
        lst = di.get(hk, [])
        ins = [x for x in lst if x["kind"] == "董事/高管" and x["date"] >= (TODAY - timedelta(days=90)).isoformat()]
        an = [a for a in ann.get(hk, []) if a["type"] and a["type"] != "回购" and a["dt"][:10] >= (TODAY - timedelta(days=30)).isoformat()]
        out_stocks.append({
            "code": s["code"], "hk": hk, "name": s["name"], "sector": s.get("sector", ""), "ccy": ccy,
            "bb_7d": round(a5 / 1e8, 3) if a5 else 0, "bb_30d": round(a30 / 1e8, 3) if a30 else 0, "bb_90d": round(a90 / 1e8, 3) if a90 else 0,
            "bb_days_30d": int(d30), "bb_days_90d": int(d90),
            "bb_pct_30d": round(s30 / issued * 100, 3) if issued and s30 else None,
            "bb_pct_90d": round(s90 / issued * 100, 3) if issued and s90 else None,
            "bb_mcap_30d": round(a30 / mcap * 100, 3) if mcap and a30 else None,
            "bb_last": b["date"].iloc[-1] if len(b) else None,
            "bb_avg_px": round(b[b["date"] >= (TODAY - timedelta(days=30)).isoformat()]["amount"].sum() / s30, 2) if s30 else None,
            "px": px.get(s["code"]),
            "mandate_pct": float(b["mandate_pct"].dropna().iloc[-1]) if b["mandate_pct"].notna().any() else None,
            "ins_n_90d": len(ins), "ins_buy_90d": sum(1 for x in ins if direction(x["code"]) in ("买入", "增持") and x["ls"] == "L"),
            "ins_sell_90d": sum(1 for x in ins if direction(x["code"]) == "卖出" and x["ls"] == "L"),
            "ann_30d": len(an)})
        for _, r in b[b["date"] >= (TODAY - timedelta(days=120)).isoformat()].iterrows():
            daily.setdefault(r["date"], {}).setdefault(s["name"], 0)
            daily[r["date"]][s["name"]] += round(float(r["amt_hkd"]) / 1e8, 4)

    di_rows = []
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        for x in di.get(hk, []):
            if x["date"] < (TODAY - timedelta(days=180)).isoformat():
                continue
            di_rows.append({**x, "hk": hk, "name": s["name"], "dir": direction(x["code"]), "reason": codes.get(x["code"], "")})
    di_rows.sort(key=lambda x: x["date"], reverse=True)

    ann_rows = []
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        for a in ann.get(hk, []):
            if not a["type"] or a["type"] == "回购" or a["dt"][:10] < (TODAY - timedelta(days=120)).isoformat():
                continue
            ann_rows.append({"dt": a["dt"], "hk": hk, "name": s["name"], "type": a["type"], "title": a["title"], "cat": a["cat"], "link": a["link"]})
    ann_rows.sort(key=lambda x: x["dt"], reverse=True)

    dates = sorted(daily)
    out = {"generated_at": now_str(), "today": TODAY.isoformat(), "stocks": out_stocks,
           "bb_daily": {"dates": dates, "rows": daily},
           "di": di_rows[:600], "ann": ann_rows[:800], "ann_types": [t for t, _ in ANN_TYPES] + ["其他"],
           "pending_pdf": max(0, len(todo) - cap), "warnings": WARN}
    write_json(DATA / "hk_events.json", out)
    print(f"  写入 hk_events.json：{len(out_stocks)} 只股票，回购日 {len(dates)} 天，权益披露 {len(di_rows)} 条，公告 {len(ann_rows)} 条；用时 {time.time() - t0:.0f} 秒", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
