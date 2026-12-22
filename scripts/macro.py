#!/usr/bin/env python3
"""
宏观与 AI 行业模块
  data/macro.json        宏观：恐慌 / 风险指标（中美）、风险闸门、美国宏观、中国宏观、跨资产
  data/ai_industry.json  行业 · AI：算力链与应用股表现、篮子走势、大厂资本开支、AI 压力信号

数据源（都不需要密钥）：
  FRED（圣路易斯联储）CSV：美国利率、通胀、就业、信用利差、流动性、金融压力
  Yahoo Finance：波动率指数、美元、商品、股价、季度现金流
  akshare（东方财富 / 中债 / 期权论坛）：中国 PMI、CPI、PPI、货币供应、信贷、中美国债收益率、50ETF 波动率
  本仓库已有的 data/margin.json（A 股两融余额，东方财富全市场合计）

公开日志只打印数量和成功 / 失败。
"""
import io
import json
import math
import re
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
WARN = []
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
START = (date.today() - timedelta(days=365 * 4)).isoformat()


def warn(m):
    print("WARN:", m, flush=True)
    WARN.append(m)


def now_str():
    return datetime.now(HKT).strftime("%Y-%m-%d %H:%M")


def num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def rd(x, d=2):
    v = num(x)
    return None if v is None else round(v, d)


def write_json(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"  写出 data/{name}", flush=True)


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def retry(fn, *a, tries=3, **k):
    for i in range(tries):
        try:
            return fn(*a, **k)
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


import concurrent.futures as _cf

_POOL = _cf.ThreadPoolExecutor(max_workers=4)


def with_timeout(fn, sec, *a, **k):
    """在线程里跑，超时就放弃（akshare / yfinance 个别接口偶尔卡住）。"""
    fut = _POOL.submit(fn, *a, **k)
    return fut.result(timeout=sec)


# ============================================================ 取数
FRED_FAIL = {"n": 0}


def fred(sid, start=START):
    """FRED 单个序列 → pd.Series（日期索引）。连续失败 4 次后不再尝试（避免整体超时）。"""
    if FRED_FAIL["n"] >= 4:  # noqa
        raise RuntimeError("FRED 暂不可用，跳过")

    def go():
        r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid, "cosd": start},
                         headers=UA, timeout=(8, 20))
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        df.columns = ["date", "v"]
        df["date"] = pd.to_datetime(df["date"])
        df["v"] = pd.to_numeric(df["v"], errors="coerce")
        s = df.dropna().set_index("date")["v"]
        if s.empty:
            raise ValueError("empty")
        return s
    try:
        s = retry(go, tries=2)
        FRED_FAIL["n"] = 0
        return s
    except Exception:
        FRED_FAIL["n"] += 1
        raise


def fred_api(sid, start=START):
    """有 FRED_API_KEY（GitHub Secrets，可选）时走官方 API，比 CSV 稳定。"""
    import os
    key = os.environ.get("FRED_API_KEY", "").strip()
    if not key:
        return None
    r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                     params={"series_id": sid, "api_key": key, "file_type": "json", "observation_start": start}, timeout=30)
    r.raise_for_status()
    obs = r.json().get("observations") or []
    s = pd.Series({pd.Timestamp(o["date"]): num(o["value"]) for o in obs}).dropna().sort_index()
    return s if len(s) else None


# ---------- FRED 取不到时的官方备用源
def treasury_curve(kind="nominal"):
    """美国财政部每日收益率曲线（名义 / 实际）。"""
    typ = "daily_treasury_yield_curve" if kind == "nominal" else "daily_treasury_real_yield_curve"
    frames = []
    for y in range(date.today().year - 3, date.today().year + 1):
        url = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all"
               f"?type={typ}&field_tdr_date_value={y}&page&_format=csv")
        try:
            r = requests.get(url, headers=UA, timeout=(8, 30))
            r.raise_for_status()
            frames.append(pd.read_csv(io.StringIO(r.text)))
        except Exception:  # noqa: BLE001
            continue
    if not frames:
        return {}
    df = pd.concat(frames, ignore_index=True)
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.drop_duplicates("Date").set_index("Date").sort_index()
    out = {}
    for c in df.columns:
        out[str(c).upper().replace(" ", "")] = pd.to_numeric(df[c], errors="coerce").dropna()
    return out


def bls(ids):
    """BLS 公共 API v1（无需密钥）：{id: 月度 Series}。"""
    y = date.today().year
    r = requests.post("https://api.bls.gov/publicAPI/v1/timeseries/data/",
                      json={"seriesid": list(ids), "startyear": str(y - 5), "endyear": str(y)}, headers=UA, timeout=(8, 40))
    r.raise_for_status()
    out = {}
    for se in (r.json().get("Results") or {}).get("series") or []:
        d = {}
        for o in se.get("data") or []:
            per = o.get("period", "")
            if per.startswith("M") and per != "M13":
                d[pd.Timestamp(int(o["year"]), int(per[1:]), 1)] = num(o.get("value"))
        if d:
            out[se["seriesID"]] = pd.Series(d).dropna().sort_index()
    return out


def nyfed_effr():
    r = requests.get("https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json",
                     params={"startDate": START, "endDate": date.today().isoformat()}, headers=UA, timeout=(8, 30))
    r.raise_for_status()
    rows = r.json().get("refRates") or []
    return pd.Series({pd.Timestamp(x["effectiveDate"]): num(x.get("percentRate")) for x in rows}).dropna().sort_index()


def nyfed_rrp():
    r = requests.get("https://markets.newyorkfed.org/api/rp/reverserepo/propositions/search.json",
                     params={"startDate": START, "endDate": date.today().isoformat()}, headers=UA, timeout=(8, 30))
    r.raise_for_status()
    ops = (r.json().get("repo") or {}).get("operations") or []
    s = pd.Series({pd.Timestamp(x["operationDate"]): num(x.get("totalAmtAccepted")) for x in ops}).dropna()
    return (s.groupby(level=0).sum() / 1e9).sort_index()  # 十亿美元


def tga():
    rows, page = [], 1
    while page <= 5:
        r = requests.get("https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v1/accounting/dts/operating_cash_balance",
                         params={"filter": f"record_date:gte:{START}", "fields": "record_date,account_type,open_today_bal,close_today_bal",
                                 "page[size]": 1000, "page[number]": page, "sort": "record_date"}, headers=UA, timeout=(8, 30))
        r.raise_for_status()
        j = r.json()
        rows += j.get("data") or []
        if page >= ((j.get("meta") or {}).get("total-pages") or 1):
            break
        page += 1
    d = {}
    for x in rows:
        at = x.get("account_type", "")
        if "Treasury General Account" in at and ("Closing" in at or "TGA" in at):
            v = num(x.get("close_today_bal")) if num(x.get("close_today_bal")) is not None else num(x.get("open_today_bal"))
            if v is not None:
                d[pd.Timestamp(x["record_date"])] = v / 1000  # 百万 → 十亿美元
    return pd.Series(d).sort_index()


def fill_us_fallback(F):
    """FRED 缺的序列用财政部 / BLS / 纽约联储 / 财政部 DTS 补。"""
    need = lambda *ks: any(k not in F for k in ks)  # noqa: E731
    if need("DGS3MO", "DGS2", "DGS10", "DGS30"):
        try:
            c = treasury_curve("nominal")
            for k, col in (("DGS3MO", "3MO"), ("DGS2", "2YR"), ("DGS10", "10YR"), ("DGS30", "30YR")):
                if k not in F and col in c and len(c[col]):
                    F[k] = c[col]
            print(f"  备用：财政部名义曲线 {len(c)} 列", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"财政部收益率曲线失败：{type(e).__name__}")
    if need("DFII10"):
        try:
            c = treasury_curve("real")
            if "10YR" in c:
                F["DFII10"] = c["10YR"]
            print(f"  备用：财政部实际利率 {len(c)} 列", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"财政部实际利率失败：{type(e).__name__}")
    if "DGS10" in F and "DFII10" in F and "T10YIE" not in F:
        F["T10YIE"] = (F["DGS10"] - F["DFII10"].reindex(F["DGS10"].index)).dropna()
    if "DGS10" in F and "DGS2" in F and "T10Y2Y" not in F:
        F["T10Y2Y"] = (F["DGS10"] - F["DGS2"].reindex(F["DGS10"].index)).dropna()
    if "DGS10" in F and "DGS3MO" in F and "T10Y3M" not in F:
        F["T10Y3M"] = (F["DGS10"] - F["DGS3MO"].reindex(F["DGS10"].index)).dropna()
    m = {"CPIAUCSL": "CUSR0000SA0", "CPILFESL": "CUSR0000SA0L1E", "UNRATE": "LNS14000000", "PAYEMS": "CES0000000001"}
    if need(*m):
        try:
            b = bls([v for k, v in m.items() if k not in F])
            for k, v in m.items():
                if k not in F and v in b:
                    F[k] = b[v]
            print(f"  备用：BLS {len(b)} 列", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"BLS 失败：{type(e).__name__}")
    for k, fn, label in (("DFF", nyfed_effr, "纽约联储 EFFR"), ("RRPONTSYD", nyfed_rrp, "纽约联储逆回购"), ("WTREGEN", tga, "财政部 TGA")):
        if k in F:
            continue
        try:
            x = with_timeout(fn, 90)
            if x is not None and len(x):
                F[k] = x
            print(f"  备用：{label} {len(x) if x is not None else 0} 天", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"{label}失败：{type(e).__name__}")


def yahoo(tickers, period="5y"):
    """Yahoo 收盘价矩阵。"""
    import yfinance as yf
    out = {}
    for i in range(0, len(tickers), 60):
        chunk = tickers[i:i + 60]
        try:
            df = with_timeout(yf.download, 180, chunk, period=period, auto_adjust=False, progress=False, group_by="ticker", threads=True)
        except Exception as e:  # noqa: BLE001
            warn(f"Yahoo 批量下载失败：{type(e).__name__}")
            continue
        for t in chunk:
            try:
                x = (df[t] if len(chunk) > 1 or isinstance(df.columns, pd.MultiIndex) else df)["Close"].dropna()
            except Exception:  # noqa: BLE001
                continue
            if len(x) > 5:
                x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
                out[t] = x[~x.index.duplicated(keep="last")]
        time.sleep(1)
    # 批量里没拿到的逐只再试一次
    for t in [t for t in tickers if t not in out]:
        try:
            x = with_timeout(lambda: yf.Ticker(t).history(period=period, auto_adjust=False), 40)["Close"].dropna()
            if len(x) > 5:
                x.index = pd.to_datetime(x.index).tz_localize(None).normalize()
                out[t] = x[~x.index.duplicated(keep="last")]
        except Exception:  # noqa: BLE001
            pass
    return out


def ak_call(names, **kw):
    """akshare 函数偶尔改名：按顺序试，参数不认就不带参数再试。"""
    import akshare as ak
    last = None
    for n in names:
        fn = getattr(ak, n, None)
        if fn is None:
            continue
        try:
            return fn(**kw)
        except TypeError as e:
            last = e
            if kw:
                return fn()
        except AttributeError as e:
            last = e
            continue
    raise last or AttributeError("akshare 函数不存在")


def pick(df, *keys, exclude=()):
    """按关键字找列名（akshare 的列名偶尔会变）。"""
    for c in df.columns:
        s = str(c)
        if all(k in s for k in keys) and not any(e in s for e in exclude):
            return c
    return None


def month_idx(v):
    s = str(v)
    m = re.search(r"(\d{4})\D{0,3}(\d{1,2})", s)
    if not m:
        return None
    return pd.Timestamp(int(m.group(1)), int(m.group(2)), 1)


def ak_monthly(fn_name, cols, **kw):
    """akshare 月度表 → {名称: pd.Series}；cols={输出名: (关键字...)}。"""
    names = fn_name if isinstance(fn_name, (list, tuple)) else [fn_name]
    df = retry(ak_call, names, **kw)
    dcol = pick(df, "月") or pick(df, "日期") or df.columns[0]
    idx = df[dcol].map(month_idx)
    out = {}
    for name, keys in cols.items():
        excl = ()
        if isinstance(keys, dict):
            excl = keys.get("ex", ())
            keys = keys["k"]
        c = pick(df, *keys, exclude=excl)
        if c is None:
            continue
        s = pd.Series(pd.to_numeric(df[c], errors="coerce").values, index=idx).dropna()
        s = s[s.index.notna()].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        if len(s):
            out[name] = s
    return out


def nbs_monthly(path, rows, period="2016-"):
    """国家统计局官网（经 akshare 的新站接口）→ {名称: pd.Series}；rows={输出名: (行名关键字...)}。"""
    import akshare as ak
    df = ak.macro_china_nbs_nation(kind="月度数据", path=path, period=period)
    out = {}
    if df is None or df.empty:
        return out
    idx = [month_idx(c) for c in df.columns]
    for name, keys in rows.items():
        hit = next((i for i in df.index if all(k in str(i) for k in keys)), None)
        if hit is None:
            continue
        s = pd.Series(pd.to_numeric(df.loc[hit].values, errors="coerce"), index=idx).dropna()
        s = s[s.index.notna()].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        if len(s):
            out[name] = s
    return out


PBC_INDEX = "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/index.html"


def pbc_social_financing():
    """人民银行官网「金融统计数据报告」→ 社融存量、存量同比、当年累计增量（万亿元），按月缓存在 mkt/pbc_sf.json。
    商务部的社融增量表（akshare macro_china_social_financing）2026-04 后停更，用这里补。"""
    from urllib.parse import urljoin
    cache_p = DATA / "mkt" / "pbc_sf.json"
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    hdr = {"User-Agent": "Mozilla/5.0"}
    r = requests.get(PBC_INDEX, timeout=30, headers=hdr)
    r.encoding = r.apparent_encoding
    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>\s*(\d{4}年[^<]{0,12}金融统计数据报告)\s*</a>', r.text)
    got = 0
    for href, title in links[:14]:
        url = urljoin(PBC_INDEX, href)
        if any(v.get("url") == url for v in cache.values()):
            continue
        try:
            rr = requests.get(url, timeout=30, headers=hdr)
            rr.encoding = rr.apparent_encoding
        except Exception:  # noqa: BLE001
            continue
        t = re.sub(r"&nbsp;|\s+", "", re.sub(r"<[^>]+>", "", rr.text))
        m = re.search(r"(\d{4})年(?:(\d{1,2})月)?末社会融资规模存量为([\d.]+)万亿元，同比增长([\d.]+)%", t)
        c = re.search(r"初步统计，\d{4}年[^，。]{0,8}社会融资规模增量(?:累计)?为([\d.]+)万亿元", t)
        if not m:
            continue
        key = f"{m.group(1)}-{int(m.group(2) or 12):02d}"
        cache[key] = {"stock": float(m.group(3)), "yoy": float(m.group(4)),
                      "cum": float(c.group(1)) if c else None, "url": url}
        got += 1
        time.sleep(0.3)
    if got:
        (DATA / "mkt").mkdir(exist_ok=True)
        cache_p.write_text(json.dumps(dict(sorted(cache.items())), ensure_ascii=False, indent=0))
    print(f"  人民银行金融统计报告：新增 {got} 期，共 {len(cache)} 期", flush=True)
    out = {}
    if cache:
        idx = pd.PeriodIndex(sorted(cache), freq="M").to_timestamp()
        ks = sorted(cache)
        out["社融存量同比"] = pd.Series([cache[k]["yoy"] for k in ks], index=idx)
        inc = {}
        for k in ks:
            y, mo = int(k[:4]), int(k[5:])
            cum = cache[k].get("cum")
            if cum is None:
                continue
            if mo == 1:
                inc[k] = cum * 1e4
            else:
                prev = cache.get(f"{y}-{mo - 1:02d}", {}).get("cum")
                if prev is not None:
                    inc[k] = round((cum - prev) * 1e4)  # 万亿 → 亿元；累计数只到 0.01 万亿，当月值误差约 ±100 亿
        if inc:
            out["社融增量_pbc"] = pd.Series(list(inc.values()), index=pd.PeriodIndex(list(inc), freq="M").to_timestamp())
    return out


MERGE_LOG = []


def merge_src(primary, backup, name=None, tol=0.3):
    """官方为主，备用源只补官方没有的月份（多为官方新站还没更新的最新一个月）。"""
    if primary is None or not len(primary):
        return backup
    if backup is None or not len(backup):
        return primary
    both = primary.index.intersection(backup.index)[-12:]
    if len(both) >= 3:
        gap = (primary[both] - backup[both]).abs().median()
        if gap > tol:  # 口径不一致（如累计 vs 当月），不拿备用源续接
            MERGE_LOG.append(f"{name or '?'} 口径差 {gap:.1f}，不续接")
            return primary
    elif len(both) == 0:
        return primary
    extra = backup[~backup.index.isin(primary.index) & (backup.index > primary.index.max())]
    return pd.concat([primary, extra]).sort_index()


# ============================================================ 计算工具
def pct_rank(s, v, n=756):
    s = s.dropna().iloc[-n:]
    if len(s) < 60 or v is None:
        return None
    return round(float((s <= v).mean() * 100))


def rolling_pct(s, n=756, minp=120):
    vals = s.values
    out = np.full(len(vals), np.nan)
    for i in range(len(vals)):
        lo = max(0, i - n + 1)
        w = vals[lo:i + 1]
        w = w[~np.isnan(w)]
        if len(w) >= minp and not np.isnan(vals[i]):
            out[i] = (w <= vals[i]).mean() * 100
    return pd.Series(out, index=s.index)


def chg(s, n, mode="diff"):
    s = s.dropna()
    if len(s) <= n:
        return None
    a, b = s.iloc[-1], s.iloc[-1 - n]
    if mode == "pct":
        return None if not b else (a / b - 1) * 100
    return a - b


def yoy(s, months=12):
    s = s.dropna().sort_index()
    p = s.shift(months, freq="MS") if isinstance(s.index, pd.DatetimeIndex) else None
    if p is None:
        return s * np.nan
    return (s / p.reindex(s.index) - 1) * 100


def realized_vol(px, n=20):
    r = np.log(px.dropna()).diff()
    return r.rolling(n).std() * math.sqrt(252) * 100


def pack(s, days=None, digits=2, weekly=False):
    """序列 → {d:[...], v:[...]}，给前端画图。"""
    if s is None:
        return None
    s = s.dropna().sort_index()
    if days:
        s = s[s.index >= s.index.max() - pd.Timedelta(days=days)]
    if weekly and len(s) > 400:  # 每周取最后一个实际日期（不用周五标签，避免出现未来日期）
        s = s.groupby(s.index.to_period("W-FRI")).tail(1)
    if s.empty:
        return None
    return {"d": [d.strftime("%Y-%m-%d") for d in s.index], "v": [rd(x, digits) for x in s.values]}


def packm(s, n=60, digits=2):
    """月度序列 → {d:['2026-11',...], v:[...]}"""
    if s is None:
        return None
    s = s.dropna().sort_index().iloc[-n:]
    if s.empty:
        return None
    return {"d": [d.strftime("%Y-%m") for d in s.index], "v": [rd(x, digits) for x in s.values]}


def last_info(s, digits=2, monthly=False):
    s = s.dropna().sort_index() if s is not None else None
    if s is None or s.empty:
        return None
    d = s.index[-1]
    return {"v": rd(s.iloc[-1], digits), "date": d.strftime("%Y-%m" if monthly else "%Y-%m-%d"),
            "prev": rd(s.iloc[-2], digits) if len(s) > 1 else None}


# ============================================================ 宏观
FRED_IDS = {
    # 风险 / 信用 / 压力
    "VIXCLS": "VIX", "VXVCLS": "VIX3M", "BAMLH0A0HYM2": "高收益债利差", "BAMLC0A0CM": "投资级利差",
    "NFCI": "芝加哥联储金融条件", "STLFSI4": "圣路易斯联储金融压力",
    # 利率
    "DFF": "联邦基金有效利率", "DGS3MO": "美债3M", "DGS2": "美债2Y", "DGS10": "美债10Y", "DGS30": "美债30Y",
    "DFII10": "10Y实际利率", "T10YIE": "10Y通胀预期", "T10Y2Y": "10Y-2Y", "T10Y3M": "10Y-3M",
    # 通胀 / 就业 / 增长
    "CPIAUCSL": "CPI", "CPILFESL": "核心CPI", "PCEPILFE": "核心PCE", "UNRATE": "失业率", "PAYEMS": "非农就业",
    "ICSA": "初请失业金", "INDPRO": "工业产出", "RSAFS": "零售销售", "UMCSENT": "密歇根消费者信心",
    # 流动性
    "WALCL": "美联储总资产", "WTREGEN": "财政部TGA", "RRPONTSYD": "隔夜逆回购",
    # 美元
    "DTWEXBGS": "美元指数（贸易加权）",
}

YH_MACRO = {
    "^VIX": "VIX", "^VIX9D": "VIX9D", "^VIX3M": "VIX3M", "^VXN": "纳指波动率VXN", "^MOVE": "MOVE美债波动率",
    "^SKEW": "SKEW尾部风险", "^VXFXI": "中国ETF波动率VXFXI", "^OVX": "原油波动率", "^GVZ": "黄金波动率",
    "DX-Y.NYB": "美元指数DXY", "CNH=X": "离岸人民币", "CNY=X": "在岸人民币", "HKD=X": "港元",
    "GC=F": "黄金", "CL=F": "WTI原油", "HG=F": "铜", "BTC-USD": "比特币",
    "^GSPC": "标普500", "^NDX": "纳指100", "^HSI": "恒生指数", "^HSTECH": "恒生科技", "3033.HK": "恒生科技ETF",
    "000300.SS": "沪深300", "^TNX": "美债10Y", "HYG": "高收益债ETF", "IEF": "7-10年美债ETF",
}


def build_macro(cfg):
    t0 = time.time()
    print("== 宏观：FRED", flush=True)
    F = {}
    cache_p = DATA / "mkt" / "macro_us_cache.json"
    api_ok = 0
    for sid in FRED_IDS:
        try:
            try:
                x = fred_api(sid)
            except Exception as e:  # noqa: BLE001
                x = None
                warn(f"FRED API {sid} 失败：{type(e).__name__}")
            api_ok += x is not None
            F[sid] = x if x is not None else fred(sid)
        except Exception as e:  # noqa: BLE001
            if FRED_FAIL["n"] < 4:
                warn(f"FRED {sid} 失败：{type(e).__name__}")
            elif FRED_FAIL["n"] == 4:
                FRED_FAIL["n"] += 1
                warn("FRED 连续失败，其余序列改用备用源 / 缓存")
        time.sleep(0.3)
    print(f"FRED API 取到 {api_ok}/{len(FRED_IDS)} 个序列", flush=True)
    fill_us_fallback(F)
    # 本次取不到的序列用上次成功的缓存（随 data/ 一起提交）
    cache = load_json(cache_p, {})
    used = 0
    for k, v in cache.items():
        if k not in F and v:
            F[k] = pd.Series(v["v"], index=pd.to_datetime(v["d"]))
            used += 1
    # TGA 统一成十亿美元（FRED WTREGEN、DTS 都是百万美元）
    if F.get("WTREGEN") is not None and len(F["WTREGEN"]) and F["WTREGEN"].tail(20).median() > 5000:
        F["WTREGEN"] = F["WTREGEN"] / 1000
    try:
        (DATA / "mkt").mkdir(exist_ok=True)
        cache_p.write_text(json.dumps({k: {"d": [d.strftime("%Y-%m-%d") for d in v.index], "v": [rd(x, 4) for x in v.values]}
                                       for k, v in F.items() if v is not None and len(v)}, separators=(",", ":")), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if used:
        print(f"  用缓存补 {used} 列", flush=True)
    print(f"  FRED 成功 {len(F)}/{len(FRED_IDS)}，{time.time() - t0:.0f} 秒", flush=True)

    print("== 宏观：Yahoo", flush=True)
    Y = yahoo(list(YH_MACRO), period="5y")
    miss = [t for t in YH_MACRO if t not in Y]
    alias = {"CNH=X": ["USDCNH=X", "CNY=X"], "000300.SS": ["510300.SS", "ASHR"], "^HSTECH": ["3033.HK"]}
    extra = yahoo([a for t in miss for a in alias.get(t, [])], period="5y") if miss else {}
    for t in miss:
        for a in alias.get(t, []):
            if a in extra or a in Y:
                Y[t] = extra.get(a, Y.get(a))
                break
    print(f"  Yahoo 缺：{', '.join(t for t in YH_MACRO if t not in Y) or '无'}", flush=True)
    print(f"  Yahoo 成功 {len(Y)}/{len(YH_MACRO)}，{time.time() - t0:.0f} 秒", flush=True)

    print("== 宏观：中国（akshare）", flush=True)
    C = {}
    ak_jobs = [
        ("macro_china_pmi", {"制造业PMI": ("制造业", "指数"), "非制造业PMI": ("非制造业", "指数")}, {}),
        ("macro_china_cpi", {"CPI同比": ("全国", "同比")}, {}),
        ("macro_china_ppi", {"PPI同比": ("当月同比",)}, {}),
        (["macro_china_money_supply_em", "macro_china_money_supply"], {"M2同比": ("M2", "同比"), "M1同比": ("M1", "同比"), "M2余额": ("M2", "数量")}, {}),
        ("macro_china_new_financial_credit", {"新增人民币贷款": {"k": ("当月",), "ex": ("同比", "环比")}}, {}),
        (["macro_china_social_financing", "macro_china_shrzgm"], {"社融增量": ("社会融资规模增量",)}, {}),
    ]
    for fn, cols, kw in ak_jobs:
        try:
            got = with_timeout(ak_monthly, 90, fn, cols, **kw)
            C.update(got)
            print(f"  {fn if isinstance(fn, str) else fn[0]}：{len(got)} 列，{time.time() - t0:.0f} 秒", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"akshare {fn if isinstance(fn, str) else fn[0]} 失败：{type(e).__name__} {str(e)[:80]}")
    try:
        P = with_timeout(pbc_social_financing, 120)
        if "社融存量同比" in P:
            C["社融存量同比"] = P["社融存量同比"]
        if "社融增量_pbc" in P:
            C["社融增量"] = merge_src(C.get("社融增量"), P["社融增量_pbc"], "社融增量", tol=300) if C.get("社融增量") is not None else P["社融增量_pbc"]
    except Exception as e:  # noqa: BLE001
        warn(f"人民银行金融统计报告失败：{type(e).__name__}")
    # 国家统计局官网（优先）；东方财富只补官方还没更新的月份
    NBS_JOBS = [
        ("国内贸易 > 社会消费品零售总额", {"社零同比": ("社会消费品零售总额_同比增长",), "社零累计同比": ("社会消费品零售总额累计增长",)}),
        ("工业 > 规上工业增加值增长速度", {"工业增加值同比": ("规上工业增加值_同比增长",)}),
        ("服务业生产指数 > 服务业生产指数", {"服务业生产指数同比": ("服务业生产指数当月同比",)}),
        ("固定资产投资 (不含农户) > 固定资产投资概况", {"固投累计同比": ("固定资产投资额累计增长",), "民间固投累计同比": ("民间固定资产投资累计增长",)}),
        ("房地产 > 房地产开发投资情况", {"地产投资累计同比": ("房地产投资_累计增长",)}),
        ("房地产 > 新建商品房销售面积", {"新房销售面积累计同比": ("新建商品房销售面积累计增长",)}),
        ("房地产 > 新建商品房销售额", {"新房销售额累计同比": ("新建商品房销售额累计增长",)}),
        ("对外经济 > 货物进出口总额", {"出口同比": ("出口总值_同比增长",), "进口同比": ("进口总值_同比增长",), "贸易差额": ("进出口差额_当期值",)}),
        ("城镇调查失业率 > 城镇调查失业率", {"城镇调查失业率": ("全国城镇调查失业率",), "青年失业率": ("16—24岁",)}),
        ("金融 > 货币供应量", {"M2同比": ("M2", "同比"), "M1同比": ("M1", "同比")}),
    ]
    N = {}
    for path, rows in NBS_JOBS:
        try:
            got = with_timeout(retry, 90, nbs_monthly, path, rows)
            N.update(got)
        except Exception as e:  # noqa: BLE001
            warn(f"统计局 {path.split('>')[-1].strip()} 失败：{type(e).__name__}")
        time.sleep(0.5)
    if "贸易差额" in N:
        N["贸易差额"] = N["贸易差额"] / 1e5  # 千美元 → 亿美元
    print(f"  统计局官网：{len(N)} 列，{time.time() - t0:.0f} 秒", flush=True)
    E = {}
    for fn, cols in (("macro_china_consumer_goods_retail", {"社零同比": ("同比增长",), "社零累计同比": ("累计", "同比")}),
                     ("macro_china_industrial_value_added", {"工业增加值同比": ("同比增长",)}),
                     ("macro_china_fixed_asset_investment", {"固投累计同比": ("同比增长",)}),
                     ("macro_china_customs_trade", {"出口同比": ("当月出口额", "同比"), "进口同比": ("当月进口额", "同比"),
                                                    "出口额": ("当月出口额", "金额"), "进口额": ("当月进口额", "金额")})):
        try:
            E.update(with_timeout(ak_monthly, 90, fn, cols))
        except Exception as e:  # noqa: BLE001
            warn(f"akshare {fn} 失败：{type(e).__name__}")
    if "出口额" in E and "进口额" in E:
        E["贸易差额"] = ((E.pop("出口额") - E.pop("进口额")) / 1e5).dropna()  # 千美元 → 亿美元
    SRC = {}
    # 进出口以海关总署公布值为准（东方财富转载，发布当天就有）；统计局数据库约晚两周、且 2026 年出口同比与海关公布值不一致，只作备用
    for k in ("出口同比", "进口同比", "贸易差额"):
        if E.get(k) is not None and len(E[k]):
            C[k] = E[k]
            SRC[k] = "海关（东方财富）"
            N.pop(k, None)
            E.pop(k)
    for k in set(N) | set(E) | {"M1同比", "M2同比"}:
        prim, bak = N.get(k), (E.get(k) if k in E else C.get(k))
        m = merge_src(prim, bak, k)
        if m is None:
            continue
        C[k] = m
        SRC[k] = "统计局" if prim is not None and len(prim) and m.index.max() == prim.index.max() else ("统计局 + 东方财富" if prim is not None and len(prim) else "东方财富")
    for k in ("制造业PMI", "非制造业PMI", "CPI同比", "PPI同比", "新增人民币贷款"):
        SRC.setdefault(k, "东方财富")
    SRC["社融增量"] = "商务部 + 人民银行"
    SRC["社融存量同比"] = "人民银行"
    print(f"  东方财富备用：{len(E)} 列；{'；'.join(MERGE_LOG) or '口径一致'}", flush=True)

    # 中美国债收益率（东方财富）
    try:
        import akshare as ak
        df = with_timeout(retry, 120, ak_call, ["bond_zh_us_yield_em", "bond_zh_us_rate"],
                          start_date=(date.today() - timedelta(days=365 * 4)).strftime("%Y%m%d"))
        dcol = pick(df, "日期") or df.columns[0]
        df.index = pd.to_datetime(df[dcol])
        for name, keys in {"中债2Y": ("中国", "2年"), "中债10Y": ("中国", "10年"), "中债30Y": ("中国", "30年"),
                           "美债10Y_em": ("美国", "10年")}.items():
            c = pick(df, *keys, exclude=("-",))
            if c is not None:
                C[name] = pd.to_numeric(df[c], errors="coerce").dropna().sort_index()
        print(f"  中美国债收益率：{sum(1 for k in C if k.startswith(('中债', '美债')))} 列", flush=True)
    except Exception as e:  # noqa: BLE001
        warn(f"akshare 中美国债收益率失败：{type(e).__name__} {str(e)[:80]}")
    # 50ETF 期权隐含波动率（中国版 VIX）
    try:
        import akshare as ak
        df = with_timeout(retry, 90, ak.index_option_50etf_qvix)
        dcol = pick(df, "date") or df.columns[0]
        ccol = pick(df, "close") or df.columns[-1]
        C["QVIX"] = pd.Series(pd.to_numeric(df[ccol], errors="coerce").values, index=pd.to_datetime(df[dcol])).dropna().sort_index()
        print(f"  50ETF QVIX：{len(C['QVIX'])} 天", flush=True)
    except Exception as e:  # noqa: BLE001
        warn(f"akshare 50ETF QVIX 失败：{type(e).__name__}")
    # A 股两融余额：用 margin.json（东方财富全市场合计，含沪深京）。
    # 不再用 a_margin.csv：那是 iFinD 上证指数 + 深证成指的「成分股」融资余额，深证成指只有 500 只，比全市场少约 5000 亿
    try:
        mj = json.load(open(DATA / "margin.json", encoding="utf-8"))["market"]
        m = pd.Series(mj["total_s"], index=pd.to_datetime(mj["dates"]), dtype=float).dropna()
        if len(m) > 20:
            C["两融余额"] = m.sort_index()
    except Exception:  # noqa: BLE001
        pass

    def g(src, k):
        s = src.get(k)
        if s is None or not len(s.dropna()):
            return None
        s = s.dropna().sort_index()
        return s[~s.index.duplicated(keep="last")]

    # ---------- 恐慌 / 风险指标
    vix = g(Y, "^VIX") if g(Y, "^VIX") is not None else g(F, "VIXCLS")
    vix3m = g(Y, "^VIX3M") if g(Y, "^VIX3M") is not None else g(F, "VXVCLS")
    term = (vix / vix3m.reindex(vix.index).ffill()).dropna() if vix is not None and vix3m is not None else None
    hsi = g(Y, "^HSI")
    hstech = g(Y, "^HSTECH") if g(Y, "^HSTECH") is not None else g(Y, "3033.HK")
    csi = g(Y, "000300.SS")
    cnh = g(Y, "CNH=X")
    hyp = None  # 信用压力代理：IEF ÷ HYG（高收益债相对国债走弱时上升）
    if g(Y, "HYG") is not None and g(Y, "IEF") is not None:
        hyp = (g(Y, "IEF") / g(Y, "HYG").reindex(g(Y, "IEF").index).ffill() * 100).dropna()
    comps = [
        # key, 名称, 地区, 序列, 单位, 说明, 小数
        ("vix", "VIX", "美国", vix, "", "标普 500 期权隐含波动率；20 以下平静，30 以上恐慌", 1),
        ("term", "VIX / VIX3M", "美国", term, "", "近月对 3 个月波动率；大于 1 为期限结构倒挂，短期恐慌", 2),
        ("vxn", "VXN 纳指波动率", "美国", g(Y, "^VXN"), "", "纳指 100 期权隐含波动率，科技股恐慌程度", 1),
        ("move", "MOVE 美债波动率", "美国", g(Y, "^MOVE"), "", "美债期权隐含波动率；120 以上利率市场紧张", 0),
        ("hy", "高收益债利差", "美国", g(F, "BAMLH0A0HYM2"), "%", "ICE 美银高收益债 OAS；信用比股市更早反映风险", 2),
        ("hyp", "IEF ÷ HYG（信用压力代理）", "美国", hyp if g(F, "BAMLH0A0HYM2") is None else None, "", "高收益债 ETF 相对国债 ETF 走弱时上升；FRED 利差取不到时替代", 1),
        ("stlfsi", "金融压力指数", "美国", g(F, "STLFSI4"), "", "圣路易斯联储金融压力指数（周度），0 为常态", 2),
        ("qvix", "50ETF 波动率 QVIX", "中国", g(C, "QVIX"), "", "上证 50ETF 期权隐含波动率，A 股的“VIX”", 1),
        ("vxfxi", "VXFXI 中国 ETF 波动率", "中国", g(Y, "^VXFXI"), "", "CBOE 中国大盘 ETF（FXI）期权隐含波动率", 1),
        ("hstech_rv", "恒生科技 20 日波动", "中国", realized_vol(hstech) if hstech is not None else None, "%", "恒生科技 20 日已实现波动率（年化）", 1),
        ("csi_rv", "沪深300 20 日波动", "中国", realized_vol(csi) if csi is not None else None, "%", "沪深 300 20 日已实现波动率（年化）", 1),
        ("cnh", "离岸人民币", "中国", cnh, "", "USDCNH；快速贬值通常伴随中国资产承压", 4),
    ]
    fear_items, pct_hist = [], {"美国": [], "中国": []}
    for key, name, region, s, unit, note, dg in comps:
        if s is None or len(s.dropna()) < 60:
            continue
        s = s.dropna()
        s = s[s.index >= pd.Timestamp(START)]
        v = num(s.iloc[-1])
        rp = rolling_pct(s)
        stale = (pd.Timestamp.today().normalize() - s.index[-1]).days > 10
        if stale:
            note = note + f"（数据源停在 {s.index[-1]:%m-%d}，暂不计入温度）"
        else:
            pct_hist[region].append(rp.rename(key))
        fear_items.append({"key": key, "name": name, "region": region, "unit": unit, "note": note,
                           "v": rd(v, dg), "date": s.index[-1].strftime("%Y-%m-%d"),
                           "chg5": rd(chg(s, 5), dg), "chg20": rd(chg(s, 20), dg),
                           "p1y": pct_rank(s, v, 252), "p3y": pct_rank(s, v, 756),
                           "hist": pack(s, days=730, digits=dg)})
    temps = {}
    for region, lst in pct_hist.items():
        if not lst:
            continue
        M = pd.concat(lst, axis=1).sort_index().ffill(limit=5)
        sc = M.mean(axis=1, skipna=True).where(M.notna().sum(axis=1) >= max(2, len(lst) // 2)).dropna()
        sc = sc[sc.index >= sc.index.max() - pd.Timedelta(days=730)]
        if sc.empty:
            continue
        cur = float(sc.iloc[-1])
        temps[region] = {"v": round(cur), "chg5": rd(cur - sc.iloc[-6], 0) if len(sc) > 5 else None,
                         "chg20": rd(cur - sc.iloc[-21], 0) if len(sc) > 20 else None,
                         "n": len(lst), "level": level_text(cur), "hist": pack(sc.rolling(5, min_periods=1).mean(), digits=0)}

    # ---------- 中国下跌压力（2026-12-22 回测后定稿；和恐慌温度并列展示，不替代）
    # 构成与权重事先定好，回测见 CLAUDE.md；不要为了贴合某次行情改权重
    def down_vol(px, n=20):
        r = np.log(px.dropna()).diff()
        return np.sqrt((r.clip(upper=0) ** 2).rolling(n).mean() * 252) * 100

    def drawdown(px, n=252):
        px = px.dropna()
        return -(px / px.rolling(n, min_periods=60).max() - 1) * 100  # 正数，回撤越深越大

    mg = g(C, "两融余额")
    pres_comps = [
        ("qvix", "50ETF 波动率 QVIX", g(C, "QVIX"), "", 1, 1),
        ("vxfxi", "VXFXI 中国 ETF 波动率", g(Y, "^VXFXI"), "", 1, 1),
        ("hst_dv", "恒生科技 20 日下行波动", down_vol(hstech) if hstech is not None else None, "%", 1, 1),
        ("csi_dv", "沪深300 20 日下行波动", down_vol(csi) if csi is not None else None, "%", 1, 1),
        ("hst_dd", "恒生科技距 52 周高点回撤", drawdown(hstech) if hstech is not None else None, "%", 1, 1),
        ("csi_dd", "沪深300 距 52 周高点回撤", drawdown(csi) if csi is not None else None, "%", 1, 1),
        ("margin", "A 股两融余额 20 日变化（降得越快越恐慌）", -(mg.pct_change(20) * 100) if mg is not None else None, "%", 2, 1),
        ("cnh20", "离岸人民币 20 日涨幅", cnh.pct_change(20) * 100 if cnh is not None else None, "%", 2, None),  # 固定占 10%
    ]
    P, W, pres_items = [], [], []
    for key, name, ser, unit, dg, w in pres_comps:
        if ser is None or len(ser.dropna()) < 60:
            continue
        ser = ser.dropna()
        ser = ser[~ser.index.duplicated(keep="last")]
        stale = (pd.Timestamp.today().normalize() - ser.index[-1]).days > 10
        rp = rolling_pct(ser)
        if not stale:
            P.append(rp.rename(key))
            W.append(w)
        shown = -ser.iloc[-1] if key == "margin" else ser.iloc[-1]  # 两融显示原始变化，分位按取负计算
        pres_items.append({"key": key, "name": name, "unit": unit, "v": rd(shown, dg), "date": ser.index[-1].strftime("%Y-%m-%d"),
                           "p3y": rd(rp.iloc[-1], 0) if len(rp.dropna()) else None, "stale": stale,
                           "years": rd((ser.index[-1] - ser.index[0]).days / 365, 1)})
    pressure = {}
    if len(P) >= 3:
        n_core = sum(1 for w in W if w is not None)
        Wv = [w if w is not None else n_core / 9 for w in W]  # 人民币 w/(n+w)=10%
        X = pd.concat(P, axis=1).sort_index().ffill(limit=5)
        wv = pd.Series(Wv, index=X.columns)
        ps = ((X * wv).sum(axis=1, skipna=True) / X.notna().mul(wv).sum(axis=1)).where(X.notna().sum(axis=1) >= max(2, len(P) // 2)).dropna()
        ps = ps[ps.index >= ps.index.max() - pd.Timedelta(days=730)]
        if len(ps):
            cur = float(ps.iloc[-1])
            pressure["中国"] = {"v": round(cur), "chg5": rd(cur - ps.iloc[-6], 0) if len(ps) > 5 else None,
                              "chg20": rd(cur - ps.iloc[-21], 0) if len(ps) > 20 else None, "n": len(P),
                              "level": "明显下跌" if cur >= 70 else ("有压力" if cur >= 45 else "压力小"),
                              "hist": pack(ps.rolling(5, min_periods=1).mean(), digits=0), "items": pres_items}
    # 港股卖空占比：历史不足一年，只展示不计入（攒满 252 个交易日后再考虑计入）
    try:
        sdf = pd.read_csv(DATA / "mkt" / "hk_short_ind.csv")
        sr = sdf.groupby("date").apply(lambda x: x["ss_hkd"].sum() / x["tv_hkd"].sum() * 100 if x["tv_hkd"].sum() else np.nan).dropna()
        sr.index = pd.to_datetime(sr.index)
        sr = sr.sort_index()
        if len(sr) and "中国" in pressure:
            pressure["中国"]["short"] = {"v": rd(sr.iloc[-1], 1), "date": sr.index[-1].strftime("%Y-%m-%d"), "days": len(sr),
                                       "avg": rd(sr.mean(), 1), "hist": pack(sr, digits=1)}
    except Exception as e:  # noqa: BLE001
        warn(f"港股卖空占比失败：{type(e).__name__}")

    # ---------- 风险闸门（规则透明，可以手动核对）
    gates = []

    def gate(name, region, s, rule, unit="", dg=2):
        if s is None or len(s.dropna()) < 25:
            return
        s = s.dropna()
        st, why = rule(s)
        gates.append({"name": name, "region": region, "v": rd(s.iloc[-1], dg), "unit": unit,
                      "c20": rd(chg(s, 20), dg), "state": st, "why": why})

    def r_vix(s):
        v = s.iloc[-1]
        t = term.iloc[-1] if term is not None and len(term) else None
        if v >= 30 or (t is not None and t > 1.05):
            return "red", "VIX ≥ 30 或期限结构明显倒挂"
        if v >= 20 or (t is not None and t > 0.95):
            return "yellow", "VIX 20–30 或期限结构接近倒挂"
        return "green", "VIX < 20 且期限结构正常"

    def r_hy(s):
        v, c = s.iloc[-1], chg(s, 20) or 0
        if v >= 5 or c >= 0.5:
            return "red", "利差 ≥ 5% 或 20 日走阔 ≥ 50bp"
        if v >= 4 or c >= 0.25:
            return "yellow", "利差 ≥ 4% 或 20 日走阔 ≥ 25bp"
        return "green", "利差平稳"

    def r_rate(s):
        c = (chg(s, 20) or 0) * 100
        if c >= 25:
            return "red", "10Y 20 日上行 ≥ 25bp"
        if c >= 15:
            return "yellow", "10Y 20 日上行 15–25bp"
        return "green", "利率没有快速上行"

    def r_usd(s):
        c = chg(s, 20, "pct") or 0
        if c >= 2:
            return "red", "美元 20 日升值 ≥ 2%"
        if c >= 1:
            return "yellow", "美元 20 日升值 1–2%"
        return "green", "美元没有快速走强"

    def r_move(s):
        v = s.iloc[-1]
        if v >= 130:
            return "red", "MOVE ≥ 130"
        if v >= 110:
            return "yellow", "MOVE 110–130"
        return "green", "MOVE < 110"

    def r_cnh(s):
        c = chg(s, 20, "pct") or 0
        if c >= 1.5:
            return "red", "人民币 20 日贬值 ≥ 1.5%"
        if c >= 0.7:
            return "yellow", "人民币 20 日贬值 0.7–1.5%"
        return "green", "人民币稳定"

    def r_qvix(s):
        p = pct_rank(s, s.iloc[-1], 756) or 0
        if p >= 90:
            return "red", "QVIX 处于三年 90% 分位以上"
        if p >= 70:
            return "yellow", "QVIX 处于三年 70–90% 分位"
        return "green", "A 股期权波动率不高"

    def r_hrv(s):
        p = pct_rank(s, s.iloc[-1], 756) or 0
        if p >= 90:
            return "red", "恒科波动处于三年 90% 分位以上"
        if p >= 70:
            return "yellow", "恒科波动处于三年 70–90% 分位"
        return "green", "恒科波动不高"

    try:
        gate("波动", "美国", vix, r_vix, dg=1)
        if g(F, "BAMLH0A0HYM2") is not None:
            gate("信用", "美国", g(F, "BAMLH0A0HYM2"), r_hy, "%")
        elif hyp is not None:
            def r_hyp(s):
                c = chg(s, 20, "pct") or 0
                if c >= 2:
                    return "red", "IEF÷HYG 20 日上升 ≥ 2%（高收益债明显跑输）"
                if c >= 1:
                    return "yellow", "IEF÷HYG 20 日上升 1–2%"
                return "green", "高收益债没有明显跑输国债"
            gate("信用（代理）", "美国", hyp, r_hyp, dg=1)
        gate("利率", "美国", g(F, "DGS10") if g(F, "DGS10") is not None else g(Y, "^TNX"), r_rate, "%")
        gate("美债波动", "美国", g(Y, "^MOVE"), r_move, dg=0)
        gate("美元", "全球", g(Y, "DX-Y.NYB") if g(Y, "DX-Y.NYB") is not None else g(F, "DTWEXBGS"), r_usd)
        gate("人民币", "中国", cnh, r_cnh, dg=4)
        gate("A 股期权波动", "中国", g(C, "QVIX"), r_qvix, dg=1)
        gate("港股波动", "中国", realized_vol(hstech) if hstech is not None else None, r_hrv, "%", 1)
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    # ---------- 美国宏观
    us = {}
    if g(F, "CPIAUCSL") is not None:
        us["cpi_yoy"] = yoy(F["CPIAUCSL"])
    if g(F, "CPILFESL") is not None:
        us["core_cpi_yoy"] = yoy(F["CPILFESL"])
    if g(F, "PCEPILFE") is not None:
        us["core_pce_yoy"] = yoy(F["PCEPILFE"])
    if g(F, "PAYEMS") is not None:
        us["payrolls"] = F["PAYEMS"].diff()
    if g(F, "INDPRO") is not None:
        us["indpro_yoy"] = yoy(F["INDPRO"])
    if g(F, "RSAFS") is not None:
        us["retail_yoy"] = yoy(F["RSAFS"])
    for k in ("UNRATE", "UMCSENT"):
        if g(F, k) is not None:
            us[k] = F[k]
    netliq = None
    if all(g(F, k) is not None for k in ("WALCL", "WTREGEN", "RRPONTSYD")):
        w = F["WALCL"].resample("W-WED").last() / 1000
        t = F["WTREGEN"].resample("W-WED").last()
        rr = F["RRPONTSYD"].resample("W-WED").last()
        netliq = (w - t.reindex(w.index).ffill() - rr.reindex(w.index).ffill()).dropna()
        netliq = netliq / 1000  # 万亿美元
    us_month_rows = [
        ("CPI 同比", "cpi_yoy", "%", 1), ("核心 CPI 同比", "core_cpi_yoy", "%", 1), ("核心 PCE 同比", "core_pce_yoy", "%", 1),
        ("失业率", "UNRATE", "%", 1), ("非农新增（千人）", "payrolls", "", 0), ("工业产出同比", "indpro_yoy", "%", 1),
        ("零售销售同比", "retail_yoy", "%", 1), ("密歇根消费者信心", "UMCSENT", "", 1),
    ]
    us_table = []
    for label, k, unit, dg in us_month_rows:
        li = last_info(us.get(k), dg, monthly=True)
        if li:
            us_table.append({"name": label, "unit": unit, **li})
    us_daily_rows = [("联邦基金利率", "DFF", "%", 2), ("美债 2Y", "DGS2", "%", 2), ("美债 10Y", "DGS10", "%", 2),
                     ("10Y 实际利率", "DFII10", "%", 2), ("10Y 通胀预期", "T10YIE", "%", 2), ("10Y−2Y 利差", "T10Y2Y", "%", 2),
                     ("10Y−3M 利差", "T10Y3M", "%", 2), ("初请失业金（千人）", "ICSA", "", 0), ("芝加哥联储金融条件", "NFCI", "", 2)]
    for label, k, unit, dg in us_daily_rows:
        s = g(F, k)
        if s is None:
            continue
        if k == "ICSA":
            s = s / 1000
        li = last_info(s, dg)
        us_table.append({"name": label, "unit": unit, **li, "c20": rd(chg(s, 20 if k not in ("ICSA", "NFCI") else 4), dg)})
    if netliq is not None:
        us_table.append({"name": "净流动性（万亿美元）", "unit": "", **last_info(netliq, 2), "c20": rd(chg(netliq, 4), 2)})

    def gs(k, src=F):
        return g(src, k)

    us_charts = {
        "rates": {"DFF": pack(gs("DFF"), 1460, weekly=True), "DGS2": pack(gs("DGS2"), 1460, weekly=True),
                  "DGS10": pack(gs("DGS10"), 1460, weekly=True), "DFII10": pack(gs("DFII10"), 1460, weekly=True)},
        "curve": {"T10Y2Y": pack(gs("T10Y2Y"), 1460, weekly=True), "T10Y3M": pack(gs("T10Y3M"), 1460, weekly=True)},
        "infl": {"cpi": packm(us.get("cpi_yoy"), 60), "core_cpi": packm(us.get("core_cpi_yoy"), 60), "core_pce": packm(us.get("core_pce_yoy"), 60)},
        "jobs": {"payrolls": packm(us.get("payrolls"), 48, 0), "unrate": packm(us.get("UNRATE"), 48, 1)},
        "liq": {"netliq": pack(netliq, 1460, 2), "walcl": pack(F["WALCL"] / 1e6, 1460, 2) if gs("WALCL") is not None else None,
                "tga": pack(gs("WTREGEN") / 1000, 1460, 3, weekly=True) if gs("WTREGEN") is not None else None,
                "rrp": pack(gs("RRPONTSYD") / 1000, 1460, 3, weekly=True) if gs("RRPONTSYD") is not None else None},
        "credit": {"hy": pack(gs("BAMLH0A0HYM2"), 1460, weekly=True), "ig": pack(gs("BAMLC0A0CM"), 1460, weekly=True)},
    }

    # ---------- 中国宏观
    cn_rows = [("制造业 PMI", "制造业PMI", "", 1), ("非制造业 PMI", "非制造业PMI", "", 1), ("CPI 同比", "CPI同比", "%", 1),
               ("PPI 同比", "PPI同比", "%", 1), ("M2 同比", "M2同比", "%", 1), ("M1 同比", "M1同比", "%", 1),
               ("新增人民币贷款（亿元）", "新增人民币贷款", "", 0), ("社融增量（亿元）", "社融增量", "", 0), ("社融存量同比", "社融存量同比", "%", 1),
               ("社零当月同比", "社零同比", "%", 1), ("社零累计同比", "社零累计同比", "%", 1),
               ("规上工业增加值同比", "工业增加值同比", "%", 1), ("服务业生产指数同比", "服务业生产指数同比", "%", 1),
               ("固定资产投资累计同比", "固投累计同比", "%", 1), ("民间投资累计同比", "民间固投累计同比", "%", 1),
               ("房地产开发投资累计同比", "地产投资累计同比", "%", 1), ("新房销售面积累计同比", "新房销售面积累计同比", "%", 1),
               ("新房销售额累计同比", "新房销售额累计同比", "%", 1),
               ("出口同比（美元）", "出口同比", "%", 1), ("进口同比（美元）", "进口同比", "%", 1), ("贸易顺差（亿美元）", "贸易差额", "", 0),
               ("城镇调查失业率", "城镇调查失业率", "%", 1), ("16–24 岁失业率", "青年失业率", "%", 1)]
    cn_table = []
    for label, k, unit, dg in cn_rows:
        li = last_info(g(C, k), dg, monthly=True)
        if li and li["date"] >= (date.today() - timedelta(days=130)).strftime("%Y-%m"):  # 数据源停更的不显示
            cn_table.append({"name": label, "unit": unit, "src": SRC.get(k, ""), **li})
    m1m2 = (g(C, "M1同比") - g(C, "M2同比")).dropna() if g(C, "M1同比") is not None and g(C, "M2同比") is not None else None
    if m1m2 is not None and len(m1m2):
        cn_table.append({"name": "M1−M2 剪刀差", "unit": "%", **last_info(m1m2, 1, monthly=True)})
    cpi_ppi = (g(C, "CPI同比") - g(C, "PPI同比")).dropna() if g(C, "CPI同比") is not None and g(C, "PPI同比") is not None else None
    loans12 = g(C, "新增人民币贷款").rolling(12).sum() / 1e4 if g(C, "新增人民币贷款") is not None else None  # 万亿元
    for label, k, dg in (("中债 2Y", "中债2Y", 3), ("中债 10Y", "中债10Y", 3), ("中债 30Y", "中债30Y", 3)):
        s = g(C, k)
        if s is not None:
            cn_table.append({"name": label, "unit": "%", **last_info(s, dg), "c20": rd(chg(s, 20) * 100 if chg(s, 20) is not None else None, 0), "c20u": "bp"})
    spread = None
    us10 = g(F, "DGS10") if g(F, "DGS10") is not None else g(C, "美债10Y_em")
    if g(C, "中债10Y") is not None and us10 is not None:
        spread = (g(C, "中债10Y") - us10.reindex(g(C, "中债10Y").index).ffill()).dropna()
        cn_table.append({"name": "中美 10Y 利差", "unit": "%", **last_info(spread, 2), "c20": rd(chg(spread, 20) * 100 if chg(spread, 20) is not None else None, 0), "c20u": "bp"})
    if g(C, "两融余额") is not None:
        s = g(C, "两融余额")
        cn_table.append({"name": "A 股两融余额（亿元）", "unit": "", **last_info(s, 0), "c20": rd(chg(s, 20), 0)})
    cn_charts = {
        "pmi": {"mfg": packm(g(C, "制造业PMI"), 60, 1), "non": packm(g(C, "非制造业PMI"), 60, 1)},
        "infl": {"cpi": packm(g(C, "CPI同比"), 60, 1), "ppi": packm(g(C, "PPI同比"), 60, 1), "gap": packm(cpi_ppi, 60, 1)},
        "money": {"m1": packm(g(C, "M1同比"), 60, 1), "m2": packm(g(C, "M2同比"), 60, 1), "gap": packm(m1m2, 60, 1)},
        "credit": {"loans12": packm(loans12, 60, 2), "tsf_yoy": packm(g(C, "社融存量同比"), 60, 1)},
        "retail": {"m": packm(g(C, "社零同比"), 60, 1), "ytd": packm(g(C, "社零累计同比"), 60, 1)},
        "prod": {"ip": packm(g(C, "工业增加值同比"), 60, 1), "svc": packm(g(C, "服务业生产指数同比"), 60, 1)},
        "fai": {"fai": packm(g(C, "固投累计同比"), 60, 1), "private": packm(g(C, "民间固投累计同比"), 60, 1),
                "re": packm(g(C, "地产投资累计同比"), 60, 1)},
        "prop": {"inv": packm(g(C, "地产投资累计同比"), 60, 1), "area": packm(g(C, "新房销售面积累计同比"), 60, 1),
                 "sales": packm(g(C, "新房销售额累计同比"), 60, 1)},
        "trade": {"ex": packm(g(C, "出口同比"), 60, 1), "im": packm(g(C, "进口同比"), 60, 1), "bal": packm(g(C, "贸易差额"), 60, 0)},
        "jobs": {"u": packm(g(C, "城镇调查失业率"), 60, 1), "youth": packm(g(C, "青年失业率"), 60, 1)},
        "rates": {"cn2": pack(g(C, "中债2Y"), 1460, 3, weekly=True), "cn10": pack(g(C, "中债10Y"), 1460, 3, weekly=True),
                  "cn30": pack(g(C, "中债30Y"), 1460, 3, weekly=True), "us10": pack(us10, 1460, 2, weekly=True),
                  "spread": pack(spread, 1460, 2, weekly=True)},
        "margin": pack(g(C, "两融余额"), 730, 0),
        "cnh": pack(cnh, 1460, 4, weekly=True),
    }

    # ---------- 跨资产
    assets = []
    for t, name, dg in (("DX-Y.NYB", "美元指数", 2), ("CNH=X", "离岸人民币", 4), ("GC=F", "黄金", 1), ("CL=F", "WTI 原油", 2),
                        ("HG=F", "铜", 3), ("BTC-USD", "比特币", 0), ("^GSPC", "标普 500", 0), ("^NDX", "纳指 100", 0),
                        ("^HSI", "恒生指数", 0), ("^HSTECH", "恒生科技", 0), ("000300.SS", "沪深 300", 0)):
        s = g(Y, t)
        if s is None:
            continue
        hi = s.iloc[-252:].max()
        if dg == 0 and abs(s.iloc[-1]) < 100:
            dg = 3  # 恒生科技 / 沪深 300 取不到指数时用 ETF 代替，价格只有几元，取整会变成 3、4
        ytd = s[s.index < pd.Timestamp(s.index[-1].year, 1, 1)]
        assets.append({"code": t, "name": name, "v": rd(s.iloc[-1], dg), "date": s.index[-1].strftime("%Y-%m-%d"),
                       "c1": rd(chg(s, 1, "pct"), 2), "c5": rd(chg(s, 5, "pct"), 2), "c20": rd(chg(s, 20, "pct"), 2),
                       "ytd": rd((s.iloc[-1] / ytd.iloc[-1] - 1) * 100, 2) if len(ytd) else None,
                       "dd": rd((s.iloc[-1] / hi - 1) * 100, 1), "spark": [rd(x, dg) for x in s.iloc[-60:].values]})
    # 大类资产相关性（近一年周收益）
    corr = None
    try:
        keys = [("^GSPC", "标普"), ("^HSI", "恒指"), ("000300.SS", "沪深300"), ("GC=F", "黄金"), ("CL=F", "原油"),
                ("DX-Y.NYB", "美元"), ("CNH=X", "USDCNH")]
        cols = {}
        for t, n in keys:
            s = g(Y, t)
            if s is not None:
                cols[n] = s.resample("W-FRI").last().pct_change()
        u10 = g(F, "DGS10")
        if u10 is not None:
            cols["美债10Y收益率"] = u10.resample("W-FRI").last().diff()
        M = pd.DataFrame(cols).dropna(how="all")
        M = M[M.index >= M.index.max() - pd.Timedelta(days=365)]
        cm = M.corr(min_periods=30)
        corr = {"names": list(cm.columns), "m": [[rd(x, 2) for x in row] for row in cm.values]}
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    out = {
        "generated_at": now_str(),
        "temps": temps,
        "pressure": pressure,
        "fear": fear_items,
        "gates": gates,
        "us": {"table": us_table, "charts": us_charts},
        "cn": {"table": cn_table, "charts": cn_charts},
        "assets": assets,
        "corr": corr,
        "summary": macro_summary(temps, gates, fear_items),
        "counts": {"fred": len(F), "yahoo": len(Y), "cn": len(C)},
        "warnings": WARN[-30:],
    }
    write_json("macro.json", out)
    return out, Y, F


def level_text(v):
    if v is None:
        return ""
    if v >= 85:
        return "极度恐慌"
    if v >= 70:
        return "恐慌"
    if v >= 45:
        return "中性"
    if v >= 25:
        return "平静"
    return "过度乐观"


def macro_summary(temps, gates, fear):
    parts = []
    for region in ("美国", "中国"):
        t = temps.get(region)
        if t:
            d = t.get("chg5")
            parts.append(f"{region}恐慌温度 {t['v']}（{t['level']}" + (f"，较 5 日前 {'+' if d and d > 0 else ''}{int(d)}" if d is not None else "") + "）")
    red = [x["name"] for x in gates if x["state"] == "red"]
    yel = [x["name"] for x in gates if x["state"] == "yellow"]
    s = "；".join(parts) + "。" if parts else ""
    if red:
        s += f"红灯：{'、'.join(red)}。"
    if yel:
        s += f"黄灯：{'、'.join(yel)}。"
    if not red and not yel and gates:
        s += "风险闸门全部绿灯。"
    hot = sorted([x for x in fear if x.get("p3y") is not None], key=lambda x: -x["p3y"])[:2]
    if hot:
        s += "三年分位最高：" + "、".join(f"{x['name']} {x['p3y']}%" for x in hot) + "。"
    return s


# ============================================================ 行业 · AI
AI_DEFAULT = {
    "groups": [
        {"name": "美股 · 算力芯片", "items": [["NVDA", "英伟达"], ["AMD", "AMD"], ["AVGO", "博通"], ["TSM", "台积电"], ["MU", "美光"],
                                         ["MRVL", "Marvell"], ["ARM", "ARM"], ["ASML", "阿斯麦"]]},
        {"name": "美股 · 网络 / 服务器 / 电力", "items": [["ANET", "Arista"], ["CSCO", "思科"], ["SMCI", "超微电脑"], ["DELL", "戴尔"],
                                                  ["VRT", "维谛"], ["CEG", "Constellation"], ["CRWV", "CoreWeave"], ["NBIS", "Nebius"]]},
        {"name": "美股 · 云与大模型平台", "items": [["MSFT", "微软"], ["GOOGL", "谷歌"], ["AMZN", "亚马逊"], ["META", "Meta"], ["ORCL", "甲骨文"]]},
        {"name": "美股 · AI 应用软件", "items": [["PLTR", "Palantir"], ["NOW", "ServiceNow"], ["CRM", "Salesforce"], ["ADBE", "Adobe"],
                                          ["SNOW", "Snowflake"], ["APP", "AppLovin"]]},
        {"name": "港股 · AI 平台与模型", "items": [["0700.HK", "腾讯控股"], ["9988.HK", "阿里巴巴"], ["9888.HK", "百度"], ["0020.HK", "商汤"],
                                           ["2513.HK", "智谱"], ["0100.HK", "MiniMax"], ["1024.HK", "快手"], ["9698.HK", "万国数据"]]},
        {"name": "中国 · 算力硬件", "items": [["0981.HK", "中芯国际"], ["1347.HK", "华虹半导体"], ["688256.SS", "寒武纪"], ["688041.SS", "海光信息"],
                                        ["300308.SZ", "中际旭创"], ["300502.SZ", "新易盛"], ["601138.SS", "工业富联"], ["002371.SZ", "北方华创"]]},
    ],
    "etfs": [["SOXX", "费城半导体ETF"], ["SMH", "半导体ETF SMH"], ["IGV", "软件ETF IGV"], ["QQQ", "纳指100 ETF"],
             ["KWEB", "中概互联网ETF"], ["3033.HK", "恒生科技ETF"], ["588000.SS", "科创50ETF"], ["159819.SZ", "人工智能ETF"]],
    # 腾讯 / 阿里 / 百度：Yahoo 没有季度现金流，暂不列
    "capex": [["MSFT", "微软"], ["GOOGL", "谷歌"], ["AMZN", "亚马逊"], ["META", "Meta"], ["ORCL", "甲骨文"]],
}


def capex_one(t):
    import yfinance as yf
    tk = yf.Ticker(t)
    cf = tk.quarterly_cashflow
    if cf is None or cf.empty:
        return None
    cur = None
    try:
        cur = (tk.fast_info or {}).get("currency")
    except Exception:  # noqa: BLE001
        pass
    if not cur:
        try:
            cur = tk.info.get("financialCurrency") or tk.info.get("currency")
        except Exception:  # noqa: BLE001
            cur = None

    def row(*names):
        for n in names:
            if n in cf.index:
                return cf.loc[n]
        return None
    cx, ocf = row("Capital Expenditure", "Capital Expenditures"), row("Operating Cash Flow", "Cash Flow From Continuing Operating Activities")
    if cx is None:
        return None
    q = {}
    for col in cf.columns:
        d = pd.Timestamp(col)
        c = num(cx.get(col))
        o = num(ocf.get(col)) if ocf is not None else None
        if c is None:
            continue
        q[d.strftime("%Y-%m-%d")] = {"capex": round(abs(c) / 1e9, 3), "ocf": round(o / 1e9, 3) if o is not None else None}
    return {"cur": cur, "q": q}


def fx_to_usd(cur, Y):
    if not cur or cur == "USD":
        return 1.0
    m = {"HKD": "HKD=X", "CNY": "CNY=X"}
    s = Y.get(m.get(cur, ""))
    if s is not None and len(s):
        return 1 / float(s.iloc[-1])
    return {"HKD": 1 / 7.8, "CNY": 1 / 7.2}.get(cur)


def build_ai(cfg, macro_Y=None, F=None):
    conf = cfg.get("ai_industry") or AI_DEFAULT
    groups = conf.get("groups") or AI_DEFAULT["groups"]
    etfs = conf.get("etfs") or AI_DEFAULT["etfs"]
    capex = conf.get("capex") or AI_DEFAULT["capex"]
    tickers = sorted({t for gp in groups for t, _ in gp["items"]} | {t for t, _ in etfs} | {"^GSPC", "HKD=X", "CNY=X"})
    print(f"== 行业 · AI：行情 {len(tickers)} 只", flush=True)
    Y = yahoo(tickers, period="2y")
    print(f"  Yahoo 成功 {len(Y)}/{len(tickers)}", flush=True)

    def stats(t, name, group):
        s = Y.get(t)
        if s is None or len(s) < 30:
            return {"code": t, "name": name, "group": group}
        hi = s.iloc[-252:].max()
        ytd = s[s.index < pd.Timestamp(s.index[-1].year, 1, 1)]
        rv = realized_vol(s).iloc[-1]
        return {"code": t, "name": name, "group": group, "px": rd(s.iloc[-1], 2), "date": s.index[-1].strftime("%Y-%m-%d"),
                "c1": rd(chg(s, 1, "pct"), 2), "c5": rd(chg(s, 5, "pct"), 2), "c20": rd(chg(s, 20, "pct"), 2),
                "c60": rd(chg(s, 60, "pct"), 2), "ytd": rd((s.iloc[-1] / ytd.iloc[-1] - 1) * 100, 1) if len(ytd) else None,
                "dd": rd((s.iloc[-1] / hi - 1) * 100, 1), "vol20": rd(rv, 0),
                "ma200": rd((s.iloc[-1] / s.iloc[-200:].mean() - 1) * 100, 1) if len(s) >= 200 else None,
                "spark": [rd(x, 2) for x in s.iloc[-60:].values]}

    stocks = [stats(t, n, gp["name"]) for gp in groups for t, n in gp["items"]]
    etf_rows = [stats(t, n, "ETF") for t, n in etfs]

    # 篮子：等权，近一年，起点 = 100
    baskets = []
    for gp in groups:
        cols = [Y[t] for t, _ in gp["items"] if t in Y]
        if not cols:
            continue
        M = pd.concat(cols, axis=1, sort=True).ffill()
        M = M[M.index >= M.index.max() - pd.Timedelta(days=365)]
        r = M.pct_change().mean(axis=1, skipna=True).fillna(0)
        idx = (1 + r).cumprod() * 100
        baskets.append({"name": gp["name"], "n": len(cols), "hist": pack(idx, digits=1),
                        "c5": rd(chg(idx, 5, "pct"), 2), "c20": rd(chg(idx, 20, "pct"), 2), "c1y": rd(idx.iloc[-1] - 100, 1)})
    # 相对强弱
    rel = {}
    for k, a, b in (("soxx_igv", "SOXX", "IGV"), ("nvda_soxx", "NVDA", "SOXX"), ("soxx_spx", "SOXX", "^GSPC"), ("kweb_qqq", "KWEB", "QQQ")):
        if a in Y and b in Y:
            x = (Y[a] / Y[b].reindex(Y[a].index).ffill()).dropna()
            x = x[x.index >= x.index.max() - pd.Timedelta(days=365)]
            if len(x) > 20:
                rel[k] = pack(x / x.iloc[0] * 100, digits=1)

    # 资本开支（季度，十亿美元）；历史累积保存，Yahoo 只给最近 4–5 个季度
    print(f"== 行业 · AI：资本开支 {len(capex)} 家", flush=True)
    hist_p = DATA / "ai_capex_hist.json"
    H = load_json(hist_p, {})
    ok = 0
    for t, n in capex:
        try:
            r = with_timeout(capex_one, 60, t)
        except Exception:  # noqa: BLE001
            r = None
        if not r:
            continue
        ok += 1
        fx = fx_to_usd(r.get("cur"), Y) or 1.0
        e = H.setdefault(t, {"name": n, "q": {}})
        e["name"], e["cur"] = n, r.get("cur")
        for d, v in r["q"].items():
            e["q"][d] = {"capex": rd(v["capex"] * fx, 2), "ocf": rd(v["ocf"] * fx, 2) if v.get("ocf") is not None else None}
        time.sleep(0.5)
    print(f"  资本开支成功 {ok}/{len(capex)}", flush=True)
    if ok:
        hist_p.write_text(json.dumps(H, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    capex_rows = []
    for t, n in capex:
        e = H.get(t)
        if not e or not e.get("q"):
            continue
        qs = sorted(e["q"].items())
        last_d, last = qs[-1]
        prev = qs[-2][1] if len(qs) > 1 else None
        yago = None
        for d, v in qs:
            if abs((pd.Timestamp(last_d) - pd.Timestamp(d)).days - 365) <= 20:
                yago = v
        ttm_c = sum(v["capex"] for _, v in qs[-4:]) if len(qs) >= 4 else None
        ttm_o = sum(v["ocf"] for _, v in qs[-4:] if v.get("ocf") is not None) if len(qs) >= 4 else None
        capex_rows.append({"code": t, "name": n, "q": last_d, "capex": last["capex"], "ocf": last.get("ocf"),
                           "qoq": rd((last["capex"] / prev["capex"] - 1) * 100, 1) if prev and prev["capex"] else None,
                           "yoy": rd((last["capex"] / yago["capex"] - 1) * 100, 1) if yago and yago["capex"] else None,
                           "ttm": rd(ttm_c, 1), "ratio": rd(ttm_c / ttm_o * 100, 0) if ttm_c and ttm_o else None,
                           "fcf": rd(ttm_o - ttm_c, 1) if ttm_c is not None and ttm_o is not None else None,
                           "series": [[d[:7], v["capex"]] for d, v in qs[-12:]]})

    # AI 压力信号（规则透明）
    sig = []

    def add_sig(name, val, unit, state, why):
        sig.append({"name": name, "v": rd(val, 1), "unit": unit, "state": state, "why": why})

    def st_dd(x, r, y):
        return "red" if x <= r else ("yellow" if x <= y else "green")
    try:
        s = next((x for x in etf_rows if x["code"] == "SOXX"), {})
        if s.get("dd") is not None:
            add_sig("SOXX 距一年高点", s["dd"], "%", st_dd(s["dd"], -20, -10), "≤ −20% 红；≤ −10% 黄")
        b = next((x for x in baskets if "算力芯片" in x["name"]), None)
        if b and b.get("c20") is not None:
            add_sig("算力芯片篮子 20 日", b["c20"], "%", st_dd(b["c20"], -15, -7), "≤ −15% 红；≤ −7% 黄")
        for t, nm in (("ORCL", "甲骨文 20 日（举债扩张代表）"), ("CRWV", "CoreWeave 20 日（GPU 云信用代表）")):
            x = next((y for y in stocks if y["code"] == t), {})
            if x.get("c20") is not None:
                add_sig(nm, x["c20"], "%", st_dd(x["c20"], -20, -10), "≤ −20% 红；≤ −10% 黄")
        if "soxx_igv" in rel:
            v = rel["soxx_igv"]["v"]
            c = (v[-1] / v[-21] - 1) * 100 if len(v) > 21 else None
            if c is not None:
                add_sig("硬件 / 软件 相对强弱 20 日", c, "%", "yellow" if abs(c) >= 10 else "green", "单月偏离 ≥ 10% 提示风格切换")
        if F is not None and F.get("BAMLH0A0HYM2") is not None:
            hy = F["BAMLH0A0HYM2"].dropna()
            c = (chg(hy, 20) or 0) * 100
            add_sig("高收益债利差 20 日变化", c, "bp", "red" if c >= 50 else ("yellow" if c >= 25 else "green"), "≥ 50bp 红；≥ 25bp 黄")
        tot = [r for r in capex_rows if r["code"] in ("MSFT", "GOOGL", "AMZN", "META", "ORCL")]
        ys = [r["yoy"] for r in tot if r.get("yoy") is not None]
        if ys:
            m = float(np.median(ys))
            add_sig("美国大厂资本开支同比（中位数）", m, "%", "red" if m < 0 else ("yellow" if m < 20 else "green"), "< 0 红；< 20% 黄（投入放缓）")
    except Exception:  # noqa: BLE001
        traceback.print_exc()

    out = {"generated_at": now_str(), "groups": [gp["name"] for gp in groups], "stocks": stocks, "etfs": etf_rows,
           "baskets": baskets, "rel": rel, "capex": capex_rows, "signals": sig,
           "counts": {"yahoo": len(Y), "capex": ok}}
    write_json("ai_industry.json", out)
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    Y = F = None
    try:
        _, Y, F = build_macro(cfg)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"宏观模块失败：{type(e).__name__}")
    try:
        build_ai(cfg, Y, F)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        warn(f"AI 行业模块失败：{type(e).__name__}")
    print(f"完成，{len(WARN)} 条提示", flush=True)


if __name__ == "__main__":
    main()
    import os
    os._exit(0)  # 卡住的后台线程不再等待
