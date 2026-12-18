#!/usr/bin/env python3
"""资金面 · 空头拥挤与逼空风险（data/squeeze.json）。研究看板，不进打分。

港股（一手港股）
  - 证监会每周淡仓（data/mkt/sfc_short_stock.csv，shortmargin.py 维护）：淡仓占实际流通股、4 周变化、回补天数
  - 港交所每日卖空成交（data/hk_short.json）：卖空比例 5 / 20 / 60 日
  - 实际流通股 = data/free_float.json（free_float.py：CCASS 扣 H 股全流通 / Yahoo floatShares 取小），没有时退回总股本
美股（ADR 与只在美国上市的）
  - FINRA 汇总空头头寸（api.finra.org consolidatedShortInterest，每月两次，约晚两周公布）：空头股数、回补天数、历史
  - 占流通股：按 Yahoo 的 sharesShort / shortPercentOfFloat 推出流通股，再用 FINRA 股数计算
价格与触发条件：data/prices/*.csv、latest.json（20 日涨跌、港股通持股比例）

借券利用率 / 费率：没有能从 GitHub 访问的免费来源（盈透公开借券文件、iborrowdesk 都连不上），页面上注明，暂不展示。
日志只打印数量和日期。
"""
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
FINRA = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
WARN = []
FF, SB = {}, None


def warn(m):
    WARN.append(m)
    print("  ! " + m, flush=True)


def r(v, d=2):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else round(v, d)


def load_json(p, d):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return d


def us_ticker(s):
    """股票的美股代码：本身是美股，或 consensus_code 是美股代码（ADR）。"""
    c = s.get("code", "")
    if not c.endswith(".HK"):
        return c
    cc = s.get("consensus_code") or ""
    return cc if cc and not cc.endswith(".HK") else None


def prices(code):
    p = DATA / "prices" / f"{code}.csv"
    if not p.exists():
        return None
    try:
        df = pd.read_csv(p, parse_dates=["date"]).dropna(subset=["close"]).sort_values("date")
        return df.set_index("date")
    except Exception:  # noqa: BLE001
        return None


# ---------------- FINRA ----------------
def finra_fetch(tickers, since):
    """返回 DataFrame：sym, date, qty, prev, adv, dtc。按缓存增量补。"""
    cache_p = MKT / "finra_si.csv"
    try:
        cache = pd.read_csv(cache_p, dtype={"sym": str})
    except Exception:  # noqa: BLE001
        cache = pd.DataFrame(columns=["sym", "date", "qty", "prev", "adv", "dtc"])
    rows = []
    for i in range(0, len(tickers), 20):
        chunk = tickers[i:i + 20]
        body = {"limit": 5000, "domainFilters": [{"fieldName": "symbolCode", "values": chunk}],
                "compareFilters": [{"compareType": "GREATER", "fieldName": "settlementDate", "fieldValue": since}]}
        for _ in range(3):
            try:
                x = requests.post(FINRA, json=body, headers={"Accept": "application/json"}, timeout=60)
                if x.status_code == 200:
                    for d in x.json() or []:
                        rows.append({"sym": d.get("symbolCode"), "date": d.get("settlementDate"),
                                     "qty": d.get("currentShortPositionQuantity"), "prev": d.get("previousShortPositionQuantity"),
                                     "adv": d.get("averageDailyVolumeQuantity"), "dtc": d.get("daysToCoverQuantity")})
                    break
                warn(f"FINRA 返回 {x.status_code}")
            except Exception as e:  # noqa: BLE001
                warn(f"FINRA 请求失败 {type(e).__name__}")
    new = pd.DataFrame(rows)
    df = pd.concat([cache, new], ignore_index=True) if len(new) else cache
    if len(df):
        df = df.dropna(subset=["sym", "date"]).drop_duplicates(["sym", "date"], keep="last").sort_values(["sym", "date"])
        df.to_csv(cache_p, index=False)
    print(f"FINRA：本次取到 {len(new)} 条，缓存 {len(df)} 条，最新结算日 {df['date'].max() if len(df) else '-'}", flush=True)
    return df


# ---------------- 打分辅助 ----------------
def pct_rank(vals):
    """截面百分位 0–100（None 保持 None）。"""
    s = pd.Series(vals, dtype="float64")
    ok = s.notna()
    out = pd.Series([None] * len(s), dtype="object")
    if ok.sum() >= 3:
        out[ok] = (s[ok].rank(pct=True) * 100).round(0)
    return list(out)


def weighted(parts):
    """parts: [(score, w)]，可用权重 ≥ 一半才出分。"""
    tw = sum(w for _, w in parts)
    got = [(s, w) for s, w in parts if s is not None and not (isinstance(s, float) and math.isnan(s))]
    gw = sum(w for _, w in got)
    if not got or gw < tw * 0.5:
        return None
    return round(sum(s * w for s, w in got) / gw, 0)


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    latest = load_json(DATA / "latest.json", {})
    L = {s["code"]: s for s in latest.get("stocks", [])}
    hks = load_json(DATA / "hk_short.json", {})
    H = {s["code"]: s for s in hks.get("stocks", [])}
    cons = (load_json(DATA / "consensus_cache.json", {}) or {}).get("items", {})
    stocks = cfg.get("stocks", [])
    global FF, SB
    FF = (load_json(DATA / "free_float.json", {}) or {}).get("stocks", {})
    try:
        SB = pd.read_csv(DATA / "southbound.csv", dtype={"hk_code": str})
        SB["hk_code"] = SB["hk_code"].str.zfill(5)
    except Exception:  # noqa: BLE001
        SB = pd.DataFrame(columns=["date", "hk_code", "shares", "pct", "src"])

    # 证监会淡仓周度历史（只取自选股）
    try:
        sfc = pd.read_csv(MKT / "sfc_short_stock.csv", dtype={"code": str})
        sfc["code"] = sfc["code"].str.zfill(5)
    except Exception:  # noqa: BLE001
        sfc = pd.DataFrame(columns=["date", "code", "sh", "hkd"])
        warn("淡仓文件读不到")

    tick = sorted({t for t in (us_ticker(s) for s in stocks) if t})
    since = (datetime.now(HKT) - timedelta(days=400)).strftime("%Y-%m-%d")
    fin = finra_fetch(tick, since) if tick else pd.DataFrame()

    out = []
    for s in stocks:
        code, hk = s["code"], s.get("hk_code") or ""
        ls = L.get(code, {})
        row = {"code": code, "name": s.get("name"), "sector": s.get("sector"), "sub": s.get("sub"),
               "hk_code": hk or None, "us": us_ticker(s), "price": ls.get("price"), "ccy": ls.get("currency"),
               "chg_20d": ls.get("chg_20d"), "mcap_hkd_b": ls.get("mcap_hkd_b"), "adv_hkd_m": ls.get("adv_hkd_m"),
               "next_earnings": ls.get("next_earnings")}
        # ---- 价格触发：价格 vs 20 日均线、距 60 日低点 ----
        px = prices(code)
        if px is not None and len(px) >= 60:
            c = px["close"]
            row["above_ma20"] = bool(c.iloc[-1] > c.iloc[-20:].mean())
            row["off_low60"] = r((c.iloc[-1] / c.iloc[-60:].min() - 1) * 100, 1)
            row["chg_5d"] = r((c.iloc[-1] / c.iloc[-6] - 1) * 100, 1)
            w = c.resample("W-FRI").last().dropna().iloc[-52:]
            row["px_dates"] = [d.strftime("%Y-%m-%d") for d in w.index]
            row["px"] = [r(v, 2) for v in w.values]
        # ---- 港股 ----
        if hk:
            h = H.get(hk, {})
            ff = FF.get(hk) or {}
            shares = ff.get("float_sh")  # 实际流通股（free_float.py），没有时退回总股本
            if not shares and ls.get("mcap_hkd_b") and ls.get("price") and ls.get("currency") == "HKD":
                shares = ls["mcap_hkd_b"] * 1e8 / ls["price"]
            row["float_ratio"], row["float_src"], row["float_note"] = ff.get("ratio"), ff.get("src") or "总股本", ff.get("note") or ""
            g = sfc[sfc["code"] == hk].sort_values("date")
            if len(g):
                last = g.iloc[-1]
                row["sfc_date"] = last["date"]
                row["sfc_hkd"] = r(last["hkd"] / 1e8, 2)
                if shares:
                    row["sfc_pct"] = r(last["sh"] / shares * 100, 2)
                    gg = g.iloc[-52:]
                    row["sfc_dates"] = list(gg["date"])
                    row["sfc_pct_s"] = [r(v / shares * 100, 2) for v in gg["sh"]]
                    hist = (g["sh"] / shares * 100).iloc[-52:]
                    if len(hist) >= 20:
                        row["sfc_pctile"] = r((hist <= hist.iloc[-1]).mean() * 100, 0)
                if len(g) >= 2 and g.iloc[-2]["sh"] > 0:
                    row["sfc_chg1"] = r((last["sh"] / g.iloc[-2]["sh"] - 1) * 100, 1)
                if len(g) >= 5 and g.iloc[-5]["sh"] > 0:
                    row["sfc_chg4"] = r((last["sh"] / g.iloc[-5]["sh"] - 1) * 100, 1)
            row["dtc_hk"] = h.get("dtc")
            row["sr_ma5"], row["sr_ma20"], row["sr_ma60"] = h.get("ma5"), h.get("ma20"), h.get("ma60")
            sbh = SB[SB["hk_code"] == hk].sort_values("date").drop_duplicates("date", keep="last") if len(SB) else SB
            if shares and len(sbh) >= 6:
                v = sbh["shares"].astype(float).values
                row["sb_chg5"] = r((v[-1] - v[-6]) / shares * 100, 2)   # 港股通持股 5 日变化，占流通股百分点
        # ---- 美股 ----
        t = row["us"]
        if t and len(fin):
            g = fin[fin["sym"] == t].sort_values("date")
            if len(g):
                last = g.iloc[-1]
                row["si_date"] = last["date"]
                row["si_sh_m"] = r(last["qty"] / 1e6, 2)
                row["dtc_us"] = r(last["dtc"], 1)
                if last.get("prev") and last["prev"] > 0:
                    row["si_chg1"] = r((last["qty"] / last["prev"] - 1) * 100, 1)
                if len(g) >= 3 and g.iloc[-3]["qty"] > 0:
                    row["si_chg2"] = r((last["qty"] / g.iloc[-3]["qty"] - 1) * 100, 1)  # 约一个月
                c = cons.get(t) or {}
                flt = None
                if c.get("shares_short") and c.get("short_float"):
                    flt = c["shares_short"] / (c["short_float"] / 100)
                gg = g.iloc[-26:]
                row["si_dates"] = list(gg["date"])
                row["si_s"] = [r(v / 1e6, 2) for v in gg["qty"]]
                row["dtc_s"] = [r(v, 1) for v in gg["dtc"]]
                if flt:
                    row["si_float"] = r(last["qty"] / flt * 100, 2)
                    row["si_float_s"] = [r(v / flt * 100, 2) for v in gg["qty"]]
            if row.get("si_float") is None:
                c = cons.get(t) or {}
                if c.get("short_float") is not None:
                    row["si_float"] = r(c["short_float"], 2)
                    row["si_src"] = "Yahoo"
        out.append(row)

    # ---- 空头拥挤分：港股、美股各自在池内排百分位，取较高的一边 ----
    def side_score(keys_w):
        cols = {k: pct_rank([o.get(k) for o in out]) for k, _ in keys_w}
        return [weighted([(cols[k][i], w) for k, w in keys_w]) for i in range(len(out))]
    hk_sc = side_score([("sfc_pct", 45), ("dtc_hk", 30), ("sr_ma20", 15), ("sfc_chg4", 10)])
    us_sc = side_score([("si_float", 45), ("dtc_us", 30), ("si_chg2", 10)])
    for o, a, b in zip(out, hk_sc, us_sc):
        o["crowd_hk"], o["crowd_us"] = a, b
        if a is None and b is None:
            o["crowd"], o["crowd_side"] = None, None
        else:
            o["crowd"] = max(x for x in (a, b) if x is not None)
            o["crowd_side"] = "港股" if (a is not None and (b is None or a >= b)) else "美股"
        # 触发条件（价格转强 / 空头开始回补 / 南向买入 / 业绩临近）
        trig = []
        if o.get("above_ma20") and (o.get("chg_5d") or 0) > 3:
            trig.append("股价站上 20 日线、5 日 +" + f"{o['chg_5d']:.0f}%")
        elif o.get("off_low60") is not None and o["off_low60"] >= 15:
            trig.append(f"较 60 日低点反弹 {o['off_low60']:.0f}%")
        if (o.get("sfc_chg1") or 0) <= -5:
            trig.append(f"淡仓周减 {abs(o['sfc_chg1']):.0f}%")
        if (o.get("si_chg1") or 0) <= -10:
            trig.append(f"美股空头半月减 {abs(o['si_chg1']):.0f}%")
        if (o.get("sb_chg5") or 0) >= 0.3:
            trig.append(f"港股通 5 日增持 {o['sb_chg5']:.1f}pp")
        ne = o.get("next_earnings")
        try:
            dd = (datetime.strptime(ne[:10], "%Y-%m-%d").date() - datetime.now(HKT).date()).days if ne else None
        except Exception:  # noqa: BLE001
            dd = None
        if dd is not None and 0 <= dd <= 14:
            trig.append(f"{dd} 天后业绩")
        o["triggers"] = trig
        c = o["crowd"]
        if c is None:
            o["risk"] = None
        elif c >= 70 and len(trig) >= 2:
            o["risk"] = "高"
        elif (c >= 70 and trig) or (c >= 85):
            o["risk"] = "中"
        else:
            o["risk"] = "低"

    # 汇总
    def med(k):
        v = [o[k] for o in out if o.get(k) is not None]
        return r(float(np.median(v)), 2) if v else None
    m = hks.get("market", {}) or {}
    res = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "sfc_date": max([o["sfc_date"] for o in out if o.get("sfc_date")] or [None], key=lambda x: x or ""),
        "si_date": max([o["si_date"] for o in out if o.get("si_date")] or [None], key=lambda x: x or ""),
        "summary": {"hk_ratio": m.get("ratio"), "hk_ratio_ma60": m.get("ma60"), "hk_ratio_date": m.get("date"),
                    "sfc_total": ((hks.get("sfc") or {}).get("total") or {}).get("hkd"),
                    "sfc_total_chg4": ((hks.get("sfc") or {}).get("total") or {}).get("chg4"),
                    "med_sfc_pct": med("sfc_pct"), "med_si_float": med("si_float"),
                    "n_high": sum(1 for o in out if o.get("risk") == "高"),
                    "n_mid": sum(1 for o in out if o.get("risk") == "中")},
        "stocks": out,
        "warnings": WARN,
    }
    (DATA / "squeeze.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"squeeze.json：{len(out)} 只，港股淡仓 {sum(1 for o in out if o.get('sfc_pct') is not None)}，"
          f"美股空头 {sum(1 for o in out if o.get('si_float') is not None)}，高风险 {res['summary']['n_high']}，中 {res['summary']['n_mid']}", flush=True)


if __name__ == "__main__":
    main()
