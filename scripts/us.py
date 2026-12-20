#!/usr/bin/env python3
"""
美股板块（不含中概）：行情 + Yahoo 一致预期 + 截面打分 → data/us.json（列表）、data/us/detail/<代码>.json（个股拆解，点开才加载）

- 名单在 config.yaml `us.stocks`（来自用户 Coverage Tracker 的 Dashboard US 工作表）
- 打分复用 update.py 的因子与截面百分位（config.yaml factors / weights / signal），只在美股池内排名，
  不和 A/H 股自选股混排；资金面只有空头数据（沽空占流通股、空头月变化），台 / 韩 / 日股没有，按 50 分
- 一致预期一天只抓一次（data/us/consensus_cache.json），第二次运行直接复用
- 存档：data/us/consensus_history.csv（EPS FY1、目标价、覆盖家数）、data/us/factors_history.csv（全部因子原始值），之后测 IC 用
用法：
  python scripts/us.py          正常运行
  python scripts/us.py --demo   不联网，生成演示数据（只用来看页面）
"""
import json
import math
import os
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update as U  # noqa: E402

ROOT, DATA, HKT = U.ROOT, U.DATA, U.HKT
UD = DATA / "us"
DEMO = "--demo" in sys.argv
USD_HKD = U.USD_HKD
BETA_LABEL = "120日 beta（对基准）"


def load_cfg():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = []
    for s in (cfg.get("us") or {}).get("stocks") or []:
        s = dict(s)
        s["code"] = str(s["code"]).strip()
        s["benchmark"] = s.get("benchmark") or "QQQ"
        s["sector"] = s.get("sector") or "其他"
        s["layer"] = s.get("layer") or "其他"
        stocks.append(s)
    return cfg, stocks


def get_prices(codes):
    """一次批量下载 2 年日线；批量里缺的逐只补一次。不落盘（160 多只每天两次，仓库会涨得很快）。"""
    got = U.batch_yahoo(codes)
    miss = [c for c in codes if c not in got or len(got[c]) < 25]
    for c in miss:
        try:
            got[c] = U.retry(lambda: U.prices_from_yahoo(c), tries=2)
        except Exception:  # noqa: BLE001
            pass
    bad = [c for c in codes if c not in got or len(got[c]) < 25]
    print(f"  行情：{len(codes) - len(bad)}/{len(codes)} 只成功" + (f"，失败 {len(bad)} 只" if bad else ""))
    if bad:
        U.warn("行情没取到：" + "、".join(bad[:20]) + ("…" if len(bad) > 20 else ""))
    return got


def get_consensus_all(stocks):
    cp = UD / "consensus_cache.json"
    today_s = datetime.now(HKT).strftime("%Y-%m-%d")
    try:
        cache = json.loads(cp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    old = dict(cache.get("items") or {})
    if cache.get("date") != today_s or os.environ.get("FORCE_CONSENSUS") == "1":
        cache = {"date": today_s, "items": {}}
    # 2026-12-20 之前的缓存没有 earn_confirmed（业绩日是否公司已公布），重抓一次
    need = [s["code"] for s in stocks if s["code"] not in cache["items"] or "earn_confirmed" not in cache["items"][s["code"]]]

    def _get(code):
        try:
            return code, U.get_consensus(code), None
        except Exception as e:  # noqa: BLE001
            return code, {}, e

    ok = fail = 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for code, c, err in ex.map(_get, need):
            if err is None and c and (c.get("eps_fy1") is not None or c.get("market_cap") is not None):
                cache["items"][code] = c
                ok += 1
            else:
                fail += 1
                if code in old:  # 这次没取到（多为限流）：沿用上一次的
                    cache["items"][code] = old[code]

    def _js(o):
        if isinstance(o, (np.floating, np.integer)):
            return None if (isinstance(o, np.floating) and np.isnan(o)) else o.item()
        return str(o)

    cp.write_text(json.dumps(cache, ensure_ascii=False, default=_js), encoding="utf-8")
    print(f"  一致预期：今天已缓存 {len(stocks) - len(need)} 只，本次抓取 {len(need)} 只（成功 {ok}，失败 {fail}）")
    return cache["items"]


FX = {}
EARN = {}


def fx(a, b):
    if not a or not b or a == b:
        return 1.0
    if (a, b) not in FX:
        FX[(a, b)] = 1.0 if DEMO else U.get_fx(a, b)
    return FX[(a, b)]


def ccy_of(code, cons):
    c = cons.get("px_ccy")
    if c:
        return c
    return {".TW": "TWD", ".KS": "KRW", ".T": "JPY"}.get("." + code.split(".")[-1], "USD") if "." in code else "USD"


def demo_inputs(stocks):
    fake = [{"code": s["code"], "benchmark": s["benchmark"], "cons_code": s["code"], "hk_code": "", "sector": s["sector"]}
            for s in stocks]
    prices, cons, _, _ = U.demo_inputs(fake)
    rng = np.random.default_rng(11)
    for s in stocks:
        c = cons[s["code"]]
        c["market_cap"] = float(rng.lognormal(24, 1.2))
        c["mcap_ccy"] = c["px_ccy"] = c["fin_ccy"] = "USD"
        c["shares_short"] = float(rng.uniform(1e6, 5e7))
        c["shares_short_prior"] = c["shares_short"] * rng.uniform(0.8, 1.2)
        c["eps_fy0"] = c["eps_fy1"] / rng.uniform(1.0, 1.4)
    return prices, cons


def pct_chg(c, n):
    return round((c.iloc[-1] / c.iloc[-1 - n] - 1) * 100, 2) if len(c) > n else None


def r4(v, d=4):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), d)


def main():
    cfg, stocks = load_cfg()
    if not stocks:
        print("config.yaml 没有 us.stocks，跳过")
        return
    UD.mkdir(parents=True, exist_ok=True)
    now = datetime.now(HKT)
    print(f"== 美股板块：{len(stocks)} 只")
    if DEMO:
        prices, cons_all = demo_inputs(stocks)
    else:
        codes = sorted({s["code"] for s in stocks} | {s["benchmark"] for s in stocks})
        print("== 行情")
        prices = get_prices(codes)
        print("== 一致预期")
        cons_all = get_consensus_all(stocks)

    sig = cfg["signal"]
    today = now.date()
    global EARN
    try:
        EARN = json.loads((UD / "earnings_dates.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        EARN = {}
    ctx, raws, is_hk = {}, {}, {}
    for s in stocks:
        code = s["code"]
        px = prices.get(code)
        if px is None or len(px) < 25:
            continue
        try:
            px = px.dropna(subset=["close"])
            bench = prices.get(s["benchmark"])
            cons = dict(cons_all.get(code) or {})
            ccy = ccy_of(code, cons)
            cons["fx"] = fx(ccy, cons.get("fin_ccy") or ccy)
            price = float(px["close"].iloc[-1])
            # 美国上市的 ADR（如 TSM）：Yahoo 一致预期常是每 ADR 美元口径，financialCurrency 却写本币；
            # 按本币换算后 PE 不在 2–200 倍、而不换算在范围内时，按美元口径处理
            e1 = cons.get("eps_fy1")
            if "." not in code and cons.get("fx") not in (None, 1.0) and e1 and e1 > 0:
                pe_fx, pe_1 = price * cons["fx"] / e1, price / e1
                if not (2 <= pe_fx < 200) and 2 <= pe_1 < 200:
                    cons["fx"] = 1.0
                    cons["eps_usd_adr"] = True
            traw = U.technical_raw(px, bench)
            fraw = U.fundamental_raw(cons, price, s.get("pe_5y_avg"), s["name"])
            flraw = U.flow_raw("", None, {}, px, cons)
            to_usd = fx(ccy, "USD") or 0
            adv_usd = float((px["close"] * px["volume"]).iloc[-20:].mean()) * to_usd
            mc = cons.get("market_cap")
            mcap_usd = float(mc) * (fx(cons.get("mcap_ccy") or ccy, "USD") or 0) if mc else None
            raw = {**traw, **fraw, **flraw, "_sector": s["sector"], "_n_analysts": cons.get("n_analysts"),
                   "_adv_hkd": adv_usd * USD_HKD if adv_usd else None,
                   "_mcap_hkd": mcap_usd * USD_HKD if mcap_usd else None}
            raw["_fmcap_hkd"] = raw["_mcap_hkd"]
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            U.warn(f"{code} 计算出错，已跳过：{e}")
            continue
        raws[code] = raw
        is_hk[code] = False
        ctx[code] = (s, px, cons, price, ccy, traw, fraw, flraw, adv_usd, mcap_usd)

    scored = U.score_cross(raws, is_hk, cfg)
    rows, detail, fac_rows, cons_rows = [], {}, [], []
    for code, (s, px, cons, price, ccy, traw, fraw, flraw, adv_usd, mcap_usd) in ctx.items():
        r = scored[code]
        layers, comp, signal = r["layers"], r["score"], r["signal"]
        c = px["close"]
        as_of = px.index[-1].date()
        # 业绩日只放已公布的（用户 2026-12-20）：Alpha派 公告（us_extra.py 缓存）> Yahoo 标记已确认；估计日期不用
        ne, ne_src = None, None
        a = EARN.get(code) or {}
        if a.get("date") and a["date"] >= (today - timedelta(days=7)).isoformat():
            ne, ne_src = a["date"], "Alpha派 公告"
        elif cons.get("earn_confirmed") and cons.get("next_earnings") and cons["next_earnings"] >= (today - timedelta(days=7)).isoformat():
            ne, ne_src = cons["next_earnings"], "公司已公布（Yahoo 确认）"
        days_to = None
        try:
            days_to = (datetime.strptime(ne, "%Y-%m-%d").date() - today).days if ne else None
        except ValueError:
            ne = None
        if signal == "积极" and days_to is not None and 0 <= days_to <= sig.get("earnings_days", 7):
            signal = "中性"
        gaps = []
        n_an = int(cons.get("n_analysts") or 0)
        if n_an < sig.get("min_analysts", 5):
            gaps.append(f"覆盖券商 {n_an} 家，不足 {sig.get('min_analysts', 5)} 家，一致预期类因子不计分，预期层按 50 分")
        if cons.get("eps_fy1") is not None and cons["eps_fy1"] <= 0:
            gaps.append("下一财年预期仍亏损，PE 和利润增速不适用")
        if layers["flow"]["score"] is None:
            gaps.append("没有空头数据（Yahoo 只给美国上市股票的沽空数），资金面按 50 分")
        if r["liq_k"] < 1:
            gaps.append(f"日均成交额偏低，综合分已向 50 收缩（系数 {r['liq_k']:.2f}）")
        if r["small_cap"]:
            gaps.append("市值低于约 6.4 亿美元，市场确认层和拥挤度调整打折")
        if signal == "中性" and r["signal"] == "积极":
            gaps.append("业绩发布前 7 天内，积极信号暂时改为中性")
        if traw.get("ma_checks", 8) < 8:
            gaps.append("上市时间较短，均线和周线只用部分条件")
        for lk in layers:
            for f in layers[lk]["factors"]:
                if f["key"] == "beta_120":
                    f["label"] = BETA_LABEL
        hi52 = float(c.iloc[-250:].max())
        e1, e0 = cons.get("eps_fy1"), cons.get("eps_fy0")
        fxv = cons.get("fx")
        pe0 = price * fxv / e0 if e0 and e0 > 0 and fxv else None
        row = {
            "code": code, "name": s["name"], "cn": s.get("cn"), "layer": s["layer"], "sector": s["sector"],
            "desc": s.get("desc"), "benchmark": s["benchmark"], "ccy": ccy, "as_of": as_of.isoformat(),
            "price": round(price, 3),
            "chg_1d": pct_chg(c, 1), "chg_5d": pct_chg(c, 5), "chg_20d": pct_chg(c, 20), "chg_60d": pct_chg(c, 60),
            "chg_ytd": round((price / float(c[c.index < pd.Timestamp(f"{as_of.year}-01-01")].iloc[-1]) - 1) * 100, 2)
            if (c.index < pd.Timestamp(f"{as_of.year}-01-01")).any() else None,
            "dist_high": round((price / hi52 - 1) * 100, 2),
            "mcap_usd_b": None if not mcap_usd else round(mcap_usd / 1e9, 1),
            "adv_usd_m": None if not adv_usd else round(adv_usd / 1e6, 1),
            "pe_fy1": r4(fraw.get("pe_fy1"), 1),
            "pe_fy0": None if pe0 is None or not (0 < pe0 < 500) else round(pe0, 1),
            "pe_5y_avg": s.get("pe_5y_avg"),
            "eps_rev_30d": r4(fraw.get("eps_rev_30d"), 2), "eps_rev_90d": r4(fraw.get("eps_rev_90d"), 2),
            "rev_breadth": r4(fraw.get("rev_breadth"), 1), "eps_growth": r4(fraw.get("eps_growth_fy1"), 1),
            "rev_growth": r4(fraw.get("growth_fy1"), 1), "tp_upside": r4(fraw.get("tp_upside"), 1),
            "n_analysts": n_an or None, "short_float": r4(flraw.get("short_float"), 2),
            "short_chg_1m": r4(flraw.get("short_chg_1m"), 1),
            "next_earnings": ne, "earn_src": ne_src, "score": comp, "signal": signal,
            "L": {k: layers[k]["score"] for k in ("fundamental", "technical", "flow")},
            "crowd": r["crowd"], "x": r["x"], "y": r["y"],
            "reason": U.reason_text(layers, r["crowd"]),
            "spark": [round(float(v), 2) for v in (c.iloc[-60:] / c.iloc[-60] * 100).values] if len(c) >= 60 else None,
        }
        rows.append(row)
        ma = traw["ma"]
        ch = pd.DataFrame({"close": c, "ma60": ma[60], "ma250": ma[250]}).iloc[-250:]
        bench = prices.get(s["benchmark"])
        rel = None
        if bench is not None and len(bench):
            b = bench["close"].reindex(ch.index).ffill()
            if b.notna().any():
                rel = (ch["close"] / ch["close"].iloc[0]) / (b / b.dropna().iloc[0]) * 100
        detail[code] = {
            "layers": {k: {"name": v["name"], "score": v["score"], "cover": v.get("cover"),
                           "factors": [{x: f[x] for x in ("key", "label", "raw_fmt", "score", "w", "ref")} for f in v["factors"]]}
                       for k, v in layers.items()},
            "watch": U.watch_text(px, traw, ne, as_of), "gaps": gaps, "crowd_adj": r["crowd_adj"],
            "tp_mean": r4(cons.get("tp_mean"), 2), "eps_fy1": r4(e1, 3), "eps_fy0": r4(e0, 3),
            "fin_ccy": cons.get("fin_ccy"), "rec_key": cons.get("rec_key"), "up30": cons.get("up30"), "down30": cons.get("down30"),
            "chart": {"d": [x.strftime("%Y-%m-%d") for x in ch.index], "close": U.rnd(ch["close"], 3),
                      "ma60": U.rnd(ch["ma60"], 3), "ma250": U.rnd(ch["ma250"], 3),
                      "rel": None if rel is None else U.rnd(rel, 2)},
        }
        fr = {"date": as_of.isoformat(), "code": code, "score": comp, "x": r["x"], "y": r["y"], "crowd": r["crowd"]}
        for lk, _ in U.LAYERS:
            fr["L_" + lk] = layers[lk]["score"]
        for key, *_ in U.FACTOR_DEFS:
            if key in U.HK_ONLY or key == "crowd_mod":
                continue
            fr[key] = r4(raws[code].get(key))
        fr["pe_fy1"] = r4(raws[code].get("pe_fy1"))
        fac_rows.append(fr)
        cons_rows.append({"date": as_of.isoformat(), "code": code, "eps_fy1": cons.get("eps_fy1"),
                          "eps_fy0": cons.get("eps_fy0"), "tp_mean": cons.get("tp_mean"), "n_analysts": cons.get("n_analysts")})

    if not rows:
        U.warn("美股板块没有任何股票算出结果，沿用上次的 data/us.json")
        print("\n".join(U.WARNINGS))
        return
    rows.sort(key=lambda x: -(x["score"] if x["score"] is not None else -1))
    if not DEMO:
        U.merge_csv(UD / "factors_history.csv", pd.DataFrame(fac_rows), ["code", "date"])
        U.merge_csv(UD / "consensus_history.csv", pd.DataFrame(cons_rows), ["code", "date"])
    missing = [s["code"] for s in stocks if s["code"] not in ctx]
    out = {
        "demo": DEMO, "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "as_of": max(r["as_of"] for r in rows),
        "weights": cfg["weights"], "signal": {k: sig.get(k) for k in ("positive", "cautious", "min_analysts")},
        "layers": list(dict.fromkeys(s["layer"] for s in stocks)),
        "sectors": list(dict.fromkeys(s["sector"] for s in stocks)),
        "groups": (cfg.get("us") or {}).get("groups") or {},
        "missing": missing, "stocks": rows, "warnings": U.WARNINGS,
    }
    (DATA / "us.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    dd = UD / "detail"
    dd.mkdir(exist_ok=True)
    for code, d in detail.items():
        (dd / f"{code}.json").write_text(json.dumps({"as_of": out["as_of"], **d}, ensure_ascii=False,
                                                    separators=(",", ":")), encoding="utf-8")
    print(f"完成：{len(rows)} 只（缺 {len(missing)} 只），{len(U.WARNINGS)} 条提示 → data/us.json、data/us/detail/")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
