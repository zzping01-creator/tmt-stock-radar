#!/usr/bin/env python3
"""
每日更新脚本：抓公开数据 → 计算因子 → 三层打分 → 写 data/latest.json

数据来源（全部公开）：
  行情       Yahoo Finance（yfinance），失败时改用东方财富 K 线
  一致预期   Yahoo Finance（EPS 预期及 7/30/90 天前数值、上调/下调家数、目标价、收入预期）
  港股通持股 东方财富数据中心（带历史），失败时改用港交所披露易每日快照
  沽空       港交所每日沽空成交报告
用法：
  python scripts/update.py          正常运行（GitHub Actions 每天自动跑）
  python scripts/update.py --demo   不联网，生成演示数据（只用来测试页面）
"""
import json
import math
import re
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PRICES = DATA / "prices"
HKT = timezone(timedelta(hours=8))
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}
DEMO = "--demo" in sys.argv
WARNINGS = []


def warn(msg):
    print("WARN:", msg)
    WARNINGS.append(msg)


def num(x):
    """转成 float，无效值返回 None。"""
    try:
        if x is None:
            return None
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def retry(fn, tries=3, wait=4):
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(wait * (i + 1))
    raise last


# ============================================================
# 因子定义：key、所属层、页面标签、理由里的简称、数值格式
# 打分区间（bad / good）在 config.yaml 里改
# ============================================================
FACTOR_DEFS = [
    # 基本面
    ("eps_rev_30d", "fundamental", "EPS预期 30天修正", "EPS预期30天", "pct"),
    ("eps_rev_90d", "fundamental", "EPS预期 90天修正", "EPS预期90天", "pct"),
    ("rev_breadth", "fundamental", "上调-下调家数占比(30天)", "预期上调广度", "pct"),
    ("tp_upside", "fundamental", "一致目标价空间", "目标价空间", "pct"),
    ("pe_vs_5y", "fundamental", "下一财年PE vs 5年均值", "PE相对5年均值", "pct"),
    ("growth_fy1", "fundamental", "下一财年收入增速", "下一财年收入增速", "pct"),
    # 技术面
    ("trend", "technical", "趋势结构(均线)", "均线结构", "trend"),
    ("rs_20d", "technical", "相对基准 20日超额", "20日相对强弱", "pct"),
    ("rs_60d", "technical", "相对基准 60日超额", "60日相对强弱", "pct"),
    ("rsi14", "technical", "RSI(14)", "RSI", "int"),
    ("vol_ratio", "technical", "上涨/下跌日成交量比(20日)", "量价配合", "x"),
    # 资金面
    ("sb_chg_5d", "flow", "港股通持股占比 5日变化", "南向5日", "pp"),
    ("sb_chg_20d", "flow", "港股通持股占比 20日变化", "南向20日", "pp"),
    ("short_trend", "flow", "沽空比例 5日 vs 60日均值", "沽空比例", "pp"),
    ("short_float", "flow", "沽空占流通股(美股)", "沽空占流通股", "pct_abs"),
]
LAYERS = [("fundamental", "基本面"), ("technical", "技术面"), ("flow", "资金面")]


def fmt(v, kind):
    if v is None:
        return "—"
    v = round(float(v), 2) + 0.0  # 去掉 -0.00
    if kind == "pct":
        return f"{v:+.1f}%"
    if kind == "pct_abs":
        return f"{v:.1f}%"
    if kind == "pp":
        return f"{v:+.2f}pp"
    if kind == "x":
        return f"{v:.2f}x"
    if kind == "int":
        return f"{v:.0f}"
    if kind == "trend":
        return f"{int(round(v / 20))}/5"
    return f"{v}"


def linear_score(raw, bad, good):
    if raw is None:
        return None
    if good == bad:
        return 50.0
    s = (raw - bad) / (good - bad)
    return float(np.clip(s, 0, 1) * 100)


def rsi_score(rsi):
    # 45-65 最健康；超买（>75）和过弱（<40）都扣分
    if rsi is None:
        return None
    return float(np.interp(rsi, [20, 40, 50, 65, 75, 85], [20, 60, 100, 100, 50, 0]))


# ============================================================
# 数据抓取
# ============================================================
def em_secid(code):
    """Yahoo 代码 → 东方财富 secid。"""
    if code.endswith(".HK"):
        return "116." + code[:-3].zfill(5)
    nyse = {"KWEB": "107", "BABA": "106", "TCOM": "105"}
    return nyse.get(code, "105") + "." + code


def prices_from_eastmoney(code):
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": em_secid(code),
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56",
        "klt": "101",
        "fqt": "1",
        "beg": (datetime.now(HKT) - timedelta(days=760)).strftime("%Y%m%d"),
        "end": "20500101",
    }
    r = requests.get(url, params=params, headers=UA, timeout=20)
    kl = (r.json().get("data") or {}).get("klines") or []
    rows = []
    for line in kl:
        p = line.split(",")
        rows.append({"date": p[0], "close": float(p[2]), "volume": float(p[5])})
    if not rows:
        raise ValueError("eastmoney kline empty")
    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")


def prices_from_yahoo(code):
    import yfinance as yf

    h = yf.Ticker(code).history(period="2y", auto_adjust=True)
    if h is None or h.empty:
        raise ValueError("yahoo history empty")
    df = h[["Close", "Volume"]].rename(columns={"Close": "close", "Volume": "volume"})
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    return df[~df.index.duplicated(keep="last")]


def get_prices(code):
    path = PRICES / f"{code.replace('^', '_')}.csv"
    for name, fn in (("Yahoo", prices_from_yahoo), ("东方财富", prices_from_eastmoney)):
        try:
            df = retry(lambda: fn(code), tries=2)
            df = df.dropna(subset=["close"])
            df.to_csv(path, index_label="date")
            print(f"  行情 {code}: {name} {len(df)} 行，至 {df.index[-1].date()}")
            return df
        except Exception as e:  # noqa: BLE001
            print(f"  行情 {code}: {name} 失败 {e}")
    if path.exists():
        warn(f"{code} 行情抓取失败，沿用上次保存的数据")
        return pd.read_csv(path, parse_dates=["date"], index_col="date")
    warn(f"{code} 行情抓取失败且无历史数据")
    return None


def _row(df, label):
    if df is None or getattr(df, "empty", True) or label not in df.index:
        return None
    return df.loc[label]


def _col(row, *names):
    if row is None:
        return None
    low = {str(k).lower(): k for k in row.index}
    for n in names:
        k = low.get(n.lower())
        if k is not None:
            return num(row[k])
    return None


def get_consensus(code):
    """Yahoo 一致预期。下一财年 = '+1y'。"""
    import yfinance as yf

    out = {}
    t = yf.Ticker(code)

    def safe(fn, label):
        try:
            return retry(fn, tries=2)
        except Exception as e:  # noqa: BLE001
            print(f"  预期 {code}: {label} 失败 {e}")
            return None

    info = safe(lambda: t.info, "info") or {}
    trend = safe(lambda: t.eps_trend, "eps_trend")
    revs = safe(lambda: t.eps_revisions, "eps_revisions")
    est = safe(lambda: t.earnings_estimate, "earnings_estimate")
    rev_est = safe(lambda: t.revenue_estimate, "revenue_estimate")
    tps = safe(lambda: t.analyst_price_targets, "price_targets") or {}
    cal = safe(lambda: t.calendar, "calendar") or {}

    r = _row(trend, "+1y")
    out["eps_fy1"] = _col(r, "current")
    out["eps_fy1_7d"] = _col(r, "7daysAgo")
    out["eps_fy1_30d"] = _col(r, "30daysAgo")
    out["eps_fy1_90d"] = _col(r, "90daysAgo")
    r = _row(revs, "+1y")
    out["up30"] = _col(r, "upLast30days")
    out["down30"] = _col(r, "downLast30days", "downLast30Days")
    out["n_analysts"] = _col(_row(est, "+1y"), "numberOfAnalysts")
    g = _col(_row(rev_est, "+1y"), "growth")
    out["rev_growth_fy1"] = g * 100 if g is not None else None
    out["tp_mean"] = num(tps.get("mean")) if isinstance(tps, dict) else None
    out["px_ccy"] = info.get("currency")
    out["fin_ccy"] = info.get("financialCurrency") or info.get("currency")
    sp = num(info.get("shortPercentOfFloat"))
    out["short_float"] = sp * 100 if sp is not None else None
    ed = None
    if isinstance(cal, dict):
        v = cal.get("Earnings Date")
        if isinstance(v, (list, tuple)) and v:
            ed = v[0]
        elif v:
            ed = v
    out["next_earnings"] = str(ed)[:10] if ed else None
    return out


def get_fx(px_ccy, fin_ccy):
    """把股价换成财报货币（Yahoo 港股的 EPS 预期通常是人民币）。"""
    if not px_ccy or not fin_ccy or px_ccy == fin_ccy:
        return 1.0
    import yfinance as yf

    try:
        h = retry(lambda: yf.Ticker(f"{px_ccy}{fin_ccy}=X").history(period="5d"))
        return float(h["Close"].dropna().iloc[-1])
    except Exception as e:  # noqa: BLE001
        warn(f"汇率 {px_ccy}{fin_ccy} 获取失败（{e}），PE 未换算")
        return None


def southbound_from_eastmoney(hk_code):
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params = {
        "sortColumns": "TRADE_DATE",
        "sortTypes": "-1",
        "pageSize": "300",
        "pageNumber": "1",
        "reportName": "RPT_MUTUAL_STOCK_HOLDRANKS",
        "columns": "ALL",
        "source": "WEB",
        "client": "WEB",
        "filter": f'(SECUCODE="{hk_code}.HK")(MUTUAL_TYPE="002")',
    }
    r = requests.get(url, params=params, headers=UA, timeout=20)
    data = ((r.json() or {}).get("result") or {}).get("data") or []
    rows = []
    for d in data:
        pct = num(d.get("HOLD_SHARES_RATIO"))
        if pct is None:
            continue
        rows.append(
            {
                "date": str(d.get("TRADE_DATE"))[:10],
                "hk_code": hk_code,
                "shares": num(d.get("HOLD_SHARES")),
                "pct": pct,
                "src": "eastmoney",
            }
        )
    if not rows:
        raise ValueError("eastmoney southbound empty")
    return pd.DataFrame(rows)


def southbound_from_hkex():
    """港交所披露易：港股通（沪+深）持股，当日全量快照。"""
    from bs4 import BeautifulSoup

    url = "https://www3.hkexnews.hk/sdw/search/mutualmarket.aspx?t=hk"
    r = requests.get(url, headers=UA, timeout=30)
    html = r.text
    m = re.search(r'txtShareholdingDate"[^>]*value="(\d{4}/\d{2}/\d{2})"', html) or re.search(
        r"(\d{4}/\d{2}/\d{2})", html
    )
    date = m.group(1).replace("/", "-") if m else None
    soup = BeautifulSoup(html, "lxml")
    rows = []

    def cell(tr, key):
        td = tr.find("td", class_=lambda c: c and key in c)
        if td is None:
            return None
        body = td.find(class_="mobile-list-body")
        return (body or td).get_text(strip=True)

    for tr in soup.find_all("tr"):
        code = cell(tr, "col-stock-code")
        pct = cell(tr, "col-shareholding-percent")
        sh = cell(tr, "col-shareholding")
        if not code or not pct:
            continue
        try:
            rows.append(
                {
                    "date": date,
                    "hk_code": code.zfill(5),
                    "shares": float(sh.replace(",", "")) if sh else None,
                    "pct": float(pct.replace("%", "").replace(",", "")),
                    "src": "hkex",
                }
            )
        except ValueError:
            continue
    if not rows or not date:
        raise ValueError("hkex southbound parse failed")
    return pd.DataFrame(rows)


def short_from_hkex():
    """港交所每日沽空成交报告（主板）。返回 date, hk_code, short_shares, short_turnover。"""
    url = "https://www.hkex.com.hk/eng/stat/smstat/ssturnover/ncms/ASHTMAIN.HTM"
    r = requests.get(url, headers=UA, timeout=30)
    text = re.sub(r"<[^>]+>", " ", r.text)
    months = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
    m = re.search(r"(\d{1,2})\s+(" + "|".join(months) + r")\s+(\d{4})", text.upper())
    if not m:
        raise ValueError("short report date not found")
    date = datetime(int(m.group(3)), months.index(m.group(2)) + 1, int(m.group(1))).strftime(
        "%Y-%m-%d"
    )
    rows = {}
    pat = re.compile(r"^\s*\*?\s*(\d{1,5})\s+(.+?)\s+([\d,]+)\s+([\d,]+)\s*$")
    for line in text.splitlines():
        mm = pat.match(line)
        if not mm:
            continue
        code = mm.group(1).zfill(5)
        sh = float(mm.group(3).replace(",", ""))
        to = float(mm.group(4).replace(",", ""))
        prev = rows.get(code)
        if prev is None or sh > prev[0]:  # 报告分上午/全日时取全日（较大值）
            rows[code] = (sh, to)
    if not rows:
        raise ValueError("short report parse failed")
    return pd.DataFrame(
        [
            {"date": date, "hk_code": c, "short_shares": v[0], "short_turnover": v[1]}
            for c, v in rows.items()
        ]
    )


def merge_csv(path, new_df, keys):
    if path.exists():
        old = pd.read_csv(path, dtype={"hk_code": str, "code": str})
        df = pd.concat([old, new_df], ignore_index=True)
    else:
        df = new_df
    df = df.drop_duplicates(subset=keys, keep="last").sort_values(keys)
    if not DEMO:
        df.to_csv(path, index=False)
    return df


# ============================================================
# 因子计算
# ============================================================
def technical_raw(px, bench):
    out = {}
    c = px["close"]
    n = len(c)
    ma = {w: c.rolling(w).mean() for w in (20, 60, 120)}
    checks = []
    last = c.iloc[-1]
    for w in (20, 60, 120):
        v = ma[w].iloc[-1]
        if not math.isnan(v):
            checks.append(last > v)
    if not math.isnan(ma[60].iloc[-1]):
        checks.append(ma[20].iloc[-1] > ma[60].iloc[-1])
    if n >= 80 and not math.isnan(ma[60].iloc[-21]):
        checks.append(ma[60].iloc[-1] > ma[60].iloc[-21])
    out["trend"] = 100 * sum(checks) / len(checks) if len(checks) >= 2 else None
    out["trend_checks"] = len(checks)
    out["trend_pass"] = int(sum(checks))

    if bench is not None:
        j = pd.concat([c, bench["close"]], axis=1, join="inner").dropna()
        j.columns = ["s", "b"]
        for k in (20, 60):
            if len(j) > k:
                rs = (j["s"].iloc[-1] / j["s"].iloc[-1 - k] - j["b"].iloc[-1] / j["b"].iloc[-1 - k]) * 100
                out[f"rs_{k}d"] = float(rs)
    if n > 15:
        d = c.diff()
        up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
        dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
        rsi = 100 - 100 / (1 + up.iloc[-1] / dn.iloc[-1]) if dn.iloc[-1] > 0 else 100.0
        out["rsi14"] = float(rsi)
    if n > 21:
        ret = c.pct_change().iloc[-20:]
        vol = px["volume"].iloc[-20:]
        upv, dnv = vol[ret > 0].sum(), vol[ret < 0].sum()
        if dnv > 0:
            out["vol_ratio"] = float(upv / dnv)
    out["ma"] = ma
    return out


def fundamental_raw(cons, price, pe_5y):
    out = {}
    e, e30, e90 = cons.get("eps_fy1"), cons.get("eps_fy1_30d"), cons.get("eps_fy1_90d")
    if e is not None and e30 not in (None, 0):
        out["eps_rev_30d"] = (e - e30) / abs(e30) * 100
    if e is not None and e90 not in (None, 0):
        out["eps_rev_90d"] = (e - e90) / abs(e90) * 100
    n, up, dn = cons.get("n_analysts"), cons.get("up30"), cons.get("down30")
    if n and up is not None and dn is not None:
        out["rev_breadth"] = (up - dn) / n * 100
    tp = cons.get("tp_mean")
    if tp and price:
        u = (tp / price - 1) * 100
        if abs(u) < 150:
            out["tp_upside"] = u
        else:
            warn(f"目标价空间 {u:.0f}% 异常，已忽略（可能是货币口径问题）")
    fx = cons.get("fx")
    if e and e > 0 and price and fx:
        pe = price * fx / e
        if 0 < pe < 200:
            out["pe_fy1"] = pe
            if pe_5y:
                out["pe_vs_5y"] = (pe / pe_5y - 1) * 100
    if cons.get("rev_growth_fy1") is not None:
        out["growth_fy1"] = cons["rev_growth_fy1"]
    return out


def flow_raw(hk_code, sb_all, short_all, px, cons):
    out = {"sb_series": None, "short_series": None}
    if hk_code:
        s = sb_all[sb_all["hk_code"] == hk_code] if sb_all is not None else pd.DataFrame()
        if not s.empty:
            em = s[s["src"] == "eastmoney"]
            use = em if len(em) >= 25 else s[s["src"] == "hkex"]
            if use.empty:
                use = em
            ser = use.sort_values("date").drop_duplicates("date", keep="last").set_index("date")["pct"]
            out["sb_series"] = ser
            if len(ser) >= 6:
                out["sb_chg_5d"] = float(ser.iloc[-1] - ser.iloc[-6])
            if len(ser) >= 21:
                out["sb_chg_20d"] = float(ser.iloc[-1] - ser.iloc[-21])
        if short_all is not None and not short_all.empty:
            sh = short_all[short_all["hk_code"] == hk_code].copy()
            if not sh.empty:
                sh["date"] = pd.to_datetime(sh["date"])
                sh = sh.set_index("date").join(px["volume"], how="inner")
                sh = sh[sh["volume"] > 0]
                ratio = (sh["short_shares"] / sh["volume"] * 100).sort_index()
                out["short_series"] = ratio
                if len(ratio) >= 20:
                    out["short_trend"] = float(ratio.iloc[-5:].mean() - ratio.iloc[-60:].mean())
    else:
        if cons.get("short_float") is not None:
            out["short_float"] = cons["short_float"]
    return out


# ============================================================
# 打分
# ============================================================
HK_ONLY = {"sb_chg_5d", "sb_chg_20d", "short_trend"}
US_ONLY = {"short_float"}


def score_stock(raw, cfg, is_hk):
    fcfg = cfg["factors"]
    layers = {}
    for key, layer, label, short, kind in FACTOR_DEFS:
        if (is_hk and key in US_ONLY) or (not is_hk and key in HK_ONLY):
            continue
        v = raw.get(key)
        if key == "rsi14":
            s = rsi_score(v)
        elif key == "trend":
            s = v
        else:
            b = fcfg.get(key, {})
            s = linear_score(v, b.get("bad"), b.get("good")) if b else None
        layers.setdefault(layer, []).append(
            {
                "key": key,
                "label": label,
                "short": short,
                "raw": None if v is None else round(float(v), 4),
                "raw_fmt": (f"{raw.get('trend_pass')}/{raw.get('trend_checks')}" if key == "trend" and v is not None else fmt(v, kind)),
                "score": None if s is None else round(s, 1),
            }
        )
    out_layers = {}
    for lk, lname in LAYERS:
        fs = layers.get(lk, [])
        avail = [f["score"] for f in fs if f["score"] is not None]
        out_layers[lk] = {
            "name": lname,
            "score": round(float(np.mean(avail)), 1) if avail else None,
            "n": len(avail),
            "factors": fs,
        }
    w = cfg["weights"]
    tot, wsum = 0.0, 0.0
    for lk, _ in LAYERS:
        s = out_layers[lk]["score"]
        if s is not None:
            tot += s * w[lk]
            wsum += w[lk]
    comp = round(tot / wsum, 1) if wsum > 0 else None
    sig = cfg["signal"]
    if comp is None:
        signal = "数据不足"
    elif comp >= sig["positive"]:
        signal = "积极"
    elif comp <= sig["cautious"]:
        signal = "谨慎"
    else:
        signal = "中性"
    return comp, signal, out_layers


def reason_text(layers):
    allf = [f for l in layers.values() for f in l["factors"] if f["score"] is not None]
    pos = sorted([f for f in allf if f["score"] >= 70], key=lambda f: -f["score"])[:2]
    neg = sorted([f for f in allf if f["score"] <= 30], key=lambda f: f["score"])[:2]
    parts = []
    if pos:
        parts.append("、".join(f"{f['short']} {f['raw_fmt']}" for f in pos))
    if neg:
        parts.append("拖累：" + "、".join(f"{f['short']} {f['raw_fmt']}" for f in neg))
    return "；".join(parts) if parts else "各项信号均处于中性区间"


def watch_text(px, ma, next_earn, as_of):
    c = px["close"].iloc[-1]
    m20, m60 = ma[20].iloc[-1], ma[60].iloc[-1]
    items = []
    if not math.isnan(m60) and c < m60:
        items.append(f"能否收复60日线 {m60:.2f}")
    elif not math.isnan(m20) and c < m20:
        items.append(f"能否收复20日线 {m20:.2f}")
    elif not math.isnan(m20):
        items.append(f"回踩20日线 {m20:.2f} 是否守住")
    if next_earn:
        try:
            d = datetime.strptime(next_earn, "%Y-%m-%d").date()
            if 0 <= (d - as_of).days <= 45:
                items.append(f"业绩 {next_earn}")
        except ValueError:
            pass
    return "；".join(items)


def series_out(s, n, digits=3):
    if s is None or len(s) == 0:
        return None
    s = s.dropna().iloc[-n:]
    return {
        "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in s.index],
        "values": [round(float(v), digits) for v in s.values],
    }


# ============================================================
# 演示数据（不联网）
# ============================================================
def demo_inputs(stocks):
    rng = np.random.default_rng(7)
    idx = pd.bdate_range(end=datetime.now(HKT).date(), periods=480)
    prices, cons, sb, sh = {}, {}, [], []
    bases = {"0700.HK": 430, "9988.HK": 120, "3690.HK": 95, "PDD": 110, "2513.HK": 1800, "3033.HK": 5.2, "KWEB": 34}
    drifts = {"0700.HK": 0.0009, "9988.HK": 0.0004, "3690.HK": -0.0008, "PDD": 0.0002, "2513.HK": 0.0015}
    codes = {s["code"] for s in stocks} | {s["benchmark"] for s in stocks}
    for code in codes:
        n = 200 if code == "2513.HK" else len(idx)
        r = rng.normal(drifts.get(code, 0.0003), 0.02, n)
        close = bases.get(code, 50) * np.exp(np.cumsum(r))
        vol = rng.lognormal(16, 0.3, n)
        prices[code] = pd.DataFrame({"close": close, "volume": vol}, index=idx[-n:])
    for s in stocks:
        c = prices[s["code"]]["close"].iloc[-1]
        eps = c / rng.uniform(9, 18)
        cons[s["code"]] = {
            "eps_fy1": eps,
            "eps_fy1_30d": eps / (1 + rng.normal(0.005, 0.02)),
            "eps_fy1_90d": eps / (1 + rng.normal(0.01, 0.05)),
            "up30": float(rng.integers(0, 12)),
            "down30": float(rng.integers(0, 8)),
            "n_analysts": 35.0,
            "rev_growth_fy1": float(rng.uniform(3, 18)),
            "tp_mean": c * rng.uniform(1.0, 1.35),
            "fx": 1.0,
            "px_ccy": "HKD" if s["code"].endswith(".HK") else "USD",
            "fin_ccy": "HKD" if s["code"].endswith(".HK") else "USD",
            "short_float": 3.4,
            "next_earnings": (datetime.now(HKT).date() + timedelta(days=int(rng.integers(10, 80)))).isoformat(),
        }
        if s["code"] == "2513.HK":
            cons[s["code"]].update({"eps_fy1": -2.0, "eps_fy1_30d": None, "eps_fy1_90d": None, "tp_mean": None})
        if s["hk_code"]:
            pct = 8 + np.cumsum(rng.normal(0.01, 0.08, 150))
            for d, p in zip(idx[-150:], pct):
                sb.append({"date": d.strftime("%Y-%m-%d"), "hk_code": s["hk_code"], "shares": None, "pct": p, "src": "eastmoney"})
            vols = prices[s["code"]]["volume"].iloc[-60:]
            for d, v in zip(vols.index, vols.values):
                sh.append({"date": d.strftime("%Y-%m-%d"), "hk_code": s["hk_code"], "short_shares": v * rng.uniform(0.05, 0.2), "short_turnover": 0})
    return prices, cons, pd.DataFrame(sb), pd.DataFrame(sh)


# ============================================================
# 主流程
# ============================================================
def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = cfg["stocks"]
    for s in stocks:
        s["hk_code"] = str(s.get("hk_code") or "").strip()
        s["benchmark"] = s.get("benchmark") or "3033.HK"
    DATA.mkdir(exist_ok=True)
    PRICES.mkdir(exist_ok=True)

    if DEMO:
        prices, cons_all, sb_all, short_all = demo_inputs(stocks)
    else:
        prices, cons_all = {}, {}
        print("== 行情")
        for code in sorted({s["code"] for s in stocks} | {s["benchmark"] for s in stocks}):
            prices[code] = get_prices(code)
        print("== 一致预期")
        fx_cache = {}
        for s in stocks:
            try:
                c = get_consensus(s["code"])
            except Exception as e:  # noqa: BLE001
                warn(f"{s['name']} 一致预期抓取失败：{e}")
                c = {}
            key = (c.get("px_ccy"), c.get("fin_ccy"))
            if key not in fx_cache:
                fx_cache[key] = get_fx(*key)
            c["fx"] = fx_cache[key]
            cons_all[s["code"]] = c
            print(f"  {s['code']}: EPS FY1={c.get('eps_fy1')} TP={c.get('tp_mean')} {key}")
        print("== 港股通持股")
        frames = []
        for s in stocks:
            if not s["hk_code"]:
                continue
            try:
                frames.append(retry(lambda: southbound_from_eastmoney(s["hk_code"]), tries=2))
                print(f"  {s['hk_code']}: 东方财富 {len(frames[-1])} 天")
            except Exception as e:  # noqa: BLE001
                print(f"  {s['hk_code']}: 东方财富失败 {e}")
        try:
            hk = retry(southbound_from_hkex, tries=2)
            mine = hk[hk["hk_code"].isin([s["hk_code"] for s in stocks])]
            frames.append(mine)
            print(f"  港交所快照 {hk['date'].iloc[0]}：匹配 {len(mine)} 只")
        except Exception as e:  # noqa: BLE001
            warn(f"港交所港股通快照抓取失败：{e}")
        sb_new = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
            columns=["date", "hk_code", "shares", "pct", "src"]
        )
        sb_all = merge_csv(DATA / "southbound.csv", sb_new, ["src", "hk_code", "date"])
        print("== 沽空")
        try:
            shn = retry(short_from_hkex, tries=2)
            shn = shn[shn["hk_code"].isin([s["hk_code"] for s in stocks if s["hk_code"]])]
            print(f"  港交所沽空 {shn['date'].iloc[0] if len(shn) else '-'}：匹配 {len(shn)} 只")
        except Exception as e:  # noqa: BLE001
            warn(f"港交所沽空报告抓取失败：{e}")
            shn = pd.DataFrame(columns=["date", "hk_code", "short_shares", "short_turnover"])
        short_all = merge_csv(DATA / "short_selling.csv", shn, ["hk_code", "date"])

    # ---------- 逐只打分 ----------
    now = datetime.now(HKT)
    out_stocks = []
    as_of_dates = []
    for s in stocks:
        px = prices.get(s["code"])
        if px is None or len(px) < 25:
            warn(f"{s['name']} 行情不足，跳过")
            continue
        bench = prices.get(s["benchmark"])
        cons = cons_all.get(s["code"], {})
        price = float(px["close"].iloc[-1])
        as_of = px.index[-1].date()
        as_of_dates.append(as_of)

        traw = technical_raw(px, bench)
        fraw = fundamental_raw(cons, price, s.get("pe_5y_avg"))
        flraw = flow_raw(s["hk_code"], sb_all, short_all, px, cons)
        raw = {**{k: v for k, v in traw.items() if k != "ma"}, **fraw, **flraw}
        comp, signal, layers = score_stock(raw, cfg, bool(s["hk_code"]))

        gaps = []
        for lk, lname in LAYERS:
            if layers[lk]["score"] is None:
                gaps.append(f"{lname}无可用数据，已按剩余层重新加权")
        if s["hk_code"] and flraw.get("short_series") is not None and len(flraw["short_series"]) < 20:
            gaps.append(f"沽空历史仅 {len(flraw['short_series'])} 天，满 20 天后计入")
        if not s["hk_code"]:
            gaps.append("美股无港股通数据，资金面仅用沽空占流通股")
        if cons.get("eps_fy1") is not None and cons["eps_fy1"] <= 0:
            gaps.append("下一财年预期仍亏损，PE 类因子不适用")
        if not cons.get("eps_fy1") and not DEMO:
            gaps.append("Yahoo 无该股一致预期，基本面只用到可得部分")
        if traw.get("trend_checks", 5) < 5:
            gaps.append("上市时间较短，均线结构只用部分条件")

        ma = traw["ma"]
        chart = pd.DataFrame(
            {"close": px["close"], "ma20": ma[20], "ma60": ma[60], "ma120": ma[120]}
        ).iloc[-250:]
        c = px["close"]
        out_stocks.append(
            {
                "code": s["code"],
                "name": s["name"],
                "hk_code": s["hk_code"],
                "benchmark": s["benchmark"],
                "as_of": as_of.isoformat(),
                "price": round(price, 3),
                "currency": cons.get("px_ccy") or ("HKD" if s["code"].endswith(".HK") else "USD"),
                "chg_1d": round((c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                "chg_20d": round((c.iloc[-1] / c.iloc[-21] - 1) * 100, 2) if len(c) > 21 else None,
                "pe_fy1": round(fraw["pe_fy1"], 1) if fraw.get("pe_fy1") else None,
                "pe_5y_avg": s.get("pe_5y_avg"),
                "tp_mean": round(cons["tp_mean"], 2) if cons.get("tp_mean") else None,
                "n_analysts": cons.get("n_analysts"),
                "next_earnings": cons.get("next_earnings"),
                "score": comp,
                "signal": signal,
                "layers": layers,
                "reason": reason_text(layers),
                "watch": watch_text(px, ma, cons.get("next_earnings"), as_of),
                "gaps": gaps,
                "chart": {
                    "dates": [d.strftime("%Y-%m-%d") for d in chart.index],
                    **{
                        k: [None if pd.isna(v) else round(float(v), 3) for v in chart[k].values]
                        for k in ("close", "ma20", "ma60", "ma120")
                    },
                },
                "southbound": series_out(flraw.get("sb_series"), 120),
                "short_ratio": series_out(flraw.get("short_series"), 120, 2),
            }
        )
        # 一致预期快照：自建历史，以后可直接算任意区间的修正
        if not DEMO:
            merge_csv(
                DATA / "consensus_history.csv",
                pd.DataFrame(
                    [
                        {
                            "date": as_of.isoformat(),
                            "code": s["code"],
                            "eps_fy1": cons.get("eps_fy1"),
                            "tp_mean": cons.get("tp_mean"),
                            "n_analysts": cons.get("n_analysts"),
                        }
                    ]
                ),
                ["code", "date"],
            )

    # ---------- 分数历史 ----------
    hist_rows = [
        {
            "date": st["as_of"],
            "code": st["code"],
            "score": st["score"],
            "fundamental": st["layers"]["fundamental"]["score"],
            "technical": st["layers"]["technical"]["score"],
            "flow": st["layers"]["flow"]["score"],
        }
        for st in out_stocks
    ]
    hist = merge_csv(DATA / "scores_history.csv", pd.DataFrame(hist_rows), ["code", "date"]) if hist_rows else None
    for st in out_stocks:
        if hist is not None:
            h = hist[hist["code"] == st["code"]].sort_values("date").iloc[-120:]
            st["score_history"] = {"dates": list(h["date"]), "values": [num(v) for v in h["score"]]}

    out_stocks.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    result = {
        "demo": DEMO,
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "as_of": max(as_of_dates).isoformat() if as_of_dates else None,
        "weights": cfg["weights"],
        "signal": cfg["signal"],
        "factor_defs": [
            {"key": k, "layer": l, "label": lab, "bad": cfg["factors"].get(k, {}).get("bad"),
             "good": cfg["factors"].get(k, {}).get("good")}
            for k, l, lab, _, _ in FACTOR_DEFS
        ],
        "stocks": out_stocks,
        "warnings": WARNINGS,
    }
    (DATA / "latest.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"完成：{len(out_stocks)} 只股票，{len(WARNINGS)} 条提示 → data/latest.json")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
