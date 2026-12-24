#!/usr/bin/env python3
"""港交所披露易的"硬事实"（自选股里的港股）→ data/mkt/hk_facts.json：
  results  业绩公告的发布日（标题、日期；带报告期的英文标题）
  board    董事会会议通告里的业绩公布日期
  div      现金股息公告表格（每股金额、币种、除净日、派付日、是否特别股息）
  shares   月报表的已发行股数（扣除 / 含库存股，全部股份类别合计）
events_hk.py 每次运行时把英文公告清单交给 update()，只下载没解析过的新文件（每次最多 PER_RUN 份）。
用的地方：earnings_cal.py（历史业绩日、已公布的下次日期）、update.py（市值）、shareholder.py（派息、回购）、data_check.py（每日核对）。
第二上市的公司（京东、携程、腾讯音乐、新东方、微博、汽车之家、万国）没有月报表，回购也不逐日披露。
日志只打印数量。
"""
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "data" / "mkt" / "hk_facts.json"
HKT = timezone(timedelta(hours=8))
PER_RUN = 80
MONTHS = "January February March April May June July August September October November December".split()
_MO = "|".join(MONTHS)
DATE_PAT = re.compile(rf"(\d{{1,2}})\s+({_MO}),?\s+(\d{{4}})|({_MO})\s+(\d{{1,2}}),?\s+(\d{{4}})")


def kind_of(cat, title):
    """英文公告分类 → results / board / div / shares；其他返回 None。"""
    if "Monthly Return" in cat:
        return "shares"
    if "Announcement Form" in cat:
        return "div"
    if "Date of Board Meeting" in cat:
        return "board"
    if re.search(r"date of|board meeting|board action|poll|general meeting|supplement|clarif|warning|profit alert|release of", title, re.I):
        return None
    if re.search(r"(Quarterly|Interim|Final) Results", cat):
        return "results"
    # 二次上市公司的二季度业绩归在 Interim Report；部分公司把季度业绩发成内幕消息
    if re.search(r"Business Update|Interim/Half|Inside Information", cat) and "Subsidiary" not in cat and (
            re.search(r"\bresults\b.*(quarter|ended|interim|year)|(quarter|interim).*\bresults\b|update on the \d{4} \w+ quarter", title, re.I)
            and (re.search(r"quarter", title, re.I) or not re.search(r"interim report|half-year report", title, re.I))):
        return "results"
    return None


def find_dates(t):
    out = []
    for m in DATE_PAT.finditer(t or ""):
        a = m.groups()
        d, mo, y = (a[0], a[1], a[2]) if a[0] else (a[4], a[3], a[5])
        try:
            out.append(date(int(y), MONTHS.index(mo) + 1, int(d)))
        except ValueError:
            continue
    return out


def _i(s):
    s = (s or "").replace(",", "")
    return int(s) if s.isdigit() else 0


def parse_board(text, title, pub):
    """业绩公布日：会议日之后 3 天内若另有"公布日"取后者（阿里、网易、腾讯音乐、新东方的会议比公布早一天）。"""
    t = re.sub(r"\s+", " ", text or "")
    if not re.search(r"results", t, re.I):
        return None
    t = re.sub(r"(ended|ending|ends|end date|as (at|of))\s+(on\s+)?" + DATE_PAT.pattern, " ", t)  # 报告期末不是公布日
    ds = [d for d in find_dates(t) if pub < d <= pub + timedelta(days=130)]
    if not ds:
        return None
    if re.search(r"change|revis|postpone", title, re.I):
        return max(ds)
    f = min(ds)
    return max(d for d in ds if d <= f + timedelta(days=3))


def parse_div(text):
    g = lambda p: (re.search(p, text or "", re.S) or [None, None])[1]  # noqa: E731
    amt = re.compile(r"([A-Z]{3})\s+([\d.]+)\s+per share")
    decl, paid = amt.search(g(r"Dividend declared ([^\n]+)") or ""), amt.search(g(r"the dividend will be paid\s+([^\n]+)") or "")
    if not decl:
        return None
    d1 = lambda p: (lambda x: x[0].isoformat() if x else None)(find_dates(g(p) or ""))  # noqa: E731
    return {"ccy": decl[1], "amt": float(decl[2]), "pay_ccy": paid[1] if paid else None, "pay": float(paid[2]) if paid else None,
            "ex": d1(r"Ex-dividend date ([^\n]+)"), "payday": d1(r"Payment date ([^\n]+)"),
            "special": bool(re.search(r"Special", g(r"Dividend nature ([^\n]+)") or "")), "end": d1(r"For the financial year end ([^\n]+)")}


def parse_shares(text):
    """月报表 → {net 扣库存股, treasury, total}；同一类别因多个代码重复列示时只算一次。"""
    t, cls = text or "", {}
    if "FF301" in t[:40] or "Monthly Return" in t[:300]:
        i = t.find("II. Movements")
        j = t.find("\nIII.", i)
        for b in re.split(r"\n\s*\d+\. Class of shares", t[i:j if j > 0 else None])[1:]:
            m = re.search(r"Balance at close of the month\s+([\d,]+)(?:\s+([\d,]+))?(?:\s+([\d,]+))?", b)
            if m:
                cls[tuple(_i(x) for x in m.groups())] = 1
    else:
        for b in re.split(r"\nB\. Issued shares", t)[1:]:
            m = re.search(r"Closing balance\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)", b)
            if m:
                cls[tuple(_i(x) for x in m.groups())] = 1
    if not cls:
        return None
    return {"net": sum(k[0] for k in cls), "treasury": sum(k[1] for k in cls), "total": sum(k[2] or k[0] for k in cls)}


def parse(kind, title, pub, text):
    """一份公告 → 要存的字段；不需要正文的类型 text 可为空。解析不出返回 None。"""
    if kind == "results":
        return {"title": title[:120]}
    if kind == "board":
        d = parse_board(text, title, pub)
        return {"date": d.isoformat() if d else None}  # 没有业绩日期的（只议派息等）也存，避免重复下载
    if kind == "div":
        return parse_div(text)
    if kind == "shares":
        r = parse_shares(text)
        end = pub.replace(day=1) - timedelta(days=1)
        return {**r, "month": end.isoformat()[:7]} if r else None
    return None


def load():
    try:
        return json.loads(FACTS.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def save(f):
    for s in f.values():
        for k, days in (("results", 1000), ("board", 400), ("div", 800), ("shares", 400)):
            cut = (datetime.now(HKT).date() - timedelta(days=days)).isoformat()
            s[k] = sorted([x for x in s.get(k, []) if x["pub"] >= cut], key=lambda x: (x["pub"], x["id"]), reverse=True)
    FACTS.write_text(json.dumps(f, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def pdf_text(content, cap=20000):
    from pypdf import PdfReader
    s = ""
    for p in PdfReader(io.BytesIO(content)).pages:
        s += (p.extract_text() or "") + "\n"
        if len(s) > cap:
            break
    return s


def update(lists, get):
    """lists = {港股代码: [{id, dt, cat, title, link}]}（英文公告清单）；get(url) → response 或 None。"""
    f, todo, n = load(), [], 0
    for hk, rows in lists.items():
        s = f.setdefault(hk, {})
        for a in rows:
            k = kind_of(a["cat"], a["title"])
            if k and "Cancelled" not in a["cat"] and all(x["id"] != a["id"] for x in s.get(k, [])):
                todo.append((k, hk, a))
    todo.sort(key=lambda x: (x[0] != "results", x[2]["dt"]), reverse=False)
    bad = down = 0
    for k, hk, a in todo:
        text = None
        if k != "results":
            if down >= PER_RUN:
                continue
            down += 1
            r = get(a["link"])
            try:
                text = pdf_text(r.content) if r else None
            except Exception:  # noqa: BLE001
                text = None
            if not text:
                bad += 1
                continue
        rec = parse(k, a["title"], date.fromisoformat(a["dt"][:10]), text)
        if rec is None:
            bad += 1
            continue
        f[hk].setdefault(k, []).append({"id": a["id"], "pub": a["dt"], **rec})
        n += 1
    save(f)
    print(f"  披露易事实：新增 {n} 条，没解析出 {bad} 份", flush=True)
    return f


# ---------------------------------------------------------------- 给其他脚本用
def fx_hkd():
    """各币种 → 港元，取 data/fx_weekly.json 最新一周；没有时用近似值。"""
    out = {"HKD": 1.0, "USD": 7.8, "CNY": 1.17}
    try:
        u = json.loads((ROOT / "data" / "fx_weekly.json").read_text(encoding="utf-8"))["usd_per"]
        h = u["HKD"]["v"][-1]
        out.update({k: v["v"][-1] / h for k, v in u.items()}, USD=1 / h, HKD=1.0)
    except Exception:  # noqa: BLE001
        pass
    out["RMB"] = out["CNY"]
    return out


def next_board(facts, hk, today):
    """最近一份通告里还没到的业绩公布日 → (date, 通告日)。"""
    for x in facts.get(hk, {}).get("board", []):  # 新 → 旧，改期以最新的为准
        if x.get("date"):
            return (date.fromisoformat(x["date"]), x["pub"][:10]) if x["date"] >= today.isoformat() else None
    return None


def month_shares(facts, hk, today, max_age=70):
    """最近月报表的已发行股数（扣库存股）；太旧返回 None。"""
    x = (facts.get(hk, {}).get("shares") or [None])[0]
    if not x or (today - date.fromisoformat(x["pub"][:10])).days > max_age:
        return None
    return x


def dividends(facts, hk):
    """派息表格去重：同一次派息的更新公告以最新的为准（财年末 + 是否特别 + 除净日或金额相同）。"""
    out = []
    for x in facts.get(hk, {}).get("div", []):  # 新 → 旧
        if not x.get("ex"):
            continue
        if any(o["special"] == x["special"] and abs((date.fromisoformat(o["ex"]) - date.fromisoformat(x["ex"])).days) <= 21 for o in out):
            continue
        out.append(x)
    return out


def clean_buybacks(df):
    """翌日披露报表的回购记录去重：同一只股票 3 天内金额完全相同的是更正 / 重发，只留最后一份。"""
    d = df[df["shares"].fillna(0) > 0].reset_index(drop=True)
    d["_n"] = d["news_id"].astype(str)
    d = d.sort_values(["hk", "_n"])
    keep, last = [], {}
    for i, r in d.iterrows():
        k = (r["hk"], round(float(r["amount"]), 2), r["ccy"])
        o = last.get(k)
        if o is not None and abs((date.fromisoformat(str(r["date"])[:10]) - date.fromisoformat(str(d.at[o, "date"])[:10])).days) <= 3:
            keep.remove(o)
        last[k] = i
        keep.append(i)
    return d.loc[keep].drop(columns="_n")
