#!/usr/bin/env python3
"""PE band：自选股中的港股，近 5 年「未来 12 个月一致预期 PE」及均值 ±1σ / ±2σ → data/pe_band.json。

- 一致预期 EPS：同花顺 iFinD ths_fore_eps_mean_consensus_hks，参数 [财年, 截止日]，截止日取历史月末，
  所以历史可以一次回补。每个月末存一份，缓存 data/mkt/pe_band_eps.csv，之后每次只补新月份和今天。
- 未来 12 个月 EPS（NTM）= 按月份把当前财年和下一财年 EPS 加权（财年结束月取自 Yahoo lastFiscalYearEnd）。
  缺一个财年且其权重不到一半时，用另一个代替。
- 股价：Yahoo 周线收盘（不复权分红，只按拆股调整）；EPS 是财报货币，按当周汇率换成股价货币。
- EPS ≤ 0、PE > 300 或超过自身中位数 3 倍的点不画、不计入均值。
- iFinD EPS 货币默认按 Yahoo financialCurrency；不一致的在 config.yaml stocks 里写 pe_ccy（如赤子城 CNY）。美股（只在美国上市的中概）iFinD 没有，暂不覆盖。
日志只打印数量，不打印数值（仓库公开）。
"""
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consensus_ifind as C  # noqa: E402
import ifind  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "mkt" / "pe_band_eps.csv"
META = ROOT / "data" / "mkt" / "pe_band_meta.json"
OUT = ROOT / "data" / "pe_band.json"
YEARS = 5
MAX_CALLS = 400          # 单次运行 iFinD 调用上限（首次回补约 150–200 次）
CHUNK = 40
IND = C.IND["eps"] + "_hks"


def month_ends(today):
    out, d = [], date(today.year, today.month, 1) - timedelta(days=1)
    start = date(today.year - YEARS, today.month, 1)
    while d >= start:
        out.append(d)
        d = date(d.year, d.month, 1) - timedelta(days=1)
    return sorted(out)


def cur_fy(d, fe):
    """d 所在财年的标签（财年结束那一年）。fe = 财年结束月。"""
    return d.year if d.month <= fe else d.year + 1


def ntm_weights(d, fe):
    """返回 [(财年, 权重)]：从 d 的下个月起算 12 个月，当前财年剩余月数 / 12，其余给下一财年。
    （快照取月末，用于之后一个月，所以当月不算。）"""
    nx = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    a = cur_fy(nx, fe)
    k = (a - nx.year) * 12 + (fe - nx.month) + 1
    k = max(0, min(12, k))
    return [(a, k / 12), (a + 1, 1 - k / 12)]


def load_meta(codes):
    import yfinance as yf

    meta = json.loads(META.read_text()) if META.exists() else {}
    for c in codes:
        m = meta.get(c)
        if m and m.get("ok"):
            continue
        try:
            info = yf.Ticker(c).info or {}
            fe = 12
            ts = info.get("lastFiscalYearEnd")
            if ts:
                fe = datetime.utcfromtimestamp(int(ts)).month
            meta[c] = {"fin_ccy": info.get("financialCurrency") or info.get("currency"),
                       "px_ccy": info.get("currency") or "HKD", "fy_end": fe, "ok": bool(ts and info.get("financialCurrency"))}
        except Exception:  # noqa: BLE001
            meta.setdefault(c, {"fin_ccy": None, "px_ccy": "HKD", "fy_end": 12, "ok": False})
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    return meta


def fetch_eps(codes, meta, today):
    """补缓存：每个月末 + 今天，每只股票需要的两个财年。"""
    cache = pd.read_csv(CACHE, dtype={"code": str}) if CACHE.exists() else pd.DataFrame(columns=["asof", "code", "fy", "eps"])
    # 只保留月末和最近一天（之前运行存的「今天」过期就丢掉）
    mes = {d.isoformat() for d in month_ends(today)}
    have = set(zip(cache["asof"].astype(str), cache["code"], cache["fy"].astype(int)))
    # 已查过但无值的也要记住，避免每次重复查：eps 为空的行同样保留
    todo = {}  # (asof, fy) -> [codes]
    for d in sorted(mes) + [today.isoformat()]:
        dd = date.fromisoformat(d)
        for c in codes:
            fe = meta[c]["fy_end"]
            for fy, w in ntm_weights(dd, fe):
                if w <= 0:
                    continue
                if d != today.isoformat() and (d, c, fy) in have:
                    continue
                todo.setdefault((d, fy), []).append(c)
    by_ic = {C.ifind_code(c): c for c in codes}
    rows, calls, fails = [], 0, 0
    # 新的日期优先：先保证今天和最近几年
    for (d, fy) in sorted(todo, key=lambda k: k[0], reverse=True):
        cs = todo[(d, fy)]
        for i in range(0, len(cs), CHUNK):
            if calls >= MAX_CALLS:
                break
            part = cs[i:i + CHUNK]
            calls += 1
            got = {}
            try:
                j = ifind.post("basic_data_service", {"codes": ",".join(C.ifind_code(c) for c in part),
                                                      "indipara": [{"indicator": IND, "indiparams": [str(fy), d]}]})
                for t in j.get("tables") or []:
                    v = (t.get("table") or {}).get(IND)
                    v = v[0] if isinstance(v, list) and v else v
                    if t.get("thscode") in by_ic:
                        got[by_ic[t["thscode"]]] = C._num(v)
            except Exception:  # noqa: BLE001
                fails += 1
                continue
            for c in part:
                rows.append({"asof": d, "code": c, "fy": fy, "eps": got.get(c)})
    new = pd.DataFrame(rows)
    keep = cache[cache["asof"].astype(str).isin(mes)]
    allc = pd.concat([keep, new], ignore_index=True) if len(new) else keep
    allc = allc.drop_duplicates(["asof", "code", "fy"], keep="last").sort_values(["code", "asof", "fy"])
    allc.to_csv(CACHE, index=False)
    left = sum(len(v) for v in todo.values()) - len(rows)
    print(f"  iFinD 调用 {calls} 次，失败 {fails} 次，新取 {len(rows)} 条，未补完 {max(0, left)} 条")
    return allc


def ntm_series(cache, code, fe):
    """返回 {asof: ntm_eps}（财报货币）。"""
    sub = cache[cache["code"] == code]
    eps = {(str(r.asof), int(r.fy)): r.eps for r in sub.itertuples() if pd.notna(r.eps)}
    out = {}
    for d in sorted({str(x) for x in sub["asof"]}):
        w = ntm_weights(date.fromisoformat(d), fe)
        (a, wa), (b, wb) = w
        ea, eb = eps.get((d, a)), eps.get((d, b))
        # 缺一个财年时，只有缺的那个权重不到一半才用另一个代替
        if ea is None and eb is None:
            continue
        if ea is None:
            if wa > 0.5:
                continue
            v = eb
        elif eb is None:
            if wb > 0.5:
                continue
            v = ea
        else:
            v = wa * ea + wb * eb
        out[d] = v
    return out


def us_band(stocks, start):
    """美股（只在美国上市的中概）：iFinD 没有，用 Yahoo 每季实际 EPS（经调整，earnings_dates 的 Reported EPS）
    滚动 4 个季度 = 过去 12 个月 EPS（TTM），周线 PE = 股价 / TTM EPS。是「历史 PE」，不是一致预期 PE。
    EPS 货币：Yahoo 中概常用人民币，用 info.trailingPE 反推的 TTM EPS 判断要不要按汇率换算。"""
    import yfinance as yf

    out, fails = {}, 0
    for s in stocks:
        c = s["code"]
        try:
            t = yf.Ticker(c)
            info = t.info or {}
            ed = t.get_earnings_dates(limit=40)
            p = t.history(start=start, interval="1wk", auto_adjust=False)["Close"].dropna()
        except Exception:  # noqa: BLE001
            fails += 1
            continue
        if ed is None or ed.empty or len(p) < 52:
            fails += 1
            continue
        p.index = pd.to_datetime(p.index).tz_localize(None)
        r = ed["Reported EPS"].dropna()
        r.index = pd.to_datetime(r.index).tz_localize(None).normalize()
        r = r[~r.index.duplicated()].sort_index()
        if len(r) < 8:
            fails += 1
            continue
        ttm = r.rolling(4).sum().dropna()
        px_ccy = info.get("currency") or "USD"
        fin = info.get("financialCurrency") or px_ccy
        fxs = None
        mult = "1"
        if fin != px_ccy:
            try:
                fxs = yf.Ticker(f"{fin}{px_ccy}=X").history(start=start, interval="1wk")["Close"]
                fxs.index = pd.to_datetime(fxs.index).tz_localize(None)
            except Exception:  # noqa: BLE001
                fxs = None
        e_w = ttm.reindex(p.index.union(ttm.index)).ffill().reindex(p.index)
        # 判断 EPS 货币：用 Yahoo 的 trailingPE 反推出以股价货币计的 TTM EPS，与两种假设比
        tpe = info.get("trailingPE")
        if fxs is not None and not fxs.empty:
            fx_w = fxs.reindex(p.index.union(fxs.index)).ffill().reindex(p.index).bfill()
            conv = e_w * fx_w
            if tpe and float(tpe) > 0 and pd.notna(e_w.iloc[-1]) and e_w.iloc[-1] > 0:
                ref = float(p.iloc[-1]) / float(tpe)
                import math
                d1 = abs(math.log(ref / float(e_w.iloc[-1])))
                d2 = abs(math.log(ref / float(conv.iloc[-1])))
                if d2 < d1:
                    e_w, mult = conv, "fx"
            else:
                e_w, mult = conv, "fx"
        pe = p / e_w
        pe[(e_w <= 0) | (pe > 300)] = float("nan")
        med = pe.dropna().median()
        n_excl = int((pe > 3 * med).sum()) if pd.notna(med) else 0
        if pd.notna(med):
            pe[pe > 3 * med] = float("nan")
        valid = pe.dropna()
        if len(valid) < 52:
            fails += 1
            continue
        mu, sd = float(valid.mean()), float(valid.std())
        cur = float(pe.iloc[-1]) if pd.notna(pe.iloc[-1]) else None
        out[c] = {
            "dates": [d.strftime("%Y-%m-%d") for d in pe.index],
            "pe": [None if pd.isna(v) else round(float(v), 2) for v in pe],
            "price": [round(float(v), 3) for v in p],
            "eps_ntm": [None if pd.isna(v) else round(float(v), 4) for v in e_w],
            "mean": round(mu, 2), "sd": round(sd, 2), "cur": None if cur is None else round(cur, 2),
            "pctile": None if cur is None else round(float((valid < cur).mean() * 100), 0),
            "z": None if cur is None or not sd else round((cur - mu) / sd, 2),
            "n_weeks": int(len(valid)), "n_excl": n_excl, "start": valid.index[0].strftime("%Y-%m"),
            "ccy": px_ccy, "basis": "ttm", "eps_fx": mult,
            "yahoo_trailing_pe": round(float(tpe), 2) if tpe else None,
        }
    print(f"  美股 PE band：{len(out)}/{len(stocks)} 只，失败 {fails} 只")
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = [s for s in cfg["stocks"] if str(s["code"]).endswith(".HK")]
    us_stocks = [s for s in cfg["stocks"] if C.ifind_code(s["code"]) is None]
    codes = [s["code"] for s in stocks]
    today = date.today()
    start = (today - timedelta(days=365 * YEARS + 10)).isoformat()
    if "--us-only" in sys.argv:  # 分支上试跑：只算美股，并入现有文件
        old = json.loads(OUT.read_text()) if OUT.exists() else {"stocks": {}}
        old["stocks"].update(us_band(us_stocks, start))
        OUT.write_text(json.dumps(old, ensure_ascii=False))
        return
    if not ifind.enabled():
        print("iFinD 未配置，跳过 PE band")
        return
    import yfinance as yf

    meta = load_meta(codes)
    cache = fetch_eps(codes, meta, today)

    px = yf.download(codes, start=start, interval="1wk", auto_adjust=False, progress=False, group_by="column")["Close"]
    if isinstance(px, pd.Series):
        px = px.to_frame(codes[0])
    px.index = pd.to_datetime(px.index).tz_localize(None)
    fx = {}
    for s in stocks:
        c, m = s["code"], meta[s["code"]]
        k = (s.get("pe_ccy") or m.get("fin_ccy") or m["px_ccy"], m["px_ccy"])
        if k[0] == k[1] or k in fx:
            continue
        try:
            h = yf.Ticker(f"{k[0]}{k[1]}=X").history(start=start, interval="1wk")["Close"]
            h.index = pd.to_datetime(h.index).tz_localize(None)
            fx[k] = h
        except Exception:  # noqa: BLE001
            fx[k] = None

    res, ok = {}, 0
    for s in stocks:
        c = s["code"]
        m = meta[c]
        ntm = ntm_series(cache, c, m["fy_end"])
        if c not in px or not ntm:
            continue
        p = px[c].dropna()
        if len(p) < 20:
            continue
        e = pd.Series(ntm)
        e.index = pd.to_datetime(e.index)
        e = e.sort_index()
        # 每周用不晚于当周的最近一次快照；最后一个点用今天的快照
        e_w = e.reindex(p.index.union(e.index)).ffill().reindex(p.index)
        k = (s.get("pe_ccy") or m.get("fin_ccy") or m["px_ccy"], m["px_ccy"])
        if k[0] != k[1]:
            f = fx.get(k)
            if f is None or f.empty:
                continue
            fxw = f.reindex(p.index.union(f.index)).ffill().reindex(p.index).bfill()
            e_w = e_w * fxw
        pe = p / e_w
        pe[(e_w <= 0) | (pe > 300)] = float("nan")
        # EPS 接近 0（亏损转盈前后）时 PE 会冲到几十上百倍，把均值和 σ 撑爆：超过中位数 3 倍的点不画、不计入
        med = pe.dropna().median()
        n_excl = int((pe > 3 * med).sum()) if pd.notna(med) else 0
        if pd.notna(med):
            pe[pe > 3 * med] = float("nan")
        valid = pe.dropna()
        if len(valid) < 52:
            continue
        mu, sd = float(valid.mean()), float(valid.std())
        cur = float(pe.iloc[-1]) if pd.notna(pe.iloc[-1]) else None
        res[c] = {
            "dates": [d.strftime("%Y-%m-%d") for d in pe.index],
            "pe": [None if pd.isna(v) else round(float(v), 2) for v in pe],
            "price": [round(float(v), 3) for v in p],
            "eps_ntm": [None if pd.isna(v) else round(float(v), 4) for v in e_w],
            "mean": round(mu, 2), "sd": round(sd, 2), "cur": None if cur is None else round(cur, 2),
            "pctile": None if cur is None else round(float((valid < cur).mean() * 100), 0),
            "z": None if cur is None or not sd else round((cur - mu) / sd, 2),
            "n_weeks": int(len(valid)), "n_excl": n_excl, "start": valid.index[0].strftime("%Y-%m"),
            "fy_end": m["fy_end"], "ccy": m["px_ccy"], "basis": "ntm",
        }
        ok += 1
    try:
        res.update(us_band(us_stocks, start))
    except Exception as e:  # noqa: BLE001
        print(f"  美股 PE band 失败：{type(e).__name__}")
    OUT.write_text(json.dumps({"as_of": today.isoformat(), "years": YEARS, "stocks": res}, ensure_ascii=False))
    print(f"PE band 完成：{ok}/{len(codes)} 只")


if __name__ == "__main__":
    main()
