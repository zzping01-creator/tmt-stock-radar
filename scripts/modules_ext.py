#!/usr/bin/env python3
"""
第二、三期模块的数据（由 modules.py 调用，也可单独运行）

  data/ccass.json       CCASS 大户动向（港交所披露易 CCASS 持股明细）
  data/crowding.json    拥挤度（子行业成交占比分位、个股拥挤度）
  data/etf.json         ETF 资金（份额变化、申赎）
  data/verify.json      信号验证（技术面 / 资金面因子历史 IC、分组收益）
"""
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
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}
OFFLINE = "--offline" in sys.argv
WARN = []
USDHKD = 7.8


def warn(m):
    print("WARN:", m)
    WARN.append(m)


def num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def r(x, d=1):
    v = num(x)
    return None if v is None else round(v, d)


def write_json(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"  写出 data/{name}")


def load_prices(code):
    p = DATA / "prices" / f"{code}.csv"
    if not p.exists():
        return None
    df = pd.read_csv(p, parse_dates=["date"], index_col="date")
    for c in ("high", "low"):
        if c not in df:
            df[c] = df["close"]
    return df.dropna(subset=["close"])


def now_str():
    return datetime.now(HKT).strftime("%Y-%m-%d %H:%M")


# ============================================================
# 1. CCASS 大户
# ============================================================
CCASS_URL = "https://www3.hkexnews.hk/sdw/search/searchsdw.aspx"
MASK = re.compile(r"ICBC|INDUSTRIAL AND COMMERCIAL BANK|工銀|工银|工商銀行|工商银行", re.I)  # 页面上不显示这些机构名
CATS = [
    ("港股通", re.compile(r"CHINA SECURITIES DEPOSITORY AND CLEARING", re.I)),
    ("散户券商", re.compile(r"FUTU|BRIGHT SMART|PHILLIP|INTERACTIVE BROKERS|TIGER|VALUABLE CAPITAL|LONGBRIDGE|LONG BRIDGE|WEBULL|"
                         r"USMART|SOFT-?TECH|POTENTIAL|EMPEROR SECURITIES|SUPREME|KINGSTON|UP FINTECH", re.I)),
    ("外资投行", re.compile(r"MORGAN STANLEY|GOLDMAN SACHS|UBS |UBS SEC|MERRILL LYNCH|CREDIT SUISSE|BARCLAYS|J\.?P\.? ?MORGAN BROKING|"
                         r"J\.?P\.? ?MORGAN SECURITIES|CITIGROUP GLOBAL|NOMURA|MACQUARIE|BOFA|DAIWA|MIZUHO|JEFFERIES|SOCIETE GENERALE", re.I)),
    ("外资托管行", re.compile(r"HONGKONG AND SHANGHAI BANKING|CITIBANK|JPMORGAN CHASE BANK|STANDARD CHARTERED BANK|BNP PARIBAS|"
                          r"DEUTSCHE BANK|STATE STREET|BANK OF NEW YORK|NORTHERN TRUST|DBS BANK|BANK J\. SAFRA", re.I)),
    ("中资券商", re.compile(r"CHINA|ICBC|CITIC|HAITONG|GUOTAI|HUATAI|CMB|BOCI|GUOSEN|GF SEC|CICC|ESSENCE|ORIENT|SHENWAN|"
                         r"CHINA MERCHANTS|EVERBRIGHT|ZHESHANG|SOOCHOW|FOUNDER|DONGXING|CINDA|AVIC|ZHONGTAI|TF INTERNATIONAL|"
                         r"CCB|ABCI|BOCOM|CMBC|SPDB|HUAXIN|CSC|SINOLINK|GUOYUAN|CHUANGXIN|FIRST SHANGHAI", re.I)),
]


# 中国结算在 CCASS 有三个户口：A00003 沪港通、A00004 深港通（这两个才是港股通）；
# A00005 是 H 股「全流通」户口，装的是内资股东转成 H 股的股份（多为上市前股东），不是港股通资金
SB_PIDS = {"A00003", "A00004"}
HFULL_PID = "A00005"
HFULL_CAT = "H股全流通"


def ccass_cat(name, pid=None):
    pid = str(pid or "")
    if pid == HFULL_PID:
        return HFULL_CAT
    if pid in SB_PIDS:
        return "港股通"
    for c, pat in CATS:
        if pat.search(name or ""):
            return c
    return "其他"


def ccass_name(name):
    return "某中资机构" if MASK.search(name or "") else (name or "")


import threading
_TL = threading.local()


def _vs():
    if not hasattr(_TL, "vs"):
        _TL.vs = {}
    return _TL.vs


def ccass_fetch(sess, hk_code, day):
    """港交所 CCASS 持股查询，返回参与者列表。表单隐藏字段复用上一次返回页面里的。"""
    from bs4 import BeautifulSoup

    _VS = _vs()
    if not _VS.get("__VIEWSTATE"):
        g = sess.get(CCASS_URL, headers=UA, timeout=(8, 20))
        soup = BeautifulSoup(g.text, "lxml")
        for k in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
            el = soup.find("input", {"name": k})
            _VS[k] = el.get("value", "") if el else ""

    VS = _vs()

    def v(name):
        return VS.get(name, "")

    form = {
        "__EVENTTARGET": "btnSearch", "__EVENTARGUMENT": "",
        "__VIEWSTATE": v("__VIEWSTATE"), "__VIEWSTATEGENERATOR": v("__VIEWSTATEGENERATOR"),
        "__EVENTVALIDATION": v("__EVENTVALIDATION"),
        "today": datetime.now(HKT).strftime("%Y%m%d"), "sortBy": "shareholding", "sortDirection": "desc",
        "alertMsg": "", "txtShareholdingDate": day.strftime("%Y/%m/%d"), "txtStockCode": hk_code,
        "txtStockName": "", "txtParticipantID": "", "txtParticipantName": "", "txtSelPartID": "",
    }
    p = sess.post(CCASS_URL, data=form, headers=UA, timeout=(8, 25))
    soup = BeautifulSoup(p.text, "lxml")
    for k in ("__VIEWSTATE", "__VIEWSTATEGENERATOR", "__EVENTVALIDATION"):
        el = soup.find("input", {"name": k})
        if el is not None:
            _VS[k] = el.get("value", "")
    rows = []

    def cell(tr, key):
        td = tr.find("td", class_=lambda c: c and key in c.split())
        if td is None:
            return None
        body = td.find(class_="mobile-list-body")
        return (body or td).get_text(" ", strip=True)

    for tr in soup.find_all("tr"):
        pid = cell(tr, "col-participant-id")
        name = cell(tr, "col-participant-name")
        sh = cell(tr, "col-shareholding")
        pct = cell(tr, "col-shareholding-percent")
        if not name or sh is None:
            continue
        try:
            rows.append({"pid": pid or "", "name": name, "shares": float(sh.replace(",", "")),
                         "pct": float((pct or "0").replace("%", "").replace(",", ""))})
        except ValueError:
            continue
    return rows


def trading_days():
    px = load_prices("0700.HK")
    if px is None:
        return []
    return [d.date() for d in px.index]


def build_ccass(cfg):
    print("== CCASS 大户")
    stocks = [s for s in cfg["stocks"] if s.get("hk_code")]
    hist_dir = DATA / "ccass"
    hist_dir.mkdir(exist_ok=True)
    days = trading_days()
    today = datetime.now(HKT).date()
    days = [d for d in days if d < today]  # CCASS 数据 T+1 才有
    if not days:
        warn("CCASS：没有交易日数据，跳过")
        return None
    latest = days[-1]
    want = [latest]
    if len(days) > 21:
        want += [days[-2], days[-6], days[-21]]
    from concurrent.futures import ThreadPoolExecutor, as_completed

    t0 = time.time()
    budget = float(cfg.get("ccass_budget_sec", 480))  # 每次运行最多花在 CCASS 上的时间，没抓完的下次接着抓
    olds, tasks = {}, []
    for k, d in enumerate(want):  # 先抓最新日期（所有股票），再补历史日期
        for s in stocks:
            hk = str(s["hk_code"]).zfill(5)
            if hk not in olds:
                p = hist_dir / f"{hk}.csv"
                olds[hk] = pd.read_csv(p, dtype={"pid": str}) if p.exists() else pd.DataFrame(columns=["date", "pid", "name", "shares", "pct"])
            if d.isoformat() not in set(olds[hk]["date"].astype(str)):
                tasks.append((s, hk, d))
    state = {"fails": 0, "stop": False, "ok": 0}
    lock = threading.Lock()

    def work(t):
        s, hk, d = t
        if state["stop"] or time.time() - t0 > budget:
            return t, None
        if not hasattr(_TL, "sess"):
            _TL.sess = requests.Session()
        try:
            rows = ccass_fetch(_TL.sess, hk, d)
            with lock:
                state["fails"] = 0
                state["ok"] += 1
            return t, rows
        except Exception as e:  # noqa: BLE001
            _vs().clear()
            with lock:
                state["fails"] += 1
                if state["fails"] >= 8:
                    state["stop"] = True
            print(f"  {s['name']} {d}: CCASS 抓取失败 {str(e)[:80]}", flush=True)
            return t, None

    got = {}
    if not OFFLINE and tasks:
        with ThreadPoolExecutor(max_workers=int(cfg.get("ccass_workers", 4))) as ex:
            for fut in as_completed([ex.submit(work, t) for t in tasks]):
                (s, hk, d), rows = fut.result()
                if rows:
                    got.setdefault(hk, []).append((d, rows))
        if state["stop"]:
            warn("CCASS：港交所连续多次请求失败，本次提前结束")
        left = len(tasks) - state["ok"]
        if left and time.time() - t0 > budget:
            print(f"  CCASS 达到时间上限 {budget:.0f} 秒，还有 {left} 个请求下次运行再抓")
    for hk, lst in got.items():
        new = []
        for d, rows in lst:
            rows.sort(key=lambda x: -x["shares"])
            top = rows[:40]
            # 其余参与者合并成一行，保证分类汇总完整
            rest = rows[40:]
            for c in set(ccass_cat(x["name"], x.get("pid")) for x in rest):
                grp = [x for x in rest if ccass_cat(x["name"], x.get("pid")) == c]
                top.append({"pid": f"_REST_{c}", "name": f"其余{c}", "shares": sum(x["shares"] for x in grp),
                            "pct": sum(x["pct"] for x in grp)})
            for x in top:
                if MASK.search(x["name"]):
                    x = {**x, "name": "某中资机构"}
                new.append({"date": d.isoformat(), **x})
        df = pd.concat([olds[hk], pd.DataFrame(new)], ignore_index=True).drop_duplicates(["date", "pid"], keep="last")
        keep = sorted(df["date"].astype(str).unique())[-130:]
        df[df["date"].astype(str).isin(keep)].to_csv(hist_dir / f"{hk}.csv", index=False)
    fetched = state["ok"]
    print(f"  CCASS 请求 {fetched} 次，用时 {time.time() - t0:.0f} 秒", flush=True)

    out = {"generated_at": now_str(), "date": latest.isoformat(), "stocks": [], "anomalies": [], "cats": [c for c, _ in CATS] + [HFULL_CAT, "其他"]}
    for s in stocks:
        hk = str(s["hk_code"]).zfill(5)
        p = hist_dir / f"{hk}.csv"
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype={"pid": str})
        if df.empty:
            continue
        if df["name"].astype(str).str.contains(MASK).any():
            df["name"] = df["name"].astype(str).map(ccass_name)
            df.to_csv(p, index=False)
        df["cat"] = [str(n).replace("其余", "") if str(n).startswith("其余") else ccass_cat(n, pid)
                     for n, pid in zip(df["name"], df["pid"])]
        ds = sorted(df["date"].astype(str).unique())
        cur = ds[-1]

        def prev(k):
            target = days[-1 - k] if len(days) > k else None
            if target is None:
                return None
            cands = [x for x in ds if x <= target.isoformat()]
            return cands[-1] if cands and cands[-1] != cur else None

        p1, p5, p20 = prev(1), prev(5), prev(20)
        catp = df.groupby(["date", "cat"])["pct"].sum().unstack(fill_value=0)
        cats = {}
        for c in out["cats"]:
            now_v = float(catp.loc[cur, c]) if c in catp.columns else 0.0

            def ch(pd_):
                if pd_ is None or c not in catp.columns or pd_ not in catp.index:
                    return None
                return round(now_v - float(catp.loc[pd_, c]), 2)

            cats[c] = {"pct": round(now_v, 2), "chg1": ch(p1), "chg5": ch(p5), "chg20": ch(p20)}
        curdf = df[(df["date"].astype(str) == cur) & (~df["pid"].astype(str).str.startswith("_REST_"))].sort_values("shares", ascending=False)
        top10 = round(float(curdf["pct"].head(10).sum()), 2)
        top = []
        for _, x in curdf.head(10).iterrows():
            def pchg(pd_):
                if pd_ is None:
                    return None
                o = df[(df["date"].astype(str) == pd_) & (df["pid"] == x["pid"])]
                return round(float(x["pct"] - (o["pct"].iloc[0] if len(o) else 0.0)), 2)
            top.append({"pid": x["pid"], "name": ccass_name(x["name"]), "cat": x["cat"], "pct": round(float(x["pct"]), 2),
                        "chg1": pchg(p1), "chg5": pchg(p5)})
        # 异动：5 日内单一参与者变化 ≥ 0.5% 股本；当日一增一减、数量接近 → 疑似转仓
        movers = []
        if p5:
            a = df[df["date"].astype(str) == cur].set_index("pid")["pct"]
            b = df[df["date"].astype(str) == p5].set_index("pid")["pct"]
            dd = a.subtract(b, fill_value=0)
            names = df.drop_duplicates("pid", keep="last").set_index("pid")["name"]
            for pid, v in dd.items():
                if str(pid).startswith("_REST_"):
                    continue
                if abs(v) >= 0.5:
                    movers.append({"name": ccass_name(names.get(pid, pid)), "cat": ccass_cat(names.get(pid, ""), pid), "chg5": round(float(v), 2)})
                    out["anomalies"].append({"stock": s["name"], "code": s["code"], "kind": "大额变动",
                                             "text": f"{ccass_name(names.get(pid, pid))}（{ccass_cat(names.get(pid, ''), pid)}）5 日 {v:+.2f}% 股本",
                                             "size": round(abs(float(v)), 2)})
        if p1:
            a = df[df["date"].astype(str) == cur].set_index("pid")["pct"]
            b = df[df["date"].astype(str) == p1].set_index("pid")["pct"]
            dd = a.subtract(b, fill_value=0)
            dd = dd[~dd.index.astype(str).str.startswith("_REST_")]
            names = df.drop_duplicates("pid", keep="last").set_index("pid")["name"]
            ups = dd[dd >= 0.3].sort_values(ascending=False)
            dns = dd[dd <= -0.3].sort_values()
            used = set()
            for pu, vu in ups.items():
                for pdn, vd in dns.items():
                    if pdn in used:
                        continue
                    if abs(vu + vd) <= 0.1 * max(vu, -vd):
                        used.add(pdn)
                        out["anomalies"].append({"stock": s["name"], "code": s["code"], "kind": "疑似转仓",
                                                 "text": f"{ccass_name(names.get(pdn, pdn))} → {ccass_name(names.get(pu, pu))}，约 {vu:.2f}% 股本",
                                                 "size": round(float(vu), 2)})
                        break
        out["stocks"].append({"name": s["name"], "code": s["code"], "hk_code": hk, "sector": s.get("sector"),
                              "date": cur, "days": len(ds), "top10": top10, "cats": cats, "top": top,
                              "movers": sorted(movers, key=lambda m: -abs(m["chg5"]))[:5]})
    out["anomalies"].sort(key=lambda a: -a["size"])
    out["warnings"] = list(WARN)
    write_json("ccass.json", out)
    return out


# ============================================================
# 2. 拥挤度
# ============================================================
def pctile(series, value):
    s = pd.Series(series).dropna()
    if len(s) < 20 or value is None:
        return None
    return round(float((s <= value).mean() * 100))


def build_crowding(cfg, sbm=None):
    print("== 拥挤度")
    turn = {}
    meta = {}
    for s in cfg["stocks"]:
        px = load_prices(s["code"])
        if px is None or len(px) < 60:
            continue
        fx = 1.0 if s["code"].endswith(".HK") else USDHKD
        turn[s["code"]] = (px["close"] * px["volume"] * fx).rename(s["code"])
        meta[s["code"]] = s
    if not turn:
        warn("拥挤度：没有行情数据")
        return None
    T = pd.concat(turn.values(), axis=1).sort_index().iloc[-300:]
    T = T.ffill(limit=2).fillna(0)
    total = T.sum(axis=1)
    subs = sorted(set(meta[c].get("sub") or "其他" for c in T.columns))
    sub_rows = []
    for sb in subs:
        cols = [c for c in T.columns if (meta[c].get("sub") or "其他") == sb]
        share = (T[cols].sum(axis=1) / total.replace(0, np.nan) * 100).rolling(20).mean().dropna()
        if len(share) < 30:
            continue
        cur = float(share.iloc[-1])
        sub_rows.append({"sub": sb, "n": len(cols), "share": round(cur, 2),
                         "chg20": round(cur - float(share.iloc[-21]), 2) if len(share) > 21 else None,
                         "pctile": pctile(share.iloc[-250:], cur),
                         "series": {"dates": [d.strftime("%Y-%m-%d") for d in share.index[-120:]],
                                    "values": [round(float(v), 3) for v in share.iloc[-120:]]},
                         "members": [meta[c]["name"] for c in cols]})
    sub_rows.sort(key=lambda x: -(x["pctile"] if x["pctile"] is not None else -1))

    sb_pct = {}
    for u in (sbm or {}).get("universe", []) if sbm else []:
        sb_pct[u["code"]] = u.get("pctile")
    stocks = []
    for c in T.columns:
        s = meta[c]
        px = load_prices(c)
        t20 = T[c].rolling(20).mean().dropna()
        ret20 = (px["close"] / px["close"].shift(20) - 1).dropna() * 100
        ma60 = px["close"].rolling(60).mean()
        dist60 = ((px["close"] / ma60 - 1) * 100).dropna()
        parts = {"turnover": pctile(t20.iloc[-250:], float(t20.iloc[-1])) if len(t20) else None,
                 "ret20": pctile(ret20.iloc[-250:], float(ret20.iloc[-1])) if len(ret20) else None,
                 "dist60": pctile(dist60.iloc[-250:], float(dist60.iloc[-1])) if len(dist60) else None,
                 "southbound": sb_pct.get(c)}
        vals = [v for v in parts.values() if v is not None]
        score = round(float(np.mean(vals))) if vals else None
        stocks.append({"name": s["name"], "code": c, "sub": s.get("sub") or "其他", "sector": s.get("sector"),
                       "score": score, "label": None if score is None else ("拥挤" if score >= 80 else ("冷清" if score <= 20 else "正常")),
                       "turn20": r(float(t20.iloc[-1]) / 1e8, 2) if len(t20) else None,
                       "ret20": r(float(ret20.iloc[-1])) if len(ret20) else None,
                       "dist60": r(float(dist60.iloc[-1])) if len(dist60) else None, **{"p_" + k: v for k, v in parts.items()}})
    stocks.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    tot20 = total.rolling(20).mean().dropna()
    out = {"generated_at": now_str(), "as_of": T.index[-1].strftime("%Y-%m-%d"), "subs": sub_rows, "stocks": stocks,
           "universe": {"turn20": r(float(tot20.iloc[-1]) / 1e8, 1), "pctile": pctile(tot20.iloc[-250:], float(tot20.iloc[-1])),
                        "series": {"dates": [d.strftime("%Y-%m-%d") for d in tot20.index[-120:]],
                                   "values": [round(float(v) / 1e8, 1) for v in tot20.iloc[-120:]]}}}
    write_json("crowding.json", out)
    return out


# ============================================================
# 3. ETF 资金
# ============================================================
ETFS = [
    ("2800.HK", "盈富基金", "港股", "恒生指数"),
    ("2828.HK", "恒生中国企业", "港股", "恒生国企指数"),
    ("3033.HK", "南方恒生科技", "港股", "恒生科技指数"),
    ("3032.HK", "恒生科技 ETF", "港股", "恒生科技指数"),
    ("3067.HK", "安硕恒生科技", "港股", "恒生科技指数"),
    ("3088.HK", "华夏恒生科技", "港股", "恒生科技指数"),
    ("KWEB", "KraneShares 中概互联网", "美股", "中概互联网"),
    ("FXI", "iShares 中国大盘", "美股", "富时中国 50"),
    ("MCHI", "iShares MSCI 中国", "美股", "MSCI 中国"),
    ("CQQQ", "Invesco 中国科技", "美股", "中国科技"),
    ("KTEC", "KraneShares 恒生科技", "美股", "恒生科技指数"),
]


def build_etf(cfg):
    print("== ETF 资金")
    snap_p = DATA / "etf_snapshots.csv"
    snaps = pd.read_csv(snap_p) if snap_p.exists() else pd.DataFrame(columns=["date", "code", "shares", "aum", "price"])
    today = datetime.now(HKT).date().isoformat()
    new = []
    backfill = {}
    if not OFFLINE:
        import yfinance as yf
        t0 = time.time()
        for code, *_ in ETFS:
            if time.time() - t0 > 240:
                print("  ETF 达到时间上限，剩余的下次运行再取")
                break
            try:
                t = yf.Ticker(code)
                info = t.info or {}
                h = t.history(period="2y", auto_adjust=False)
                if h is not None and not h.empty:
                    h.index = pd.to_datetime(h.index).tz_localize(None).normalize()
                    h[["Close", "Volume"]].rename(columns={"Close": "close", "Volume": "volume"}).to_csv(
                        DATA / "prices" / f"ETF_{code}.csv", index_label="date")
                sh = num(info.get("sharesOutstanding"))
                aum = num(info.get("totalAssets"))
                px = num(info.get("navPrice")) or num(info.get("previousClose"))
                new.append({"date": today, "code": code, "shares": sh, "aum": aum, "price": px})
                try:  # 尝试拿历史份额（部分 ETF 有）
                    sf = t.get_shares_full(start=(datetime.now(HKT) - timedelta(days=200)).strftime("%Y-%m-%d"))
                    if sf is not None and len(sf) > 5:
                        sf.index = pd.to_datetime(sf.index).tz_localize(None).normalize()
                        backfill[code] = sf[~sf.index.duplicated(keep="last")]
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.5)
            except Exception as e:  # noqa: BLE001
                print(f"  {code}: 获取失败 {str(e)[:80]}")
    if new:
        snaps = pd.concat([snaps, pd.DataFrame(new)], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
        snaps.to_csv(snap_p, index=False)
    rows = []
    for code, name, mkt, idx in ETFS:
        p = DATA / "prices" / f"ETF_{code}.csv"
        px = pd.read_csv(p, parse_dates=["date"], index_col="date") if p.exists() else None
        sn = snaps[snaps["code"] == code].sort_values("date")
        sh_series = None
        if code in backfill:
            sh_series = backfill[code]
        elif len(sn.dropna(subset=["shares"])) >= 2:
            s2 = sn.dropna(subset=["shares"])
            sh_series = pd.Series(s2["shares"].values, index=pd.to_datetime(s2["date"]))
        elif len(sn.dropna(subset=["aum", "price"])) >= 2:
            # Yahoo 多数 ETF 不给份额，用 规模 ÷ 单位净值 推算份额（规模更新有滞后时会集中体现在某一天）
            s2 = sn.dropna(subset=["aum", "price"])
            s2 = s2[s2["price"] > 0]
            sh_series = pd.Series((s2["aum"] / s2["price"]).values, index=pd.to_datetime(s2["date"]))
        flows = {}
        flow_series = None
        ccy = "港元" if mkt == "港股" else "美元"
        if sh_series is not None and px is not None and len(sh_series) >= 2:
            j = pd.concat([sh_series.rename("sh"), px["close"]], axis=1).sort_index()
            j["sh"] = j["sh"].ffill()
            j = j.dropna()
            f = (j["sh"].diff() * j["close"]) / 1e8
            flow_series = f.dropna()
            for k in (1, 5, 20):
                if len(flow_series) >= 1:
                    flows[f"flow{k}"] = round(float(flow_series.iloc[-k:].sum()), 2) if len(flow_series) >= k else None
        last = sn.iloc[-1] if len(sn) else None
        ret = {}
        vol_p = None
        if px is not None and len(px) > 25:
            c = px["close"]
            for k in (5, 20, 60):
                ret[f"ret{k}"] = r((c.iloc[-1] / c.iloc[-1 - k] - 1) * 100) if len(c) > k else None
            tv = (px["close"] * px["volume"]).rolling(20).mean().dropna()
            vol_p = pctile(tv.iloc[-250:], float(tv.iloc[-1])) if len(tv) else None
        rows.append({"code": code, "name": name, "market": mkt, "index": idx, "ccy": ccy,
                     "aum": r((num(last["aum"]) or 0) / 1e8, 1) if last is not None and num(last["aum"]) else None,
                     "shares_days": int(len(sh_series)) if sh_series is not None else 0,
                     "basis": None if sh_series is None else ("份额" if (code in backfill or len(sn.dropna(subset=["shares"])) >= 2) else "规模÷净值"),
                     **flows, **ret, "turn_pctile": vol_p,
                     "flow_series": None if flow_series is None else {
                         "dates": [d.strftime("%Y-%m-%d") for d in flow_series.index[-60:]],
                         "values": [round(float(v), 2) for v in flow_series.iloc[-60:]]}})
    out = {"generated_at": now_str(), "rows": rows, "snap_days": int(snaps["date"].nunique()) if len(snaps) else 0}
    write_json("etf.json", out)
    return out


# ============================================================
# 4. 信号验证（技术面 / 资金面因子历史回测）
# ============================================================
def spearman(a, b):
    s = pd.concat([pd.Series(a), pd.Series(b)], axis=1).dropna()
    if len(s) < 8 or s.iloc[:, 0].nunique() < 3:
        return None
    return float(s.iloc[:, 0].rank().corr(s.iloc[:, 1].rank()))


def ic_stats(xs):
    x = [v for v in xs if v is not None]
    if len(x) < 5:
        return None
    m, sd = float(np.mean(x)), float(np.std(x, ddof=1)) or 1e-9
    return {"mean": round(m, 3), "ir": round(m / sd, 2), "t": round(m / sd * math.sqrt(len(x)), 2),
            "hit": round(float(np.mean([v > 0 for v in x])) * 100), "n": len(x)}


def build_verify(cfg):
    """新旧两套打分在历史数据上重算，比较 IC 和五分组。基本面（一致预期）没有历史，只比市场确认 + 资金面 + 拥挤度。"""
    print("== 信号验证")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import update as U  # 复用打分逻辑

    stocks = cfg["stocks"]
    prices = {s["code"]: load_prices(s["code"]) for s in stocks}
    benches = {b: load_prices(b) for b in set(s.get("benchmark") or "3033.HK" for s in stocks)}
    sbp = DATA / "southbound.csv"
    sb = pd.read_csv(sbp, dtype={"hk_code": str}) if sbp.exists() else pd.DataFrame()
    short_data = U.load_short_data()
    ref = prices.get("0700.HK")
    if ref is None or len(ref) < 200:
        warn("信号验证：行情历史不足")
        return None
    days = list(ref.index)
    samples = days[-230:-20:5]
    rec = []
    t0 = time.time()
    for d in samples:
        raws, is_hk, fut_ret = {}, {}, {}
        for s in stocks:
            px = prices.get(s["code"])
            if px is None:
                continue
            hist = px[px.index <= d]
            fut = px[px.index > d]
            if len(hist) < 60 or len(fut) < 20:
                continue
            b = benches.get(s.get("benchmark") or "3033.HK")
            bh = b[b.index <= d] if b is not None else None
            try:
                traw = U.technical_raw(hist, bh)
            except Exception:  # noqa: BLE001
                continue
            hk = str(s.get("hk_code") or "")
            fl = U.flow_raw(hk, sb, short_data, hist, {}, asof=d) if hk else {}
            cc = s.get("consensus_code")
            cp = prices.get(cc) if cc else None
            if cc and cp is None:
                cp = prices[cc] = load_prices(cc)
            cph = cp[cp.index <= d] if cp is not None else None
            raw = {**traw, **{k: v for k, v in fl.items() if not k.endswith("_series")}, "_sector": s.get("sector"),
                   "_adv_hkd": U.adv_hkd(hist, s["code"], cph, cc),
                   "_mcap_hkd": U.mcap_hkd({}, sb, hk, float(hist["close"].iloc[-1])) if hk else None}
            _fl = U.float_shares(hk) if hk and s["code"].endswith(".HK") else None
            raw["_fmcap_hkd"] = _fl * float(hist["close"].iloc[-1]) if _fl else raw["_mcap_hkd"]  # 流通市值（与 update.py 同口径）
            raws[s["code"]], is_hk[s["code"]] = raw, bool(hk)
            c0 = float(hist["close"].iloc[-1])
            fut_ret[s["code"]] = (float(fut["close"].iloc[4] / c0 - 1) * 100, float(fut["close"].iloc[19] / c0 - 1) * 100)
        if len(raws) < 10:
            continue
        sc = U.score_cross(raws, is_hk, cfg)
        for code, r in sc.items():
            raw = raws[code]
            _, old_combo, old_l = U.score_stock_legacy(raw, is_hk[code])
            row = {"date": d, "code": code, "r5": fut_ret[code][0], "r20": fut_ret[code][1],
                   "new": r["score"], "y": r["y"], "technical": r["layers"]["technical"]["score"],
                   "flow": r["layers"]["flow"]["score"], "crowd": r["crowd"], "old": old_combo}
            for lk in ("technical", "flow", "crowd"):
                for f in r["layers"][lk]["factors"]:
                    # 计分因子用百分位分；参考项用原始值（规则类为规则分）
                    row["f_" + f["key"]] = f["raw"] if f.get("ref") else f["score"]
            rec.append(row)
    print(f"  回测样本 {len(rec)} 条，用时 {time.time() - t0:.0f} 秒")
    if not rec:
        return None
    R = pd.DataFrame(rec)
    for h in ("r5", "r20"):
        R["rel" + h[1:]] = R[h] - R.groupby("date")[h].transform("mean")
    dates = sorted(R["date"].unique())
    half = set(dates[: len(dates) // 2])
    nonov = set(dates[::4])

    def ic_of(key, h, sub=None):
        xs = []
        for d, g in R.groupby("date"):
            if sub is not None and d not in sub:
                continue
            xs.append(spearman(g[key], g[h]))
        return xs

    fl = {k: (lab, lay) for k, lay, lab, *_ in U.FACTOR_DEFS}
    keys = [("new", "新方案：市场确认 + 资金面 + 拥挤度调整", "合成"), ("old", "旧方案：技术面 + 资金面", "合成"),
            ("y", "新方案象限纵轴（不含拥挤度）", "层"), ("technical", "市场确认层", "层"), ("flow", "资金面层", "层"),
            ("crowd", "拥挤度（越高越拥挤）", "层")]
    for lk in ("technical", "flow", "crowd"):
        for k, (lab, lay) in fl.items():
            if lay == lk and "f_" + k in R:
                is_ref = k not in (cfg["factors"].get(lk) or {})
                keys.append(("f_" + k, lab, "参考项" if is_ref else {"technical": "市场确认", "flow": "资金面", "crowd": "拥挤度"}[lk]))
    res, ic_series = [], {}
    for key, lab, kind in keys:
        if key not in R or R[key].notna().sum() < 50:
            continue
        ic20 = ic_of(key, "rel20")
        h1 = ic_stats(ic_of(key, "rel20", half))
        h2 = ic_stats(ic_of(key, "rel20", set(dates) - half))
        res.append({"key": key, "label": lab, "kind": kind, "ic5": ic_stats(ic_of(key, "rel5")), "ic20": ic_stats(ic20),
                    "ic20_nonoverlap": ic_stats(ic_of(key, "rel20", nonov)),
                    "h1": h1 and h1["mean"], "h2": h2 and h2["mean"]})
        ic_series[key] = {"label": lab, "kind": kind, "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates],
                          "values": [None if v is None else round(v, 3) for v in ic20]}

    def quint(key):
        q, ls = [], []
        for d, g in R.dropna(subset=[key]).groupby("date"):
            if len(g) < 10:
                continue
            g = g.copy()
            g["q"] = pd.qcut(g[key].rank(method="first"), 5, labels=[1, 2, 3, 4, 5])
            m = g.groupby("q", observed=False)["rel20"].mean()
            q.append(m)
            if d in nonov:
                ls.append({"date": pd.Timestamp(d).strftime("%Y-%m-%d"), "ls": float(m[5] - m[1])})
        if not q:
            return None
        Q = pd.concat(q, axis=1).mean(axis=1)
        cum, path = 1.0, []
        for x in ls:
            cum *= 1 + x["ls"] / 100
            path.append({"date": x["date"], "cum": round((cum - 1) * 100, 2)})
        return {"q": [{"q": int(k), "rel20": round(float(v), 2)} for k, v in Q.items()],
                "ls_cum": path, "ls_hit": round(float(np.mean([x["ls"] > 0 for x in ls])) * 100) if ls else None}

    quints = {"new": quint("new"), "old": quint("old")}
    quint_old_fmt = quints["new"]["q"] if quints["new"] else None
    # 实盘：每日存档的综合分（含基本面）与之后 5 日收益
    live = None
    hp = DATA / "scores_history.csv"
    if hp.exists():
        H = pd.read_csv(hp)
        if "scheme" in H:
            H = H[H["scheme"].fillna("v1") == "v2"]  # 只评估新方案的实盘分数
        H["date"] = pd.to_datetime(H["date"])
        ics = []
        for d, g in H.groupby("date"):
            fr = []
            for _, x in g.iterrows():
                px = prices.get(x["code"])
                if px is None:
                    fr.append(None)
                    continue
                fut = px[px.index > d]
                cur = px[px.index <= d]
                fr.append(float(fut["close"].iloc[4] / cur["close"].iloc[-1] - 1) * 100 if len(fut) >= 5 and len(cur) else None)
            g = g.assign(r5=fr).dropna(subset=["r5"])
            if len(g) >= 10:
                ics.append(spearman(g["score"], g["r5"] - g["r5"].mean()))
        live = {"days": int(H["date"].nunique()), "ic5": ic_stats(ics), "n_eval": len([x for x in ics if x is not None])}
    out = {"generated_at": now_str(), "period": [samples[0].strftime("%Y-%m-%d"), samples[-1].strftime("%Y-%m-%d")],
           "n_dates": len(dates), "n_obs": len(R), "results": res, "ic_series": ic_series, "quintiles": quint_old_fmt,
           "quints": quints, "live": live,
           "note": "历史回测只覆盖市场确认、资金面和拥挤度；预期层（一致预期）没有可回溯的历史，靠每日因子存档（factors_history.csv）逐日积累，约两三个月后可测。"
                   "新方案用截面百分位，旧方案用固定区间线性打分。"}
    write_json("verify.json", out)
    return out


def run_all(cfg, sbm=None):
    res = {}
    import market_ext as MX
    MX.OFFLINE = OFFLINE

    def mx(fn):
        out = fn(cfg)
        WARN.extend(MX.WARN)
        MX.WARN.clear()
        return out

    for name, fn in (("crowding", lambda: build_crowding(cfg, sbm)), ("verify", lambda: build_verify(cfg)),
                     ("etf", lambda: build_etf(cfg)), ("etf_cn", lambda: mx(MX.build_etf_cn)),
                     ("market_crowding", lambda: mx(MX.build_market_crowding)), ("ccass", lambda: build_ccass(cfg))):
        try:
            res[name] = fn()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{name} 模块失败：{e}")
            res[name] = None
    return res


if __name__ == "__main__":
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    sbm = None
    p = DATA / "southbound_module.json"
    if p.exists():
        sbm = json.loads(p.read_text(encoding="utf-8"))
    run_all(cfg, sbm)
