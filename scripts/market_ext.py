#!/usr/bin/env python3
"""
全市场拥挤度（A股 / 港股 / 美股）→ data/market_crowding.json
A股 ETF 与国家队（汇金系宽基 ETF 份额变化）→ data/etf_cn.json

  A股：东方财富行业板块（全市场）日线成交额，约 2 年历史
  港股：成交额前 N 只（东方财富港股快照选股，行业取东方财富 F10"所属行业"），日线来自 Yahoo Finance
  美股：市值前 N 只（东方财富美股快照选股，行业取 Yahoo Finance sector），日线来自 Yahoo Finance
  国家队 ETF：上交所每日 ETF 份额（可按日回补）、深交所当前份额（逐日积累）、东方财富 ETF 日线

  中间数据放在 data/mkt/；公开日志只打印数量。
"""
import json
import math
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
OFFLINE = "--offline" in sys.argv
WARN = []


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


def r(x, d=2):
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


def pctile(series, value):
    s = pd.Series(series).dropna()
    if len(s) < 40 or value is None:
        return None
    return round(float((s <= value).mean() * 100))


def retry(fn, *a, tries=3, **k):
    for i in range(tries):
        try:
            return fn(*a, **k)
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


# ============================================================ 行业层面的通用汇总
US_SECTOR = {"Technology": "信息技术", "Healthcare": "医疗保健", "Financial Services": "金融", "Consumer Cyclical": "可选消费",
             "Consumer Defensive": "必需消费", "Communication Services": "通信服务", "Industrials": "工业", "Energy": "能源",
             "Utilities": "公用事业", "Real Estate": "房地产", "Basic Materials": "原材料"}
HIDE = {"未分类"}


def industry_block(amt, members=None, closes=None, ret_by_ind=None, max_days=500):
    """amt：日期 × 行业 的成交额（同一币种）。返回行业原始日度占比序列（%）和当前指标。"""
    amt = amt.sort_index().iloc[-max_days:]
    amt = amt.loc[:, (amt.sum() > 0)]
    tot = amt.sum(axis=1).replace(0, np.nan)
    share = amt.div(tot, axis=0) * 100
    dates = [d.strftime("%Y-%m-%d") for d in share.index]
    inds = []
    for c in share.columns:
        if c in HIDE:  # 计入分母，但不单列
            continue
        s = share[c]
        s20 = s.rolling(20).mean()
        cur = num(s20.iloc[-1])
        inds.append({
            "name": c, "n": (members or {}).get(c),
            "raw": [None if pd.isna(v) else round(float(v), 4) for v in s.values],
            "share20": r(cur, 3), "pct20": pctile(s20.dropna(), cur),
            "chg20": r(cur - num(s20.iloc[-21]), 3) if len(s20.dropna()) > 21 and num(s20.iloc[-21]) is not None else None,
            "amt20": r(amt[c].iloc[-20:].mean() / 1e8, 1),
            "ret20": (ret_by_ind or {}).get(c),
        })
    # 集中度：前 5 大行业成交占比（20 日均）
    s20all = share.rolling(20).mean()
    top5 = s20all.apply(lambda row: row.nlargest(5).sum(), axis=1).dropna()
    tot20 = tot.rolling(20).mean().dropna()
    return {
        "dates": dates, "industries": inds,
        "turnover": {"dates": [d.strftime("%Y-%m-%d") for d in tot20.index[-250:]],
                     "values": [round(float(v) / 1e8, 1) for v in tot20.iloc[-250:]],
                     "cur": r(tot20.iloc[-1] / 1e8, 1) if len(tot20) else None,
                     "pct": pctile(tot20, num(tot20.iloc[-1])) if len(tot20) else None},
        "conc": {"cur": r(top5.iloc[-1], 1) if len(top5) else None,
                 "pct": pctile(top5, num(top5.iloc[-1])) if len(top5) else None,
                 "dates": [d.strftime("%Y-%m-%d") for d in top5.index[-250:]],
                 "values": [round(float(v), 2) for v in top5.iloc[-250:]]},
    }


def breadth_from_closes(closes):
    """收盘价矩阵 → 站上 50 日均线的股票占比（%）序列。"""
    ma = closes.rolling(50, min_periods=40).mean()
    ok = closes.notna() & ma.notna()
    above = (closes > ma) & ok
    b = (above.sum(axis=1) / ok.sum(axis=1).replace(0, np.nan) * 100).dropna()
    return b


def index_info(tickers):
    import yfinance as yf
    out = {}
    try:
        df = yf.download(list(tickers.values()), period="2y", auto_adjust=False, progress=False, group_by="ticker", threads=True)
    except Exception as e:  # noqa: BLE001
        warn(f"指数行情获取失败：{e}")
        return out
    for name, t in tickers.items():
        try:
            c = df[t]["Close"].dropna()
        except Exception:  # noqa: BLE001
            continue
        if len(c) < 30:
            continue
        out[name] = {"code": t, "last": r(c.iloc[-1], 2), "ret5": r((c.iloc[-1] / c.iloc[-6] - 1) * 100, 1),
                     "ret20": r((c.iloc[-1] / c.iloc[-21] - 1) * 100, 1),
                     "ret60": r((c.iloc[-1] / c.iloc[-61] - 1) * 100, 1) if len(c) > 61 else None,
                     "dates": [d.strftime("%Y-%m-%d") for d in c.index[-250:]],
                     "values": [round(float(v), 2) for v in c.iloc[-250:]]}
    return out


# ============================================================ A 股：东方财富行业板块
def build_a(cfg, budget):
    import akshare as ak
    t0 = time.time()
    p = MKT / "a_boards.csv"
    old = pd.read_csv(p, dtype={"code": str}) if p.exists() else pd.DataFrame(columns=["date", "code", "name", "amount", "close"])
    boards = retry(ak.stock_board_industry_name_em)
    boards = boards.rename(columns=str)
    today = datetime.now(HKT).date()
    have_full = set(old["code"].unique()) if len(old) else set()
    tasks = []
    for _, b in boards.iterrows():
        code = str(b["板块代码"])
        start = (today - timedelta(days=760)) if code not in have_full else (today - timedelta(days=20))
        tasks.append((code, str(b["板块名称"]), start))

    def work(t):
        code, name, start = t
        if time.time() - t0 > budget:
            return t, None
        try:
            h = retry(ak.stock_board_industry_hist_em, symbol=code, start_date=start.strftime("%Y%m%d"),
                      end_date=today.strftime("%Y%m%d"), period="日k", adjust="")
            return t, h
        except Exception:  # noqa: BLE001
            return t, None

    rows, ok = [], 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in as_completed([ex.submit(work, t) for t in tasks]):
            (code, name, _), h = fut.result()
            if h is None or h.empty:
                continue
            ok += 1
            for _, x in h.iterrows():
                rows.append({"date": str(x["日期"])[:10], "code": code, "name": name,
                             "amount": num(x["成交额"]), "close": num(x["收盘"])})
    print(f"  A股行业板块 {len(boards)} 个，更新 {ok} 个，用时 {time.time() - t0:.0f} 秒", flush=True)
    if rows:
        df = pd.concat([old, pd.DataFrame(rows)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
        keep = sorted(df["date"].unique())[-520:]
        df = df[df["date"].isin(keep)]
        df.to_csv(p, index=False)
    else:
        df = old
    if df.empty:
        return None
    # 涨跌家数：快照逐日积累
    bp = MKT / "a_breadth.csv"
    bh = pd.read_csv(bp) if bp.exists() else pd.DataFrame(columns=["date", "up", "down"])
    last_day = sorted(df["date"].unique())[-1]
    up = pd.to_numeric(boards.get("上涨家数"), errors="coerce").sum()
    dn = pd.to_numeric(boards.get("下跌家数"), errors="coerce").sum()
    if up + dn > 0:
        bh = pd.concat([bh, pd.DataFrame([{"date": last_day, "up": up, "down": dn}])]).drop_duplicates("date", keep="last")
        bh.to_csv(bp, index=False)
    name_of = df.drop_duplicates("code", keep="last").set_index("code")["name"]
    amt = df.pivot_table(index="date", columns="code", values="amount", aggfunc="last")
    amt.index = pd.to_datetime(amt.index)
    amt.columns = [name_of.get(c, c) for c in amt.columns]
    cl = df.pivot_table(index="date", columns="code", values="close", aggfunc="last")
    cl.index = pd.to_datetime(cl.index)
    cl.columns = [name_of.get(c, c) for c in cl.columns]
    ret = {c: r((cl[c].dropna().iloc[-1] / cl[c].dropna().iloc[-21] - 1) * 100, 1) for c in cl.columns if len(cl[c].dropna()) > 21}
    blk = industry_block(amt, ret_by_ind=ret)
    blk["unit"] = "亿元"
    blk["coverage"] = "东方财富行业板块，覆盖沪深全部 A 股"
    if len(bh):
        bh = bh.sort_values("date")
        bh["pct_up"] = bh["up"] / (bh["up"] + bh["down"]) * 100
        blk["breadth"] = {"label": "上涨家数占比", "cur": r(bh["pct_up"].iloc[-1], 1), "days": len(bh),
                          "pct": pctile(bh["pct_up"], num(bh["pct_up"].iloc[-1])),
                          "dates": bh["date"].tolist()[-250:], "values": [round(float(v), 1) for v in bh["pct_up"].iloc[-250:]]}
    blk["index"] = index_info({"沪深300": "000300.SS", "上证指数": "000001.SS", "创业板指": "399006.SZ"})
    return blk


# ============================================================ 港股 / 美股：成交额或市值前 N 只
def yf_matrix(tickers, period):
    import yfinance as yf
    closes, amts = [], []
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        try:
            df = yf.download(chunk, period=period, auto_adjust=False, progress=False, group_by="ticker", threads=True)
        except Exception as e:  # noqa: BLE001
            print(f"  Yahoo 批量下载失败：{str(e)[:60]}", flush=True)
            continue
        for t in chunk:
            try:
                x = df[t][["Close", "Volume"]].dropna()
            except Exception:  # noqa: BLE001
                continue
            if x.empty:
                continue
            closes.append(x["Close"].rename(t))
            amts.append((x["Close"] * x["Volume"]).rename(t))
        time.sleep(1)
    if not closes:
        return None, None
    C = pd.concat(closes, axis=1).sort_index()
    A = pd.concat(amts, axis=1).sort_index()
    C.index = pd.to_datetime(C.index).tz_localize(None).normalize()
    A.index = C.index
    return C, A


def build_universe_market(cfg, mkt, budget):
    """mkt = 'hk' 或 'us'。"""
    import akshare as ak
    t0 = time.time()
    mc = (cfg.get("market_crowding") or {})
    N = int(mc.get(f"{mkt}_universe", 300))
    up = MKT / f"{mkt}_universe.json"
    uni = load_json(up, {})
    today = datetime.now(HKT).date()
    stale = not uni.get("date") or (today - date.fromisoformat(uni["date"])).days >= 30 or len(uni.get("tickers") or []) < N * 0.5
    if stale:
        if mkt == "hk":
            spot = retry(ak.stock_hk_spot_em)
            spot["成交额"] = pd.to_numeric(spot["成交额"], errors="coerce")
            spot = spot.dropna(subset=["成交额"]).sort_values("成交额", ascending=False)
            codes = [str(c).zfill(5) for c in spot["代码"].head(N)]
            names = dict(zip([str(c).zfill(5) for c in spot["代码"]], spot["名称"]))
            mine = [str(s["hk_code"]).zfill(5) for s in cfg["stocks"] if s.get("hk_code")]
            codes = list(dict.fromkeys(codes + mine))
            tickers = {c: f"{int(c):04d}.HK" for c in codes}
        else:
            spot = retry(ak.stock_us_spot_em)
            spot["总市值"] = pd.to_numeric(spot["总市值"], errors="coerce")
            spot = spot.dropna(subset=["总市值"]).sort_values("总市值", ascending=False)
            codes = [str(c).split(".")[-1] for c in spot["代码"].head(int(N * 1.3))]
            names = dict(zip([str(c).split(".")[-1] for c in spot["代码"]], spot["名称"]))
            tickers = {c: c.replace(".", "-").replace("_", "-") for c in codes}
        uni = {"date": today.isoformat(), "tickers": tickers, "names": {c: names.get(c) for c in tickers},
               "industry": uni.get("industry") or {}}
        print(f"  {mkt.upper()} 股票池重选 {len(tickers)} 只", flush=True)
    # 行业（缓存）
    ind = uni.setdefault("industry", {})
    need = [c for c in uni["tickers"] if c not in ind]
    if need:
        lim = int(mc.get("industry_lookup_per_run", 150))

        def look(c):
            try:
                if mkt == "hk":
                    d = retry(ak.stock_hk_company_profile_em, symbol=c, tries=2)
                    v = str(d["所属行业"].iloc[0]) if len(d) and "所属行业" in d else ""
                else:
                    import yfinance as yf
                    info = yf.Ticker(uni["tickers"][c]).get_info()
                    v = info.get("sector") or ("ETF" if info.get("quoteType") == "ETF" else "")
                return c, v
            except Exception:  # noqa: BLE001
                return c, None

        got = 0
        with ThreadPoolExecutor(max_workers=4) as ex:
            for fut in as_completed([ex.submit(look, c) for c in need[:lim]]):
                c, v = fut.result()
                if v is not None:
                    ind[c] = v or "其他"
                    got += 1
        print(f"  {mkt.upper()} 行业分类新增 {got} 只（待查 {max(0, len(need) - lim)}）", flush=True)
    # 美股：去掉 ETF，按市值保留前 N 只
    if mkt == "us":
        keep = [c for c in uni["tickers"] if ind.get(c) not in ("ETF",)][:N]
        uni["tickers"] = {c: uni["tickers"][c] for c in keep}
    up.write_text(json.dumps(uni, ensure_ascii=False), encoding="utf-8")
    # 行情：股票池刚重选或历史不足时下载 2 年，否则下载近 6 个月覆盖
    ap = MKT / f"{mkt}_ind_amount.csv"
    cp = MKT / f"{mkt}_breadth.csv"
    hist = pd.read_csv(ap, index_col=0, parse_dates=True) if ap.exists() else None
    full = stale or hist is None or len(hist) < 300
    C, A = yf_matrix(list(uni["tickers"].values()), "2y" if full else "6mo")
    if C is None:
        warn(f"{mkt.upper()} 拥挤度：行情下载失败")
        return None
    rev = {v: k for k, v in uni["tickers"].items()}
    grp = {t: (ind.get(rev.get(t)) or "未分类") for t in A.columns}
    if mkt == "us":
        grp = {t: US_SECTOR.get(g, g) for t, g in grp.items()}
    A_ind = A.T.groupby(grp).sum(min_count=1).T
    if mkt == "us":
        A_ind = A_ind.drop(columns=[c for c in ("未分类", "ETF") if c in A_ind.columns])
    br = breadth_from_closes(C)
    if hist is not None and not full:
        A_ind = pd.concat([hist[hist.index < A_ind.index[0]], A_ind]).sort_index()
        A_ind = A_ind[~A_ind.index.duplicated(keep="last")]
        ob = pd.read_csv(cp, index_col=0, parse_dates=True).iloc[:, 0] if cp.exists() else pd.Series(dtype=float)
        br = pd.concat([ob[ob.index < br.index[0]], br]).sort_index()
    A_ind = A_ind.iloc[-520:]
    A_ind.to_csv(ap)
    br.iloc[-520:].to_frame("pct_above_ma50").to_csv(cp)
    # 行业 20 日涨跌：成员中位数
    ret = {}
    rc = (C.iloc[-1] / C.iloc[-21] - 1) * 100 if len(C) > 21 else pd.Series(dtype=float)
    for g in set(grp.values()):
        v = rc[[t for t in rc.index if grp.get(t) == g]].dropna()
        if len(v):
            ret[g] = r(v.median(), 1)
    members = pd.Series(grp).value_counts().to_dict()
    blk = industry_block(A_ind, members=members, ret_by_ind=ret)
    cov = None
    blk["unit"] = "亿港元" if mkt == "hk" else "亿美元"
    blk["coverage"] = (f"成交额前 {len(uni['tickers'])} 只港股（含自选股），行业按东方财富港股 F10 所属行业" if mkt == "hk"
                       else f"市值前 {len(uni['tickers'])} 只美股，行业按 Yahoo Finance sector")
    blk["breadth"] = {"label": "站上 50 日均线占比", "cur": r(br.iloc[-1], 1), "days": len(br),
                      "pct": pctile(br, num(br.iloc[-1])),
                      "dates": [d.strftime("%Y-%m-%d") for d in br.index[-250:]], "values": [round(float(v), 1) for v in br.iloc[-250:]]}
    blk["index"] = index_info({"恒生指数": "^HSI", "恒生科技(3033)": "3033.HK"} if mkt == "hk"
                              else {"标普500": "^GSPC", "纳斯达克100": "^NDX", "VIX": "^VIX"})
    blk["unclassified"] = int(sum(1 for t in A.columns if grp.get(t) == "未分类"))
    print(f"  {mkt.upper()} 拥挤度：{A_ind.shape[1]} 个行业、{A.shape[1]} 只股票，用时 {time.time() - t0:.0f} 秒", flush=True)
    return blk


def market_heat(blk):
    """市场热度：成交额分位、集中度分位、广度分位的平均。"""
    parts = {"turnover": (blk.get("turnover") or {}).get("pct"), "conc": (blk.get("conc") or {}).get("pct"),
             "breadth": (blk.get("breadth") or {}).get("pct")}
    v = [x for x in parts.values() if x is not None]
    return {"score": round(float(np.mean(v))) if v else None, **parts}


def build_market_crowding(cfg):
    print("== 全市场拥挤度", flush=True)
    MKT.mkdir(exist_ok=True)
    if OFFLINE:
        return None
    out = {"generated_at": now_str(), "markets": {}}
    for key, label, fn in (("A", "A股", lambda: build_a(cfg, 240)), ("HK", "港股", lambda: build_universe_market(cfg, "hk", 300)),
                           ("US", "美股", lambda: build_universe_market(cfg, "us", 300))):
        try:
            blk = fn()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{label}拥挤度失败：{e}")
            blk = None
        if blk:
            blk["label"] = label
            blk["heat"] = market_heat(blk)
            blk["as_of"] = blk["dates"][-1] if blk.get("dates") else None
            out["markets"][key] = blk
    out["warnings"] = WARN
    if out["markets"]:
        write_json("market_crowding.json", out)
    return out


# ============================================================ A 股 ETF 与国家队
DEFAULT_NT = [
    ("510300", "华泰柏瑞沪深300ETF", "沪深300"), ("510310", "易方达沪深300ETF", "沪深300"),
    ("510330", "华夏沪深300ETF", "沪深300"), ("159919", "嘉实沪深300ETF", "沪深300"),
    ("510050", "华夏上证50ETF", "上证50"), ("510180", "华安上证180ETF", "上证180"),
    ("510500", "南方中证500ETF", "中证500"), ("512500", "华夏中证500ETF", "中证500"), ("159922", "嘉实中证500ETF", "中证500"),
    ("512100", "南方中证1000ETF", "中证1000"), ("159845", "华夏中证1000ETF", "中证1000"), ("560010", "广发中证1000ETF", "中证1000"),
    ("159915", "易方达创业板ETF", "创业板"), ("159977", "天弘创业板ETF", "创业板"),
    ("588080", "易方达科创50ETF", "科创50"), ("159901", "易方达深证100ETF", "深证100"),
]
DEFAULT_HKCN = [
    ("513050", "易方达中概互联网ETF", "中概互联网"), ("513180", "华夏恒生科技ETF", "恒生科技"),
    ("513130", "华泰柏瑞恒生科技ETF", "恒生科技"), ("513010", "易方达恒生科技ETF", "恒生科技"),
    ("513330", "华夏恒生互联网ETF", "恒生互联网"), ("159920", "华夏恒生ETF", "恒生指数"),
    ("513090", "易方达香港证券ETF", "香港证券"),
]


def etf_lists(cfg):
    ec = cfg.get("etf_cn") or {}

    def norm(lst, dflt):
        if not lst:
            return [{"code": c, "name": n, "index": i} for c, n, i in dflt]
        return [{"code": str(x["code"]).zfill(6), "name": x.get("name", ""), "index": x.get("index", "")} for x in lst]

    return norm(ec.get("national_team"), DEFAULT_NT), norm(ec.get("hk_china"), DEFAULT_HKCN)


def build_etf_cn(cfg):
    print("== A股 ETF / 国家队", flush=True)
    MKT.mkdir(exist_ok=True)
    nt, hkcn = etf_lists(cfg)
    allx = nt + hkcn
    codes = [x["code"] for x in allx]
    sp = MKT / "etf_cn_shares.csv"
    sh = pd.read_csv(sp, dtype={"code": str}) if sp.exists() else pd.DataFrame(columns=["date", "code", "shares", "src"])
    pp = MKT / "etf_cn_px.csv"
    if not OFFLINE:
        import akshare as ak
        t0 = time.time()
        today = datetime.now(HKT).date()
        # 1) 行情（东方财富）
        px_rows = []

        def px(c):
            try:
                h = retry(ak.fund_etf_hist_em, symbol=c, period="daily",
                          start_date=(today - timedelta(days=200)).strftime("%Y%m%d"), end_date=today.strftime("%Y%m%d"), adjust="")
                return c, h
            except Exception:  # noqa: BLE001
                return c, None

        with ThreadPoolExecutor(max_workers=4) as ex:
            for fut in as_completed([ex.submit(px, c) for c in codes]):
                c, h = fut.result()
                if h is None or h.empty:
                    continue
                for _, x in h.iterrows():
                    px_rows.append({"date": str(x["日期"])[:10], "code": c, "close": num(x["收盘"]), "amount": num(x["成交额"])})
        if px_rows:
            old = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame()
            pxd = pd.concat([old, pd.DataFrame(px_rows)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
            pxd.to_csv(pp, index=False)
        pxd = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame()
        tdays = sorted(pxd[pxd["code"] == "510300"]["date"].unique()) if len(pxd) else []
        print(f"  ETF 行情 {pxd['code'].nunique() if len(pxd) else 0} 只", flush=True)
        # 2) 上交所份额：按交易日回补近 60 日
        sh_codes = {c for c in codes if c.startswith(("5", "6"))}
        have = set(sh[sh["src"] == "sse"]["date"].astype(str)) if len(sh) else set()
        need = [d for d in tdays[-60:] if d not in have]
        new = []
        for d in need:
            if time.time() - t0 > 240:
                break
            try:
                x = retry(ak.fund_etf_scale_sse, date=d.replace("-", ""), tries=2)
            except Exception:  # noqa: BLE001
                continue
            if x is None or x.empty:
                continue
            x["基金代码"] = x["基金代码"].astype(str).str.zfill(6)
            for _, y in x[x["基金代码"].isin(sh_codes)].iterrows():
                new.append({"date": d, "code": y["基金代码"], "shares": num(y["基金份额"]), "src": "sse"})
            time.sleep(0.5)
        print(f"  上交所 ETF 份额补 {len(set(n['date'] for n in new))} 天", flush=True)
        # 3) 深交所份额：当前值，记在最近交易日
        try:
            z = retry(ak.fund_etf_scale_szse, tries=2)
            z["基金代码"] = z["基金代码"].astype(str).str.zfill(6)
            sz = z[z["基金代码"].isin({c for c in codes if c.startswith("1")})]
            if tdays and len(sz):
                d = tdays[-1]
                prev = sh[sh["src"] == "szse"].sort_values("date").groupby("code")["shares"].last().to_dict() if len(sh) else {}
                changed = any(abs((num(y["基金份额"]) or 0) - (prev.get(y["基金代码"]) or -1)) > 0.5 for _, y in sz.iterrows())
                if changed or not prev:
                    for _, y in sz.iterrows():
                        new.append({"date": d, "code": y["基金代码"], "shares": num(y["基金份额"]), "src": "szse"})
                print(f"  深交所 ETF 份额 {len(sz)} 只（{'已记录' if changed or not prev else '与上次相同，未更新'}）", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"深交所 ETF 份额获取失败：{str(e)[:60]}")
        if new:
            sh = pd.concat([sh, pd.DataFrame(new)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
            sh.to_csv(sp, index=False)
    pxd = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame(columns=["date", "code", "close", "amount"])
    if sh.empty or pxd.empty:
        warn("A股 ETF：份额或行情数据为空")
        return None
    S = sh.pivot_table(index="date", columns="code", values="shares", aggfunc="last").sort_index()
    P = pxd.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    T = pxd.pivot_table(index="date", columns="code", values="amount", aggfunc="last").sort_index()
    dates = sorted(set(S.index) & set(P.index))
    S, P = S.reindex(dates), P.reindex(dates)
    # 份额变化 × 当日收盘价 ≈ 净申购（亿元）；缺失日不计
    F = (S.diff() * P) / 1e8
    rows = []
    for grp_name, lst in (("national", nt), ("hkcn", hkcn)):
        for x in lst:
            c = x["code"]
            if c not in S.columns:
                rows.append({**x, "group": grp_name, "shares": None})
                continue
            s = S[c].dropna()
            f = F[c].dropna() if c in F else pd.Series(dtype=float)
            pr = P[c].dropna() if c in P else pd.Series(dtype=float)
            tv = T[c].dropna() if c in T else pd.Series(dtype=float)
            rows.append({**x, "group": grp_name, "exch": "沪" if c.startswith(("5", "6")) else "深",
                         "shares": r(s.iloc[-1] / 1e8, 2) if len(s) else None,
                         "aum": r(s.iloc[-1] * pr.iloc[-1] / 1e8, 1) if len(s) and len(pr) else None,
                         "flow1": r(f.iloc[-1], 2) if len(f) else None,
                         "flow5": r(f.iloc[-5:].sum(), 2) if len(f) >= 5 else None,
                         "flow20": r(f.iloc[-20:].sum(), 2) if len(f) >= 20 else None,
                         "shchg20": r((s.iloc[-1] / s.iloc[-21] - 1) * 100, 2) if len(s) > 21 else None,
                         "ret5": r((pr.iloc[-1] / pr.iloc[-6] - 1) * 100, 1) if len(pr) > 6 else None,
                         "turn": r(tv.iloc[-1] / 1e8, 1) if len(tv) else None,
                         "turn_x": r(tv.iloc[-1] / tv.iloc[-21:-1].mean(), 2) if len(tv) > 21 else None,
                         "days": int(len(f)), "last": s.index[-1]})

    def group_series(lst, n=60):
        cs = [x["code"] for x in lst if x["code"] in F.columns]
        if not cs:
            return None
        sub = F[cs].iloc[-n:]
        by_idx = {}
        for x in lst:
            if x["code"] in sub.columns:
                by_idx.setdefault(x["index"], []).append(x["code"])
        tot = sub.sum(axis=1, min_count=1)
        cnt = sub.notna().sum(axis=1)
        return {"dates": list(sub.index), "total": [None if pd.isna(v) else round(float(v), 2) for v in tot],
                "coverage": [int(v) for v in cnt], "n": len(cs),
                "by_index": {k: [None if pd.isna(v) else round(float(v), 2) for v in sub[v_].sum(axis=1, min_count=1)]
                             for k, v_ in by_idx.items()}}

    nt_s = group_series(nt)
    sig = None
    if nt_s and nt_s["total"]:
        tot = pd.Series([v for v in nt_s["total"]], index=nt_s["dates"]).dropna()
        if len(tot) >= 10:
            avg20 = float(tot.iloc[-21:-1].mean()) if len(tot) > 20 else float(tot.iloc[:-1].mean())
            sd = float(tot.iloc[-61:-1].std()) if len(tot) > 10 else None
            big = []
            idx = None
            pidx = P.get("510300")
            for d, v in tot.items():
                if sd and abs(v - tot.mean()) > 2 * sd:
                    ch = None
                    if pidx is not None and d in pidx.index:
                        i = list(pidx.index).index(d)
                        if i > 0:
                            ch = r((pidx.iloc[i] / pidx.iloc[i - 1] - 1) * 100, 2)
                    big.append({"date": d, "flow": r(v, 1), "hs300_chg": ch})
            sig = {"today": r(tot.iloc[-1], 1), "date": tot.index[-1], "avg20": r(avg20, 1),
                   "z": r((tot.iloc[-1] - avg20) / sd, 2) if sd else None,
                   "sum5": r(tot.iloc[-5:].sum(), 1), "sum20": r(tot.iloc[-20:].sum(), 1), "big_days": big[-12:]}
    out = {"generated_at": now_str(), "rows": rows, "national": nt_s, "hkcn": group_series(hkcn), "signal": sig,
           "share_days": int(S.shape[0]), "warnings": WARN}
    write_json("etf_cn.json", out)
    return out


if __name__ == "__main__":
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    build_market_crowding(cfg)
    build_etf_cn(cfg)
