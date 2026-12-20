#!/usr/bin/env python3
"""
业绩事件研究（自选股）→ data/event_study.json

1. 业绩后走势（PEAD）：每次业绩以「业绩日前最后一个交易日收盘」为第 0 天，算之后第 1、5、20 个交易日的
   累计涨跌和相对基准（config benchmark：3033.HK / KWEB）的超额；第 1 天 = 业绩日之后第一个交易日
   （与催化剂页的 2 日反应同口径）。另算第 1 天之后的漂移（第 1 → 5、第 1 → 20 天），这才是 PEAD。
   分组：按 EPS 意外（> +2% 超预期、< −2% 不及、其余符合）、按第 1 天相对反应（> +2% / < −2%）、意外 × 反应。
   EPS 意外来自 data/mkt/catalyst_hist.json（Yahoo 经调整 EPS，catalysts.py 逐次累积，约 3–4 年）；
   Alpha派 业绩日（data/earnings_history.json）只有日期，没有意外，只进「按反应」分组。
2. 期权隐含 vs 历史实际：美国上市代码（ADR / 中概）。
   - 业绩前后各有一期到期（业绩日为推算时两边各留 14 天）：期限结构法，业绩事件方差 = (σ后² − σ前²) × T后，
     预期波动幅度 = √(2/π) × √方差（正态下的平均绝对涨跌）；σ 用最接近现价的认购 / 认沽中间价反推。
   - 业绩前没有到期、业绩后 21 天内有到期：跨式 ÷ 股价（同催化剂页）。
   历史实际 = 历次业绩第 1 天（两日窗口）绝对涨跌，近 5 年。
   计算结果同时写回 catalysts.json 里没有期权数的行（opt / opt_ratio / 提示），业绩前检查表直接用。
价格：Yahoo 近 5 年日线（复权），取不到时用 data/prices（只有近 2 年）。只用公开数据，不调用 Alpha派、iFinD；日志只打印数量。
研究看板，不参与打分。
"""
import json
import math
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
TODAY = datetime.now(HKT).date()
YEARS = 5
PRE, POST = 10, 20            # 走势图：第 −10 天到第 +20 天
SURP_TH, REACT_TH = 2.0, 2.0  # 分组阈值（%）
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


def rnd(v, d=2):
    v = num(v)
    return None if v is None else round(v, d)


# ---------------- 价格 ----------------
def local_px(code):
    for name in (f"{code}.csv", f"ETF_{code}.csv"):
        p = DATA / "prices" / name
        if p.exists():
            try:
                df = pd.read_csv(p, parse_dates=["date"])
                return df.set_index("date")["close"].dropna().sort_index()
            except Exception:  # noqa: BLE001
                pass
    return None


def load_prices(codes, offline=False):
    """返回 {代码: 收盘 Series}。Yahoo 近 5 年复权日线优先，最近几天用 data/prices 补齐。"""
    out, n_y = {}, 0
    if not offline:
        try:
            import yfinance as yf
            px = yf.download(sorted(codes), period=f"{YEARS}y", interval="1d", auto_adjust=True, progress=False,
                             group_by="column", threads=True)["Close"]
            if isinstance(px, pd.Series):
                px = px.to_frame(sorted(codes)[0])
            px.index = pd.to_datetime(px.index).tz_localize(None).normalize()
            for c in px.columns:
                s = px[c].dropna()
                if len(s) > 250:
                    out[c] = s
                    n_y += 1
        except Exception as e:  # noqa: BLE001
            warn(f"Yahoo 日线下载失败（{type(e).__name__}），改用 data/prices（只有近 2 年）")
    for c in codes:
        loc = local_px(c)
        if c not in out:
            if loc is not None and len(loc):
                out[c] = loc
            continue
        if loc is not None and len(loc) and loc.index[-1] > out[c].index[-1]:
            # 用收益率接上 Yahoo 之后的几天（两边复权口径可能不同，不直接拼价格）
            s = out[c]
            tail = loc[loc.index >= s.index[-1]]
            if len(tail) > 1 and tail.iloc[0] > 0:
                ext = tail.iloc[1:] / tail.iloc[0] * s.iloc[-1]
                out[c] = pd.concat([s, ext])
    print(f"  价格：{len(out)}/{len(codes)} 只，其中 Yahoo 5 年 {n_y} 只")
    return out


# ---------------- 事件 ----------------
def events_of(code, hist, ehist):
    """历次业绩日：Yahoo（有意外）+ Alpha派（只有日期），3 天内视为同一次，相隔 <25 天去重。"""
    dates = {}
    for d, v in (hist.get(code) or {}).items():
        dates[d] = {"surp": num(v.get("surp")), "est": num(v.get("est")), "act": num(v.get("act"))}
        if dates[d]["surp"] is None and dates[d]["est"] and dates[d]["act"] is not None and dates[d]["est"] != 0:
            dates[d]["surp"] = (dates[d]["act"] - dates[d]["est"]) / abs(dates[d]["est"]) * 100
    for per, v in (ehist.get(code) or {}).items():
        d = v.get("date")
        if not d:
            continue
        dd = date.fromisoformat(d)
        if not any(abs((date.fromisoformat(x) - dd).days) <= 3 for x in dates):
            dates[d] = {"surp": None, "src": "Alpha派"}
    out = []
    for d in sorted(dates, reverse=True):
        dd = date.fromisoformat(d)
        if dd >= TODAY or (TODAY - dd).days > YEARS * 366:
            continue
        if any(abs((date.fromisoformat(x["date"]) - dd).days) < 25 for x in out):
            continue
        out.append(dict(dates[d], date=d))
    return out


def asof(s, t):
    a = s[s.index <= t]
    return float(a.iloc[-1]) if len(a) else None


def study(s, b, d):
    """单次业绩：第 0 天 = 业绩日前最后一个交易日；第 k 天 = 业绩日之后第 k 个交易日。"""
    D = pd.Timestamp(d)
    pre, post = s[s.index < D], s[s.index > D]
    if len(pre) < PRE + 1 or post.empty:
        return None
    t0 = pre.index[-1]
    i0 = s.index.get_loc(t0)
    i1 = s.index.get_loc(post.index[0])
    p0, b0 = float(s.iloc[i0]), asof(b, t0) if b is not None else None
    raw, rel = {}, {}
    for k in range(-PRE, POST + 1):
        if k == 0:
            i = i0
        elif k > 0:
            i = i1 + k - 1
        else:
            i = i0 + k
        if i < 0 or i >= len(s):
            continue
        r = (float(s.iloc[i]) / p0 - 1) * 100
        raw[k] = r
        if b0:
            bb = asof(b, s.index[i])
            if bb:
                rel[k] = r - (bb / b0 - 1) * 100
    if 1 not in raw:
        return None

    def drift(k):  # 第 1 天之后的超额漂移
        return None if rel.get(k) is None or rel.get(1) is None else rel[k] - rel[1]

    return {"r1": raw.get(1), "r5": raw.get(5), "r20": raw.get(20),
            "x1": rel.get(1), "x5": rel.get(5), "x20": rel.get(20),
            "d5": drift(5), "d20": drift(20),
            "path": [rel.get(k) for k in range(-PRE, POST + 1)]}


def stats(vals):
    v = [x for x in vals if x is not None]
    n = len(v)
    if not n:
        return {"n": 0}
    m = sum(v) / n
    sd = (sum((x - m) ** 2 for x in v) / (n - 1)) ** 0.5 if n > 1 else None
    srt = sorted(v)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    return {"n": n, "mean": rnd(m, 2), "med": rnd(med, 2), "hit": rnd(sum(1 for x in v if x > 0) / n * 100, 0),
            "t": rnd(m / (sd / n ** 0.5), 1) if sd else None}


def group_stats(evs):
    out = {"n": len(evs)}
    for k in ("x1", "x5", "x20", "d5", "d20", "r1"):
        out[k] = stats([e.get(k) for e in evs])
    path = []
    for j in range(PRE + POST + 1):
        v = [e["path"][j] for e in evs if e["path"][j] is not None]
        path.append(rnd(sum(v) / len(v), 2) if len(v) >= max(3, len(evs) // 2) else None)
    out["path"] = path
    return out


def surp_bucket(x):
    if x is None:
        return None
    return "超预期" if x > SURP_TH else ("不及预期" if x < -SURP_TH else "符合预期")


def react_bucket(x):
    if x is None:
        return None
    return "反应上涨" if x > REACT_TH else ("反应下跌" if x < -REACT_TH else "反应平淡")


# ---------------- 期权 ----------------
def bs_price(S, K, T, sig, call, r=0.04):
    if T <= 0 or sig <= 0:
        return max(0.0, (S - K) if call else (K - S))
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / (sig * math.sqrt(T))
    d2 = d1 - sig * math.sqrt(T)
    N = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))  # noqa: E731
    if call:
        return S * N(d1) - K * math.exp(-r * T) * N(d2)
    return K * math.exp(-r * T) * N(-d2) - S * N(-d1)


def implied_vol(price, S, K, T, call):
    if not price or price <= 0 or T <= 0:
        return None
    lo, hi = 0.01, 5.0
    if bs_price(S, K, T, hi, call) < price:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if bs_price(S, K, T, mid, call) > price:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def atm(t, exp, spot):
    """到期日 exp 的平值：认购、认沽中间价 → 隐含波动均值，及跨式价格。"""
    ch = t.option_chain(exp)
    T = max((date.fromisoformat(exp) - TODAY).days, 1) / 365

    def one(df, call):
        df = df.copy()
        df["dist"] = (df["strike"] - spot).abs()
        r = df.sort_values("dist").iloc[0]
        b, a = num(r.get("bid")), num(r.get("ask"))
        # 只用有双边报价、价差不超过中间价 30% 的合约（冷门 ADR 的成交价 / 单边报价会算出离谱的 IV）
        if not (b and a and a >= b and (a - b) <= 0.3 * (a + b) / 2):
            return None, float(r["strike"])
        return (b + a) / 2, float(r["strike"])

    c, k = one(ch.calls, True)
    p, _ = one(ch.puts, False)
    if not c or not p:
        return None
    ivs = [x for x in (implied_vol(c, spot, k, T, True), implied_vol(p, spot, k, T, False)) if x]
    iv = sum(ivs) / len(ivs) if ivs else None
    if iv is not None and not (0.08 <= iv <= 1.5):
        iv = None
    return {"exp": exp, "strike": k, "straddle": c + p, "iv": iv, "T": T}


def implied_move(yc, nd, status):
    """返回 {move, method, ...}（%）或 None。"""
    import yfinance as yf
    t = yf.Ticker(yc)
    exps = [x for x in (t.options or []) if date.fromisoformat(x) > TODAY]
    if not exps:
        return None
    h = t.history(period="5d")
    if h is None or h.empty:
        return None
    spot = float(h["Close"].dropna().iloc[-1])
    gap = 1 if status in ("确定", "预约") else 14   # 推算日期误差 ±2–3 周，前后各留 14 天
    pre = [x for x in exps if (date.fromisoformat(x) - TODAY).days >= 5 and date.fromisoformat(x) <= nd - timedelta(days=gap)]
    post = [x for x in exps if date.fromisoformat(x) >= nd + timedelta(days=gap)]
    if not post:
        return None
    e2 = post[0]
    if (date.fromisoformat(e2) - nd).days > 45:
        return None
    a2 = atm(t, e2, spot)
    if not a2:
        return None
    if pre:
        a1 = atm(t, pre[-1], spot)
        if a1 and a1["iv"] and a2["iv"]:
            var = (a2["iv"] ** 2 - a1["iv"] ** 2) * a2["T"]
            if var <= 0:  # 期限结构倒挂（远月 IV 不高于近月），读不出业绩溢价
                return None
            mv = math.sqrt(2 / math.pi) * math.sqrt(var) * 100
            return {"move": round(mv, 1), "method": "期限结构", "exp1": a1["exp"], "exp2": e2,
                    "iv1": round(a1["iv"] * 100, 0), "iv2": round(a2["iv"] * 100, 0), "spot": round(spot, 2),
                    "strike": a2["strike"], "straddle": round(a2["straddle"] / spot * 100, 1)}
    if (date.fromisoformat(e2) - nd).days <= 21:
        return {"move": round(a2["straddle"] / spot * 100, 1), "method": "跨式", "exp2": e2, "spot": round(spot, 2),
                "strike": a2["strike"], "iv2": round(a2["iv"] * 100, 0) if a2["iv"] else None}
    return None


# ---------------- 主流程 ----------------
def build(cfg, offline=False):
    stocks = cfg.get("stocks", [])
    hist = load(MKT / "catalyst_hist.json", {})
    ehist = load(DATA / "earnings_history.json", {})
    cat = load(DATA / "catalysts.json", {})
    crow = {r["code"]: r for r in cat.get("rows", [])}
    benches = {s.get("benchmark") or ("3033.HK" if s["code"].endswith(".HK") else "KWEB") for s in stocks}
    px = load_prices({s["code"] for s in stocks} | benches, offline)

    all_ev, rows = [], []
    n_opt, n_opt_try = 0, 0
    for s in stocks:
        code = s["code"]
        bench = s.get("benchmark") or ("3033.HK" if code.endswith(".HK") else "KWEB")
        sp, bp = px.get(code), px.get(bench)
        evs = []
        if sp is not None and len(sp) > PRE + 5:
            for e in events_of(code, hist, ehist):
                st = study(sp, bp, e["date"])
                if not st:
                    continue
                st.update({"date": e["date"], "surp": rnd(e.get("surp"), 1), "code": code,
                           "mkt": "港股" if code.endswith(".HK") else "美股", "sector": s.get("sector"),
                           "sb": surp_bucket(e.get("surp")), "rb": react_bucket(st.get("x1"))})
                evs.append(st)
        all_ev.extend(evs)
        moves = [abs(e["r1"]) for e in evs if e.get("r1") is not None]
        beat = [e for e in evs if e["sb"] == "超预期"]
        miss = [e for e in evs if e["sb"] == "不及预期"]

        def avg(lst, k):
            v = [e[k] for e in lst if e.get(k) is not None]
            return rnd(sum(v) / len(v), 1) if v else None

        cr = crow.get(code) or {}
        nxt = cr.get("next") or {}
        row = {"code": code, "name": s["name"], "sector": s.get("sector"), "sub": s.get("sub"), "bench": bench,
               "n": len(evs), "n_surp": sum(1 for e in evs if e["surp"] is not None),
               "beats": len(beat), "misses": len(miss),
               "x1": avg(evs, "x1"), "d20": avg(evs, "d20"), "d20_beat": avg(beat, "d20"), "d20_miss": avg(miss, "d20"),
               "x1_beat": avg(beat, "x1"), "x1_miss": avg(miss, "x1"),
               "mv_mean": rnd(sum(moves) / len(moves), 1) if moves else None,
               "mv_med": rnd(sorted(moves)[len(moves) // 2], 1) if moves else None,
               "mv_last4": rnd(sum(moves[:4]) / len(moves[:4]), 1) if moves else None,
               "mv_max": rnd(max(moves), 1) if moves else None,
               "moves": [rnd(x, 1) for x in moves[:12]],
               "next": {k: nxt.get(k) for k in ("date", "status", "period", "days")} if nxt.get("date") else None,
               "events": [{k: (rnd(e[k], 1) if isinstance(e.get(k), float) else e.get(k))
                           for k in ("date", "surp", "sb", "r1", "x1", "x5", "x20", "d5", "d20")} for e in evs]}
        # 期权隐含
        yc = s.get("consensus_code") or code
        opt = None
        if not offline and not yc.endswith(".HK") and row["next"] and 0 < (row["next"].get("days") or -1) <= 120:
            n_opt_try += 1
            try:
                opt = implied_move(yc, date.fromisoformat(row["next"]["date"]), row["next"].get("status"))
            except Exception:  # noqa: BLE001
                opt = None
            time.sleep(0.4)
        if opt is None and cr.get("opt"):  # catalysts.py 已算的跨式
            o = cr["opt"]
            opt = {"move": o.get("move"), "method": o.get("method") or "跨式", "exp2": o.get("exp"), "strike": o.get("strike"),
                   "iv2": o.get("iv"), "spot": o.get("spot")}
        if opt:
            n_opt += 1
            opt["src"] = yc
            m = row["mv_mean"]
            opt["ratio"] = rnd(opt["move"] / m, 2) if m else None
            opt["pct_above"] = rnd(sum(1 for x in moves if x > opt["move"]) / len(moves) * 100, 0) if moves else None
            r = opt["ratio"]
            opt["view"] = None if r is None or len(moves) < 4 else ("偏贵" if r >= 1.2 else ("偏便宜" if r <= 0.8 else "合理"))
        row["opt"] = opt
        row["us_code"] = None if yc.endswith(".HK") else yc
        rows.append(row)

    # 分组统计
    groups = {}
    for uni in ("全部", "港股", "美股"):
        E = [e for e in all_ev if uni == "全部" or e["mkt"] == uni]
        g = {}
        for lab in ("超预期", "符合预期", "不及预期"):
            g["sb:" + lab] = group_stats([e for e in E if e["sb"] == lab])
        for lab in ("反应上涨", "反应平淡", "反应下跌"):
            g["rb:" + lab] = group_stats([e for e in E if e["rb"] == lab])
        for a in ("超预期", "不及预期"):
            for b in ("反应上涨", "反应下跌"):
                g[f"x:{a}·{b}"] = group_stats([e for e in E if e["sb"] == a and e["rb"] == b])
        g["all"] = group_stats(E)
        groups[uni] = g

    # 写回催化剂页：没有期权数的行补上（业绩前检查表的「期权定价波动」提示）
    if not offline and cat.get("rows"):
        try:
            import catalysts as CT
            ch = 0
            for r in cat["rows"]:
                er = next((x for x in rows if x["code"] == r["code"]), None)
                if r.get("opt") or not er or not er.get("opt"):
                    continue
                o = er["opt"]
                r["opt"] = {"exp": o.get("exp2"), "strike": o.get("strike"), "spot": o.get("spot"), "move": o["move"],
                            "iv": o.get("iv2"), "method": o["method"],
                            "days": (date.fromisoformat(o["exp2"]) - TODAY).days if o.get("exp2") else None}
                r["opt_ratio"] = rnd(o["move"] / r["avg_move"], 2) if r.get("avg_move") else None
                r["flags"] = CT.flags(r)
                r["pre"] = CT.pre_flags(r)
                ch += 1
            if ch:
                (DATA / "catalysts.json").write_text(json.dumps(cat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  写回催化剂页期权数：{ch} 只")
        except Exception as e:  # noqa: BLE001
            warn(f"写回 catalysts.json 失败：{type(e).__name__}")

    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "today": TODAY.isoformat(),
           "pre": PRE, "post": POST, "surp_th": SURP_TH, "react_th": REACT_TH,
           "n_events": len(all_ev), "n_surp": sum(1 for e in all_ev if e["surp"] is not None),
           "first": min((e["date"] for e in all_ev), default=None),
           "groups": groups, "rows": rows, "warnings": WARN}
    (DATA / "event_study.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"业绩事件研究：{len(rows)} 只、{len(all_ev)} 次业绩（有意外 {out['n_surp']}）；期权尝试 {n_opt_try}、有隐含 {n_opt}")


if __name__ == "__main__":
    build(yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")), offline="--offline" in sys.argv)
