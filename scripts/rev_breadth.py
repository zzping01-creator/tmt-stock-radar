#!/usr/bin/env python3
"""
预期修正广度（按板块统计一致预期 EPS 上调 / 下调家数）→ data/rev_breadth.json

两种口径：
1. 当前（Yahoo，自选股 + 全球股市）：下一财年 EPS（+1y）30 天修正 > +0.5% 记上调公司、< −0.5% 记下调；
   前期 = 30 → 90 天前的修正折成月率（(30 天前 ÷ 90 天前)^(1/2) − 1），比较「近 30 天」和「之前两个月」看拐点。
   另列券商口径：Yahoo 近 30 天上调 / 下调预期的分析师人次（upLast30days / downLast30days）。
   覆盖 <3 家的公司不计。每天的结果存 data/mkt/rev_breadth_daily.csv，之后能画走势。
2. 月度历史（iFinD，港股自选 + A 股科技）：每个月末的一致预期 EPS（FY1：4 月起 = 当年 +1，1–3 月 = 当年，
   与 consensus_ifind 一致），同一财年比上月末 ±0.5% 记上调 / 下调；最后一列 = 本月至今（今天 vs 上月末）。
   近 5 年，缓存 data/mkt/rev_breadth_eps.csv（港股先从 pe_band_eps.csv 取已有的点），之后每次只补新月份。
   净广度 = (上调 − 下调) ÷ 有数公司数 × 100。拐点：3 个月均值由负转正 / 由正转负。
iFinD 只在 daily workflow 里跑（concurrency: ifind 排队，不并发）。日志只打印数量，不打印数值。研究看板，不参与打分。
"""
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consensus_ifind as C  # noqa: E402
import ifind  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
CACHE = MKT / "rev_breadth_eps.csv"
PEB = MKT / "pe_band_eps.csv"
DAILY = MKT / "rev_breadth_daily.csv"
HKT = timezone(timedelta(hours=8))
TODAY = datetime.now(HKT).date()
TH = 0.5           # 上调 / 下调门槛（%）
MIN_N = 3          # Yahoo 覆盖少于 3 家不计
YEARS = 5
MAX_CALLS = 160    # 单次运行 iFinD 调用上限；首次回补约 2 次运行补完
CHUNK = 40
WARN = []


def warn(m):
    WARN.append(m)
    print("  ! " + m, flush=True)


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def num(v):
    try:
        v = float(v)
        return None if math.isnan(v) or math.isinf(v) else v
    except Exception:  # noqa: BLE001
        return None


def rnd(v, d=1):
    v = num(v)
    return None if v is None else round(v, d)


def chg(new, old):
    """修正幅度（%）：(新 − 旧) ÷ |旧|，旧值接近 0 时不给。"""
    new, old = num(new), num(old)
    if new is None or old is None or abs(old) < 1e-6:
        return None
    if abs(old) < 0.01 and abs(new) < 0.01:
        return None
    return (new - old) / abs(old) * 100


def side(x):
    if x is None:
        return None
    return 1 if x > TH else (-1 if x < -TH else 0)


def net(up, dn, n):
    return rnd((up - dn) / n * 100, 0) if n else None


def turn_flag(now, prior, n):
    if now is None or prior is None or n < 3:
        return None
    if prior <= -20 and now >= 0:
        return "转向上修"
    if prior >= 20 and now <= 0:
        return "转向下修"
    if now - prior >= 30:
        return "改善"
    if now - prior <= -30:
        return "恶化"
    return None


# ---------------- 1. 当前（Yahoo） ----------------
def snapshot(members):
    """members: [{code, name, group, sub, it(缓存项)}] → 每组统计。"""
    recs = []
    for m in members:
        it = m["it"] or {}
        n = num(it.get("n_analysts")) or 0
        if n < MIN_N:
            continue
        r30 = chg(it.get("eps_fy1"), it.get("eps_fy1_30d"))
        a, b = num(it.get("eps_fy1_30d")), num(it.get("eps_fy1_90d"))
        prior = None
        if a is not None and b is not None and a * b > 0:
            prior = ((a / b) ** 0.5 - 1) * 100
        elif a is not None and b is not None:
            c = chg(a, b)
            prior = c / 2 if c is not None else None
        recs.append(dict(m, it=None, n=int(n), r30=rnd(r30, 2), prior=rnd(prior, 2),
                         up30=int(num(it.get("up30")) or 0), dn30=int(num(it.get("down30")) or 0)))
    return recs


def agg(recs, name, level):
    s_now = [side(r["r30"]) for r in recs]
    s_pri = [side(r["prior"]) for r in recs]
    n = sum(1 for x in s_now if x is not None)
    np_ = sum(1 for x in s_pri if x is not None)
    up, dn = s_now.count(1), s_now.count(-1)
    pu, pd_ = s_pri.count(1), s_pri.count(-1)
    au, ad = sum(r["up30"] for r in recs), sum(r["dn30"] for r in recs)
    g = {"name": name, "level": level, "n": n, "up": up, "dn": dn, "flat": n - up - dn, "net": net(up, dn, n),
         "p_up": pu, "p_dn": pd_, "p_net": net(pu, pd_, np_),
         "a_up": au, "a_dn": ad, "a_net": rnd((au - ad) / (au + ad) * 100, 0) if au + ad else None,
         "med30": rnd(sorted(r["r30"] for r in recs if r["r30"] is not None)[n // 2], 2) if n else None}
    g["turn"] = turn_flag(g["net"], g["p_net"], n)
    g["members"] = sorted(({"code": r["code"], "name": r["name"], "sub": r.get("sub"), "n": r["n"], "r30": r["r30"],
                            "prior": r["prior"], "up30": r["up30"], "dn30": r["dn30"]} for r in recs),
                          key=lambda x: (x["r30"] is None, -(x["r30"] or 0)))
    return g


def yahoo_part(cfg):
    out = {}
    # 自选股
    cc = (load(DATA / "consensus_cache.json", {}) or {}).get("items", {})
    mem = []
    for s in cfg.get("stocks", []):
        yc = s.get("consensus_code") or s["code"]
        mem.append({"code": s["code"], "name": s["name"], "group": s.get("sector") or "其他", "sub": s.get("sub") or "其他",
                    "it": cc.get(yc) or cc.get(s["code"])})
    recs = snapshot(mem)
    gs = [agg(recs, "全部自选股", "all")]
    for sec in dict.fromkeys(r["group"] for r in recs):
        gs.append(agg([r for r in recs if r["group"] == sec], sec, "group"))
    for sub in dict.fromkeys(r["sub"] for r in recs):
        rr = [r for r in recs if r["sub"] == sub]
        g = agg(rr, sub, "sub")
        g["parent"] = rr[0]["group"]
        gs.append(g)
    out["自选股"] = {"groups": gs, "n_cov": len(recs), "n_all": len(mem)}

    # 全球股市
    us = load(DATA / "us.json", {})
    uc = (load(DATA / "us" / "consensus_cache.json", {}) or {}).get("items", {})
    sec2grp = {}
    for g, secs in (us.get("groups") or {}).items():
        for x in secs:
            sec2grp[x] = g
    mem = [{"code": s["code"], "name": s.get("cn") or s["name"], "group": sec2grp.get(s.get("sector"), "其他"),
            "sub": s.get("sector") or "其他", "it": uc.get(s["code"])} for s in us.get("stocks", [])]
    recs = snapshot(mem)
    gs = [agg(recs, "全部", "all")]
    for grp in (us.get("groups") or {}):
        rr = [r for r in recs if r["group"] == grp]
        if rr:
            gs.append(agg(rr, grp, "group"))
    for sub in dict.fromkeys(r["sub"] for r in recs):
        rr = [r for r in recs if r["sub"] == sub]
        g = agg(rr, sub, "sub")
        g["parent"] = rr[0]["group"]
        gs.append(g)
    out["全球股市"] = {"groups": gs, "n_cov": len(recs), "n_all": len(mem)}
    return out


def save_daily(yh):
    rows = []
    for uni, v in yh.items():
        for g in v["groups"]:
            rows.append({"date": TODAY.isoformat(), "uni": uni, "group": g["name"], "level": g["level"], "n": g["n"],
                         "up": g["up"], "dn": g["dn"], "a_up": g["a_up"], "a_dn": g["a_dn"]})
    new = pd.DataFrame(rows)
    old = pd.read_csv(DAILY) if DAILY.exists() else pd.DataFrame(columns=new.columns)
    old = old[old["date"].astype(str) != TODAY.isoformat()]
    allr = pd.concat([old, new], ignore_index=True).sort_values(["uni", "group", "date"])
    allr.to_csv(DAILY, index=False)
    out = {}
    for (uni, lvl, grp), d in allr.groupby(["uni", "level", "group"], sort=False):
        if lvl == "sub":  # 页面只画全部和大组
            continue
        d = d.sort_values("date")
        out.setdefault(uni, {})[grp] = {"d": d["date"].astype(str).tolist(),
                                        "v": [net(int(a), int(b), int(n)) for a, b, n in zip(d["up"], d["dn"], d["n"])]}
    return out


# ---------------- 2. 月度历史（iFinD） ----------------
def month_ends(today):
    out, d = [], date(today.year, today.month, 1) - timedelta(days=1)
    start = date(today.year - YEARS, today.month, 1)
    while d >= start:
        out.append(d)
        d = date(d.year, d.month, 1) - timedelta(days=1)
    return sorted(out)


def fy1(d):
    return C.fiscal_years(d)[1]


def fetch_hist(codes):
    cache = pd.read_csv(CACHE, dtype={"code": str}) if CACHE.exists() else pd.DataFrame(columns=["asof", "code", "fy", "eps"])
    if PEB.exists():  # 港股先用 PE band 已取的月末快照
        pb = pd.read_csv(PEB, dtype={"code": str})
        pb = pb[pb["code"].isin(codes)]
        cache = pd.concat([cache, pb[["asof", "code", "fy", "eps"]]], ignore_index=True)
        cache = cache.drop_duplicates(["asof", "code", "fy"], keep="first")
    mes = month_ends(TODAY)
    pts = [d.isoformat() for d in mes] + [TODAY.isoformat()]
    need = set()
    for i, d in enumerate(pts):
        dd = date.fromisoformat(d)
        fy = fy1(mes[i - 1] if d == TODAY.isoformat() else dd)
        if d == TODAY.isoformat():
            need.add((d, fy))
            need.add((mes[-1].isoformat(), fy))
            continue
        need.add((d, fy))
        if i > 0:
            need.add((pts[i - 1], fy))
    have = set(zip(cache["asof"].astype(str), cache["code"], cache["fy"].astype(int)))
    todo = {}
    for (d, fy) in need:
        for c in codes:
            if d != TODAY.isoformat() and (d, c, fy) in have:
                continue
            suf = "_hks" if c.endswith(".HK") else "_stock"
            todo.setdefault((d, fy, suf), []).append(c)
    rows, calls, fails = [], 0, 0
    if ifind.enabled():
        by_ic = {C.ifind_code(c): c for c in codes}
        for (d, fy, suf) in sorted(todo, key=lambda k: k[0], reverse=True):
            if fails and (fails >= 5 or calls >= MAX_CALLS):
                break
            cs = todo[(d, fy, suf)]
            ind = C.IND["eps"] + suf
            for i in range(0, len(cs), CHUNK):
                if calls >= MAX_CALLS:
                    break
                part = cs[i:i + CHUNK]
                calls += 1
                got = {}
                try:
                    j = ifind.post("basic_data_service", {"codes": ",".join(C.ifind_code(c) for c in part),
                                                          "indipara": [{"indicator": ind, "indiparams": [str(fy), d]}]})
                    for t in j.get("tables") or []:
                        v = (t.get("table") or {}).get(ind)
                        v = v[0] if isinstance(v, list) and v else v
                        if t.get("thscode") in by_ic:
                            got[by_ic[t["thscode"]]] = C._num(v)
                except Exception as e:  # noqa: BLE001
                    fails += 1
                    if "-1303" in str(e) or fails >= 5:  # 设备数超限 / 连续失败：这次不再试，下次运行再补
                        print(f"  iFinD 失败（{'设备数超限 -1303' if '-1303' in str(e) else '连续失败'}），本次停止回补")
                        fails = max(fails, 5)
                        break
                    continue
                for c in part:
                    rows.append({"asof": d, "code": c, "fy": fy, "eps": got.get(c)})
    else:
        print("  iFinD 未配置：月度历史只用缓存")
    left = sum(len(v) for v in todo.values()) - len(rows)
    print(f"  iFinD 调用 {calls} 次，失败 {fails} 次，新取 {len(rows)} 条，未补完 {max(0, left) if ifind.enabled() else '—'} 条")
    new = pd.DataFrame(rows)
    keep = cache[cache["asof"].astype(str).isin({d.isoformat() for d in mes})]
    allc = pd.concat([keep, new], ignore_index=True) if len(new) else keep
    allc = allc.drop_duplicates(["asof", "code", "fy"], keep="last").sort_values(["code", "asof", "fy"])
    allc.to_csv(CACHE, index=False)
    return allc, mes


def monthly(cache, mes, members):
    """members: [{code, name, sub, group}] → 每月每组的上调 / 下调家数。"""
    E = {}
    for a, c, fy, e in zip(cache["asof"].astype(str), cache["code"], cache["fy"].astype(int), cache["eps"]):
        E[(a, c, fy)] = num(e)
    pts = [d.isoformat() for d in mes] + [TODAY.isoformat()]
    labels = [d[:7] for d in pts[:-1]] + ["本月至今"]
    S = {}  # code → [side]
    R = {}
    for m in members:
        c = m["code"]
        sides, revs = [], []
        for i, d in enumerate(pts):
            if i == 0:
                sides.append(None)
                revs.append(None)
                continue
            base = mes[i - 1] if d == TODAY.isoformat() else date.fromisoformat(d)
            fy = fy1(base)
            prev = pts[i - 1]
            x = chg(E.get((d, c, fy)), E.get((prev, c, fy)))
            sides.append(side(x))
            revs.append(rnd(x, 2))
        S[c], R[c] = sides, revs
    def series(codes):
        up = [sum(1 for c in codes if S[c][i] == 1) for i in range(len(pts))]
        dn = [sum(1 for c in codes if S[c][i] == -1) for i in range(len(pts))]
        n = [sum(1 for c in codes if S[c][i] is not None) for i in range(len(pts))]
        nt = [net(u, d_, k) if k >= 3 else None for u, d_, k in zip(up, dn, n)]
        ma = []
        for i in range(len(nt)):
            w = [x for x in nt[max(0, i - 2):i + 1] if x is not None]
            ma.append(rnd(sum(w) / len(w), 0) if len(w) == 3 or (i == len(nt) - 1 and w) else None)
        return {"up": up, "dn": dn, "n": n, "net": nt, "ma3": ma}

    def turn(sr):
        m = [x for x in sr["ma3"][:-1] if x is not None]  # 本月至今不算拐点
        if len(m) < 2:
            return None
        if m[-2] < 0 <= m[-1]:
            return "转向上修"
        if m[-2] > 0 >= m[-1]:
            return "转向下修"
        # 近 3 个月净广度是否持续改善 / 恶化
        if len(m) >= 4 and m[-1] - m[-4] >= 30:
            return "改善"
        if len(m) >= 4 and m[-1] - m[-4] <= -30:
            return "恶化"
        return None

    rows = []
    allc = [m["code"] for m in members]
    sr = series(allc)
    rows.append(dict(name="全部", level="all", count=len(allc), turn=turn(sr), **sr))
    for key, level in (("group", "group"), ("sub", "sub")):
        for g in dict.fromkeys(m[key] for m in members):
            cs = [m["code"] for m in members if m[key] == g]
            if level == "group" and len({m["group"] for m in members}) == 1:
                continue
            sr = series(cs)
            row = dict(name=g, level=level, count=len(cs), turn=turn(sr), **sr)
            if level == "sub":
                row["parent"] = next(m["group"] for m in members if m["code"] in cs)
            rows.append(row)
    stk = [{"code": m["code"], "name": m["name"], "sub": m["sub"], "rev": R[m["code"]][-13:]} for m in members]
    return {"months": labels, "rows": rows, "stocks": stk}


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    yh = yahoo_part(cfg)
    try:
        daily = save_daily(yh)
    except Exception as e:  # noqa: BLE001
        warn(f"每日存档失败：{type(e).__name__}")
        daily = {}
    hk = [{"code": s["code"], "name": s["name"], "sub": s.get("sub") or "其他", "group": s.get("sector") or "其他"}
          for s in cfg.get("stocks", []) if str(s["code"]).endswith(".HK")]
    a = [{"code": s["code"], "name": s["name"], "sub": s.get("sub") or "其他", "group": "A 股科技"}
         for s in (cfg.get("earnings_calendar", {}) or {}).get("a_tech", []) or []]
    mon = {}
    try:
        cache, mes = fetch_hist([m["code"] for m in hk + a])
        mon["港股自选"] = monthly(cache, mes, hk)
        if a:
            mon["A 股科技"] = monthly(cache, mes, a)
    except Exception as e:  # noqa: BLE001
        warn(f"月度历史失败：{type(e).__name__}")
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "today": TODAY.isoformat(), "th": TH, "min_n": MIN_N,
           "yahoo": yh, "daily": daily, "monthly": mon, "warnings": WARN}
    (DATA / "rev_breadth.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    nm = {k: sum(1 for x in v["rows"][0]["n"] if x) for k, v in mon.items()}
    print(f"预期修正广度：自选股有数 {yh['自选股']['n_cov']} 只、全球股市 {yh['全球股市']['n_cov']} 只；月度历史有数月份 {nm}")


if __name__ == "__main__":
    main()
