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
US_SECTOR = {"Information Technology": "信息技术", "Health Care": "医疗保健", "Financials": "金融", "Consumer Discretionary": "可选消费",
             "Consumer Staples": "必需消费", "Communication Services": "通信服务", "Industrials": "工业", "Energy": "能源",
             "Utilities": "公用事业", "Real Estate": "房地产", "Materials": "原材料"}
HIDE = {"未分类"}


def industry_block(amt, members=None, closes=None, ret_by_ind=None, max_days=500):
    """amt：日期 × 行业 的成交额（同一币种）。返回行业原始日度占比序列（%）和当前指标。"""
    amt = amt.sort_index()
    amt = amt.loc[:, (amt.sum() > 0)]
    # 去掉数据不全的日期（如某些行业当天还没发布），其余零星缺失按 0 处理
    amt = amt[amt.notna().sum(axis=1) >= max(1, int(amt.shape[1] * 0.8))].fillna(0).iloc[-max_days:]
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
            "chg20": r(cur - num(s20.iloc[-21]), 3) if cur is not None and len(s20.dropna()) > 21 and num(s20.iloc[-21]) is not None else None,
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


# ============================================================ A 股：申万一级行业指数
SW1 = {"801010": "农林牧渔", "801030": "基础化工", "801040": "钢铁", "801050": "有色金属", "801080": "电子",
       "801110": "家用电器", "801120": "食品饮料", "801130": "纺织服饰", "801140": "轻工制造", "801150": "医药生物",
       "801160": "公用事业", "801170": "交通运输", "801180": "房地产", "801200": "商贸零售", "801210": "社会服务",
       "801230": "综合", "801710": "建筑材料", "801720": "建筑装饰", "801730": "电力设备", "801740": "国防军工",
       "801750": "计算机", "801760": "传媒", "801770": "通信", "801780": "银行", "801790": "非银金融",
       "801880": "汽车", "801890": "机械设备", "801950": "煤炭", "801960": "石油石化", "801970": "环保", "801980": "美容护理"}


def ifind_mod():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import ifind as IF
    return IF if IF.enabled() else None


def sw_amount_yi(df):
    """成交额统一成亿元。iFinD 返回元，申万官网返回亿元，两者会在同一个文件里交替出现（iFinD 某天失败就走官网）；
    单个申万一级行业日成交额不会超过 1e6 亿元，也不会低于 1e6 元，所以按量级逐行判断。"""
    df = df.copy()
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    big = df["amount"] > 1e6
    df.loc[big, "amount"] = df.loc[big, "amount"] / 1e8
    return df


def build_a(cfg, budget):
    import akshare as ak
    t0 = time.time()
    p = MKT / "a_sw1.csv"
    old = pd.read_csv(p, dtype={"code": str}) if p.exists() else pd.DataFrame(columns=["date", "code", "name", "amount", "close"])
    rows, ok = [], 0
    IF = ifind_mod()
    src = "申万宏源研究"
    if IF:
        # 同花顺 iFinD：申万一级行业指数日线（当日更新，约 2 年历史）
        try:
            today = datetime.now(HKT).date()
            have = len(old) and old["date"].nunique() > 300 and "ifind" in set(old.get("src", pd.Series(dtype=str)).astype(str))
            start = (today - timedelta(days=20)) if have else (today - timedelta(days=760))
            h = IF.history([c + ".SL" for c in SW1], "close,amount", start, today)
            for _, x in h.iterrows():
                c = str(x["code"]).split(".")[0]
                if c in SW1 and num(x.get("amount")):
                    rows.append({"date": x["date"], "code": c, "name": SW1[c], "amount": num(x["amount"]), "close": num(x.get("close")), "src": "ifind"})
            ok = len(set(r_["code"] for r_ in rows))
            src = "同花顺 iFinD"
            print(f"  A股申万一级（iFinD）{ok} 个行业，{len(set(r_['date'] for r_ in rows))} 个交易日", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD 申万行情失败，改用申万官网：{str(e)[:60]}", flush=True)
            rows, ok = [], 0
    for code, name in ({} if rows else SW1).items():
        if time.time() - t0 > budget:
            break
        try:
            h = retry(ak.index_hist_sw, symbol=code, period="day", tries=2)
        except Exception as e:  # noqa: BLE001
            print(f"  申万 {code}: 失败 {str(e)[:60]}", flush=True)
            fails = locals().get("fails", 0) + 1
            if fails >= 3:
                print("  申万官网连续失败，本次跳过", flush=True)
                break
            continue
        if h is None or h.empty:
            continue
        ok += 1
        h = h.tail(520)
        for _, x in h.iterrows():
            rows.append({"date": str(x["日期"])[:10], "code": code, "name": name, "amount": num(x["成交额"]), "close": num(x["收盘"])})
        time.sleep(0.3)
    print(f"  A股申万一级行业 {len(SW1)} 个，更新 {ok} 个（{src}），用时 {time.time() - t0:.0f} 秒", flush=True)
    if rows:
        if src == "同花顺 iFinD" and len(old) and "ifind" not in set(old.get("src", pd.Series(dtype=str)).astype(str)):
            old = old.iloc[0:0]  # 首次切到 iFinD：整段历史用 iFinD 的，避免两个来源口径混在一起
        df = pd.concat([old, pd.DataFrame(rows)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
        df = sw_amount_yi(df)
        keep = sorted(df["date"].unique())[-520:]
        df = df[df["date"].isin(keep)]
        df.to_csv(p, index=False)
    else:
        df = sw_amount_yi(old) if len(old) else old
    if df.empty:
        return None
    amt = df.pivot_table(index="date", columns="name", values="amount", aggfunc="last")
    amt.index = pd.to_datetime(amt.index)
    # 统一成"元"：A股日成交额量级约 1e12 元
    med = float(amt.sum(axis=1).median() or 0)
    if med > 0:
        amt = amt * (10 ** round(math.log10(1e12 / med)))
    cl = df.pivot_table(index="date", columns="name", values="close", aggfunc="last")
    cl.index = pd.to_datetime(cl.index)
    ret = {c: r((cl[c].dropna().iloc[-1] / cl[c].dropna().iloc[-21] - 1) * 100, 1) for c in cl.columns if len(cl[c].dropna()) > 21}
    blk = industry_block(amt, ret_by_ind=ret)
    blk["unit"] = "亿元"
    blk["coverage"] = f"申万一级行业（31 个，覆盖全部 A 股；数据：{src}）"
    # 涨跌家数：快照逐日积累
    bp = MKT / "a_breadth.csv"
    bh = pd.read_csv(bp) if bp.exists() else pd.DataFrame(columns=["date", "up", "down"])
    try:
        lg = retry(ak.stock_market_activity_legu, tries=2)
        kv = dict(zip(lg["item"].astype(str), lg["value"]))
        up, dn = num(kv.get("上涨")), num(kv.get("下跌"))
        d = str(kv.get("统计日期") or "")[:10] or blk["dates"][-1]
        if up and dn:
            bh = pd.concat([bh, pd.DataFrame([{"date": d, "up": up, "down": dn}])]).drop_duplicates("date", keep="last")
            bh.to_csv(bp, index=False)
    except Exception as e:  # noqa: BLE001
        print(f"  A股涨跌家数获取失败：{str(e)[:60]}", flush=True)
    if len(bh):
        bh = bh.sort_values("date")
        bh["pct_up"] = bh["up"] / (bh["up"] + bh["down"]) * 100
        blk["breadth"] = {"label": "上涨家数占比", "cur": r(bh["pct_up"].iloc[-1], 1), "days": len(bh),
                          "pct": pctile(bh["pct_up"], num(bh["pct_up"].iloc[-1])),
                          "dates": bh["date"].tolist()[-250:], "values": [round(float(v), 1) for v in bh["pct_up"].iloc[-250:]]}
    blk["index"] = a_index_info(IF)
    m = a_margin(IF)
    if m:
        blk["margin"] = m
    return blk


def a_margin(IF):
    """A 股融资余额（亿元），逐日序列。
    优先用 data/margin.json（东方财富全市场合计，shortmargin.py 生成）。iFinD 的 ths_margin_trading_balance_index
    是指数「成分股」口径（深证成指只含 500 只），比全市场少约 5000 亿，只在 margin.json 缺失时备用。"""
    try:
        mj = json.load(open(MKT.parent / "margin.json", encoding="utf-8"))["market"]
        tot = pd.Series(mj["fin_s"], index=mj["dates"], dtype=float).dropna().sort_index()
        if len(tot) > 20:
            cur = float(tot.iloc[-1])
            print(f"  A股融资余额（margin.json 全市场）{len(tot)} 个交易日", flush=True)
            return {"cur": r(cur, 0), "chg20": r(cur - tot.iloc[-21], 0) if len(tot) > 21 else None,
                    "chg5": r(cur - tot.iloc[-6], 0) if len(tot) > 6 else None, "pct": pctile(tot.iloc[-500:], cur),
                    "date": tot.index[-1], "dates": list(tot.index[-250:]), "values": [round(float(v), 0) for v in tot.iloc[-250:]]}
    except Exception as e:  # noqa: BLE001
        print(f"  margin.json 读取失败，改用 iFinD：{str(e)[:60]}", flush=True)
    p = MKT / "a_margin.csv"
    old = pd.read_csv(p) if p.exists() else pd.DataFrame(columns=["date", "code", "v"])
    today = datetime.now(HKT).date()
    start = today - timedelta(days=20 if len(old) > 300 else 760)
    try:
        s_ = IF.series(["000001.SH", "399001.SZ"], "ths_margin_trading_balance_index", start, today)
        s_["v"] = pd.to_numeric(s_["ths_margin_trading_balance_index"], errors="coerce")
        new = s_.dropna(subset=["v"])[["date", "code", "v"]]
        if len(new):
            old = pd.concat([old, new], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
            old.to_csv(p, index=False)
    except Exception as e:  # noqa: BLE001
        print(f"  iFinD 融资余额失败：{str(e)[:60]}", flush=True)
    if old.empty:
        return None
    w = old.pivot_table(index="date", columns="code", values="v", aggfunc="last").sort_index().dropna()
    if w.empty:
        return None
    tot = w.sum(axis=1)
    med = float(tot.median())
    tot = tot * (10 ** round(math.log10(2e12 / med))) / 1e8 if med > 0 else tot  # 统一成亿元（两市融资余额约 2 万亿元量级）
    cur = float(tot.iloc[-1])
    print(f"  A股融资余额（iFinD）{len(tot)} 个交易日", flush=True)
    return {"cur": r(cur, 0), "chg20": r(cur - tot.iloc[-21], 0) if len(tot) > 21 else None,
            "chg5": r(cur - tot.iloc[-6], 0) if len(tot) > 6 else None, "pct": pctile(tot.iloc[-500:], cur),
            "date": tot.index[-1], "dates": list(tot.index[-250:]), "values": [round(float(v), 0) for v in tot.iloc[-250:]]}


def a_index_info(IF):
    names = {"沪深300": "000300.SH", "上证指数": "000001.SH", "创业板指": "399006.SZ"}
    if IF:
        try:
            today = datetime.now(HKT).date()
            h = IF.history(list(names.values()), "close", today - timedelta(days=400), today)
            out = {}
            for nm, code in names.items():
                c = pd.to_numeric(h[h["code"] == code].sort_values("date")["close"], errors="coerce").dropna()
                d = h[h["code"] == code].sort_values("date")["date"].tolist()
                if len(c) < 30:
                    continue
                out[nm] = {"code": code, "last": r(c.iloc[-1], 2), "ret5": r((c.iloc[-1] / c.iloc[-6] - 1) * 100, 1),
                           "ret20": r((c.iloc[-1] / c.iloc[-21] - 1) * 100, 1),
                           "ret60": r((c.iloc[-1] / c.iloc[-61] - 1) * 100, 1) if len(c) > 61 else None,
                           "dates": d[-250:], "values": [round(float(v), 2) for v in c.iloc[-250:]]}
            if out:
                return out
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD 指数行情失败：{str(e)[:60]}", flush=True)
    return index_info({"沪深300": "000300.SS", "上证指数": "000001.SS", "创业板指": "399006.SZ"})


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
            # 全部港股通标的（东方财富数据中心），约 550 只，覆盖港股大部分成交
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import modules as MD
            got = {}
            for k in range(1, 10):
                d = (today - timedelta(days=k)).isoformat()
                try:
                    got = MD.market_wide_holdings(d)
                except Exception:  # noqa: BLE001
                    got = {}
                if got:
                    break
            if not got:
                raise RuntimeError("港股通标的列表获取失败")
            codes = list(got.keys())
            mine = [str(s["hk_code"]).zfill(5) for s in cfg["stocks"] if s.get("hk_code")]
            codes = list(dict.fromkeys(codes + mine))
            tickers = {c: f"{int(c):04d}.HK" for c in codes}
            names = {c: (got.get(c) or {}).get("name") for c in codes}
            uni = {"date": today.isoformat(), "tickers": tickers, "names": names, "industry": uni.get("industry") or {}}
        else:
            # 标普 500 成分股及 GICS 行业（Wikipedia）
            import io
            import requests
            html = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
                                headers={"User-Agent": "Mozilla/5.0"}, timeout=30).text
            t = pd.read_html(io.StringIO(html))[0]
            t["Symbol"] = t["Symbol"].astype(str)
            tickers = {sym: sym.replace(".", "-") for sym in t["Symbol"]}
            names = dict(zip(t["Symbol"], t["Security"]))
            ind = {sym: US_SECTOR.get(sec, sec) for sym, sec in zip(t["Symbol"], t["GICS Sector"])}
            uni = {"date": today.isoformat(), "tickers": tickers, "names": names, "industry": ind}
        print(f"  {mkt.upper()} 股票池重选 {len(uni['tickers'])} 只", flush=True)
    # 港股行业：东方财富 F10 所属行业（缓存，逐次补齐）
    ind = uni.setdefault("industry", {})
    need = [c for c in uni["tickers"] if c not in ind] if mkt == "hk" else []
    if need:
        lim = int(mc.get("industry_lookup_per_run", 300))

        def look(c):
            try:
                d = retry(ak.stock_hk_company_profile_em, symbol=c, tries=2)
                return c, (str(d["所属行业"].iloc[0]) if len(d) and "所属行业" in d else "")
            except Exception:  # noqa: BLE001
                return c, None

        got = 0
        with ThreadPoolExecutor(max_workers=3) as ex:
            for fut in as_completed([ex.submit(look, c) for c in need[:lim]]):
                c, v = fut.result()
                if v is not None:
                    ind[c] = v or "其他"
                    got += 1
        print(f"  HK 行业分类新增 {got} 只（待查 {max(0, len(need) - lim)}）", flush=True)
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
    A_ind = A.T.groupby(grp).sum(min_count=1).T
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
    blk["coverage"] = (f"全部港股通标的 {len(uni['tickers'])} 只（含自选股），行业按东方财富港股 F10 所属行业" if mkt == "hk"
                       else f"标普 500 成分股 {len(uni['tickers'])} 只，行业按 GICS 一级行业")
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
             "breadth": (blk.get("breadth") or {}).get("pct"), "margin": (blk.get("margin") or {}).get("pct")}
    v = [x for x in parts.values() if x is not None]
    return {"score": round(float(np.mean(v))) if v else None, **parts}


def build_market_crowding(cfg):
    print("== 全市场拥挤度", flush=True)
    MKT.mkdir(exist_ok=True)
    if OFFLINE:
        return None
    out = {"generated_at": now_str(), "markets": {}}
    prev = load_json(DATA / "market_crowding.json", {}).get("markets", {})
    today_s = datetime.now(HKT).strftime("%Y-%m-%d")
    for key, label, fn in (("A", "A股", lambda: build_a(cfg, 240)), ("HK", "港股", lambda: build_universe_market(cfg, "hk", 300)),
                           ("US", "美股", lambda: build_universe_market(cfg, "us", 300))):
        if key in ("HK", "US") and (prev.get(key) or {}).get("run_date") == today_s:
            out["markets"][key] = prev[key]  # 港股 / 美股要下载上千只股票的行情，一天算一次
            print(f"  {label}拥挤度今天已算过，复用", flush=True)
            continue
        try:
            blk = fn()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{label}拥挤度失败：{e}")
            blk = None
        if blk:
            blk["run_date"] = today_s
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
    IF = None if OFFLINE else ifind_mod()
    if IF:
        try:
            today = datetime.now(HKT).date()
            icode = {c: c + (".SH" if c.startswith(("5", "6")) else ".SZ") for c in codes}
            inv = {v: k for k, v in icode.items()}
            fresh = len(sh) and "ifind" in set(sh["src"].astype(str))
            start = today - timedelta(days=15 if fresh else 260)
            s_ = IF.series(list(icode.values()), "ths_fund_shares_fund", start, today)
            px_ = IF.history(list(icode.values()), "close,amount", today - timedelta(days=260 if not fresh else 15), today)
            vals = pd.to_numeric(s_["ths_fund_shares_fund"], errors="coerce")
            med = float(vals.dropna().median() or 0)
            mult = 1e8 if 0 < med < 1e5 else (1e4 if 0 < med < 1e9 else 1)  # 统一成"份"
            new = [{"date": x["date"], "code": inv.get(x["code"], x["code"]), "shares": v * mult, "src": "ifind"}
                   for (_, x), v in zip(s_.iterrows(), vals) if not pd.isna(v)]
            if new:
                base = sh[sh["src"].astype(str) == "ifind"] if fresh else sh.iloc[0:0]  # 首次切换：份额历史整段换成 iFinD
                sh = pd.concat([base, pd.DataFrame(new)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
                sh.to_csv(sp, index=False)
            prow = [{"date": x["date"], "code": inv.get(x["code"], x["code"]), "close": num(x.get("close")), "amount": num(x.get("amount"))}
                    for _, x in px_.iterrows() if num(x.get("close"))]
            if prow:
                oldp = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame()
                pd.concat([oldp, pd.DataFrame(prow)], ignore_index=True).drop_duplicates(["date", "code"], keep="last").to_csv(pp, index=False)
            print(f"  ETF 份额与行情（iFinD）：{len(set(n['code'] for n in new))} 只 ETF、{len(set(n['date'] for n in new))} 个交易日", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD ETF 数据失败，改用交易所数据：{str(e)[:60]}", flush=True)
            IF = None
    if not OFFLINE and not IF:
        import akshare as ak
        t0 = time.time()
        today = datetime.now(HKT).date()
        # 1) 行情（Yahoo Finance：沪市 .SS、深市 .SZ）
        ymap = {c: c + (".SS" if c.startswith(("5", "6")) else ".SZ") for c in codes}
        C_, A_ = yf_matrix(list(ymap.values()), "1y")
        px_rows = []
        if C_ is not None:
            inv = {v: k for k, v in ymap.items()}
            for t in C_.columns:
                for d, v in C_[t].dropna().items():
                    px_rows.append({"date": d.strftime("%Y-%m-%d"), "code": inv[t], "close": float(v),
                                    "amount": num(A_[t].get(d))})
        if px_rows:
            old = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame()
            pxd = pd.concat([old, pd.DataFrame(px_rows)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
            pxd.to_csv(pp, index=False)
        pxd = pd.read_csv(pp, dtype={"code": str}) if pp.exists() else pd.DataFrame()
        tdays = sorted(pxd[pxd["code"] == "510300"]["date"].unique()) if len(pxd) else []
        print(f"  ETF 行情 {pxd['code'].nunique() if len(pxd) else 0} 只，交易日 {len(tdays)} 天", flush=True)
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
    while len(S) > 2:
        a_, b_ = S.iloc[-1], S.iloc[-2]
        m_ = a_.notna() & b_.notna()
        if m_.sum() and (a_[m_] == b_[m_]).all():
            S, P = S.iloc[:-1], P.iloc[:-1]  # 当天份额还没公布
        else:
            break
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
