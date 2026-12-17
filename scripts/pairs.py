"""配对与相对价值：把两只股票放在一起看价差、估值差、预期修正差和历史分位 → data/pairs.json。

2026-12-17 加（用户：多空视角下看 A 对 B，比如阿里对京东、腾讯对网易）。
不联网、不调用任何接口，只读其他脚本已生成的数据，所以放在 pe_band.py 之后跑：
  - data/pe_band.json      近 5 年周线股价与下一年 PE（港股 iFinD 一致预期，美股中概 Yahoo，口径见 CLAUDE.md）
  - data/mkt/pe_band_eps.csv  iFinD 一致预期 EPS 月末快照（只有港股）→ 历史 3 个月 EPS 修正
  - data/prices/*.csv      近 2 年日线收盘（相关性、beta、近一年价差）
  - data/latest.json       当前 PE、预期修正、目标价空间、打分等截面数据
  - data/consensus_ifind.json  iFinD 当前 30 / 90 天 EPS 修正
任意两只的配对指标在页面上现算；这里只输出对齐好的序列和 config.yaml `pairs` 里的默认配对。
"""
import csv
import json
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
DAILY_N = 260  # 页面上近一年日线价差、相关性用

DEFAULT_PAIRS = [
    ["9988.HK", "9618.HK", "电商"],
    ["0700.HK", "9999.HK", "游戏"],
]


def load(name, default=None):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default if default is not None else {}


def num(v):
    return isinstance(v, (int, float)) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def rnd(v, d=4):
    return round(float(v), d) if num(v) else None


def monday(d):
    dt = date.fromisoformat(d)
    return (dt - timedelta(days=dt.weekday())).isoformat()


def read_prices(code):
    p = DATA / "prices" / f"{code}.csv"
    out = []
    if not p.exists():
        return out
    with p.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                c = float(r["close"])
            except (TypeError, ValueError):
                continue
            if c > 0:
                out.append((r["date"], c))
    return out


def weekly_from_daily(rows):
    """日线 → 周线（按周一归周，取该周最后一个收盘），与 pe_band 的周线日期口径一致。"""
    w = {}
    for d, c in rows:
        w[monday(d)] = c
    return w


def rev_history(path):
    """iFinD 一致预期月末快照 → 每只股票每月的 3 个月 EPS 修正（%）。
    同一财年前后两个快照相比；两个快照共有的财年里取较晚的一个（接近"下一年"口径）。"""
    snap = defaultdict(dict)  # code -> asof -> {fy: eps}
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                snap[r["code"]].setdefault(r["asof"], {})[int(r["fy"])] = float(r["eps"])
            except (TypeError, ValueError, KeyError):
                continue
    out = {}
    for code, by in snap.items():
        dates = sorted(by)
        series = {}
        for i, d in enumerate(dates):
            if i < 3:
                continue
            prev = by[dates[i - 3]]
            cur = by[d]
            common = sorted(set(prev) & set(cur))
            if not common:
                continue
            fy = common[-1]
            a, b = cur[fy], prev[fy]
            if not (num(a) and num(b)) or abs(b) < 1e-9:
                continue
            # 亏损或接近 0 的 EPS 修正幅度没有意义
            if b <= 0 or a <= 0:
                continue
            series[d[:7]] = round((a / b - 1) * 100, 2)
        if series:
            out[code] = series
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
    stocks_cfg = cfg.get("stocks") or []
    pairs_cfg = cfg.get("pairs") or [{"a": a, "b": b, "note": n} for a, b, n in DEFAULT_PAIRS]
    pb = load("pe_band.json")
    pbs = pb.get("stocks") or {}
    latest = load("latest.json")
    lat = {s.get("code"): s for s in (latest.get("stocks") or [])}
    ifd = (load("consensus_ifind.json").get("items") or {})
    revh = rev_history(DATA / "mkt" / "pe_band_eps.csv")

    weekly = {}
    daily = {}
    meta = {}
    for s in stocks_cfg:
        code = s.get("code")
        if not code:
            continue
        rows = read_prices(code)
        band = pbs.get(code) or {}
        w_px = {}
        w_pe = {}
        if band.get("dates"):
            for d, p, e in zip(band["dates"], band.get("price") or [], band.get("pe") or []):
                if num(p):
                    w_px[d] = p
                if num(e):
                    w_pe[d] = e
        # 没有 PE band 的（亏损股等）用日线合成周线；有 PE band 的用日线补最近几周
        for d, c in weekly_from_daily(rows).items():
            if d not in w_px or (band.get("dates") and d > band["dates"][-1]):
                w_px[d] = c
        if not w_px:
            continue
        weekly[code] = (w_px, w_pe)
        daily[code] = dict(rows[-DAILY_N - 40:])
        L = lat.get(code) or {}
        fac = {}
        for lay in (L.get("layers") or {}).values():
            for fct in lay.get("factors") or []:
                fac[fct.get("key")] = fct.get("raw")
        it = ifd.get(code) or {}
        i30 = i90 = None
        if num(it.get("eps_fy1")) and num(it.get("eps_fy1_30d")) and it["eps_fy1_30d"] > 0 and it["eps_fy1"] > 0:
            i30 = (it["eps_fy1"] / it["eps_fy1_30d"] - 1) * 100
        if num(it.get("eps_fy1")) and num(it.get("eps_fy1_90d")) and it["eps_fy1_90d"] > 0 and it["eps_fy1"] > 0:
            i90 = (it["eps_fy1"] / it["eps_fy1_90d"] - 1) * 100
        meta[code] = {
            "name": s.get("name"), "sub": s.get("sub"), "sector": s.get("sector"),
            "ccy": L.get("currency") or band.get("ccy"),
            "price": rnd(L.get("price"), 3),
            "pe_band": rnd(band.get("cur"), 2), "pe_basis": band.get("basis"),
            "pe_fy1": rnd(L.get("pe_fy1"), 2),
            "eps_rev_30d": rnd(fac.get("eps_rev_30d"), 2), "eps_rev_90d": rnd(fac.get("eps_rev_90d"), 2),
            "rev_breadth": rnd(fac.get("rev_breadth"), 1),
            "eps_growth": rnd(fac.get("eps_growth_fy1"), 1), "rev_growth": rnd(fac.get("growth_fy1"), 1),
            "tp_upside": rnd(fac.get("tp_upside"), 1),
            "ifd_rev_30d": rnd(i30, 2), "ifd_rev_90d": rnd(i90, 2), "ifd_n": it.get("n_analysts"),
            "n_analysts": L.get("n_analysts"),
            "score": L.get("score"), "crowd": L.get("crowd"), "signal": L.get("signal"),
            "sb_chg_20d": rnd(fac.get("sb_chg_20d"), 2), "sfc_chg_4w": rnd(fac.get("sfc_chg_4w"), 1),
            "next_earnings": L.get("next_earnings"),
        }

    # 统一的周 / 月 / 日日期轴
    wd = sorted({d for px, _ in weekly.values() for d in px})
    if wd:
        cutoff = (date.fromisoformat(wd[-1]) - timedelta(days=int(365.25 * 5) + 7)).isoformat()
        wd = [d for d in wd if d >= cutoff]
    md = sorted({m for v in revh.values() for m in v})
    dd = sorted({d for v in daily.values() for d in v})[-DAILY_N:]

    out_stocks = {}
    for code, (px, pe) in weekly.items():
        m = meta[code]
        m["w_px"] = [rnd(px.get(d), 4) for d in wd]
        m["w_pe"] = [rnd(pe.get(d), 2) for d in wd]
        rh = revh.get(code) or {}
        m["m_rev"] = [rh.get(x) for x in md] if rh else None
        dv = daily.get(code) or {}
        m["d_px"] = [rnd(dv.get(d), 4) for d in dd]
        out_stocks[code] = m

    pairs = []
    for p in pairs_cfg:
        a, b = p.get("a"), p.get("b")
        if a in out_stocks and b in out_stocks:
            pairs.append({"a": a, "b": b, "note": p.get("note") or ""})

    res = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "as_of": dd[-1] if dd else None,
        "weeks": wd, "months": md, "days": dd,
        "pairs": pairs, "stocks": out_stocks,
    }
    (DATA / "pairs.json").write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"pairs: {len(out_stocks)} stocks, {len(pairs)} default pairs, {len(wd)} weeks, {len(md)} months, {len(dd)} days")


if __name__ == "__main__":
    main()
