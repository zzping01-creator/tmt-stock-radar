#!/usr/bin/env python3
"""
工作台各模块的数据（在 update.py 之后运行）

读取 update.py 已保存的数据，再补抓少量公开数据，生成：
  data/southbound_module.json  港股通分析
  data/revisions.json          预期修正榜
  data/calendar.json           催化剂与解禁日历
  data/earnings_calendar.json  科技公司业绩日历（scripts/earnings_cal.py）
  data/home.json               首页汇总
用法：python scripts/modules.py           （正常运行）
      python scripts/modules.py --offline （不联网，只用已保存的数据，测试用）
"""
import json
import math
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
OFFLINE = "--offline" in sys.argv
EM = "https://datacenter-web.eastmoney.com/api/data/v1/get"
WARN = []


def warn(m):
    print("WARN:", m)
    WARN.append(m)


def num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def r1(x, d=1):
    v = num(x)
    return None if v is None else round(v, d)


def pct_change(new, old):
    new, old = num(new), num(old)
    if new is None or old in (None, 0):
        return None
    return (new - old) / abs(old) * 100


def load_json(name, default=None):
    p = DATA / name
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return default


def write_json(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"  写出 data/{name}")


def em_get(params, tries=2):
    last = None
    for i in range(tries):
        try:
            r = requests.get(EM, params=params, headers=UA, timeout=25)
            j = r.json()
            res = (j or {}).get("result") or {}
            return res.get("data") or []
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise last


def price_series(code):
    p = DATA / "prices" / f"{code}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"], index_col="date")
    return df["close"].dropna() if "close" in df else None


# ============================================================
# 1. 港股通
# ============================================================
def market_southbound_flow():
    """南向资金每日成交净买额（东方财富，原始单位百万元，这里换算成亿元）。"""
    rows = em_get({"sortColumns": "TRADE_DATE", "sortTypes": "-1", "pageSize": "300", "pageNumber": "1",
                   "reportName": "RPT_MUTUAL_DEAL_HISTORY", "columns": "ALL", "source": "WEB", "client": "WEB",
                   "filter": '(MUTUAL_TYPE="006")'})
    out = []
    for d in rows:
        v = num(d.get("NET_DEAL_AMT"))
        if v is None:
            continue
        out.append({"date": str(d.get("TRADE_DATE"))[:10], "net": round(v / 100, 2),
                    "buy": r1((num(d.get("BUY_AMT")) or 0) / 100, 2), "sell": r1((num(d.get("SELL_AMT")) or 0) / 100, 2)})
    out.sort(key=lambda x: x["date"])
    return out


def market_wide_holdings(day):
    """某一天全部港股通标的的持股（东方财富）。"""
    rows = []
    for page in range(1, 4):
        data = em_get({"sortColumns": "HOLD_MARKET_CAP", "sortTypes": "-1", "pageSize": "500",
                       "pageNumber": str(page), "reportName": "RPT_MUTUAL_STOCK_HOLDRANKS", "columns": "ALL",
                       "source": "WEB", "client": "WEB",
                       "filter": f"(INTERVAL_TYPE=\"1\")(RN=1)(TRADE_DATE='{day}')"})
        if not data:
            break
        rows.extend(data)
        if len(data) < 500:
            break
    out = {}
    for d in rows:
        code = str(d.get("SECUCODE") or d.get("SECURITY_CODE") or "").split(".")[0].zfill(5)
        if not code.strip("0"):
            continue
        name = d.get("SECURITY_NAME_ABBR") or d.get("SECURITY_NAME") or d.get("NAME") or code
        shares = num(d.get("HOLD_SHARES"))
        mcap = num(d.get("HOLD_MARKET_CAP"))
        px = num(d.get("CLOSE_PRICE")) or (mcap / shares if mcap and shares else None)
        out[code] = {"name": name, "shares": shares, "px": px, "pct": num(d.get("HOLD_SHARES_RATIO"))}
    return out


def build_southbound(cfg, latest):
    print("== 港股通模块")
    stocks = [s for s in cfg["stocks"] if s.get("hk_code")]
    names = {str(s["hk_code"]).zfill(5): s for s in stocks}
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "market": None, "universe": [],
           "sectors": [], "market_top": None, "notes": []}

    # 1a. 全市场南向资金
    flow = []
    if not OFFLINE:
        try:
            flow = market_southbound_flow()
        except Exception as e:  # noqa: BLE001
            warn(f"南向资金每日净买入抓取失败：{e}")
    if flow:
        net = [x["net"] for x in flow]
        streak = 0
        sign = 1 if net[-1] >= 0 else -1
        for v in reversed(net):
            if (v >= 0) == (sign > 0):
                streak += 1
            else:
                break
        out["market"] = {
            "unit": "亿港元",  # 东方财富南向成交额与港交所每日统计（港元）逐笔一致
            "latest": flow[-1],
            "sum5": round(sum(net[-5:]), 1), "sum20": round(sum(net[-20:]), 1), "sum60": round(sum(net[-60:]), 1),
            "streak": streak * sign,
            "series": flow[-120:],
        }

    # 1b. 自选股持股变化（update.py 已存的 southbound.csv）
    p = DATA / "southbound.csv"
    sb = pd.read_csv(p, dtype={"hk_code": str}) if p.exists() else pd.DataFrame()
    rows = []
    DAILY = {}
    for code, s in names.items():
        d = sb[sb["hk_code"] == code] if not sb.empty else pd.DataFrame()
        if d.empty:
            continue
        em = d[d["src"] == "eastmoney"]
        hx = d[d["src"] == "hkex"]
        # 东方财富历史长，优先用；但东方财富可能停更（如个股一度调出港股通后不再更新），
        # 停更时最新值以港交所为准：东方财富末日之后的港交所数据接在后面，断档超过 7 天就只用港交所
        if len(em) >= 25:
            em_last = str(em["date"].max())
            tail = hx[hx["date"].astype(str) > em_last]
            if len(tail) and (pd.Timestamp(str(tail["date"].min())) - pd.Timestamp(em_last)).days > 7:
                d = hx
            else:
                d = pd.concat([em, tail])
        else:
            d = hx
        if d.empty:
            continue
        d = d.sort_values("date").drop_duplicates("date", keep="last")
        pct = d["pct"].astype(float).values
        sh = pd.to_numeric(d["shares"], errors="coerce").values
        dates = list(d["date"].astype(str))
        px = price_series(s["code"])
        last_px = float(px.iloc[-1]) if px is not None and len(px) else None

        def chg(k):
            return round(float(pct[-1] - pct[-1 - k]), 3) if len(pct) > k else None

        def flow_k(k):
            if len(sh) > k and not np.isnan(sh[-1]) and not np.isnan(sh[-1 - k]) and last_px:
                return round((sh[-1] - sh[-1 - k]) * last_px / 1e8, 2)
            return None

        # 每日估算净买入（持股数变化 × 当日收盘价，亿港元），给热力图用
        daily = {}
        if px is not None and len(px):
            pxs = px.copy()
            pxs.index = pd.to_datetime(pxs.index).strftime("%Y-%m-%d")
            for i in range(max(1, len(dates) - 25), len(dates)):
                if np.isnan(sh[i]) or np.isnan(sh[i - 1]):
                    continue
                pv = pxs.get(dates[i])
                if pv is None or pd.isna(pv):
                    pv = last_px
                if pv:
                    daily[dates[i]] = round((sh[i] - sh[i - 1]) * float(pv) / 1e8, 3)
        DAILY[code] = (s.get("sub") or s.get("sector") or "其他", s["name"], daily)
        hist = pct[-250:]
        pctile = round(float((hist <= pct[-1]).mean() * 100)) if len(hist) >= 20 else None
        streak = 0
        diffs = np.diff(pct)
        if len(diffs):
            sgn = 1 if diffs[-1] > 0 else -1
            for x in diffs[::-1]:
                if (x > 0 and sgn > 0) or (x < 0 and sgn < 0):
                    streak += 1
                else:
                    break
            streak *= sgn
        rows.append({
            "name": s["name"], "code": s["code"], "hk_code": code, "sector": s.get("sector") or "其他",
            "date": dates[-1], "pct": round(float(pct[-1]), 2),
            "chg1": chg(1), "chg5": chg(5), "chg20": chg(20), "chg60": chg(60),
            "flow5": flow_k(5), "flow20": flow_k(20), "pctile": pctile, "streak": streak,
            "series": {"dates": dates[-120:], "values": [round(float(x), 3) for x in pct[-120:]]},
        })
    rows.sort(key=lambda r: -(r["flow5"] if r["flow5"] is not None else -1e9))
    out["universe"] = rows
    if not rows:
        out["notes"].append("还没有自选股的港股通持股数据")

    # 1c. 按分组汇总
    secs = {}
    for r in rows:
        g = secs.setdefault(r["sector"], {"sector": r["sector"], "n": 0, "flow5": 0.0, "flow20": 0.0, "up": 0})
        g["n"] += 1
        g["flow5"] += r["flow5"] or 0
        g["flow20"] += r["flow20"] or 0
        g["up"] += 1 if (r["chg5"] or 0) > 0 else 0
    out["sectors"] = [{**g, "flow5": round(g["flow5"], 1), "flow20": round(g["flow20"], 1)} for g in secs.values()]
    # 1c'. 子行业 × 近 20 个交易日的估算净买入（热力图）
    alld = sorted({d for _, _, dl in DAILY.values() for d in dl})[-20:]
    if alld:
        subs, stk = {}, []
        for code, (sub, nm, dl) in DAILY.items():
            vals = [dl.get(d) for d in alld]
            stk.append({"name": nm, "sub": sub, "values": vals})
            acc = subs.setdefault(sub, [0.0] * len(alld))
            for i, v in enumerate(vals):
                acc[i] += v or 0
        out["sub_daily"] = {"dates": alld, "rows": [{"sub": k, "values": [round(v, 2) for v in vs]} for k, vs in subs.items()],
                            "stocks": stk}

    # 1d. 全市场 5 日净买入排行（东方财富全量持股，两天相减 × 价格）
    if not OFFLINE and flow and len(flow) >= 6:
        try:
            d1, d0 = flow[-1]["date"], flow[-6]["date"]
            a, b = market_wide_holdings(d1), market_wide_holdings(d0)
            if not a:  # 当天持股可能 T+1 才披露，往前挪一天
                d1, d0 = flow[-2]["date"], flow[-7]["date"]
                a, b = market_wide_holdings(d1), market_wide_holdings(d0)
            lst = []
            for code, x in a.items():
                y = b.get(code)
                if not y or x["shares"] is None or y["shares"] is None or not x["px"]:
                    continue
                lst.append({"hk_code": code, "name": x["name"], "net": round((x["shares"] - y["shares"]) * x["px"] / 1e8, 2),
                            "pct": r1(x["pct"], 2), "in_watchlist": code in names})
            lst.sort(key=lambda r: -r["net"])
            if lst:
                out["market_top"] = {"from": d0, "to": d1, "unit": "亿港元",
                                     "buy": [x for x in lst if x["net"] > 0][:15],
                                     "sell": [x for x in lst[::-1] if x["net"] < 0][:15],
                                     "n": len(lst)}
        except Exception as e:  # noqa: BLE001
            warn(f"全市场港股通持股排行抓取失败：{e}")
    out["warnings"] = [w for w in WARN]
    write_json("southbound_module.json", out)
    return out


# ============================================================
# 2. 预期修正榜
# ============================================================
def ifd_cols(rec):
    """iFinD 一致预期 → 修正榜列。覆盖不足 3 家时修正不显示（与打分规则一致）。"""
    rec = rec or {}
    if not rec:
        return {}
    n = num(rec.get("n_analysts"))
    ok = (n or 0) >= 3

    def rv(new_k, old_k):
        new, old = num(rec.get(new_k)), num(rec.get(old_k))
        if not ok or new is None or old in (None, 0):
            return None
        return r1((new - old) / abs(old) * 100)

    e1, e0 = num(rec.get("eps_fy1")), num(rec.get("eps_fy0"))
    return {"ifd_n": int(n) if n else None, "ifd_7d": rv("eps_fy1", "eps_fy1_7d"), "ifd_30d": rv("eps_fy1", "eps_fy1_30d"),
            "ifd_90d": rv("eps_fy1", "eps_fy1_90d"), "ifd_fy0_30d": rv("eps_fy0", "eps_fy0_30d"),
            "ifd_eps_growth": r1((e1 / e0 - 1) * 100) if e1 is not None and e0 and e0 > 0 else None,
            "ifd_rev_growth": r1(rec.get("rev_growth_fy1")), "ifd_loss": e1 is not None and e1 <= 0}


def build_revisions(cfg, latest):
    print("== 预期修正模块")
    det = load_json("consensus_detail.json", {}) or {}
    px_by_code = {s["code"]: s for s in (latest or {}).get("stocks", [])}
    hist_p = DATA / "consensus_history.csv"
    hist = pd.read_csv(hist_p) if hist_p.exists() else pd.DataFrame()
    rows = []
    for s in cfg["stocks"]:
        d = det.get(s["code"]) or {}
        if not d:
            continue
        cons_code = s.get("consensus_code") or s["code"]
        cpx = price_series(cons_code)
        cp = float(cpx.iloc[-1]) if cpx is not None and len(cpx) else None
        px_fin = cp * num(d.get("fx")) if cp and num(d.get("fx")) else None

        def rev(new_k, old_k):
            old = num(d.get(old_k))
            if old is None or old == 0 or (px_fin and abs(old) / px_fin < 0.02):
                return None  # EPS 接近 0（PE 超过 50 倍）时百分比没有意义
            return r1(pct_change(d.get(new_k), old))

        n = num(d.get("n_analysts"))
        up, dn = num(d.get("up30")), num(d.get("down30"))
        tp = num(d.get("tp_mean"))
        tp30 = None
        if not hist.empty and tp:
            h = hist[hist["code"] == cons_code].sort_values("date")
            if len(h):
                old = h[h["date"] <= (datetime.now(HKT).date() - timedelta(days=30)).isoformat()]
                if len(old):
                    tp30 = pct_change(tp, old["tp_mean"].iloc[-1])
        st = px_by_code.get(s["code"]) or {}
        rows.append({
            "name": s["name"], "code": s["code"], "cons_code": cons_code, "sector": s.get("sector") or "其他",
            "n": int(n) if n else None,
            "eps_fy1": r1(d.get("eps_fy1"), 3),
            "fy1_7d": rev("eps_fy1", "eps_fy1_7d"),
            "fy1_30d": rev("eps_fy1", "eps_fy1_30d"),
            "fy1_90d": rev("eps_fy1", "eps_fy1_90d"),
            "fy0_30d": rev("eps_fy0", "eps_fy0_30d"),
            "fy0_90d": rev("eps_fy0", "eps_fy0_90d"),
            "up30": int(up) if up is not None else None, "down30": int(dn) if dn is not None else None,
            "up7": int(d["up7"]) if num(d.get("up7")) is not None else None,
            "down7": int(d["down7"]) if num(d.get("down7")) is not None else None,
            "breadth": r1((up - dn) / n * 100) if n and up is not None and dn is not None else None,
            "rev_growth": r1(d.get("rev_growth_fy1")),
            "tp": r1(tp, 2), "tp_ccy": d.get("px_ccy"),
            "tp_upside": r1((tp / cp - 1) * 100) if tp and cp else None,
            "tp_30d": r1(tp30),
            "rec": r1(d.get("rec_mean"), 2),
            "loss": (num(d.get("eps_fy1")) or 0) <= 0 and d.get("eps_fy1") is not None,
            "score": st.get("score"), "signal": st.get("signal"),
            **ifd_cols(d.get("ifind")),
        })
    up_n = sum(1 for r in rows if (r["fy1_30d"] or 0) > 0.5)
    dn_n = sum(1 for r in rows if (r["fy1_30d"] or 0) < -0.5)
    secs = {}
    for r in rows:
        g = secs.setdefault(r["sector"], {"sector": r["sector"], "vals": [], "up": 0, "down": 0})
        if r["fy1_30d"] is not None and not r["loss"]:
            g["vals"].append(r["fy1_30d"])
        g["up"] += r["up30"] or 0
        g["down"] += r["down30"] or 0
    sectors = [{"sector": g["sector"], "median30": r1(np.median(g["vals"])) if g["vals"] else None,
                "up": g["up"], "down": g["down"], "n": len(g["vals"])} for g in secs.values()]
    days = 0
    if not hist.empty:
        days = hist["date"].nunique()
    # A 股科技：iFinD 一致预期（config earnings_calendar.a_tech）
    ifd_all = (load_json("consensus_ifind.json", {}) or {}).get("items") or {}
    a_rows = []
    for a in (cfg.get("earnings_calendar") or {}).get("a_tech") or []:
        rec = ifd_all.get(a["code"])
        if rec:
            a_rows.append({"name": a.get("name") or rec.get("name"), "code": a["code"], "sub": a.get("sub"), **ifd_cols(rec)})
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "rows": rows, "a_rows": a_rows,
           "ifind_fy": (next(iter(ifd_all.values()), {}) or {}).get("fy1"),
           "summary": {"up": up_n, "down": dn_n, "flat": len(rows) - up_n - dn_n, "n": len(rows)},
           "sectors": sectors, "history_days": days}
    write_json("revisions.json", out)
    return out


# ============================================================
# 3a. 业绩日期：Alpha派 公告（董事会会议通告 / 业绩发布公告）
# ============================================================
import os
import re

AP_BASE = os.environ.get("ALPHAPAI_BASE_URL", "https://open-api.rabyte.cn").rstrip("/")
AP_KEY = os.environ.get("ALPHAPAI_API_KEY", "").strip()
AP_PAUSE = 1.2
ANN_PAT = re.compile(r"董事[會会]會議|董事[會会]会议|董事会会议|board meeting|業績公佈日期|业绩公布日期|業績發佈日期|业绩发布日期|"
                     r"(to (report|announce|release)|will (report|announce|release)).{0,80}(results|earnings)|"
                     r"(results|earnings).{0,30}(release|announcement) date|财报发布|業績發佈|业绩发布会", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("january february march april may june july august september october november december".split())}


def ap_post(path, body, raw=False):
    time.sleep(AP_PAUSE)
    r = requests.post(AP_BASE + path, headers={"app-agent": AP_KEY, "Content-Type": "application/json; charset=utf-8"},
                      data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=40)
    if raw:
        return r
    j = r.json()
    if not isinstance(j, dict) or j.get("code") != 200000:
        raise RuntimeError(f"code {j.get('code') if isinstance(j, dict) else r.status_code}")
    return j.get("data")


DATE_PATS = [
    (re.compile(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"), "ymd"),
    (re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(20\d{2})", re.I), "mdy"),
    (re.compile(r"(\d{1,2})\s+(January|February|March|April|May|June|July|August|September|October|November|December),?\s+(20\d{2})", re.I), "dmy"),
]
GOOD_CTX = re.compile(r"舉行|举行|召開|召开|公佈|公布|發佈|发布|held|hold|on which|announce|release|report|conference call", re.I)
BAD_BEFORE = re.compile(r"(截至|截止|止於|ended|ending|period|as at|as of|for the year|for the quarter)\s*$", re.I)
BAD_AFTER = re.compile(r"^\s*(止|止年度|止季度|止六個月|止六个月|止三個月|止三个月)")


def find_dates(text, not_before):
    """从文字里找出业绩日期：跳过"截至……止"这类报告期日期，优先取"举行/召开/公布"附近的日期。"""
    cands = []
    for pat, kind in DATE_PATS:
        for m in pat.finditer(text):
            g = m.groups()
            try:
                if kind == "ymd":
                    dt = date(int(g[0]), int(g[1]), int(g[2]))
                elif kind == "mdy":
                    dt = date(int(g[2]), MONTHS[g[0].lower()], int(g[1]))
                else:
                    dt = date(int(g[2]), MONTHS[g[1].lower()], int(g[0]))
            except ValueError:
                continue
            if not (not_before <= dt <= not_before + timedelta(days=120)):
                continue
            before, after = text[max(0, m.start() - 20):m.start()], text[m.end():m.end() + 8]
            if BAD_BEFORE.search(before) or BAD_AFTER.search(after):
                continue
            ctx = text[max(0, m.start() - 60):m.end() + 60]
            cands.append((0 if GOOD_CTX.search(ctx) else 1, dt))
    cands.sort()
    if not cands:
        return []
    best = cands[0][0]
    return [d for r, d in cands if r == best]


def is_board(title):
    return bool(re.search(r"董事|board", title or "", re.I))


def bad_notice(c):
    """董事会会议通告要提前发，解析出的日期不晚于发布日 = 误取了通告落款日期（2026-11 美团、阿里都出过）。"""
    return bool(c.get("date") and c.get("published") and c.get("kind") == "董事会会议通告" and c["date"] <= c["published"])


def ann_text(ann_id):
    r = ap_post("/alpha/open-api/v1/common/parsing/download",
                {"documentId": ann_id, "documentType": "announcement", "downloadType": "markdown"}, raw=True)
    t = r.content.decode("utf-8", "ignore")
    if t.lstrip().startswith("{") and '"code"' in t[:200]:
        return ""
    return t[:20000]


def fetch_earnings_dates(cfg):
    """每只股票查近 45 天公告，找董事会会议通告 / 业绩发布公告，解析出业绩日期，结果缓存在 earnings_dates.json。"""
    cache = load_json("earnings_dates.json", {}) or {}
    for k, v in cache.items():
        if bad_notice(v):
            cache[k] = {}
    if not AP_KEY:
        print("  未配置 ALPHAPAI_API_KEY，跳过业绩日期")
        return cache, False
    today = datetime.now(HKT).date()
    start = (today - timedelta(days=45)).isoformat()
    calls0 = 0
    found = 0
    import alphapai_intel as _AI
    scope, ap_list = _AI.ap_stocks(cfg)
    print(f"  范围：{scope}，查业绩日期的股票 {len(ap_list)} 只")
    for s in ap_list:
        code = s["code"]
        c = cache.get(code) or {}
        # 已有未来的确定日期：不再查；其余每 2 天查一次
        if c.get("date") and c["date"] >= today.isoformat():
            continue
        if c.get("checked") and (today - date.fromisoformat(c["checked"])).days < 2:
            continue
        hk = str(s.get("hk_code") or "").zfill(5) if s.get("hk_code") else None
        codes = []
        if hk:
            codes += [hk + ".HK", hk[1:] + ".HK"]
        cc = s.get("consensus_code") or code
        if not cc.endswith(".HK"):
            codes += [cc, cc + ".O", cc + ".N"]
        try:
            data = ap_post("/alpha/open-api/v1/announcement/list",
                           {"stockCode": codes, "publishFrom": start, "pageNum": 1, "pageSize": 30,
                            "sortBy": "actual_publish_time", "sortOrder": "desc"})
            calls0 += 1
            items = (data or {}).get("data") or []
            if not items:
                nm = s["name"]
                data = ap_post("/alpha/open-api/v1/announcement/list",
                               {"stockName": [nm, nm + "-W", nm + "-SW", nm + "-S"], "publishFrom": start, "pageNum": 1,
                                "pageSize": 30, "sortBy": "actual_publish_time", "sortOrder": "desc"})
                calls0 += 1
                items = (data or {}).get("data") or []
            best = None
            for a in items:
                title = a.get("title") or ""
                if not ANN_PAT.search(title):
                    continue
                pub = (a.get("actualPublishTime") or a.get("publishTime") or "")[:10]
                try:
                    pubd = date.fromisoformat(pub)
                except ValueError:
                    pubd = today - timedelta(days=45)
                # 会议通告：从发布次日起找，避免把落款日期当成业绩日
                nb = pubd + timedelta(days=1) if is_board(title) else pubd
                ds = find_dates(title, nb)
                if not ds and a.get("announcementId"):
                    ds = find_dates(ann_text(a["announcementId"]), nb)
                    calls0 += 1
                if ds:
                    best = {"date": min(ds).isoformat(), "published": pub,
                            "kind": "董事会会议通告" if is_board(title) else "业绩发布公告"}
                    break
            if best:
                cache[code] = {**best, "checked": today.isoformat(), "source": "Alpha派 公告"}
                found += 1
                print(f"  {s['name']}: 业绩日 {best['date']}（{best['kind']}）")
            else:
                cache[code] = {**({k: v for k, v in c.items() if k in ('date', 'published', 'kind', 'source')}
                                  if c.get("date") else {}), "checked": today.isoformat()}
        except Exception as e:  # noqa: BLE001
            print(f"  {s['name']}: Alpha派 查询失败 {str(e)[:80]}")
    print(f"  Alpha派 调用 {calls0} 次，新找到 {found} 个业绩日期")
    write_json("earnings_dates.json", cache)
    return cache, True


# ============================================================
# 3. 催化剂与解禁日历
# ============================================================
def first_weekday(y, m, wd):
    d = date(y, m, 1)
    while d.weekday() != wd:
        d += timedelta(days=1)
    return d


def index_review_events(today):
    """恒生指数季检：按惯例推算。生效日 = 3/6/9/12 月第一个周五之后的周一；公布日 = 生效日前 17 天（周五）。"""
    ev = []
    for y in (today.year, today.year + 1):
        for m in (3, 6, 9, 12):
            eff = first_weekday(y, m, 4) + timedelta(days=3)
            ann = eff - timedelta(days=17)
            for d, title, t in ((ann, "恒生指数季检结果公布", "index"),
                                (eff, "指数成分调整生效（含恒生科技、港股通名单随恒生综合指数调整）", "connect")):
                if today - timedelta(days=3) <= d <= today + timedelta(days=120):
                    ev.append({"date": d.isoformat(), "type": t, "title": title, "stock": None,
                               "confidence": "推算", "note": "按恒指公司惯例推算，以官方公告为准"})
    return ev


def add_months(d, n):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    from calendar import monthrange
    return date(y, m, min(d.day, monthrange(y, m)[1]))


def build_calendar(cfg, latest, earn=None, ap_on=False):
    print("== 催化剂与解禁日历")
    today = datetime.now(HKT).date()
    det = load_json("consensus_detail.json", {}) or {}
    ev = []
    for s in cfg["stocks"]:
        d = det.get(s["code"]) or {}
        name = s["name"]
        cons_code = s.get("consensus_code") or s["code"]
        ed = (earn or {}).get(s["code"]) or {}
        if ed.get("date"):
            try:
                nd = date.fromisoformat(ed["date"])
                if today - timedelta(days=3) <= nd <= today + timedelta(days=120):
                    ev.append({"date": nd.isoformat(), "type": "earnings", "title": f"{name} 业绩发布",
                               "stock": name, "code": s["code"], "confidence": "确定",
                               "note": f"来源：{ed.get('source', 'Alpha派 公告')}（{ed.get('kind', '')}，{ed.get('published', '')} 发布）"})
            except ValueError:
                pass
        xd = d.get("ex_dividend")
        if xd:
            try:
                xdd = date.fromisoformat(xd[:10])
                if today - timedelta(days=3) <= xdd <= today + timedelta(days=120):
                    ev.append({"date": xdd.isoformat(), "type": "dividend", "title": f"{name} 除息",
                               "stock": name, "code": s["code"], "confidence": "确定", "note": ""})
            except ValueError:
                pass
        # 解禁：只对一次上市的标的（一致预期代码 = 行情代码）按上市规则推算
        ld = d.get("listing_date")
        if ld and cons_code == s["code"]:
            try:
                l0 = date.fromisoformat(ld[:10])
            except ValueError:
                l0 = None
            if l0 and (today - l0).days <= 400:
                if s["code"].endswith(".HK"):
                    rules = ((6, "基石投资者及控股股东第一阶段禁售期届满（6 个月）"),
                             (12, "控股股东第二阶段禁售期届满（12 个月）"))
                else:
                    rules = ((6, "IPO 锁定期届满（约 180 天）"),)
                for mths, title in rules:
                    dd = add_months(l0, mths)
                    if today - timedelta(days=3) <= dd <= today + timedelta(days=180):
                        ev.append({"date": dd.isoformat(), "type": "lockup", "title": f"{name} {title}",
                                   "stock": name, "code": s["code"], "confidence": "推算",
                                   "note": f"上市日 {l0.isoformat()}，按上市规则推算；实际以招股书和公告为准"})
    ev += index_review_events(today)
    for e in cfg.get("events") or []:
        try:
            dd = date.fromisoformat(str(e.get("date"))[:10])
        except ValueError:
            continue
        if today - timedelta(days=3) <= dd <= today + timedelta(days=365):
            ev.append({"date": dd.isoformat(), "type": e.get("type") or "other", "title": e.get("title") or "",
                       "stock": e.get("stock"), "confidence": "手动", "note": e.get("note") or ""})
    for e in ev:
        e["days"] = (date.fromisoformat(e["date"]) - today).days
    ev.sort(key=lambda e: (e["date"], e["type"]))
    types = {"earnings": "业绩", "lockup": "解禁", "index": "指数", "connect": "港股通", "dividend": "除息", "other": "其他"}
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "today": today.isoformat(),
           "types": types, "events": ev, "earnings_source": "alphapai" if ap_on else None,
           "next7": [e for e in ev if 0 <= e["days"] <= 7],
           "counts7": {t: sum(1 for e in ev if 0 <= e["days"] <= 7 and e["type"] == t) for t in types}}
    write_json("calendar.json", out)
    return out


# ============================================================
# 4. 首页汇总
# ============================================================
def build_home(cfg, latest, sbm, rev, cal, ext=None):
    ext = ext or {}
    print("== 首页")
    stocks = (latest or {}).get("stocks", [])
    sig = (latest or {}).get("signal", {"positive": 65, "cautious": 40})

    def label(x):
        if x is None or (isinstance(x, float) and math.isnan(x)):
            return None
        return "积极" if x >= sig["positive"] else ("谨慎" if x <= sig["cautious"] else "中性")

    prev = {}
    hp = DATA / "scores_history.csv"
    ic_days = 0
    if hp.exists():
        h = pd.read_csv(hp)
        # 每只股票和它自己的上一个交易日比（港股、美股的最新交易日可能不同）
        for code, g in h.sort_values("date").groupby("code"):
            ic_days = max(ic_days, len(g))
            # 2026-12-16 起换成新打分（scheme=v2），新旧分数不可比，只和同一方案的上一天比
            if "scheme" in g:
                g = g[g["scheme"].fillna("v1") == "v2"]
            if len(g) >= 2:
                prev[code] = num(g["score"].iloc[-2])
    table, changes = [], []
    for i, s in enumerate(stocks):
        p = prev.get(s["code"])
        delta = round(s["score"] - p, 1) if (p is not None and s.get("score") is not None) else None
        row = {"rank": i + 1, "name": s["name"], "code": s["code"], "score": s.get("score"), "signal": s.get("signal"),
               "delta": delta, "f": s["layers"]["fundamental"]["score"], "t": s["layers"]["technical"]["score"],
               "fl": s["layers"]["flow"]["score"], "reason": s.get("reason"), "sector": s.get("sector")}
        table.append(row)
        ps, cs = label(p), s.get("signal")
        if ps and cs and ps != cs and cs in ("积极", "谨慎"):
            changes.append({"name": s["name"], "from": round(p, 1), "to": s.get("score"), "new": cs, "old": ps,
                            "reason": s.get("reason")})
        elif ps and cs and ps != cs:
            changes.append({"name": s["name"], "from": round(p, 1), "to": s.get("score"), "new": cs, "old": ps,
                            "reason": s.get("reason")})
    counts = {k: sum(1 for s in stocks if s.get("signal") == k) for k in ("积极", "中性", "谨慎")}

    # 一句话要点（全部由数据生成）
    parts = []
    newpos = [c["name"] for c in changes if c["new"] == "积极"]
    newcau = [c["name"] for c in changes if c["new"] == "谨慎"]
    if newpos:
        parts.append("、".join(newpos[:3]) + " 新进积极")
    if newcau:
        parts.append("、".join(newcau[:3]) + " 转为谨慎")
    m = (sbm or {}).get("market")
    if m:
        parts.append(f"南向今日净买入 {m['latest']['net']:+.1f} 亿元，" +
                     (f"连续 {abs(m['streak'])} 日净{'流入' if m['streak'] > 0 else '流出'}" if abs(m["streak"]) >= 2 else "近 5 日合计 " + f"{m['sum5']:+.1f} 亿元"))
    uni = (sbm or {}).get("universe") or []
    if uni and uni[0].get("flow5"):
        parts.append(f"自选股中南向近 5 日净买入最多的是{uni[0]['name']}（约 {uni[0]['flow5']:+.1f} 亿港元）")
    if rev and rev.get("summary"):
        sm = rev["summary"]
        parts.append(f"下一财年 EPS 预期 30 天上修 {sm['up']} 只、下修 {sm['down']} 只")
    if cal and cal.get("next7") is not None:
        n7 = len(cal["next7"])
        if n7:
            c7 = cal["counts7"]
            bits = [f"{cal['types'][k]} {v}" for k, v in c7.items() if v]
            parts.append(f"未来 7 天有 {n7} 项事件（" + "、".join(bits) + "）")
    cr = ext.get("crowding")
    if cr and cr.get("subs"):
        hot = [x["sub"] for x in cr["subs"] if (x.get("pctile") or 0) >= 85][:3]
        if hot:
            parts.append("、".join(hot) + " 成交占比处于一年高位，拥挤度偏高")
    it = ext.get("intel")
    if it and it.get("rows"):
        top = sorted(it["rows"], key=lambda r: -r["r7"])[0]
        if top["r7"] >= 3:
            parts.append(f"近 7 日卖方研报最多的是{top['name']}（{top['r7']} 篇）")
    cc = ext.get("ccass")
    if cc and cc.get("anomalies"):
        parts.append(f"CCASS 发现 {len(cc['anomalies'])} 条大户异动")
    summary = "；".join(parts) + "。" if parts else "数据积累中。"

    out = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "as_of": (latest or {}).get("as_of"), "updated_at": (latest or {}).get("updated_at"),
        "demo": (latest or {}).get("demo", False),
        "summary": summary,
        "kpi": {
            "counts": counts, "total": len(stocks),
            "changes": {"pos": len(newpos), "cau": len(newcau), "all": len(changes)},
            "southbound": m and {"net": m["latest"]["net"], "date": m["latest"]["date"], "streak": m["streak"],
                                 "sum5": m["sum5"], "unit": m["unit"]},
            "catalysts7": cal and {"n": len(cal["next7"]), "counts": cal["counts7"], "types": cal["types"]},
            "revisions": rev and rev.get("summary"),
            "ic_days": ic_days,
        },
        "top": table[:5], "bottom": table[-2:] if len(table) > 7 else [], "n_mid": max(0, len(table) - 7),
        "changes": changes[:6],
        "catalysts": [e for e in (cal or {}).get("events", []) if 0 <= e["days"] <= 14][:8],
        "sb_watch": [{"name": r["name"], "flow5": r["flow5"]} for r in uni if r.get("flow5") is not None],
        "weights": (latest or {}).get("weights"),
        "crowding": cr and {"subs": [{"sub": x["sub"], "pctile": x["pctile"], "share": x["share"]} for x in cr["subs"][:8]],
                            "universe": {k: cr["universe"][k] for k in ("turn20", "pctile")}},
        "etf": ext.get("etf") and [{k: x.get(k) for k in ("code", "name", "market", "ccy", "flow1", "flow5", "ret5", "aum", "shares_days")}
                                   for x in ext["etf"]["rows"]],
        "verify": ext.get("verify") and {"combo20": next((x["ic20"] for x in ext["verify"]["results"] if x["key"] in ("new", "combo")), None),
                                         "live": ext["verify"].get("live"), "period": ext["verify"].get("period")},
        "ccass_n": len(cc["anomalies"]) if cc else None,
        "warnings": ((latest or {}).get("warnings") or []) + WARN,
    }
    write_json("home.json", out)
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    latest = load_json("latest.json", {})
    sbm = rev = cal = None
    print("== 业绩日期（Alpha派）")
    try:
        earn_res = fetch_earnings_dates(cfg)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"业绩日期获取失败：{e}")
        earn_res = (load_json("earnings_dates.json", {}) or {}, False)
    for name, fn in (("港股通", lambda: build_southbound(cfg, latest)),
                     ("预期修正", lambda: build_revisions(cfg, latest)),
                     ("日历", lambda: build_calendar(cfg, latest, *earn_res))):
        try:
            res = fn()
            if name == "港股通":
                sbm = res
            elif name == "预期修正":
                rev = res
            else:
                cal = res
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{name}模块生成失败：{e}")
    ext = {}
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import alphapai_intel as AI
        ext["intel"] = None if OFFLINE else AI.build(cfg)
        WARN.extend(AI.WARN)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"私有情报模块失败：{e}")
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import modules_ext as E
        E.OFFLINE = OFFLINE
        ext = {**E.run_all(cfg, sbm), "intel": ext.get("intel")}
        WARN.extend(E.WARN)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"扩展模块失败：{e}")
    try:
        import earnings_cal
        earnings_cal.build(cfg, offline=OFFLINE)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"业绩日历生成失败：{e}")
    build_home(cfg, latest, sbm, rev, cal, ext)
    print(f"完成，{len(WARN)} 条提示")


if __name__ == "__main__":
    main()
