#!/usr/bin/env python3
"""资金面 · 港股卖空 与 A股融资融券。

港股卖空（data/hk_short.json）
  - 港交所每日《市场报价》（dayquot/dYYMMDDe.htm）的"SHORT SELLING TURNOVER - DAILY REPORT"段：
    每只股票当天的卖空股数 / 金额和总成交股数 / 金额，以及全市场卖空金额与总成交额。
    文件约 20MB，卖空段在末尾，只用 Range 请求取最后约 1.5MB。港交所只保留最近几个月的文件，历史逐日积累。
  - 证监会每周《淡仓申报汇总》（Short_Position_Reporting_Aggregated_Data_YYYYMMDD.csv）：每只股票的淡仓股数与金额。
A股融资融券（data/margin.json）
  - 东方财富数据中心（数据来自沪深北交易所）：两市合计历史、分市场、行业 / 概念板块、个股明细。
    深交所官网对 GitHub 的 IP 不通，所以没有直接用交易所官网。

日志只打印数量和日期。
"""
import io
import json
import math
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
WARN = []


def warn(m):
    WARN.append(m)
    print("  ! " + m, flush=True)


def r(v, d=2):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else round(v, d)


def pctile(s, v):
    s = pd.to_numeric(pd.Series(s), errors="coerce").dropna()
    if len(s) < 20 or v is None:
        return None
    return round(float((s <= v).mean() * 100), 0)


def load_json(p, d):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return d


def dump(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def num(s):
    return float(str(s).replace(",", ""))


# =====================================================================
# 港股卖空
# =====================================================================
DAYQ = "https://www.hkex.com.hk/eng/stat/smstat/dayquot/d{:%y%m%d}e.htm"
SS_ROW = re.compile(r"^\s*([%*#@+]?)\s*(\d{1,5})\s+(.+?)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s*$")


def is_etp(code):
    c = int(code)
    # 7700–7799：单只股票杠杆及反向产品（如 07709 南方两倍做多海力士），也不算个股
    return any(a <= c <= b for a, b in ((2800, 2849), (3000, 3199), (3400, 3499), (7200, 7399), (7500, 7599), (7700, 7799),
                                         (9000, 9199), (9800, 9849)))


def fetch_dayquot(d):
    """返回 (market_dict, stocks_df)；文件不存在返回 None。"""
    url = DAYQ.format(d)
    text = None
    for tail in (1_500_000, 5_000_000):
        resp = requests.get(url, headers={**UA, "Range": f"bytes=-{tail}"}, timeout=60)
        if resp.status_code == 404:
            return None
        if resp.status_code not in (200, 206):
            raise RuntimeError(f"HTTP {resp.status_code}")
        t = resp.content.decode("latin-1")
        if "SHORT SELLING TURNOVER - DAILY REPORT" in t:
            text = t
            break
        if resp.status_code == 200:  # 已经是全文
            break
    if text is None:
        return None
    text = re.sub(r"<[^>]+>", " ", text).replace("&amp;", "&").replace("\r", "")
    i = text.find("SHORT SELLING TURNOVER - DAILY REPORT")
    j = text.find("PREVIOUS DAY'S ADJUSTED SHORT SELLING TURNOVER", i)
    sec = text[i:j if j > 0 else None]
    rows = []
    for line in sec.split("\n"):
        m = SS_ROW.match(line)
        if not m or m.group(1) == "%":  # % = 非港元交易（人民币柜台）
            continue
        rows.append({"code": m.group(2).zfill(5), "name": m.group(3).strip(), "ss_sh": num(m.group(4)),
                     "ss_hkd": num(m.group(5)), "tv_sh": num(m.group(6)), "tv_hkd": num(m.group(7))})
    if not rows:
        return None
    df = pd.DataFrame(rows).drop_duplicates("code", keep="last")
    mk = {}
    m = re.search(r"Total market turnover\s*:\s*HKD\s*([\d,]+)", sec)
    if m:
        mk["mkt_tv"] = num(m.group(1))
    a = sec.find("(A) Short Selling of Designated Securities (excluding ETP)")
    if a > 0:
        b = sec.find("Total market turnover", a)
        m = re.search(r"Total Value \(\$\)\s*:\s*HKD\s*([\d,]+)", sec[a:b if b > a else a + 400])
        if m:
            mk["ss_pub"] = num(m.group(1))
    stocks = df[~df["code"].map(is_etp)]
    mk["ss_calc"] = float(stocks["ss_hkd"].sum())
    mk["ss_etp"] = float(df[df["code"].map(is_etp)]["ss_hkd"].sum())
    mk["n"] = int(len(df))
    return mk, df


def trading_days_back(n_days):
    today = datetime.now(HKT).date()
    out = []
    for k in range(n_days):
        d = today - timedelta(days=k)
        if d.weekday() < 5:
            out.append(d)
    return out


def hk_watch(cfg):
    out = {}
    for s in cfg.get("stocks", []):
        if s.get("hk_code"):
            out[str(s["hk_code"]).zfill(5)] = {"name": s["name"], "sector": s.get("sector"), "sub": s.get("sub"), "yahoo": s["code"]}
    for s in (cfg.get("hk_short") or {}).get("extra", []) or []:
        out.setdefault(str(s["hk_code"]).zfill(5), {"name": s["name"], "sector": s.get("sector", "其他"), "sub": s.get("sub"), "yahoo": s.get("code")})
    return out


def update_dayquot(watch, univ):
    """逐日补齐港交所日报：全市场、自选股、行业汇总；最新一天的横截面另存。"""
    p_m, p_s, p_i = MKT / "hk_short_mkt.csv", MKT / "hk_short_stock.csv", MKT / "hk_short_ind.csv"
    p_state = MKT / "hk_short_state.json"
    M = pd.read_csv(p_m, dtype={"date": str}) if p_m.exists() else pd.DataFrame(columns=["date"])
    S = pd.read_csv(p_s, dtype={"date": str, "code": str}) if p_s.exists() else pd.DataFrame(columns=["date", "code"])
    I = pd.read_csv(p_i, dtype={"date": str}) if p_i.exists() else pd.DataFrame(columns=["date", "industry"])
    state = load_json(p_state, {"missing": []})
    missing = set(state.get("missing", []))
    have = set(M["date"].astype(str)) if len(M) else set()
    today = datetime.now(HKT).date()
    todo = [d for d in trading_days_back(400) if d.isoformat() not in have and d.isoformat() not in missing]
    # 新的日期优先，然后往回补历史；单次最多 45 个文件、4 分钟
    t0, got, miss, latest = time.time(), 0, 0, None
    ind_map = univ.get("industry", {})
    cn_names = univ.get("names", {})
    new_m, new_s, new_i = [], [], []
    consecutive_404 = 0
    for d in todo[:80]:
        if got >= 45 or time.time() - t0 > 240:
            break
        try:
            res = fetch_dayquot(d)
        except Exception as e:  # noqa: BLE001
            print(f"  港交所日报 {d} 失败：{str(e)[:60]}", flush=True)
            continue
        if res is None:
            miss += 1
            if (today - d).days > 4:
                missing.add(d.isoformat())
                consecutive_404 += 1
            if consecutive_404 >= 12:  # 连续十几个交易日没有文件：已超出港交所保留期
                break
            continue
        consecutive_404 = 0
        got += 1
        mk, df = res
        ds = d.isoformat()
        ss = mk.get("ss_pub") or mk.get("ss_calc")
        new_m.append({"date": ds, "ss_hkd": ss, "ss_etp": mk.get("ss_etp"), "mkt_tv": mk.get("mkt_tv"),
                      "ratio": (ss / mk["mkt_tv"] * 100) if mk.get("mkt_tv") else None, "n": mk.get("n")})
        w = df[df["code"].isin(watch.keys())].copy()
        w["date"] = ds
        new_s.append(w[["date", "code", "ss_sh", "ss_hkd", "tv_sh", "tv_hkd"]])
        st = df[~df["code"].map(is_etp)].copy()
        st["industry"] = st["code"].map(ind_map)
        g = st.dropna(subset=["industry"]).groupby("industry")[["ss_hkd", "tv_hkd"]].sum().reset_index()
        g["date"] = ds
        new_i.append(g)
        if latest is None or ds > latest[0]:
            latest = (ds, df)
    if new_m:
        M = pd.concat([M, pd.DataFrame(new_m)], ignore_index=True).drop_duplicates("date", keep="last").sort_values("date")
        M.to_csv(p_m, index=False)
    if new_s:
        S = pd.concat([S] + new_s, ignore_index=True).drop_duplicates(["date", "code"], keep="last").sort_values(["code", "date"])
        S.to_csv(p_s, index=False)
    if new_i:
        I = pd.concat([I] + new_i, ignore_index=True).drop_duplicates(["date", "industry"], keep="last").sort_values(["date", "industry"])
        I.to_csv(p_i, index=False)
    state["missing"] = sorted(missing)[-400:]
    p_state.write_text(json.dumps(state), encoding="utf-8")
    # 最新一天横截面：只在拿到新文件时更新，否则用上次保存的
    p_x = MKT / "hk_short_latest.json"
    if latest is not None and (not M.empty and latest[0] == M["date"].max()):
        df = latest[1]
        x = df[(~df["code"].map(is_etp)) & (df["tv_hkd"] >= 1e8)].copy()
        x["ratio"] = x["ss_hkd"] / x["tv_hkd"] * 100
        x["cn"] = x["code"].map(cn_names)
        x["industry"] = x["code"].map(ind_map)
        top = x.sort_values("ratio", ascending=False).head(40)
        p_x.write_text(json.dumps({"date": latest[0], "rows": [
            {"code": rr.code, "name": rr.cn if isinstance(rr.cn, str) else rr.name.title(), "industry": rr.industry if isinstance(rr.industry, str) else None,
             "ratio": r(rr.ratio, 1), "ss": r(rr.ss_hkd / 1e8, 2), "tv": r(rr.tv_hkd / 1e8, 2)} for rr in top.itertuples()]},
            ensure_ascii=False), encoding="utf-8")
    print(f"  港交所日报：本次新增 {got} 天，无文件 {miss} 天，累计 {len(M)} 天", flush=True)
    return M, S, I, load_json(p_x, {})


SFC = "https://www.sfc.hk/-/media/EN/pdf/spr/{:%Y/%m/%d}/Short_Position_Reporting_Aggregated_Data_{:%Y%m%d}.csv"


def fetch_sfc(d):
    resp = requests.get(SFC.format(d, d), headers=UA, timeout=40)
    if resp.status_code != 200 or not resp.text.lstrip().startswith("Date,"):
        return None
    df = pd.read_csv(io.StringIO(resp.text))
    df.columns = ["date", "code", "name", "sh", "hkd"]
    df["code"] = df["code"].astype(str).str.zfill(5)
    df["date"] = d.isoformat()
    df["sh"] = pd.to_numeric(df["sh"], errors="coerce")
    df["hkd"] = pd.to_numeric(df["hkd"], errors="coerce")
    return df


def update_sfc(watch, univ):
    """证监会每周淡仓：全市场合计、自选股逐周；最近两周的全市场明细用来排行。"""
    p_t, p_s, p_st = MKT / "sfc_short_total.csv", MKT / "sfc_short_stock.csv", MKT / "sfc_short_state.json"
    T = pd.read_csv(p_t, dtype={"date": str}) if p_t.exists() else pd.DataFrame(columns=["date", "hkd", "n"])
    S = pd.read_csv(p_s, dtype={"date": str, "code": str}) if p_s.exists() else pd.DataFrame(columns=["date", "code", "sh", "hkd"])
    state = load_json(p_st, {"missing": []})
    missing = set(state.get("missing", []))
    have = set(T["date"].astype(str))
    today = datetime.now(HKT).date()
    fri = today - timedelta(days=(today.weekday() - 4) % 7)
    weeks = [fri - timedelta(days=7 * k) for k in range(60)]
    t0, got, frames = time.time(), 0, {}
    for f in weeks:
        if got >= 30 or time.time() - t0 > 150:
            break
        if any((f - timedelta(days=k)).isoformat() in have for k in range(5)):
            continue
        if f.isoformat() in missing:
            continue
        df = None
        for k in range(5):  # 周五休市就往前找
            d = f - timedelta(days=k)
            try:
                df = fetch_sfc(d)
            except Exception as e:  # noqa: BLE001
                print(f"  证监会淡仓 {d} 失败：{str(e)[:60]}", flush=True)
                df = None
            if df is not None:
                break
        if df is None:
            if (today - f).days > 14:  # 证监会约晚一周公布
                missing.add(f.isoformat())
            continue
        got += 1
        frames[df["date"].iloc[0]] = df
        T = pd.concat([T, pd.DataFrame([{"date": df["date"].iloc[0], "hkd": float(df["hkd"].sum()), "n": int(len(df))}])], ignore_index=True)
        S = pd.concat([S, df[df["code"].isin(watch.keys())][["date", "code", "sh", "hkd"]]], ignore_index=True)
    T = T.drop_duplicates("date", keep="last").sort_values("date")
    S = S.drop_duplicates(["date", "code"], keep="last").sort_values(["code", "date"])
    if got:
        T.to_csv(p_t, index=False)
        S.to_csv(p_s, index=False)
    state["missing"] = sorted(missing)
    p_st.write_text(json.dumps(state), encoding="utf-8")
    print(f"  证监会淡仓：本次新增 {got} 周，累计 {len(T)} 周", flush=True)
    # 最近两周全市场明细 → 排行（缓存，避免每次都下载）
    p_x = MKT / "sfc_short_latest.json"
    X = load_json(p_x, {})
    dates = list(T["date"].tail(2))
    if len(dates) == 2 and X.get("date") != dates[-1]:
        try:
            cur = frames.get(dates[-1]) if dates[-1] in frames else fetch_sfc(date.fromisoformat(dates[-1]))
            prv = frames.get(dates[-2]) if dates[-2] in frames else fetch_sfc(date.fromisoformat(dates[-2]))
            if cur is not None and prv is not None:
                m = cur.merge(prv[["code", "sh", "hkd"]], on="code", how="left", suffixes=("", "_p"))
                m["chg_sh"] = (m["sh"] / m["sh_p"] - 1) * 100
                m["chg_hkd"] = m["hkd"] - m["hkd_p"].fillna(0)
                m["cn"] = m["code"].map(univ.get("names", {}))
                m["industry"] = m["code"].map(univ.get("industry", {}))

                def rows(df):
                    return [{"code": x.code, "name": x.cn if isinstance(x.cn, str) else str(x.name).title(),
                             "industry": x.industry if isinstance(x.industry, str) else None,
                             "hkd": r(x.hkd / 1e8, 2), "chg_hkd": r(x.chg_hkd / 1e8, 2), "chg_sh": r(x.chg_sh, 1)} for x in df.itertuples()]
                m = m[~m["code"].map(is_etp)]  # ETF 不进排行
                big = m[m["hkd"] >= 1e8]
                X = {"date": dates[-1], "prev": dates[-2],
                     "top": rows(m.sort_values("hkd", ascending=False).head(30)),
                     "up": rows(big.sort_values("chg_hkd", ascending=False).head(20)),
                     "down": rows(big.sort_values("chg_hkd").head(20))}
                p_x.write_text(json.dumps(X, ensure_ascii=False), encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            print(f"  证监会淡仓排行失败：{str(e)[:60]}", flush=True)
    return T, S, X


def build_hk_short(cfg):
    watch = hk_watch(cfg)
    univ = load_json(MKT / "hk_universe.json", {})
    M, S, I, X = update_dayquot(watch, univ)
    T, W, SX = update_sfc(watch, univ)
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "market": None, "stocks": [], "industry": [],
           "top_ratio": X, "sfc": {"total": None, "rank": SX}}
    if len(M):
        M = M.sort_values("date")
        rt = pd.to_numeric(M["ratio"], errors="coerce")
        cur = r(rt.iloc[-1], 1)
        out["market"] = {"date": M["date"].iloc[-1], "ratio": cur, "ma5": r(rt.tail(5).mean(), 1), "ma20": r(rt.tail(20).mean(), 1),
                         "ma60": r(rt.tail(60).mean(), 1), "pct": pctile(rt, cur), "days": int(len(M)),
                         "ss": r(M["ss_hkd"].iloc[-1] / 1e8, 1), "tv": r(M["mkt_tv"].iloc[-1] / 1e8, 0),
                         "dates": list(M["date"]), "ratio_s": [r(v, 2) for v in rt],
                         "ss_s": [r(v / 1e8, 1) for v in M["ss_hkd"]], "tv_s": [r(v / 1e8, 0) for v in M["mkt_tv"]]}
    if len(T):
        out["sfc"]["total"] = {"date": T["date"].iloc[-1], "hkd": r(T["hkd"].iloc[-1] / 1e8, 0),
                               "chg": r((T["hkd"].iloc[-1] - T["hkd"].iloc[-2]) / 1e8, 0) if len(T) > 1 else None,
                               "chg4": r((T["hkd"].iloc[-1] - T["hkd"].iloc[-5]) / 1e8, 0) if len(T) > 4 else None,
                               "dates": list(T["date"]), "values": [r(v / 1e8, 0) for v in T["hkd"]]}
    # 行业：最新一天与近 20 日
    if len(I):
        dts = sorted(I["date"].unique())
        last, last20 = dts[-1], dts[-20:]
        g1 = I[I["date"] == last].set_index("industry")
        g20 = I[I["date"].isin(last20)].groupby("industry")[["ss_hkd", "tv_hkd"]].sum()
        g60 = I[I["date"].isin(dts[-60:])].groupby("industry")[["ss_hkd", "tv_hkd"]].sum()
        for ind in g20.index:
            if g20.loc[ind, "tv_hkd"] < 20e8:
                continue
            out["industry"].append({"name": ind,
                                    "ratio": r(g1.loc[ind, "ss_hkd"] / g1.loc[ind, "tv_hkd"] * 100, 1) if ind in g1.index and g1.loc[ind, "tv_hkd"] else None,
                                    "r20": r(g20.loc[ind, "ss_hkd"] / g20.loc[ind, "tv_hkd"] * 100, 1),
                                    "r60": r(g60.loc[ind, "ss_hkd"] / g60.loc[ind, "tv_hkd"] * 100, 1) if ind in g60.index else None,
                                    "tv20": r(g20.loc[ind, "tv_hkd"] / 1e8 / len(last20), 1)})
    # 自选股
    for code, info in watch.items():
        s = S[S["code"] == code].sort_values("date") if len(S) else pd.DataFrame()
        w = W[W["code"] == code].sort_values("date") if len(W) else pd.DataFrame()
        row = {"code": code, "name": info["name"], "sector": info.get("sector"), "sub": info.get("sub")}
        if len(s):
            rt = (s["ss_hkd"] / s["tv_hkd"].where(s["tv_hkd"] > 0) * 100)
            cur = r(rt.iloc[-1], 1)
            row.update({"date": s["date"].iloc[-1], "ratio": cur, "ma5": r(rt.tail(5).mean(), 1), "ma20": r(rt.tail(20).mean(), 1),
                        "ma60": r(rt.tail(60).mean(), 1), "pct": pctile(rt, r(rt.tail(5).mean(), 2)), "days": int(len(s)),
                        "ss": r(s["ss_hkd"].iloc[-1] / 1e8, 2),
                        "s_dates": list(s["date"]), "s_ratio": [r(v, 1) for v in rt]})
            vol20 = s["tv_sh"].tail(20).mean()
        else:
            vol20 = None
        if len(w):
            row.update({"sfc_date": w["date"].iloc[-1], "sfc_hkd": r(w["hkd"].iloc[-1] / 1e8, 2),
                        "sfc_chg": r((w["sh"].iloc[-1] / w["sh"].iloc[-2] - 1) * 100, 1) if len(w) > 1 and w["sh"].iloc[-2] else None,
                        "sfc_chg4": r((w["sh"].iloc[-1] / w["sh"].iloc[-5] - 1) * 100, 1) if len(w) > 4 and w["sh"].iloc[-5] else None,
                        "dtc": r(w["sh"].iloc[-1] / vol20, 1) if vol20 else None,
                        "w_dates": list(w["date"]), "w_hkd": [r(v / 1e8, 2) for v in w["hkd"]]})
        if len(s) or len(w):
            out["stocks"].append(row)
    dump("hk_short.json", out)
    print(f"  港股卖空：自选股 {len(out['stocks'])} 只，行业 {len(out['industry'])} 个", flush=True)


# =====================================================================
# A股融资融券（东方财富数据中心）
# =====================================================================
EM = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def em(report, filt="", sort="", sort_type=-1, columns="ALL", page_size=500, max_pages=20):
    out = []
    for p in range(1, max_pages + 1):
        params = {"reportName": report, "columns": columns, "source": "WEB", "client": "WEB",
                  "pageSize": page_size, "pageNumber": p}
        if filt:
            params["filter"] = filt
        if sort:
            params["sortColumns"], params["sortTypes"] = sort, sort_type
        j = None
        for k in range(3):
            try:
                j = requests.get(EM, params=params, headers=UA, timeout=30).json()
                break
            except Exception:  # noqa: BLE001
                time.sleep(2 + 2 * k)
        if j is None:
            raise RuntimeError(f"{report} 请求失败")
        res = j.get("result") or {}
        data = res.get("data") or []
        out.extend(data)
        if p >= (res.get("pages") or 1) or not data:
            break
    return pd.DataFrame(out)


GENERIC_CONCEPT = re.compile(
    r"融资融券|基金|MSCI|沪股通|深股通|港股通|大盘|中盘|小盘|微盘|HS300|上证|深证|中证|创业板|科创|富时|标普|机构|百元股|"
    r"预增|预减|预亏|预盈|扭亏|中报|年报|三季报|一季报|破净|低价|低市盈率|高送转|AH股|GDR|QFII|社保|养老金|证金|汇金|"
    r"央企|国企|ST|次新|注册制|股权激励|股权转让|茅指数|宁组合|核心资产|红利|价值|成长|举牌|参股|分拆|并购|重组|"
    r"昨日|最近|专精特新|北交所|同花顺|东方财富|长江三角|京津冀|粤港澳|成渝|西部|东北|一带一路|自贸区|雄安|稀缺资源|贬值受益|节能环保|风格|权重股|回购|市净率|股东户数|金股|增持|减持|高股息|破发|龙头股|白马")


def yi(v, d=1):
    return r(v / 1e8, d) if v is not None and not pd.isna(v) else None


def build_margin(cfg):
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M")}
    # ---- 市场合计（近 3 年）
    H = em("RPTA_RZRQ_LSHJ", sort="DIM_DATE", page_size=500, max_pages=2)
    H["date"] = H["DIM_DATE"].str[:10]
    H = H.sort_values("date").reset_index(drop=True)
    for c in ("RZYE", "RQYE", "RZRQYE", "RZMRE", "RZJME", "LTSZ", "RZYEZB", "NEW"):
        H[c] = pd.to_numeric(H[c], errors="coerce")
    H["RZJME"] = H["RZJME"].where(H["RZJME"].notna(), H["RZYE"].diff())
    dts = list(H["date"])
    last = H.iloc[-1]
    cur = float(last["RZRQYE"])
    out["market"] = {
        "date": last["date"], "total": yi(cur, 0), "fin": yi(last["RZYE"], 0), "sec": yi(last["RQYE"], 1),
        "fin_ratio": r(last["RZYEZB"], 2), "buy": yi(last["RZMRE"], 0), "net1": yi(last["RZJME"], 1),
        "net5": yi(H["RZJME"].tail(5).sum(), 0), "net20": yi(H["RZJME"].tail(20).sum(), 0),
        "pct": pctile(H["RZRQYE"].tail(750), cur), "ratio_pct": pctile(H["RZYEZB"].tail(750), float(last["RZYEZB"])),
        "dates": dts[-500:], "total_s": [yi(v, 0) for v in H["RZRQYE"].tail(500)], "fin_s": [yi(v, 0) for v in H["RZYE"].tail(500)],
        "net_s": [yi(v, 1) for v in H["RZJME"].tail(500)], "ratio_s": [r(v, 3) for v in H["RZYEZB"].tail(500)],
        "idx_s": [r(v, 1) for v in H["NEW"].tail(500)],
        "sec_s": [yi(v, 1) for v in H["RQYE"].tail(500)], "buy_s": [yi(v, 0) for v in H["RZMRE"].tail(500)]}
    print(f"  两融合计：{len(H)} 个交易日，最新 {last['date']}", flush=True)
    # ---- 分市场
    try:
        B = em("RPTA_RZRQ_LSDB", sort="DIM_DATE", page_size=30, max_pages=1).sort_values("DIM_DATE")
        B = B[B["DIM_DATE"].str[:10] <= dts[-1]]  # 沪市当天先出，深市晚一些：用和合计一致的日期
        b0, b5 = B.iloc[-1], B.iloc[-6] if len(B) > 5 else None
        mk = []
        for k, nm in (("H", "沪市"), ("S", "深市"), ("B", "北交所")):
            v = pd.to_numeric(b0.get(f"{k}_RZYE"), errors="coerce")
            if pd.isna(v):
                continue
            mk.append({"name": nm, "fin": yi(v, 0), "sec": yi(pd.to_numeric(b0.get(f"{k}_RQYE"), errors="coerce"), 1),
                       "ratio": r(b0.get(f"{k}_RZYEZB"), 2), "buy": yi(pd.to_numeric(b0.get(f"{k}_RZMRE"), errors="coerce"), 0),
                       "chg5": yi(v - pd.to_numeric(b5.get(f"{k}_RZYE"), errors="coerce"), 0) if b5 is not None else None})
        out["by_market"] = mk
    except Exception as e:  # noqa: BLE001
        print(f"  分市场失败：{str(e)[:60]}", flush=True)
    # ---- 行业（申万一级，用个股明细汇总）/ 概念（东方财富概念板块）：用最新、1 日前、5 日前、20 日前的融资余额算净买入
    want = {"d0": dts[-1], "d1": dts[-2], "d5": dts[-6], "d20": dts[-21]}
    try:
        swm = load_json(DATA / "funds" / "sw1_map.json", {}).get("map", {})
        if not swm:
            raise RuntimeError("没有申万一级成分（data/funds/sw1_map.json）")
        agg = {}
        for k, d in want.items():
            f = em("RPTA_WEB_RZRQ_GGMX", filt=f"(DATE='{d}')", columns="SCODE,RZYE,RQYE,RZMRE,SZ", page_size=500, max_pages=20)
            if f.empty:
                continue
            for c in ("RZYE", "RQYE", "RZMRE", "SZ"):
                f[c] = pd.to_numeric(f[c], errors="coerce")
            f["ind"] = f["SCODE"].astype(str).map(swm)
            agg[k] = f.dropna(subset=["ind"]).groupby("ind")[["RZYE", "RQYE", "RZMRE", "SZ"]].sum()
        if "d0" not in agg:
            raise RuntimeError("最新一日无个股明细")
        g0, rows = agg["d0"], []
        for ind, x in g0.iterrows():
            rec = {"name": ind, "fin": yi(x["RZYE"], 1), "sec": yi(x["RQYE"], 2), "buy": yi(x["RZMRE"], 2),
                   "ratio": r(x["RZYE"] / x["SZ"] * 100, 2) if x["SZ"] else None}
            for k, lab in (("d1", "net1"), ("d5", "net5"), ("d20", "net20")):
                if k in agg and ind in agg[k].index:
                    pv = agg[k].loc[ind, "RZYE"]
                    rec[lab] = yi(x["RZYE"] - pv, 2)
                    if lab == "net20" and pv:
                        rec["chg20"] = r((x["RZYE"] / pv - 1) * 100, 1)
            rows.append(rec)
        out["industry"] = rows
        print(f"  申万一级两融：{len(rows)} 个行业", flush=True)
    except Exception as e:  # noqa: BLE001
        warn(f"行业两融失败：{str(e)[:80]}")
    try:
        frames = {}
        for k, d in want.items():
            f = em("RPTA_WEB_BKJYMX", filt=f"(TRADE_DATE='{d}')(BOARD_TYPE_CODE=\"006\")", page_size=500, max_pages=3)
            if len(f):
                frames[k] = f.drop_duplicates("BOARD_NAME").set_index("BOARD_NAME")
        if "d0" not in frames:
            raise RuntimeError("最新一日无数据")
        rows = []
        for nm, x in frames["d0"].iterrows():
            fb = pd.to_numeric(x["FIN_BALANCE"], errors="coerce")
            rec = {"name": nm, "fin": yi(fb, 1), "ratio": r(x.get("FIN_BALANCE_RATIO"), 2)}
            for k, lab in (("d1", "net1"), ("d5", "net5"), ("d20", "net20")):
                if k in frames and nm in frames[k].index:
                    pv = pd.to_numeric(frames[k].loc[nm, "FIN_BALANCE"], errors="coerce")
                    rec[lab] = yi(fb - pv, 2)
                    if lab == "net20" and pv:
                        rec["chg20"] = r((fb / pv - 1) * 100, 1)
            rows.append(rec)
        # 只保留融资余额 ≥ 50 亿元的主题概念；去掉指数成分、资金属性、财务特征一类的"概念"
        out["concept"] = [x for x in rows if (x.get("fin") or 0) >= 50 and not GENERIC_CONCEPT.search(x["name"])]
        print(f"  概念板块两融：{len(rows)} 个（保留 {len(out['concept'])} 个）", flush=True)
    except Exception as e:  # noqa: BLE001
        warn(f"概念板块两融失败：{str(e)[:80]}")
    # ---- 个股：A股科技名单逐日序列 + 全市场排行
    d0 = dts[-1]
    tech = (cfg.get("earnings_calendar") or {}).get("a_tech") or []
    codes = [t["code"].split(".")[0] for t in tech]
    keep = "DATE,SCODE,SECNAME,RZYE,RQYE,RZJME,RZMRE,RZYEZB,RZJME5D,RZJME10D,SPJ,ZDF,RCHANGE5DCP,RCHANGE10DCP,SZ,FIN_BALANCE_GR,SECUCODE"
    try:
        start = dts[-260]
        cl = ",".join(f'"{c}"' for c in codes)
        G = em("RPTA_WEB_RZRQ_GGMX", filt=f"(SCODE in ({cl}))(DATE>='{start}')", columns=keep, page_size=500, max_pages=15)
        if G.empty:
            raise RuntimeError("无数据")
        G["date"] = G["DATE"].str[:10]
        for c in ("RZYE", "RQYE", "RZJME", "RZYEZB", "RZJME5D", "RZJME10D", "ZDF", "RCHANGE5DCP", "RCHANGE10DCP"):
            G[c] = pd.to_numeric(G[c], errors="coerce")
        rows = []
        for t in tech:
            c = t["code"].split(".")[0]
            g = G[G["SCODE"] == c].sort_values("date")
            if g.empty:
                continue
            x = g.iloc[-1]
            fb = g["RZYE"]
            rows.append({"code": t["code"], "name": t["name"], "sub": t.get("sub"), "date": x["date"],
                         "fin": yi(x["RZYE"], 2), "sec": yi(x["RQYE"], 3), "ratio": r(x["RZYEZB"], 2),
                         "net1": yi(x["RZJME"], 2), "net5": yi(x["RZJME5D"], 2), "net10": yi(x["RZJME10D"], 2),
                         "chg20": r((fb.iloc[-1] / fb.iloc[-21] - 1) * 100, 1) if len(fb) > 21 and fb.iloc[-21] else None,
                         "pct": pctile(fb, float(fb.iloc[-1])), "ret5": r(x["RCHANGE5DCP"], 1), "ret10": r(x["RCHANGE10DCP"], 1),
                         "dates": list(g["date"]), "fin_s": [yi(v, 2) for v in fb], "px_s": None})
        out["tech"] = rows
        print(f"  A股科技个股两融：{len(rows)} 只", flush=True)
    except Exception as e:  # noqa: BLE001
        warn(f"A股科技个股两融失败：{str(e)[:80]}")
    try:
        def rank(sort_type):
            f = em("RPTA_WEB_RZRQ_GGMX", filt=f"(DATE='{d0}')", columns=keep, sort="RZJME5D", sort_type=sort_type, page_size=25, max_pages=1)
            return [{"code": x["SECUCODE"], "name": x["SECNAME"], "fin": yi(pd.to_numeric(x["RZYE"], errors="coerce"), 1),
                     "ratio": r(x["RZYEZB"], 2), "net5": yi(pd.to_numeric(x["RZJME5D"], errors="coerce"), 2),
                     "net1": yi(pd.to_numeric(x["RZJME"], errors="coerce"), 2), "ret5": r(x["RCHANGE5DCP"], 1)} for _, x in f.iterrows()]
        out["rank"] = {"date": d0, "buy": rank(-1), "sell": rank(1)}
    except Exception as e:  # noqa: BLE001
        warn(f"个股两融排行失败：{str(e)[:80]}")
    dump("margin.json", out)


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    MKT.mkdir(parents=True, exist_ok=True)
    print("== 港股卖空", flush=True)
    try:
        build_hk_short(cfg)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        warn(f"港股卖空失败：{str(e)[:80]}")
    print("== A股融资融券", flush=True)
    try:
        build_margin(cfg)
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        warn(f"融资融券失败：{str(e)[:80]}")
    print(f"完成，{len(WARN)} 条提示", flush=True)


if __name__ == "__main__":
    main()
