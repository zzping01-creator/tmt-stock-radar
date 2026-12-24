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
import os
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hkex_facts  # noqa: E402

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
# 打分区间（bad / good）和层内权重（w）在 config.yaml 里改
# kind = "direct"：因子按规则直接给分，页面显示文字描述
# ============================================================
FACTOR_DEFS = [
    # 预期（基本面）
    ("eps_rev_30d", "fundamental", "EPS预期 30天修正", "EPS预期30天", "pct"),
    ("rev_breadth", "fundamental", "上调-下调家数占比(30天)", "预期上调广度", "pct"),
    ("eps_growth_fy1", "fundamental", "下一财年利润增速(EPS)", "利润增速", "pct"),
    ("pe_vs_5y", "fundamental", "下一财年PE vs 5年均值", "PE相对5年均值", "pct"),
    ("pe_vs_sector", "fundamental", "下一财年PE vs 同板块中位数", "PE相对板块", "pct"),
    ("growth_fy1", "fundamental", "下一财年收入增速", "收入增速", "pct"),
    ("eps_rev_90d", "fundamental", "EPS预期 90天修正", "EPS预期90天", "pct"),
    ("tp_upside", "fundamental", "一致目标价空间", "目标价空间", "pct"),
    # 市场确认（技术面）。后面几项只展示不计分（config.yaml 没写的就是参考项）
    ("rs_60d", "technical", "相对基准 60日超额", "60日相对强弱", "pct"),
    ("mom_120_20", "technical", "中期动量(120日,剔除近20日)", "中期动量", "pct"),
    ("dist_high", "technical", "距52周高点", "距52周高点", "pct"),
    ("low_vol", "technical", "60日波动率(年化,越低越好)", "波动率", "pct_abs"),
    ("max_ret_20d", "technical", "20日最大单日涨幅", "最大涨幅", "pct"),
    ("idio_vol", "technical", "60日特质波动(年化)", "特质波动", "pct_abs"),
    ("beta_120", "technical", "120日 beta（对 3033）", "beta", "x2"),
    ("trend_state", "technical", "趋势状态(均线/周线/突破/回撤)", "趋势状态", "int"),
    ("ma_align", "technical", "均线系统 MA20/60/120/250", "均线", "direct"),
    ("weekly_trend", "technical", "周线主要趋势(道氏)", "周线趋势", "direct"),
    ("breakout", "technical", "放量突破/跌破(60日高低点)", "突破", "direct"),
    ("retrace", "technical", "波段回撤位置(33/50/67%)", "回撤", "direct"),
    ("rs_20d", "technical", "相对基准 20日超额", "20日相对强弱", "pct"),
    ("macd", "technical", "MACD(12,26,9)", "MACD", "direct"),
    ("divergence", "technical", "MACD/RSI 背离(60日)", "背离", "direct"),
    ("kdj", "technical", "KDJ(9,3,3)", "KDJ", "direct"),
    ("obv", "technical", "OBV 20日方向", "OBV", "x2"),
    ("vol_ratio", "technical", "上涨/下跌日量比(20日)", "量价配合", "x"),
    # 资金面
    ("sb_chg_5d", "flow", "港股通持股占比 5日变化", "南向5日", "pp"),
    ("sb_chg_20d", "flow", "港股通持股占比 20日变化", "南向20日", "pp"),
    ("sfc_chg_4w", "flow", "证监会淡仓 4周变化", "淡仓4周", "pct"),
    ("short_trend", "flow", "每日卖空比例 5日 vs 60日均值", "卖空比例", "pp"),
    ("short_float", "flow", "沽空占流通股(美股)", "沽空占流通股", "pct_abs"),
    ("short_chg_1m", "flow", "空头股数较上月变化(美股)", "空头月变化", "pct"),
    # 拥挤度（越高越拥挤）
    ("crowd_sb20", "crowd", "港股通 20日加仓", "南向加仓", "pp"),
    ("rsi14", "crowd", "RSI(14)", "RSI", "int"),
    ("boll_pb", "crowd", "布林 %B(20,2)", "布林%B", "x2"),
    ("ret_5d", "crowd", "5日涨幅", "5日涨幅", "pct"),
    ("crowd_mod", "crowd", "拥挤度模块个股分", "拥挤分", "int"),
]
LAYERS = [("fundamental", "预期"), ("technical", "市场确认"), ("flow", "资金面"), ("crowd", "拥挤度(高=拥挤)")]
SCORE_LAYERS = ("fundamental", "technical", "flow")

# 旧方案（2026-12-16 之前）：只用于"信号验证"新旧对比，不再参与线上打分
LEGACY_DEFS = [
    ("eps_rev_30d", "fundamental", "pct"), ("eps_rev_90d", "fundamental", "pct"), ("rev_breadth", "fundamental", "pct"),
    ("tp_upside", "fundamental", "pct"), ("pe_vs_5y", "fundamental", "pct"), ("growth_fy1", "fundamental", "pct"),
    ("ma_align", "technical", "direct"), ("weekly_trend", "technical", "direct"), ("rs_20d", "technical", "pct"),
    ("rs_60d", "technical", "pct"), ("macd", "technical", "direct"), ("divergence", "technical", "direct"),
    ("kdj", "technical", "direct"), ("rsi14", "technical", "int"), ("boll", "technical", "direct"),
    ("obv", "technical", "x2"), ("vol_ratio", "technical", "x"), ("breakout", "technical", "direct"),
    ("retrace", "technical", "direct"), ("sb_chg_5d", "flow", "pp"), ("sb_chg_20d", "flow", "pp"),
    ("short_trend", "flow", "pp"), ("short_float", "flow", "pct_abs"),
]
LEGACY_CFG = {
    "weights": {"fundamental": 0.4, "technical": 0.3, "flow": 0.3},
    "factors": {
        "eps_rev_30d": {"bad": -3, "good": 3}, "eps_rev_90d": {"bad": -8, "good": 8},
        "rev_breadth": {"bad": -30, "good": 30}, "tp_upside": {"bad": 0, "good": 30},
        "pe_vs_5y": {"bad": 30, "good": -50}, "growth_fy1": {"bad": 0, "good": 20},
        "ma_align": {"w": 2}, "weekly_trend": {"w": 2}, "rs_20d": {"bad": -8, "good": 8}, "rs_60d": {"bad": -15, "good": 15},
        "macd": {}, "divergence": {}, "kdj": {"w": 0.5}, "rsi14": {"w": 0.5}, "boll": {"w": 0.5},
        "obv": {"bad": -0.3, "good": 0.3}, "vol_ratio": {"bad": 0.7, "good": 1.5}, "breakout": {}, "retrace": {},
        "sb_chg_5d": {"bad": -0.3, "good": 0.3}, "sb_chg_20d": {"bad": -1.0, "good": 1.0},
        "short_trend": {"bad": 3, "good": -3}, "short_float": {"bad": 8, "good": 2},
    },
}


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
    if kind == "x2":
        return f"{v:+.2f}"
    if kind == "int":
        return f"{v:.0f}"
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
    """Yahoo 代码 → 东方财富 secid（仅作备用行情源）。"""
    if code.endswith(".HK"):
        return "116." + code[:-3].zfill(5)
    if code in {"KWEB"}:
        return "107." + code
    nyse = {"BABA", "TME", "YMM", "VIPS", "TAL", "EDU", "HUYA", "ATHM", "ZH"}
    return ("106." if code in nyse else "105.") + code


def _norm(df):
    df = df.copy()
    df.columns = [str(c).lower() for c in df.columns]
    for c in ("high", "low"):
        if c not in df.columns:
            df[c] = df["close"]
    df = df[["close", "high", "low", "volume"]].dropna(subset=["close"])
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df.index.name = "date"
    return df[~df.index.duplicated(keep="last")]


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
        rows.append({"date": p[0], "close": float(p[2]), "high": float(p[3]),
                     "low": float(p[4]), "volume": float(p[5])})
    if not rows:
        raise ValueError("eastmoney kline empty")
    return _norm(pd.DataFrame(rows).set_index("date"))


def prices_from_yahoo(code):
    import yfinance as yf

    h = yf.Ticker(code).history(period="2y", auto_adjust=True)
    if h is None or h.empty:
        raise ValueError("yahoo history empty")
    return _norm(h)


def batch_yahoo(codes):
    """一次性下载全部行情，减少请求次数。"""
    import yfinance as yf

    out = {}
    try:
        df = yf.download(codes, period="2y", auto_adjust=True, group_by="ticker",
                         threads=True, progress=False)
    except Exception as e:  # noqa: BLE001
        print(f"  批量下载失败：{e}")
        return out
    for c in codes:
        try:
            sub = df[c] if isinstance(df.columns, pd.MultiIndex) else df
            sub = _norm(sub)
            if len(sub) > 0:
                out[c] = sub
        except Exception:  # noqa: BLE001
            pass
    return out


def get_all_prices(codes):
    prices = {}
    got = batch_yahoo(codes)
    for code in codes:
        path = PRICES / f"{code}.csv"
        df = got.get(code)
        src = "Yahoo批量"
        if df is None or len(df) < 5:
            df = None
            for name, fn in (("Yahoo", prices_from_yahoo), ("东方财富", prices_from_eastmoney)):
                try:
                    df = retry(lambda: fn(code), tries=2)
                    src = name
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"  行情 {code}: {name} 失败 {e}")
        if df is not None:
            df.to_csv(path, index_label="date")
            print(f"  行情 {code}: {src} {len(df)} 行，至 {df.index[-1].date()}")
        elif path.exists():
            warn(f"{code} 行情抓取失败，沿用上次保存的数据")
            df = _norm(pd.read_csv(path, parse_dates=["date"], index_col="date"))
        else:
            warn(f"{code} 行情抓取失败且无历史数据")
        prices[code] = df
    return prices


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
    out["market_cap"] = num(info.get("marketCap"))
    out["mcap_ccy"] = info.get("currency")
    out["shares_short"] = num(info.get("sharesShort"))
    out["shares_short_prior"] = num(info.get("sharesShortPriorMonth"))
    ed = None
    if isinstance(cal, dict):
        v = cal.get("Earnings Date")
        if isinstance(v, (list, tuple)) and v:
            ed = v[0]
        elif v:
            ed = v
    out["next_earnings"] = str(ed)[:10] if ed else None
    # Yahoo 标记业绩日是否仍是估计值（False = 公司已公布）；美股板块用，A/H 仍不用 Yahoo 业绩日
    est_flag = info.get("isEarningsDateEstimate")
    out["earn_confirmed"] = None if est_flag is None else (not bool(est_flag))
    # ---- 预期修正模块和催化剂日历用的补充字段 ----
    r0 = _row(trend, "0y")
    out["eps_fy0"] = _col(r0, "current")
    out["eps_fy0_30d"] = _col(r0, "30daysAgo")
    out["eps_fy0_90d"] = _col(r0, "90daysAgo")
    r = _row(revs, "+1y")
    out["up7"] = _col(r, "upLast7days")
    out["down7"] = _col(r, "downLast7Days", "downLast7days")
    out["rev_fy1"] = _col(_row(rev_est, "+1y"), "avg")
    if isinstance(tps, dict):
        out["tp_high"] = num(tps.get("high"))
        out["tp_low"] = num(tps.get("low"))
    out["rec_mean"] = num(info.get("recommendationMean"))
    out["rec_key"] = info.get("recommendationKey")
    ms = info.get("firstTradeDateMilliseconds") or (
        info.get("firstTradeDateEpochUtc") * 1000 if info.get("firstTradeDateEpochUtc") else None)
    out["listing_date"] = (datetime.fromtimestamp(ms / 1000, tz=HKT).strftime("%Y-%m-%d")
                           if isinstance(ms, (int, float)) else None)
    xd = cal.get("Ex-Dividend Date") if isinstance(cal, dict) else None
    out["ex_dividend"] = str(xd)[:10] if xd else None
    return out


def load_ifind_consensus(stocks, cfg):
    """iFinD 一致预期：只取一手港股（cons_code 是 .HK）和 config earnings_calendar.a_tech 的 A 股，一天取一次。
    打分暂时仍用 Yahoo（经调整口径），iFinD 值并排展示、写进因子存档，攒够历史后比较 IC 再决定。"""
    p = DATA / "consensus_ifind.json"
    today_s = datetime.now(HKT).strftime("%Y-%m-%d")
    try:
        cache = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    if cache.get("date") == today_s and cache.get("items") and os.environ.get("FORCE_CONSENSUS") != "1":
        print(f"  iFinD 一致预期：今天已缓存 {len(cache['items'])} 只")
        return cache["items"]
    try:
        import ifind
        import consensus_ifind
    except Exception as e:  # noqa: BLE001
        warn(f"iFinD 模块导入失败：{e}")
        return cache.get("items") or {}
    if not ifind.enabled():
        print("  未配置 IFIND_REFRESH_TOKEN，跳过 iFinD 一致预期")
        return cache.get("items") or {}
    a_list = (cfg.get("earnings_calendar") or {}).get("a_tech") or []
    codes = [s["code"] for s in stocks if s["cons_code"].endswith(".HK")] + [a["code"] for a in a_list]
    try:
        items = consensus_ifind.fetch(codes)
    except Exception as e:  # noqa: BLE001
        warn(f"iFinD 一致预期获取失败：{str(e)[:80]}，沿用上次数据")
        return cache.get("items") or {}
    names = {s["code"]: s["name"] for s in stocks}
    names.update({a["code"]: a.get("name") for a in a_list})
    subs = {a["code"]: a.get("sub") for a in a_list}
    for c, rec in items.items():
        rec["name"] = names.get(c)
        if c in subs:
            rec["sub"] = subs[c]
    print(f"  iFinD 一致预期：{len(items)}/{len(codes)} 只有数据，调用 {ifind.STATS['calls']} 次")
    if items:
        p.write_text(json.dumps({"date": today_s, "items": items}, ensure_ascii=False), encoding="utf-8")
        return items
    return cache.get("items") or {}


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
def _ema(x, n):
    return x.ewm(span=n, adjust=False).mean()


def _rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def technical_raw(px, bench):
    """Murphy 框架的技术指标。返回原始值、直接得分（*_score）和文字描述（*_txt）。"""
    out = {}
    c, h, lo, v = px["close"], px["high"], px["low"], px["volume"]
    n = len(c)
    last = float(c.iloc[-1])
    ma = {w: c.rolling(w).mean() for w in (5, 10, 20, 60, 120, 250)}

    def ok(x):
        return x is not None and not (isinstance(x, float) and math.isnan(x))

    # ---- 1. 均线系统（价格位置 + 多头排列 + 中期均线方向）----
    m = {w: float(ma[w].iloc[-1]) for w in ma}
    checks = []
    for w in (20, 60, 120, 250):
        if ok(m[w]):
            checks.append(last > m[w])
    for a_, b_ in ((20, 60), (60, 120), (120, 250)):
        if ok(m[a_]) and ok(m[b_]):
            checks.append(m[a_] > m[b_])
    if n >= 81 and ok(float(ma[60].iloc[-21])):
        checks.append(m[60] > float(ma[60].iloc[-21]))
    if len(checks) >= 3:
        out["ma_align"] = 100 * sum(checks) / len(checks)
        full = all(ok(m[w]) for w in (5, 10, 20, 60)) and m[5] > m[10] > m[20] > m[60]
        bear = all(ok(m[w]) for w in (5, 10, 20, 60)) and m[5] < m[10] < m[20] < m[60]
        tag = "多头排列" if full else ("空头排列" if bear else "交织")
        out["ma_align_txt"] = f"{sum(checks)}/{len(checks)} · {tag}"
    out["ma_checks"] = len(checks)

    # ---- 2. 周线主要趋势（道氏：高点/低点抬升 + 30周均线）----
    wk = c.resample("W-FRI").last().dropna()
    if len(wk) >= 30:
        ma30 = wk.rolling(30).mean()
        r13, p13 = wk.iloc[-13:], wk.iloc[-26:-13]
        wc = [
            wk.iloc[-1] > ma30.iloc[-1],
            ma30.iloc[-1] > ma30.iloc[-5] if not math.isnan(ma30.iloc[-5]) else wk.iloc[-1] > wk.iloc[-5],
            r13.max() > p13.max(),
            r13.min() > p13.min(),
        ]
        sc = 100 * sum(wc) / 4
        out["weekly_trend"] = sc
        hh, hl = wc[2], wc[3]
        desc = "上升趋势(高低点抬升)" if hh and hl else ("下降趋势(高低点下移)" if not hh and not hl else "震荡/转折")
        out["weekly_trend_txt"] = f"{desc} · {'站上' if wc[0] else '跌破'}30周线"

    # ---- 3. 相对强弱 ----
    if bench is not None:
        j = pd.concat([c, bench["close"]], axis=1, join="inner").dropna()
        j.columns = ["s", "b"]
        for k in (20, 60):
            if len(j) > k:
                out[f"rs_{k}d"] = float((j["s"].iloc[-1] / j["s"].iloc[-1 - k] - j["b"].iloc[-1] / j["b"].iloc[-1 - k]) * 100)

    # ---- 4. MACD ----
    dif = _ema(c, 12) - _ema(c, 26)
    dea = _ema(dif, 9)
    hist = 2 * (dif - dea)
    if n >= 40:
        d0, e0, h0, h3 = float(dif.iloc[-1]), float(dea.iloc[-1]), float(hist.iloc[-1]), float(hist.iloc[-4])
        mc = [d0 > e0, d0 > 0, h0 > h3]
        out["macd"] = 100 * sum(mc) / 3
        bar = ("红柱" if h0 > 0 else "绿柱") + ("放大" if abs(h0) > abs(h3) else "缩短")
        out["macd_txt"] = f"{'金叉' if d0 > e0 else '死叉'} · {'零轴上' if d0 > 0 else '零轴下'} · {bar}"
    out["macd_series"] = (dif, dea, hist)

    # ---- 5. 背离（近 15 日 vs 前 45 日的高/低点）----
    rsi = _rsi(c)
    if n >= 80:
        rc, pc = c.iloc[-15:], c.iloc[-60:-15]
        rd, pd_ = dif.iloc[-15:], dif.iloc[-60:-15]
        rr, pr = rsi.iloc[-15:], rsi.iloc[-60:-15]
        top = rc.max() >= pc.max() * 0.995 and (rd.max() < pd_.max() or rr.max() < pr.max() - 3)
        bot = rc.min() <= pc.min() * 1.005 and (rd.min() > pd_.min() or rr.min() > pr.min() + 3)
        if top and not bot:
            out["divergence"], out["divergence_txt"] = 15.0, "顶背离：价格新高、动能未跟"
        elif bot and not top:
            out["divergence"], out["divergence_txt"] = 85.0, "底背离：价格新低、动能企稳"
        else:
            out["divergence"], out["divergence_txt"] = 50.0, "无背离"

    # ---- 6. KDJ(9,3,3) ----
    if n >= 20:
        ll, hh_ = lo.rolling(9).min(), h.rolling(9).max()
        rsv = ((c - ll) / (hh_ - ll).replace(0, np.nan) * 100).fillna(50)
        k = rsv.ewm(alpha=1 / 3, adjust=False).mean()
        d = k.ewm(alpha=1 / 3, adjust=False).mean()
        jv = 3 * k - 2 * d
        k0, d0k, j0 = float(k.iloc[-1]), float(d.iloc[-1]), float(jv.iloc[-1])
        kd_cross = (k.iloc[-6:] > d.iloc[-6:]).astype(int).diff().iloc[-5:].eq(1).any()
        md_cross = (dif.iloc[-6:] > dea.iloc[-6:]).astype(int).diff().iloc[-5:].eq(1).any()
        if j0 > 100:
            s_, t_ = 20.0, "J>100 超买"
        elif j0 < 0:
            s_, t_ = 60.0, "J<0 超卖"
        elif k0 > d0k and kd_cross and md_cross and dif.iloc[-1] > dea.iloc[-1]:
            s_, t_ = 95.0, "MACD+KDJ 双金叉"
        elif k0 > d0k:
            s_, t_ = 75.0, "K>D 金叉区"
        else:
            s_, t_ = 35.0, "K<D 死叉区"
        out["kdj"], out["kdj_txt"] = s_, f"{t_} · J {j0:.0f}"

    # ---- 7. RSI ----
    if n > 15 and not math.isnan(rsi.iloc[-1]):
        out["rsi14"] = float(rsi.iloc[-1])

    # ---- 8. 布林带(20,2)：%B 与收口 ----
    if n >= 40:
        mid, sd = c.rolling(20).mean(), c.rolling(20).std()
        up, dn = mid + 2 * sd, mid - 2 * sd
        pb = float((c.iloc[-1] - dn.iloc[-1]) / (up.iloc[-1] - dn.iloc[-1]))
        bw = ((up - dn) / mid).dropna()
        squeeze = len(bw) >= 120 and bw.iloc[-1] <= bw.iloc[-250:].quantile(0.1)
        out["boll"] = float(np.interp(pb, [-0.2, 0, 0.5, 0.8, 1.0, 1.2], [0, 10, 50, 85, 80, 55]))
        pos = "沿上轨" if pb >= 0.8 else ("沿下轨" if pb <= 0.2 else "中轨附近")
        out["boll_txt"] = f"%B {pb:.2f} · {pos}" + (" · 收口" if squeeze else "")
        out["boll_squeeze"] = bool(squeeze)

    # ---- 9. OBV ----
    if n > 21:
        obv = (np.sign(c.diff().fillna(0)) * v).cumsum()
        vs = v.iloc[-20:].sum()
        if vs > 0:
            out["obv"] = float((obv.iloc[-1] - obv.iloc[-21]) / vs)

    # ---- 10. 量价配合 ----
    if n > 21:
        ret = c.pct_change().iloc[-20:]
        vol = v.iloc[-20:]
        upv, dnv = vol[ret > 0].sum(), vol[ret < 0].sum()
        if dnv > 0:
            out["vol_ratio"] = float(upv / dnv)

    # ---- 11. 突破：近 5 日收盘突破/跌破此前 60 日高低点，看是否放量 ----
    if n >= 70:
        ev = None
        for i in range(n - 5, n):
            prior_hi = c.iloc[i - 60:i].max()
            prior_lo = c.iloc[i - 60:i].min()
            vavg = v.iloc[i - 20:i].mean()
            heavy = vavg > 0 and v.iloc[i] > 1.5 * vavg
            if c.iloc[i] > prior_hi:
                ev = (90.0, "放量突破60日高点") if heavy else (70.0, "缩量突破60日高点")
            elif c.iloc[i] < prior_lo:
                ev = (10.0, "放量跌破60日低点") if heavy else (30.0, "缩量跌破60日低点")
        if ev:
            out["breakout"], out["breakout_txt"] = ev
        else:
            out["breakout_txt"] = "近5日无突破"

    # ---- 12. 波段回撤（近一年波段高低点）----
    win = c.iloc[-250:]
    if len(win) >= 60:
        hi_d, lo_d = win.idxmax(), win.idxmin()
        H, L = float(win.max()), float(win.min())
        if H > L:
            if hi_d > lo_d:  # 上升波段，看回撤深度
                dep = (H - last) / (H - L)
                out["retrace"] = float(np.interp(dep, [0, 0.236, 0.382, 0.5, 0.618, 0.67, 1], [90, 85, 75, 60, 40, 25, 10]))
                out["retrace_txt"] = f"上升波段回撤 {dep * 100:.0f}%"
                out["retrace_levels"] = ("上升", H - 0.5 * (H - L), H - 0.618 * (H - L))
            else:  # 下降波段，看反弹高度
                reb = (last - L) / (H - L)
                out["retrace"] = float(np.interp(reb, [0, 0.33, 0.5, 0.67, 1], [10, 20, 35, 55, 70]))
                out["retrace_txt"] = f"下降波段反弹 {reb * 100:.0f}%"
                out["retrace_levels"] = ("下降", L + 0.5 * (H - L), L + 0.67 * (H - L))

    # ---- 13. 新方案的市场确认与拥挤度指标 ----
    if n >= 121:
        out["mom_120_20"] = float((c.iloc[-21] / c.iloc[-121] - 1) * 100)
    if n >= 60:
        out["dist_high"] = float((last / c.iloc[-250:].max() - 1) * 100)
        out["low_vol"] = float(c.pct_change().iloc[-60:].std() * math.sqrt(252) * 100)
        # 2026-12-17 候选因子（只展示和存档，不计分；回测 20 日 IC：最大单日涨幅 -0.10、特质波动 -0.12）
        out["max_ret_20d"] = float(c.pct_change().iloc[-20:].max() * 100)
        if bench is not None and len(bench) >= 60:
            rr = pd.concat([c.pct_change(), bench["close"].pct_change()], axis=1).iloc[-120:].dropna()
            if len(rr) >= 60 and rr.iloc[:, 1].var() > 0:
                bt = float(np.cov(rr.iloc[:, 0], rr.iloc[:, 1])[0, 1] / rr.iloc[:, 1].var())
                res = rr.iloc[-60:, 0] - bt * rr.iloc[-60:, 1]
                out["idio_vol"] = float(res.std() * math.sqrt(252) * 100)
                out["beta_120"] = bt
    parts = [out.get(k) for k in ("ma_align", "weekly_trend", "breakout", "retrace")]
    parts = [x for x in parts if x is not None]
    if len(parts) >= 2:
        out["trend_state"] = float(np.mean(parts))
    if n >= 40:
        out["boll_pb"] = pb
    if n > 6:
        out["ret_5d"] = float((last / c.iloc[-6] - 1) * 100)

    out["ma"] = ma
    return out


def fundamental_raw(cons, price, pe_5y, name=""):
    out = {}
    e, e30, e90 = cons.get("eps_fy1"), cons.get("eps_fy1_30d"), cons.get("eps_fy1_90d")
    fx = cons.get("fx")
    px_fin = price * fx if price and fx else None

    def meaningful(old):
        # EPS 接近 0（不到股价的 2%，即 PE 超过 50 倍）时，百分比修正没有意义，不计分
        return old not in (None, 0) and (px_fin is None or abs(old) / px_fin >= 0.02)

    # 覆盖家数少于 3 家时，一致预期常是一两家券商的数字，修正幅度不可靠，修正类因子不计分
    thin = (cons.get("n_analysts") or 0) < 3
    if thin:
        e30 = e90 = None
    if e is not None and meaningful(e30):
        out["eps_rev_30d"] = (e - e30) / abs(e30) * 100
    if e is not None and meaningful(e90):
        out["eps_rev_90d"] = (e - e90) / abs(e90) * 100
    n, up, dn = cons.get("n_analysts"), cons.get("up30"), cons.get("down30")
    if n and n >= 3 and up is not None and dn is not None:
        out["rev_breadth"] = (up - dn) / n * 100
    tp = cons.get("tp_mean")
    if tp and price:
        u = (tp / price - 1) * 100
        if abs(u) < 150:
            out["tp_upside"] = u
        else:
            warn(f"{name} 一致目标价空间 {u:.0f}% 超出 ±150%，已剔除（可能是目标价未更新或口径问题）")
    if e and e > 0 and price and fx:
        pe = price * fx / e
        if 2 <= pe < 200:  # 低于 2 倍多半是 Yahoo 数据单位错误
            out["pe_fy1"] = pe
            if pe_5y:
                out["pe_vs_5y"] = (pe / pe_5y - 1) * 100
    if cons.get("rev_growth_fy1") is not None:
        out["growth_fy1"] = cons["rev_growth_fy1"]
    e0 = cons.get("eps_fy0")
    if e is not None and e0 is not None and e0 > 0 and meaningful(e0):
        g = (e / e0 - 1) * 100
        out["eps_growth_fy1"] = float(np.clip(g, -100, 300))
    return out


USD_HKD = 7.8
FACTS_HK = hkex_facts.load()  # 港交所月报表股数


def adv_hkd(px, code, cpx=None, cons_code=None, n=20):
    """近 n 日日均成交额（港元）。两地上市的把 ADR 成交额（美元 × 7.8）也加上。"""
    def one(p, c):
        if p is None or len(p) < 5:
            return 0.0
        v = (p["close"] * p["volume"]).iloc[-n:].mean()
        return float(v) * (1.0 if str(c).endswith(".HK") else USD_HKD)
    tot = one(px, code)
    if cons_code and cons_code != code:
        tot += one(cpx, cons_code)
    return tot


def mcap_hkd(cons, sb_all, hk_code, price):
    """市值（港元）。港股优先用港交所月报表的已发行股数（扣库存股，含 A 股 / 特别投票权股）× 股价；
    没有月报表的（二次上市）用 Yahoo 市值；再没有用港股通持股反推总股本 × 股价。"""
    if hk_code:
        x = hkex_facts.month_shares(FACTS_HK, str(hk_code).zfill(5), datetime.now(HKT).date())
        if x:
            return float(price) * x["net"]
    m, ccy = cons.get("market_cap"), cons.get("mcap_ccy")
    if m:
        return float(m) * (USD_HKD if ccy == "USD" else (1.0 if ccy in (None, "HKD") else hkex_facts.fx_hkd().get(ccy, 1.0)))
    if hk_code and sb_all is not None and len(sb_all):
        h = sb_all[(sb_all["hk_code"] == hk_code) & sb_all["shares"].notna() & (sb_all["pct"] > 0)].sort_values("date")
        if len(h):
            return float(price) * float(h["shares"].iloc[-1]) / (float(h["pct"].iloc[-1]) / 100)
    return None


def load_short_data():
    """港交所每日卖空（shortmargin.py 维护，含成交股数）和证监会淡仓周报。读不到返回空表。"""
    out = {}
    for k, f in (("daily", DATA / "mkt" / "hk_short_stock.csv"), ("sfc", DATA / "mkt" / "sfc_short_stock.csv")):
        try:
            df = pd.read_csv(f, dtype={"code": str})
            df["date"] = pd.to_datetime(df["date"])
            out[k] = df
        except Exception:  # noqa: BLE001
            out[k] = pd.DataFrame()
    return out


_FF = None


def float_shares(hk_code):
    """实际流通股（scripts/free_float.py 生成，上一次运行的结果）。没有返回 None。"""
    global _FF
    if _FF is None:
        try:
            _FF = json.loads((DATA / "free_float.json").read_text(encoding="utf-8")).get("stocks", {})
        except Exception:  # noqa: BLE001
            _FF = {}
    v = (_FF.get(str(hk_code).zfill(5)) or {}).get("float_sh") if hk_code else None
    return float(v) if v else None


def flow_raw(hk_code, sb_all, short_data, px, cons, asof=None):
    """资金面原始值。asof 给定时只用该日（含）之前的数据（信号验证回测用）。"""
    out = {"sb_series": None, "short_series": None}
    if hk_code:
        s = sb_all[sb_all["hk_code"] == hk_code] if sb_all is not None and len(sb_all) else pd.DataFrame()
        if not s.empty:
            em, hx = s[s["src"] == "eastmoney"], s[s["src"] == "hkex"]
            if asof is not None:
                em = em[em["date"].astype(str) <= asof.strftime("%Y-%m-%d")]
                hx = hx[hx["date"].astype(str) <= asof.strftime("%Y-%m-%d")]
            # 东方财富历史长，优先用；东方财富停更时（如个股一度调出港股通），之后的港交所数据接在后面，
            # 断档超过 7 天就只用港交所（与 modules.py 港股通模块同一规则）
            if len(em) >= 25:
                em_last = str(em["date"].max())
                tail = hx[hx["date"].astype(str) > em_last]
                ref = asof if asof is not None else pd.Timestamp(str(sb_all["date"].max()))
                if len(tail) and (pd.Timestamp(str(tail["date"].min())) - pd.Timestamp(em_last)).days > 7:
                    use = hx
                elif not len(tail) and (ref - pd.Timestamp(em_last)).days > 10:
                    use = hx  # 东方财富已停更、港交所也没有数据：不计分，避免用过期数据算出 0 变化
                else:
                    use = pd.concat([em, tail])
            else:
                use = hx if not hx.empty else em
            use = use.sort_values("date").drop_duplicates("date", keep="last").set_index("date")
            fl = float_shares(hk_code)
            if fl and "shares" in use.columns and use["shares"].notna().all():
                # 港股通持股占实际流通股（free_float.json），而不是占已发行股本（用户 2026-12-18）
                ser = (use["shares"].astype(float) / fl * 100)
            else:
                ser = use["pct"].astype(float)
            if asof is not None:
                ser = ser[ser.index <= asof.strftime("%Y-%m-%d")]
            out["sb_series"] = ser
            if len(ser) >= 6:
                out["sb_chg_5d"] = float(ser.iloc[-1] - ser.iloc[-6])
            if len(ser) >= 21:
                out["sb_chg_20d"] = out["crowd_sb20"] = float(ser.iloc[-1] - ser.iloc[-21])
        sd = (short_data or {}).get("daily")
        if sd is not None and not sd.empty:
            sh = sd[sd["code"] == hk_code]
            if asof is not None:
                sh = sh[sh["date"] <= asof]
            sh = sh[sh["tv_sh"] > 0].sort_values("date")
            if not sh.empty:
                ratio = pd.Series((sh["ss_sh"] / sh["tv_sh"] * 100).values, index=sh["date"])
                out["short_series"] = ratio
                if len(ratio) >= 60:
                    out["short_trend"] = float(ratio.iloc[-5:].mean() - ratio.iloc[-60:].mean())
        sf = (short_data or {}).get("sfc")
        if sf is not None and not sf.empty:
            q = sf[sf["code"] == hk_code]
            if asof is not None:
                q = q[q["date"] <= asof]
            q = q.sort_values("date")
            if len(q) >= 5 and q["sh"].iloc[-5] > 0:
                out["sfc_chg_4w"] = float(np.clip((q["sh"].iloc[-1] / q["sh"].iloc[-5] - 1) * 100, -100, 300))
    else:
        if cons.get("short_float") is not None:
            out["short_float"] = cons["short_float"]
        ss, sp = cons.get("shares_short"), cons.get("shares_short_prior")
        if ss and sp:
            out["short_chg_1m"] = float(np.clip((ss / sp - 1) * 100, -100, 300))
    return out


# ============================================================
# 打分
# ============================================================
HK_ONLY = {"sb_chg_5d", "sb_chg_20d", "short_trend", "sfc_chg_4w", "crowd_sb20"}
US_ONLY = {"short_float", "short_chg_1m"}


def score_stock_legacy(raw, is_hk):
    """旧方案（固定区间线性打分 + 三层 40/30/30）。只供信号验证做新旧对比。返回 (综合分, 技术+资金合成, 各层分)。"""
    fcfg, lay = LEGACY_CFG["factors"], {}
    for key, layer, kind in LEGACY_DEFS:
        if (is_hk and key in US_ONLY) or (not is_hk and key in HK_ONLY):
            continue
        b, v = fcfg.get(key, {}), raw.get(key)
        if kind == "direct":
            sc = v
        elif key == "rsi14":
            sc = rsi_score(v)
        else:
            sc = linear_score(v, b.get("bad"), b.get("good")) if v is not None else None
        if sc is not None:
            lay.setdefault(layer, []).append((sc, b.get("w", 1)))
    ls = {k: (sum(a * w for a, w in v) / sum(w for _, w in v)) for k, v in lay.items()}
    w = LEGACY_CFG["weights"]
    av = [(ls[k], w[k]) for k in w if k in ls]
    comp = sum(a * b for a, b in av) / sum(b for _, b in av) if av else None
    tf = [(ls[k], w[k]) for k in ("technical", "flow") if k in ls]
    combo = sum(a * b for a, b in tf) / sum(b for _, b in tf) if tf else None
    return comp, combo, ls


def pctile_scores(vals, direction, min_n=5):
    """截面百分位：{code: 原始值} → {code: 0–100}。dir=-1 时越低分越高。有值的股票少于 min_n 只时不计分。"""
    v = {k: x for k, x in vals.items() if x is not None and not (isinstance(x, float) and math.isnan(x))}
    if len(v) < min_n:
        return {}
    s = pd.Series(v, dtype=float) * (1 if direction >= 0 else -1)
    r = s.rank(method="average")
    return {k: float((r[k] - 0.5) / len(s) * 100) for k in s.index}


def score_cross(raws, is_hk, cfg):
    """新方案：截面百分位打分。raws = {code: 原始值字典}，is_hk = {code: bool}。
    返回 {code: {"score", "signal", "layers", "crowd", "x", "y"}}（signal 未考虑事件，事件在 main 里处理）。"""
    fc, wts, sig = cfg["factors"], cfg["weights"], cfg["signal"]
    min_n = sig.get("min_n", 5)
    codes = list(raws)
    # 覆盖券商太少时，一致预期常是一两家券商的数字，整个预期层不计分
    min_an = sig.get("min_analysts", 5)
    for c in codes:
        if (raws[c].get("_n_analysts") or 0) < min_an:
            for key in (fc.get("fundamental") or {}):
                raws[c][key] = None
            raws[c]["pe_fy1"] = None
    # 同板块 PE 中位数
    sec = {}
    for c in codes:
        pe = raws[c].get("pe_fy1")
        if pe:
            sec.setdefault(raws[c].get("_sector"), []).append(pe)
    for c in codes:
        pe, peers = raws[c].get("pe_fy1"), sec.get(raws[c].get("_sector"), [])
        if pe and len(peers) >= 3:
            raws[c]["pe_vs_sector"] = (pe / float(np.median(peers)) - 1) * 100
    pct = {}
    for layer in fc:
        for key, b in (fc[layer] or {}).items():
            vals = {}
            for c in codes:
                if (is_hk[c] and key in US_ONLY) or (not is_hk[c] and key in HK_ONLY):
                    continue
                vals[c] = raws[c].get(key)
            pct[(layer, key)] = pctile_scores(vals, b.get("dir", 1), min_n)
    out = {}
    for c in codes:
        raw, layers = raws[c], {}
        for lk, lname in LAYERS:
            scored = fc.get(lk) or {}
            fs = []
            for key, layer, label, short, kind in FACTOR_DEFS:
                if layer != lk or (is_hk[c] and key in US_ONLY) or (not is_hk[c] and key in HK_ONLY):
                    continue
                v = raw.get(key)
                ref = key not in scored
                sc = None if ref else pct.get((lk, key), {}).get(c)
                shown = (raw.get(key + "_txt") or "—") if kind == "direct" else fmt(v, kind)
                fs.append({"key": key, "label": label, "short": short,
                           "raw": None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4),
                           "raw_fmt": shown, "score": None if sc is None else round(sc, 1),
                           "w": 0.0 if ref else float(scored[key].get("w", 1)), "kind": kind, "ref": ref})
            av = [(f["score"], f["w"]) for f in fs if f["score"] is not None and f["w"] > 0]
            ws = sum(w for _, w in av)
            tw = sum(f["w"] for f in fs if f["w"] > 0)
            sc = sum(a * w for a, w in av) / ws if ws > 0 else None
            cover = ws / tw if tw > 0 else 0
            mc = sig.get("layer_min_cover", 0.5)
            if sc is not None and lk in SCORE_LAYERS and cover < mc:
                sc = 50 + (sc - 50) * cover / mc  # 可用因子太少，向中性收缩
            layers[lk] = {"name": lname, "score": None if sc is None else round(sc, 1),
                          "n": len(av), "cover": round(cover, 2), "factors": fs}
        # 小市值：价格类因子打折（成交稀少时一点异动就会把百分位推到两端）
        mcap = raws[c].get("_fmcap_hkd", raws[c].get("_mcap_hkd"))  # 流通市值
        small = mcap is not None and mcap < sig.get("small_cap_hkd", 5e9)
        k_sc = sig.get("small_cap_k", 0.6) if small else 1.0
        if small and layers["technical"]["score"] is not None:
            layers["technical"]["score"] = round(50 + (layers["technical"]["score"] - 50) * k_sc, 1)
        if all(layers[k]["score"] is None for k in SCORE_LAYERS):
            base = None
        else:
            # 某层整层没有数据时按 50 分（中性）计，不再按其余层重新加权
            base = sum((50 if layers[k]["score"] is None else layers[k]["score"]) * wts[k] for k in SCORE_LAYERS) / sum(wts[k] for k in SCORE_LAYERS)
        crowd = layers["crowd"]["score"]
        if crowd is None:
            adj = 0.0
        elif crowd >= 50:
            adj = (50 - crowd) / 50 * sig.get("crowd_adj", 10)
        else:
            adj = (50 - crowd) / 50 * sig.get("crowd_bonus", 5)
        adj *= k_sc
        comp = None if base is None else float(np.clip(base + adj, 0, 100))
        # 低流动性：综合分整体向 50 收缩
        adv = raws[c].get("_adv_hkd")
        liq_min = sig.get("liquidity_min_hkd", 3e7)
        k_liq = 1.0
        if adv is not None and adv < liq_min:
            k_liq = max(sig.get("liquidity_floor", 0.3), adv / liq_min)
        if comp is not None:
            comp = round(50 + (comp - 50) * k_liq, 1)
        t, f = layers["technical"]["score"], layers["flow"]["score"]
        if t is None and f is None:
            y = None
        else:
            t, f = (50 if t is None else t), (50 if f is None else f)
            y = (t * wts["technical"] + f * wts["flow"]) / (wts["technical"] + wts["flow"])
            y = 50 + (y - 50) * k_liq
        if comp is None:
            signal = "数据不足"
        elif comp >= sig["positive"]:
            signal = "积极"
        elif comp <= sig["cautious"]:
            signal = "谨慎"
        else:
            signal = "中性"
        out[c] = {"score": comp, "signal": signal, "layers": layers, "crowd": crowd, "crowd_adj": round(adj, 1),
                  "small_cap": small, "liq_k": round(k_liq, 2), "adv_hkd": adv, "mcap_hkd": raws[c].get("_mcap_hkd"), "fmcap_hkd": mcap,
                  "x": 50.0 if layers["fundamental"]["score"] is None else layers["fundamental"]["score"], "y": None if y is None else round(y, 1)}
    return out


def _short_txt(f):
    if f.get("kind") != "direct":
        return f"{f['short']} {f['raw_fmt']}"
    parts = f["raw_fmt"].split(" · ")
    if f["key"] == "ma_align":
        return "均线" + parts[-1]
    t = re.sub(r"\(.*?\)", "", parts[0].split("：")[0]).strip()
    if t.startswith("MACD+KDJ"):
        return t
    pre = {"weekly_trend": "周线", "macd": "MACD", "kdj": "KDJ ", "boll": "布林"}.get(f["key"], "")
    return pre + t


def reason_text(layers, crowd=None):
    allf = [f for lk in SCORE_LAYERS for f in layers[lk]["factors"] if f["score"] is not None and not f.get("ref")]
    pos = sorted([f for f in allf if f["score"] >= 75], key=lambda f: (-f["score"] * f["w"]))[:2]
    neg = sorted([f for f in allf if f["score"] <= 25], key=lambda f: (f["score"] - 100) * f["w"])[:2]
    parts = []
    if pos:
        parts.append("、".join(_short_txt(f) for f in pos))
    if neg:
        parts.append("拖累：" + "、".join(_short_txt(f) for f in neg))
    if crowd is not None and crowd >= 70:
        parts.append(f"拥挤度 {crowd:.0f}，短期偏热")
    elif crowd is not None and crowd <= 30:
        parts.append(f"拥挤度 {crowd:.0f}，交易不拥挤")
    return "；".join(parts) if parts else "各项信号均处于股票池中间水平"


def load_events(stocks, earn, today=None, cfg_days=7):
    """事件标签：业绩（前后 cfg_days 天）、解禁（30 天内）、指数调整 / 港股通调整（30 天内）。
    block=True 表示业绩发布前，积极信号暂时降为中性（只对确定 / 预约日期生效，推算的日期只打标签）。"""
    today = today or datetime.now(HKT).date()
    codes = {s["code"] for s in stocks}
    out = {}

    def add(code, d, tag, title, block=False):
        if code in codes:
            out.setdefault(code, []).append({"date": d.isoformat(), "tag": tag, "title": title, "block": block})

    def pdate(x):
        try:
            return datetime.strptime(str(x)[:10], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return None

    try:
        ec = json.loads((DATA / "earnings_calendar.json").read_text(encoding="utf-8"))
        for r in ec.get("rows", []):
            d = pdate(r.get("date"))
            if d and 0 <= (d - today).days <= cfg_days:
                firm = r.get("status") in ("确定", "预约")
                add(r.get("code"), d, "业绩" if firm else "业绩(推算)", f"{r.get('period') or ''} 业绩 {d.isoformat()}" + ("" if firm else "（推算）"), firm)
    except Exception:  # noqa: BLE001
        pass
    for code, e in (earn or {}).items():
        d = pdate((e or {}).get("date"))
        if d and 0 <= (today - d).days <= cfg_days:
            add(code, d, "刚发业绩", f"业绩已于 {d.isoformat()} 发布")
    try:
        cal = json.loads((DATA / "calendar.json").read_text(encoding="utf-8"))
        names = {"lockup": "解禁", "index": "指数调整", "connect": "港股通调整"}
        for e in cal.get("events", []):
            d = pdate(e.get("date"))
            if e.get("type") in names and d and 0 <= (d - today).days <= 30:
                add(e.get("code"), d, names[e["type"]], e.get("title") or names[e["type"]])
    except Exception:  # noqa: BLE001
        pass
    return out


def watch_text(px, traw, next_earn, as_of):
    ma = traw["ma"]
    c = px["close"].iloc[-1]
    m20, m60, m250 = ma[20].iloc[-1], ma[60].iloc[-1], ma[250].iloc[-1]
    items = []
    if not math.isnan(m60) and c < m60:
        items.append(f"能否收复60日线 {m60:.2f}")
    elif not math.isnan(m20) and c < m20:
        items.append(f"能否收复20日线 {m20:.2f}")
    elif not math.isnan(m20):
        items.append(f"回踩20日线 {m20:.2f} 是否守住")
    if not math.isnan(m250) and abs(c / m250 - 1) < 0.03:
        items.append(f"贴近年线 {m250:.2f}")
    lv = traw.get("retrace_levels")
    if lv:
        if lv[0] == "上升":
            items.append(f"上升波段 50% 回撤位 {lv[1]:.2f}、61.8% 位 {lv[2]:.2f}")
        else:
            items.append(f"下降波段 50% 反弹位 {lv[1]:.2f}、2/3 位 {lv[2]:.2f}")
    if traw.get("boll_squeeze"):
        items.append("布林带收口，留意方向选择")
    if traw.get("divergence") == 15.0:
        items.append("顶背离预警，等价格确认")
    elif traw.get("divergence") == 85.0:
        items.append("底背离，等价格确认反转")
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
    codes = {s["code"] for s in stocks} | {s["benchmark"] for s in stocks} | {s["cons_code"] for s in stocks}
    for code in sorted(codes):
        n = 150 if code in ("2513.HK", "0100.HK", "2590.HK") else len(idx)
        r = rng.normal(rng.normal(0.0003, 0.001), 0.022, n)
        close = rng.uniform(5, 400) * np.exp(np.cumsum(r))
        hi = close * (1 + np.abs(rng.normal(0, 0.01, n)))
        lo = close * (1 - np.abs(rng.normal(0, 0.01, n)))
        vol = rng.lognormal(16, 0.35, n)
        prices[code] = pd.DataFrame({"close": close, "high": hi, "low": lo, "volume": vol}, index=idx[-n:])
    for s in stocks:
        c = prices[s["cons_code"]]["close"].iloc[-1]
        eps = c / rng.uniform(6, 30)
        cc = {
            "eps_fy1": eps,
            "eps_fy1_30d": eps / (1 + rng.normal(0.0, 0.03)),
            "eps_fy1_90d": eps / (1 + rng.normal(0.0, 0.07)),
            "up30": float(rng.integers(0, 12)),
            "down30": float(rng.integers(0, 10)),
            "n_analysts": float(rng.integers(5, 45)),
            "rev_growth_fy1": float(rng.uniform(-5, 30)),
            "tp_mean": c * rng.uniform(0.9, 1.5),
            "fx": 1.0,
            "px_ccy": "HKD" if s["cons_code"].endswith(".HK") else "USD",
            "fin_ccy": "HKD" if s["cons_code"].endswith(".HK") else "USD",
            "short_float": float(rng.uniform(1, 9)),
            "next_earnings": (datetime.now(HKT).date() + timedelta(days=int(rng.integers(10, 90)))).isoformat(),
        }
        cc.update({
            "eps_fy0": eps * 0.85, "eps_fy0_30d": eps * 0.85 / (1 + rng.normal(0, 0.02)),
            "eps_fy0_90d": eps * 0.85 / (1 + rng.normal(0, 0.05)),
            "up7": float(rng.integers(0, 4)), "down7": float(rng.integers(0, 3)),
            "tp_high": cc["tp_mean"] * 1.3, "tp_low": cc["tp_mean"] * 0.75,
            "rec_mean": float(rng.uniform(1.4, 3.0)), "rec_key": "buy",
            "listing_date": (datetime.now(HKT).date() - timedelta(days=int(rng.integers(120, 3000)))).isoformat(),
            "ex_dividend": None,
        })
        if s["sector"] == "AI/科技":
            cc.update({"eps_fy1": -abs(eps), "rev_growth_fy1": float(rng.uniform(40, 200))})
        cons[s["code"]] = cc
        if s["hk_code"]:
            pct = rng.uniform(2, 30) + np.cumsum(rng.normal(0.0, 0.06, 150))
            for d, p in zip(idx[-150:], pct):
                sb.append({"date": d.strftime("%Y-%m-%d"), "hk_code": s["hk_code"], "shares": None, "pct": p, "src": "eastmoney"})
            vols = prices[s["code"]]["volume"].iloc[-60:]
            for d, v in zip(vols.index, vols.values):
                sh.append({"date": d.strftime("%Y-%m-%d"), "hk_code": s["hk_code"], "short_shares": v * rng.uniform(0.05, 0.2), "short_turnover": 0})
    return prices, cons, pd.DataFrame(sb), pd.DataFrame(sh)


def rnd(series, d=3):
    return [None if pd.isna(v) else round(float(v), d) for v in series.values]


# ============================================================
# 主流程
# ============================================================
def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = cfg["stocks"]
    for s in stocks:
        s["hk_code"] = str(s.get("hk_code") or "").strip()
        s["benchmark"] = s.get("benchmark") or "3033.HK"
        s["cons_code"] = s.get("consensus_code") or s["code"]
        s["sector"] = s.get("sector") or "其他"
    DATA.mkdir(exist_ok=True)
    PRICES.mkdir(exist_ok=True)

    if DEMO:
        prices, cons_all, sb_all, short_all = demo_inputs(stocks)
    else:
        print("== 行情")
        codes = sorted({s["code"] for s in stocks} | {s["benchmark"] for s in stocks} | {s["cons_code"] for s in stocks})
        prices = get_all_prices(codes)
        print("== 一致预期")
        cons_all, fx_cache = {}, {}
        # 一致预期一天变化很小：同一天（香港时间）已取过的直接复用，其余 4 线程并发抓取
        from concurrent.futures import ThreadPoolExecutor
        cp = DATA / "consensus_cache.json"
        today_s = datetime.now(HKT).strftime("%Y-%m-%d")
        try:
            cache = json.loads(cp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            cache = {}
        if cache.get("date") != today_s or os.environ.get("FORCE_CONSENSUS") == "1":
            cache = {"date": today_s, "items": {}}
        # 缓存里没有市值字段的（2026-12-16 之前的缓存）也重新抓一次
        need = [s["cons_code"] for s in stocks
                if s["cons_code"] not in cache["items"] or "market_cap" not in cache["items"][s["cons_code"]]]

        def _get(code):
            try:
                return code, get_consensus(code), None
            except Exception as e:  # noqa: BLE001
                return code, {}, e

        with ThreadPoolExecutor(max_workers=4) as ex:
            for code, c, err in ex.map(_get, need):
                if err is None and c:
                    prev = cache["items"].get(code)
                    if prev is not None and c.get("eps_fy1") is None and prev.get("eps_fy1") is not None:
                        # 这次一致预期没取到（多为限流），保留已有的，只补市值
                        prev["market_cap"], prev["mcap_ccy"] = c.get("market_cap"), c.get("mcap_ccy")
                    else:
                        cache["items"][code] = c
                elif err is not None:
                    warn(f"{code} 一致预期抓取失败：{err}")
        try:
            def _js(o):
                if isinstance(o, (np.floating, np.integer)):
                    return None if (isinstance(o, np.floating) and np.isnan(o)) else o.item()
                return str(o)
            cp.write_text(json.dumps(cache, ensure_ascii=False, default=_js), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        print(f"  一致预期：今天已缓存 {len(cache['items']) - len([c for c in need if c in cache['items']])} 只，本次抓取 {len(need)} 只")
        for s in stocks:
            c = dict(cache["items"].get(s["cons_code"]) or {})
            key = (c.get("px_ccy"), c.get("fin_ccy"))
            if key not in fx_cache:
                fx_cache[key] = get_fx(*key)
            c["fx"] = fx_cache[key]
            cons_all[s["code"]] = c
            print(f"  {s['cons_code']}: EPS FY1={c.get('eps_fy1')} TP={c.get('tp_mean')} {key}")
        print("== 一致预期（iFinD，港股 / A 股科技）")
        ifd = load_ifind_consensus(stocks, cfg)
        for s in stocks:
            rec = ifd.get(s["code"])
            if rec and s["cons_code"].endswith(".HK"):
                cons_all[s["code"]]["ifind"] = rec
        print("== 港股通持股")
        frames = []
        for s in stocks:
            if not s["hk_code"]:
                continue
            try:
                frames.append(retry(lambda: southbound_from_eastmoney(s["hk_code"]), tries=2))
                print(f"  {s['hk_code']}: 东方财富 {len(frames[-1])} 天")
            except Exception as e:  # noqa: BLE001
                print(f"  {s['hk_code']}: 东方财富无数据 {e}")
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

    # 业绩日期只用 Alpha派 公告解析结果（modules.py 维护），不用 Yahoo 的估计值
    earn = {}
    ep = DATA / "earnings_dates.json"
    if ep.exists():
        try:
            earn = json.loads(ep.read_text(encoding="utf-8"))
        except ValueError:
            earn = {}

    # 拥挤度模块的个股分（上一次运行的结果；modules.py 在本脚本之后运行）
    crowd_mod = {}
    try:
        for x in json.loads((DATA / "crowding.json").read_text(encoding="utf-8")).get("stocks", []):
            if x.get("score") is not None:
                crowd_mod[x["code"]] = float(x["score"])
    except Exception:  # noqa: BLE001
        pass
    short_data = load_short_data() if not DEMO else {}
    events_by_code = load_events(stocks, earn, cfg_days=cfg["signal"].get("earnings_days", 7))

    # ---------- 第一步：逐只算原始值 ----------
    now = datetime.now(HKT)
    ctx, raws, is_hk = {}, {}, {}
    for s in stocks:
        px = prices.get(s["code"])
        if px is None or len(px) < 25:
            warn(f"{s['name']}（{s['code']}）行情不足，跳过")
            continue
        try:
            bench = prices.get(s["benchmark"])
            cons = cons_all.get(s["code"], {})
            cons["next_earnings"] = (earn.get(s["code"]) or {}).get("date")
            cpx = prices.get(s["cons_code"])
            price = float(px["close"].iloc[-1])
            cons_price = float(cpx["close"].iloc[-1]) if cpx is not None and len(cpx) else None
            as_of = px.index[-1].date()
            traw = technical_raw(px, bench)
            fraw = fundamental_raw(cons, cons_price, s.get("pe_5y_avg"), s["name"])
            flraw = flow_raw(s["hk_code"], sb_all, short_data, px, cons)
            raw = {**traw, **fraw, **flraw, "_sector": s["sector"], "_n_analysts": cons.get("n_analysts"),
                   "_adv_hkd": adv_hkd(px, s["code"], cpx, s["cons_code"]),
                   "_mcap_hkd": mcap_hkd(cons, sb_all, s["hk_code"], price)}
            fl = float_shares(s["hk_code"]) if s["code"].endswith(".HK") else None  # 小市值门槛按流通市值（用户 2026-12-18）
            raw["_fmcap_hkd"] = fl * price if fl else raw["_mcap_hkd"]
            if s["code"] in crowd_mod:
                raw["crowd_mod"] = crowd_mod[s["code"]]
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{s['name']} 计算出错，已跳过：{e}")
            continue
        raws[s["code"]] = raw
        is_hk[s["code"]] = bool(s["hk_code"])
        ctx[s["code"]] = (s, px, cons, price, cons_price, as_of, traw, fraw, flraw)

    # ---------- 第二步：截面打分 ----------
    scored = score_cross(raws, is_hk, cfg)
    out_stocks, as_of_dates, cons_rows, fac_rows = [], [], [], []
    for code, (s, px, cons, price, cons_price, as_of, traw, fraw, flraw) in ctx.items():
        r = scored[code]
        layers, comp, signal = r["layers"], r["score"], r["signal"]
        evs = events_by_code.get(code, [])
        if signal == "积极" and any(e.get("block") for e in evs):
            signal = "中性"
        as_of_dates.append(as_of)

        gaps = []
        for lk, lname in LAYERS[:3]:
            if layers[lk]["score"] is None:
                if not (lk == "fundamental" and (cons.get("n_analysts") or 0) < cfg["signal"].get("min_analysts", 5)):
                    gaps.append(f"{lname}无可用数据，按 50 分（中性）计")
            elif layers[lk].get("cover", 1) < cfg["signal"].get("layer_min_cover", 0.5):
                gaps.append(f"{lname}可用因子只占权重 {layers[lk]['cover'] * 100:.0f}%，层分已向 50 收缩")
        if s["hk_code"] and flraw.get("sb_series") is None:
            gaps.append("无港股通数据（可能不在港股通名单内）")
        if s["hk_code"] and flraw.get("short_series") is not None and len(flraw["short_series"]) < 60:
            gaps.append(f"每日卖空历史 {len(flraw['short_series'])} 天，满 60 天后计分")
        if not s["hk_code"]:
            gaps.append("纯美股，无港股通数据，资金面用空头数据")
        if cons.get("eps_fy1") is not None and cons["eps_fy1"] <= 0:
            gaps.append("下一财年预期仍亏损，PE 和利润增速不适用")
        if (cons.get("n_analysts") or 0) < cfg["signal"].get("min_analysts", 5):
            gaps.append(f"覆盖券商 {int(cons.get('n_analysts') or 0)} 家，不足 {cfg['signal'].get('min_analysts', 5)} 家，一致预期类因子全部不计分，预期层按 50 分")
        if not cons.get("eps_fy1") and not DEMO:
            gaps.append("Yahoo 无该股 EPS 一致预期，预期层只用到可得部分")
        if traw.get("ma_checks", 8) < 8:
            gaps.append("上市时间较短，均线和周线只用部分条件")
        if r["liq_k"] < 1:
            gaps.append(f"日均成交额约 {r['adv_hkd'] / 1e6:.0f} 百万港元，低于 {cfg['signal'].get('liquidity_min_hkd', 3e7) / 1e6:.0f} 百万，综合分已向 50 收缩（系数 {r['liq_k']:.2f}）")
        if r["small_cap"]:
            gaps.append(f"流通市值约 {(r.get('fmcap_hkd') or r['mcap_hkd']) / 1e8:.0f} 亿港元，低于 {cfg['signal'].get('small_cap_hkd', 5e9) / 1e8:.0f} 亿，市场确认层和拥挤度调整打 {cfg['signal'].get('small_cap_k', 0.6) * 10:.0f} 折")
        if signal == "中性" and r["signal"] == "积极":
            gaps.append("业绩发布前，积极信号暂时改为中性")

        ma = traw["ma"]
        dif, dea, hist = traw["macd_series"]
        chart = pd.DataFrame({"close": px["close"], "ma20": ma[20], "ma60": ma[60], "ma120": ma[120],
                              "ma250": ma[250], "dif": dif, "dea": dea, "hist": hist}).iloc[-250:]
        c = px["close"]
        cons_ccy = cons.get("px_ccy") or ("HKD" if s["cons_code"].endswith(".HK") else "USD")
        out_stocks.append(
            {
                "code": s["code"],
                "name": s["name"],
                "sector": s["sector"],
                "hk_code": s["hk_code"],
                "cons_code": s["cons_code"],
                "benchmark": s["benchmark"],
                "as_of": as_of.isoformat(),
                "price": round(price, 3),
                "currency": "HKD" if s["code"].endswith(".HK") else "USD",
                "chg_1d": round((c.iloc[-1] / c.iloc[-2] - 1) * 100, 2),
                "chg_20d": round((c.iloc[-1] / c.iloc[-21] - 1) * 100, 2) if len(c) > 21 else None,
                "pe_fy1": round(fraw["pe_fy1"], 1) if fraw.get("pe_fy1") else None,
                "pe_5y_avg": s.get("pe_5y_avg"),
                "eps_basis": "报表口径" if str(s.get("eps_basis", "")).lower() == "gaap" else "经调整",
                "tp_mean": round(cons["tp_mean"], 2) if cons.get("tp_mean") else None,
                "cons_price": round(cons_price, 2) if cons_price else None,
                "cons_ccy": cons_ccy,
                "n_analysts": cons.get("n_analysts"),
                "next_earnings": cons.get("next_earnings"),
                "score": comp,
                "signal": signal,
                "x": r["x"],
                "y": r["y"],
                "crowd": r["crowd"],
                "crowd_adj": r["crowd_adj"],
                "adv_hkd_m": None if r["adv_hkd"] is None else round(r["adv_hkd"] / 1e6, 1),
                "mcap_hkd_b": None if r["mcap_hkd"] is None else round(r["mcap_hkd"] / 1e8, 1),
                "fmcap_hkd_b": None if r.get("fmcap_hkd") is None else round(r["fmcap_hkd"] / 1e8, 1),
                "events": [{k: e[k] for k in ("date", "tag", "title")} for e in evs],
                "layers": layers,
                "reason": reason_text(layers, r["crowd"]),
                "watch": watch_text(px, traw, cons.get("next_earnings"), as_of),
                "gaps": gaps,
                "chart": {"dates": [d.strftime("%Y-%m-%d") for d in chart.index],
                          **{k: rnd(chart[k], 4 if k in ("dif", "dea", "hist") else 3) for k in chart.columns}},
                "southbound": series_out(flraw.get("sb_series"), 120),
                "short_ratio": series_out(flraw.get("short_series"), 120, 2),
            }
        )
        cons_rows.append({"date": as_of.isoformat(), "code": s["cons_code"], "eps_fy1": cons.get("eps_fy1"),
                          "tp_mean": cons.get("tp_mean"), "n_analysts": cons.get("n_analysts")})
        # 因子存档：每天每只股票一行，原始值 + 各层分，之后用来测预期类因子的 IC
        fr = {"date": as_of.isoformat(), "code": s["code"], "score": comp, "x": r["x"], "y": r["y"], "crowd": r["crowd"]}
        for lk, _ in LAYERS:
            fr["L_" + lk] = layers[lk]["score"]
        raw = raws[code]
        for key, *_ in FACTOR_DEFS:
            v = raw.get(key)
            fr[key] = None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 4)
        for key in ("pe_fy1", "boll"):
            v = raw.get(key)
            fr[key] = None if v is None else round(float(v), 4)
        # iFinD 一致预期修正（只存档不计分，之后和 Yahoo 版比 IC）
        ic = cons.get("ifind") or {}
        for k, old in (("ifd_eps_rev_30d", "eps_fy1_30d"), ("ifd_eps_rev_90d", "eps_fy1_90d")):
            e1, e0 = ic.get("eps_fy1"), ic.get(old)
            fr[k] = round((e1 - e0) / abs(e0) * 100, 4) if e1 is not None and e0 not in (None, 0) and (ic.get("n_analysts") or 0) >= 3 else None
        fr["ifd_n"] = ic.get("n_analysts")
        fr["ifd_rev_growth"] = round(ic["rev_growth_fy1"], 4) if ic.get("rev_growth_fy1") is not None else None
        fac_rows.append(fr)

    # 一致预期明细（预期修正模块、催化剂日历使用）
    detail = {}
    for s in stocks:
        c = cons_all.get(s["code"], {})
        detail[s["code"]] = {"name": s["name"], "sector": s["sector"], "cons_code": s["cons_code"],
                             "hk_code": s["hk_code"],
                             **c}
    (DATA / "consensus_detail.json").write_text(json.dumps(detail, ensure_ascii=False, default=str), encoding="utf-8")

    # 一致预期快照：自建历史，以后可直接算任意区间的修正
    if cons_rows and not DEMO:
        merge_csv(DATA / "consensus_history.csv", pd.DataFrame(cons_rows), ["code", "date"])

    # ---------- 分数历史 ----------
    hist_rows = [
        {"date": st["as_of"], "code": st["code"], "score": st["score"], "scheme": "v2",
         "fundamental": st["layers"]["fundamental"]["score"],
         "technical": st["layers"]["technical"]["score"], "flow": st["layers"]["flow"]["score"]}
        for st in out_stocks
    ]
    hist = merge_csv(DATA / "scores_history.csv", pd.DataFrame(hist_rows), ["code", "date"]) if hist_rows else None
    if fac_rows and not DEMO:
        merge_csv(DATA / "factors_history.csv", pd.DataFrame(fac_rows), ["code", "date"])
    for st in out_stocks:
        if hist is not None:
            h = hist[(hist["code"] == st["code"]) & (hist["scheme"].fillna("v1") == "v2")].sort_values("date").iloc[-120:]
            st["score_history"] = {"dates": list(h["date"]), "values": [num(v) for v in h["score"]]}

    out_stocks.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    fdefs = []
    for k, l, lab, _, kind in FACTOR_DEFS:
        b = (cfg["factors"].get(l) or {}).get(k)
        fdefs.append({"key": k, "layer": l, "label": lab, "kind": kind, "ref": b is None,
                      "w": None if b is None else b.get("w", 1), "dir": None if b is None else b.get("dir", 1)})
    result = {
        "demo": DEMO,
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "as_of": max(as_of_dates).isoformat() if as_of_dates else None,
        "weights": cfg["weights"],
        "signal": cfg["signal"],
        "sectors": sorted({st["sector"] for st in out_stocks}),
        "factor_defs": fdefs,
        "stocks": out_stocks,
        "warnings": WARNINGS,
    }
    (DATA / "latest.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"完成：{len(out_stocks)} 只股票，{len(WARNINGS)} 条提示 → data/latest.json")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
