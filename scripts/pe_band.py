#!/usr/bin/env python3
"""PE band：自选股，近 5 年「下一年 PE」（26 年的周用 2027 财年 EPS；用户 2026-12-17 定，原为未来 12 个月）及均值 ±1σ / ±2σ → data/pe_band.json。

- 一致预期 EPS：同花顺 iFinD ths_fore_eps_mean_consensus_hks，参数 [财年, 截止日]，截止日取历史月末，
  所以历史可以一次回补。每个月末存一份，缓存 data/mkt/pe_band_eps.csv，之后每次只补新月份和今天。
- 港股：每个月末快照取「下个月所在年份 + 1」财年的 iFinD 一致预期 EPS（财年标签 = 财年结束那一年）。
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
OUT_PX = ROOT / "data" / "pe_band_px.json"   # 周线股价 + 财年结束月：浏览器解密 BBG 历史 EPS 后自己算 PE band
OUT_FX = ROOT / "data" / "fx_weekly.json"     # 周线汇率（每单位外币折多少美元）
FX_CCY = ("CNY", "HKD", "EUR", "JPY", "KRW", "TWD", "GBP", "CHF")
YEARS = 5
STALE_DAYS = 62     # 快照超过这个天数不再沿用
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
    """返回 [(财年, 1.0)]：用「下一年」的财年 EPS（用户 2026-12-17 定：26 年用 27 年）。
    月末快照用于之后一个月，所以按下个月所在年份 +1；当天快照按当年 +1。财年标签 = 财年结束那一年。"""
    nx = d + timedelta(days=1)
    if nx.day != 1:
        nx = d
    return [(cur_fy(nx, fe) + 1, 1.0)]  # 12 月财年 = 当年 +1；非 12 月财年 = 当前财年的下一个（用户 2026-12-17 定）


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
    """返回 {asof: 下一年 EPS}（财报货币）。函数名沿用旧的 NTM。"""
    sub = cache[cache["code"] == code]
    eps = {(str(r.asof), int(r.fy)): r.eps for r in sub.itertuples() if pd.notna(r.eps)}
    out = {}
    for d in sorted({str(x) for x in sub["asof"]}):
        fy = ntm_weights(date.fromisoformat(d), fe)[0][0]
        v = eps.get((d, fy))
        if v is not None:
            out[d] = v
    return out


def _qe_of(report, fe):
    """财报发布日 → 对应的季度末（与财年结束月同余的月末，且至少早于发布日 20 天）。"""
    d = report - timedelta(days=20)
    y, m = d.year, d.month
    if d.day < 28:  # 当月月末在 d 之后，从上个月开始找
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    while (m - fe) % 3 != 0:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    nm = date(y + (m == 12), m % 12 + 1, 1)
    return nm - timedelta(days=1)


def us_band(stocks, start):
    """美股（只在美国上市的中概）：iFinD 没有。每周用「下一年」财年 EPS（26 年用 27 年）。
    Yahoo 没有历史一致预期，所以已完整披露的财年用实际 EPS（earnings_dates 的 Reported EPS，经调整，四季相加），
    还没披露完的两个财年用 Yahoo 当前一致预期（earnings_estimate 0y / +1y）。往年是事后实际值，与港股的时点预期不同。
    EPS 货币：Yahoo 中概常用人民币，用 info.trailingPE 反推的 TTM EPS 判断要不要按汇率换算。"""
    import math

    import yfinance as yf

    out, fails = {}, 0
    for s in stocks:
        c = s["code"]
        try:
            t = yf.Ticker(c)
            info = t.info or {}
            ed = t.get_earnings_dates(limit=40)
            est = t.earnings_estimate
            p = t.history(start=start, interval="1wk", auto_adjust=False)["Close"].dropna()
        except Exception:  # noqa: BLE001
            fails += 1
            continue
        if ed is None or ed.empty or len(p) < 52:
            fails += 1
            continue
        p.index = pd.to_datetime(p.index).tz_localize(None)
        fe = 12
        if info.get("lastFiscalYearEnd"):
            fe = datetime.utcfromtimestamp(int(info["lastFiscalYearEnd"])).month
        r = ed["Reported EPS"].dropna()
        r.index = pd.to_datetime(r.index).tz_localize(None).normalize()
        r = r[~r.index.duplicated()].sort_index()
        if len(r) < 4:
            fails += 1
            continue
        q = {}
        for d0, v in r.items():
            qe = _qe_of(d0.date(), fe)
            q[qe] = float(v)
        by_fy = {}
        for qe, v in q.items():
            by_fy.setdefault(cur_fy(qe, fe), []).append(v)
        actual = {fy: sum(v) for fy, v in by_fy.items() if len(v) == 4}
        fy_eps = dict(actual)
        # Yahoo 的 0y = 最近已披露季度之后、尚未披露完的财年（按最近一季推，不受中间缺季影响）
        qe_last = max(q)
        fy0 = cur_fy(qe_last, fe) + (1 if qe_last.month == fe else 0)
        try:
            if est is not None and not est.empty:
                for lab, off in (("0y", 0), ("+1y", 1)):
                    if lab in est.index and pd.notna(est.loc[lab, "avg"]):
                        fy_eps[fy0 + off] = float(est.loc[lab, "avg"])
        except Exception:  # noqa: BLE001
            pass
        if not fy_eps:
            fails += 1
            continue
        px_ccy = info.get("currency") or "USD"
        fin = info.get("financialCurrency") or px_ccy
        # 货币判断：最近四季实际 EPS 与 trailingPE 反推值比较
        ttm = sum(v for _, v in sorted(q.items())[-4:]) if len(q) >= 4 else None
        fxs, mult = None, "1"
        if fin != px_ccy:
            try:
                fxs = yf.Ticker(f"{fin}{px_ccy}=X").history(start=start, interval="1wk")["Close"]
                fxs.index = pd.to_datetime(fxs.index).tz_localize(None)
            except Exception:  # noqa: BLE001
                fxs = None
        tpe = info.get("trailingPE")
        use_fx = False
        if fxs is not None and not fxs.empty:
            use_fx = True
            if tpe and float(tpe) > 0 and ttm and ttm > 0:
                ref = float(p.iloc[-1]) / float(tpe)
                use_fx = abs(math.log(ref / (ttm * float(fxs.iloc[-1])))) < abs(math.log(ref / ttm))
        e_w = pd.Series([fy_eps.get(cur_fy(d.date(), fe) + 1) for d in p.index], index=p.index, dtype="float64")
        if use_fx:
            fx_w = fxs.reindex(p.index.union(fxs.index)).ffill().reindex(p.index).bfill()
            e_w, mult = e_w * fx_w, "fx"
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
            "ccy": px_ccy, "basis": "fy_next_actual", "eps_fx": mult, "fy_end": fe,
            "fy_actual": sorted(actual), "fy_est": sorted(set(fy_eps) - set(actual)),
            "yahoo_forward_pe": round(float(info["forwardPE"]), 2) if info.get("forwardPE") else None,
        }
    print(f"  美股 PE band：{len(out)}/{len(stocks)} 只，失败 {fails} 只")
    return out


def write_px(cfg, start, today):
    """不依赖 iFinD：自选股全部 47 只的周线收盘、股价货币、财年结束月，及周线汇率。
    BBG 历史一致预期只有密文（Actions 解不了），PE band 的 BBG 版在浏览器里用这些价格算。"""
    import yfinance as yf

    stocks = cfg["stocks"]
    codes = [s["code"] for s in stocks]
    fye_cfg = (cfg.get("earnings_calendar") or {}).get("fiscal_year_end") or {}
    meta = load_meta(codes)
    try:
        px = yf.download(codes, start=start, interval="1wk", auto_adjust=False, progress=False, group_by="column")["Close"]
        px.index = pd.to_datetime(px.index).tz_localize(None)
    except Exception as e:  # noqa: BLE001
        print(f"  周线股价失败：{type(e).__name__}")
        return
    out = {}
    for s in stocks:
        c = s["code"]
        if c not in px:
            continue
        p = px[c].dropna()
        if len(p) < 20:
            continue
        m = meta.get(c) or {}
        out[c] = {"dates": [d.strftime("%Y-%m-%d") for d in p.index], "price": [round(float(v), 3) for v in p],
                  "ccy": m.get("px_ccy") or ("HKD" if c.endswith(".HK") else "USD"),
                  "fy_end": int(fye_cfg.get(c) or m.get("fy_end") or 12)}
    OUT_PX.write_text(json.dumps({"as_of": today.isoformat(), "stocks": out}, ensure_ascii=False))
    fx = {}
    for k in FX_CCY:
        try:
            h = yf.Ticker(f"{k}USD=X").history(start=start, interval="1wk")["Close"].dropna()
            h.index = pd.to_datetime(h.index).tz_localize(None)
            if len(h) > 20:
                fx[k] = {"dates": [d.strftime("%Y-%m-%d") for d in h.index], "v": [float(f"{v:.6g}") for v in h]}
        except Exception:  # noqa: BLE001
            pass
    if fx:
        OUT_FX.write_text(json.dumps({"as_of": today.isoformat(), "usd_per": fx}, ensure_ascii=False))
    print(f"  周线股价 {len(out)}/{len(codes)} 只，汇率 {len(fx)}/{len(FX_CCY)} 种")


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = [s for s in cfg["stocks"] if str(s["code"]).endswith(".HK")]
    us_stocks = [s for s in cfg["stocks"] if C.ifind_code(s["code"]) is None]
    codes = [s["code"] for s in stocks]
    today = date.today()
    start = (today - timedelta(days=365 * YEARS + 10)).isoformat()
    try:
        write_px(cfg, start, today)
    except Exception as e:  # noqa: BLE001
        print(f"  周线股价 / 汇率失败：{type(e).__name__}")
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

    res, ok, skipped = {}, 0, {}
    for s in stocks:
        c = s["code"]
        m = meta[c]
        ntm = ntm_series(cache, c, m["fy_end"])
        if s.get("pe_band_skip"):  # 人工核对后口径不可用，写原因（config.yaml stocks）
            skipped[c] = str(s["pe_band_skip"])
            continue
        if c not in px or not ntm:
            continue
        p = px[c].dropna()
        if len(p) < 20:
            continue
        e = pd.Series(ntm)
        e.index = pd.to_datetime(e.index)
        e = e.sort_index()
        # 每周用不晚于当周的最近一次快照；最后一个点用今天的快照
        # 只用 62 天内的快照（最多跳过一个月末）：iFinD 某段时间没有数时留空，不拿更早、可能是另一财年的数顶上
        idx = p.index.union(e.index)
        e_w = e.reindex(idx).ffill().reindex(p.index)
        age = pd.Series(e.index, index=e.index).reindex(idx).ffill().reindex(p.index)
        e_w[(p.index - age).dt.days > STALE_DAYS] = float("nan")
        if (pd.Timestamp(today) - e.index[-1]).days <= STALE_DAYS:
            e_w.iloc[-1] = e.iloc[-1]  # 最后一周用最新（今天）的快照
        else:
            e_w.iloc[-1] = float("nan")
            skipped[c] = f"iFinD 一致预期最近一次是 {e.index[-1]:%Y-%m}，之后没有更新"
            continue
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
            "fy_end": m["fy_end"], "ccy": m["px_ccy"], "basis": "fy_next",
        }
        ok += 1
    try:
        res.update(us_band(us_stocks, start))
    except Exception as e:  # noqa: BLE001
        print(f"  美股 PE band 失败：{type(e).__name__}")
    OUT.write_text(json.dumps({"as_of": today.isoformat(), "years": YEARS, "stocks": res, "skipped": skipped}, ensure_ascii=False))
    print(f"  不显示 {len(skipped)} 只（原因写在 pe_band.json skipped）")
    print(f"PE band 完成：{ok}/{len(codes)} 只")


if __name__ == "__main__":
    main()
