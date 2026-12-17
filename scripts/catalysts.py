#!/usr/bin/env python3
"""
催化剂与预期差（自选股）→ data/catalysts.json

每只股票：
  下次业绩          data/earnings_calendar.json（Alpha派 / iFinD / 推算，口径同业绩日历页）
  本季一致预期      Yahoo earnings_estimate / revenue_estimate / eps_trend 的 0q（当季，未公布）；
                    港股有 ADR 的用 ADR（config consensus_code），Yahoo 港股代码多数没有季度预期
  历次 EPS 意外     Yahoo get_earnings_dates（经调整 EPS，预期 vs 实际），逐次累积在 data/mkt/catalyst_hist.json
  公布后股价反应    data/prices（主上市地收盘价）：业绩日前一交易日收盘 → 业绩日后第一个交易日收盘（两日窗口，
                    盘前 / 盘后、港美时差都能覆盖），减基准（config benchmark：3033.HK / KWEB）得相对反应；
                    另算业绩前 20 日、业绩后 20 日的相对走势
  期权隐含波动      美国上市代码（ADR / 中概）：业绩日之后最近一期到期的平值跨式 ÷ 股价。只在 75 天内有业绩时算
  其他事件          data/calendar.json（解禁、除息、指数调整）、data/hk_events.json（回购、董事 / 大股东增减持、配售）、
                    config.yaml catalysts.manual（产品发布等手动维护）
只用公开数据，不调用 Alpha派、iFinD；日志只打印数量。不改打分。
"""
import json
import math
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
TODAY = datetime.now(HKT).date()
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


def quarter_of(release):
    """发布日 → 报告期（自然季度）：发布日前至少 20 天的最近一个季末。"""
    d = release - timedelta(days=20)
    y, qm = d.year, (d.month - 1) // 3 * 3 + 3
    while date(y + (qm == 12), qm % 12 + 1, 1) - timedelta(days=1) > d:
        qm -= 3
        if qm == 0:
            y, qm = y - 1, 12
    return f"{qm // 3}Q{str(y)[2:]}"


# ---------------- 价格 ----------------
_PX = {}


def prices(code):
    if code in _PX:
        return _PX[code]
    s = None
    for name in (f"{code}.csv", f"ETF_{code}.csv"):
        p = DATA / "prices" / name
        if p.exists():
            try:
                df = pd.read_csv(p, parse_dates=["date"])
                s = df.set_index("date")["close"].dropna().sort_index()
                break
            except Exception:  # noqa: BLE001
                pass
    _PX[code] = s
    return s


def window_ret(s, d0, d1):
    """d0、d1 是 Timestamp：取 ≤d0 的最后收盘、≤d1 的最后收盘。"""
    if s is None or s.empty:
        return None
    a = s[s.index <= d0]
    b = s[s.index <= d1]
    if a.empty or b.empty or a.index[-1] == b.index[-1]:
        return None
    return (float(b.iloc[-1]) / float(a.iloc[-1]) - 1) * 100


def reaction(code, bench, rel_date):
    """业绩日 D：D 前最后一个交易日收盘 → D 之后第一个交易日收盘。返回 dict（%）。"""
    s, b = prices(code), prices(bench) if bench else None
    if s is None or s.empty:
        return {}
    D = pd.Timestamp(rel_date)
    pre = s[s.index < D]
    post = s[s.index > D]
    if pre.empty or post.empty:
        return {}
    t0, t1 = pre.index[-1], post.index[0]
    out = {"r2": window_ret(s, t0, t1)}
    i1 = s.index.get_loc(t1)
    i0 = s.index.get_loc(t0)
    t20 = s.index[i1 + 19] if i1 + 19 < len(s) else None
    tpre = s.index[i0 - 20] if i0 - 20 >= 0 else None
    out["post20"] = window_ret(s, t1, t20) if t20 is not None else None
    out["pre20"] = window_ret(s, tpre, t0) if tpre is not None else None
    if b is not None and not b.empty:
        for k, (x0, x1) in (("r2", (t0, t1)), ("post20", (t1, t20)), ("pre20", (tpre, t0))):
            if out.get(k) is None or x0 is None or x1 is None:
                continue
            br = window_ret(b, x0, x1)
            out[k + "_rel"] = None if br is None else out[k] - br
    return {k: rnd(v, 2) for k, v in out.items()}


def ret_n(code, bench, n):
    s = prices(code)
    if s is None or len(s) <= n:
        return None, None
    r = (float(s.iloc[-1]) / float(s.iloc[-1 - n]) - 1) * 100
    b = prices(bench) if bench else None
    rel = None
    if b is not None and len(b) > n:
        bb = window_ret(b, s.index[-1 - n], s.index[-1])
        rel = None if bb is None else r - bb
    return rnd(r), rnd(rel)


# ---------------- Yahoo ----------------
def yahoo_one(yc, next_date):
    import yfinance as yf

    out = {"src": yc}
    t = yf.Ticker(yc)

    def safe(fn):
        for i in range(2):
            try:
                return fn()
            except Exception:  # noqa: BLE001
                time.sleep(1.5 * (i + 1))
        return None

    est = safe(lambda: t.earnings_estimate)
    rev = safe(lambda: t.revenue_estimate)
    trend = safe(lambda: t.eps_trend)
    revs = safe(lambda: t.eps_revisions)
    if est is not None and not est.empty and "0q" in est.index:
        r = est.loc["0q"]
        out.update(eps_q=num(r.get("avg")), eps_q_ya=num(r.get("yearAgoEps")), eps_q_n=num(r.get("numberOfAnalysts")),
                   eps_q_g=num(r.get("growth")), eps_q_lo=num(r.get("low")), eps_q_hi=num(r.get("high")))
    if rev is not None and not rev.empty and "0q" in rev.index:
        r = rev.loc["0q"]
        out.update(rev_q=num(r.get("avg")), rev_q_g=num(r.get("growth")), rev_q_n=num(r.get("numberOfAnalysts")))
    if trend is not None and not trend.empty and "0q" in trend.index:
        r = trend.loc["0q"]
        cur = num(r.get("current"))
        for k, lab in (("rv7", "7daysAgo"), ("rv30", "30daysAgo"), ("rv90", "90daysAgo")):
            old = num(r.get(lab))
            # 正负号变化或基数太小时百分比没有意义，不给
            out["eps_q_" + k] = (cur / old - 1) * 100 if cur and old and cur > 0 and old > 0 else None
    if revs is not None and not revs.empty and "0q" in revs.index:
        r = revs.loc["0q"]
        out["q_up30"] = num(r.get("upLast30days"))
        out["q_dn30"] = num(r.get("downLast30days", r.get("downLast30Days")))
    # 历次 EPS 意外
    ed = safe(lambda: t.get_earnings_dates(limit=16))
    hist = []
    if ed is not None and not ed.empty:
        for ts, row in ed.iterrows():
            try:
                d = pd.Timestamp(ts)
                if d.tzinfo is not None:
                    d = d.tz_convert("Asia/Hong_Kong" if yc.endswith(".HK") else "America/New_York")
                dd = d.date()
            except Exception:  # noqa: BLE001
                continue
            if dd > TODAY:
                continue
            e, a = num(row.get("EPS Estimate")), num(row.get("Reported EPS"))
            sp = num(row.get("Surprise(%)"))
            if a is None and e is None:
                continue
            hist.append({"date": dd.isoformat(), "est": e, "act": a, "surp": sp})
    out["hist"] = hist
    # 期权隐含波动（美国上市代码）
    if not yc.endswith(".HK") and next_date and 0 <= (next_date - TODAY).days <= 75:
        try:
            exps = list(t.options or [])
            exp = next((x for x in exps if date.fromisoformat(x) >= next_date), None)
            # 到期日离业绩日超过 3 周时，跨式里非业绩的波动太多，不算
            if exp and (date.fromisoformat(exp) - next_date).days <= 21:
                ch = t.option_chain(exp)
                spot = None
                h = safe(lambda: t.history(period="5d"))
                if h is not None and not h.empty:
                    spot = float(h["Close"].dropna().iloc[-1])
                if spot:
                    def mid(df):
                        df = df.copy()
                        df["dist"] = (df["strike"] - spot).abs()
                        r = df.sort_values("dist").iloc[0]
                        b, a = num(r.get("bid")), num(r.get("ask"))
                        m = (b + a) / 2 if b and a and a >= b else num(r.get("lastPrice"))
                        return m, float(r["strike"]), num(r.get("impliedVolatility"))
                    c, k, ivc = mid(ch.calls)
                    p, _, ivp = mid(ch.puts)
                    if c and p:
                        out["opt"] = {"exp": exp, "strike": k, "spot": round(spot, 2),
                                      "move": round((c + p) / spot * 100, 1),
                                      "iv": rnd((ivc + ivp) / 2 * 100 if ivc and ivp and ivc > 0.01 and ivp > 0.01 else None, 0),
                                      "days": (date.fromisoformat(exp) - TODAY).days}
        except Exception:  # noqa: BLE001
            pass
    return out


# ---------------- 主流程 ----------------
def build(cfg, offline=False):
    stocks = cfg.get("stocks", [])
    ccfg = cfg.get("catalysts", {}) or {}
    manual = ccfg.get("manual", []) or []
    ecal = load(DATA / "earnings_calendar.json", {})
    erows = {r["code"]: r for r in ecal.get("rows", []) if r.get("group") == "自选股"}
    ehist = load(DATA / "earnings_history.json", {})
    cal = load(DATA / "calendar.json", {})
    hke = load(DATA / "hk_events.json", {})
    cons = load(DATA / "consensus_detail.json", {})
    cache_p = MKT / "catalyst_hist.json"
    cache = load(cache_p, {})  # code → {date: {est, act, surp}}
    yq_p = MKT / "catalyst_yahoo.json"
    ycache = load(yq_p, {})  # 上次 Yahoo 结果，失败时沿用

    hk_by_code = {s["code"]: s for s in hke.get("stocks", [])}
    ann = hke.get("ann", []) or []
    di = hke.get("di", []) or []

    rows, n_y, n_fail = [], 0, 0
    for s in stocks:
        code, name = s["code"], s["name"]
        yc = s.get("consensus_code") or code
        bench = s.get("benchmark") or ("3033.HK" if code.endswith(".HK") else "KWEB")
        er = erows.get(code, {})
        nd = date.fromisoformat(er["date"]) if er.get("date") else None

        y = None
        if not offline:
            try:
                y = yahoo_one(yc, nd)
                n_y += 1
            except Exception:  # noqa: BLE001
                y = None
            if not y or (y.get("eps_q") is None and not y.get("hist")):
                n_fail += 1
                old = ycache.get(code)
                if old:
                    y = dict(old, stale=True)
            else:
                ycache[code] = {k: v for k, v in y.items() if k != "opt"}
            time.sleep(0.4)
        else:
            y = ycache.get(code)
        y = y or {}

        # 合并历次业绩：Yahoo（有预期 / 实际）+ Alpha派 业绩日（只有日期）
        hc = cache.setdefault(code, {})
        for h in y.get("hist", []) or []:
            hc[h["date"]] = {k: h.get(k) for k in ("est", "act", "surp")}
        dates = dict(hc)
        for per, v in (ehist.get(code) or {}).items():
            d = v.get("date")
            if not d:
                continue
            # 与 Yahoo 日期相差 3 天内视为同一次（中概美东 / 北京时差）
            dd = date.fromisoformat(d)
            if not any(abs((date.fromisoformat(x) - dd).days) <= 3 for x in dates):
                dates[d] = {"est": None, "act": None, "surp": None, "src": "Alpha派"}
        # 去掉相隔不到 25 天的重复（Yahoo 偶尔同一季给两条）
        qs = []
        for d in sorted(dates, reverse=True):
            if any(abs((date.fromisoformat(x["date"]) - date.fromisoformat(d)).days) < 25 for x in qs):
                continue
            v = dates[d]
            dd = date.fromisoformat(d)
            if dd > TODAY or (TODAY - dd).days > 3 * 366:  # Yahoo 偶尔给很多年前的旧记录
                continue
            q = {"date": d, "period": quarter_of(dd), "est": rnd(v.get("est"), 3), "act": rnd(v.get("act"), 3),
                 "surp": rnd(v.get("surp"), 1)}
            if q["surp"] is None and q["est"] and q["act"] is not None and q["est"] != 0:
                q["surp"] = rnd((q["act"] - q["est"]) / abs(q["est"]) * 100, 1)
            q.update(reaction(code, bench, dd))
            qs.append(q)
            if len(qs) >= 12:
                break
        qs8 = [q for q in qs[:8]]
        surps = [q["surp"] for q in qs8 if q.get("surp") is not None]
        moves = [abs(q["r2"]) for q in qs8 if q.get("r2") is not None]
        rels = [q.get("r2_rel") for q in qs8 if q.get("r2_rel") is not None]
        last = qs[0] if qs and (TODAY - date.fromisoformat(qs[0]["date"])).days <= 200 else {}

        # 其他事件
        ev = []
        for e in cal.get("events", []):
            if e.get("code") == code and 0 <= (e.get("days") or 0) <= 120 and e.get("type") != "earnings":
                ev.append({"date": e["date"], "type": cal.get("types", {}).get(e["type"], e["type"]),
                           "title": e["title"], "conf": e.get("confidence"), "days": e.get("days")})
        for m in manual:
            if m.get("code") == code and m.get("date"):
                dd = date.fromisoformat(str(m["date"]))
                if (dd - TODAY).days >= -7:
                    ev.append({"date": str(m["date"]), "type": m.get("type", "产品 / 其他"), "title": m.get("title", ""),
                               "conf": m.get("conf", "手动"), "days": (dd - TODAY).days})
        ev.sort(key=lambda x: x["date"])
        recent = []  # 近期已发生（港股）
        hs = hk_by_code.get(code)
        if hs:
            if hs.get("bb_30d"):
                recent.append({"type": "回购", "text": f"近 30 天回购 {hs['bb_days_30d']} 天，{hs['bb_30d']:.2f} 亿港元"
                               + (f"（占市值 {hs['bb_mcap_30d']:.2f}%）" if hs.get("bb_mcap_30d") else "")})
            elif hs.get("bb_90d"):
                recent.append({"type": "回购", "text": f"近 90 天回购 {hs['bb_90d']:.2f} 亿港元，最近一次 {hs.get('bb_last') or '—'}"})
            hk = s.get("hk_code")
            for a in ann:
                if a.get("hk") == hk and a.get("type") == "配售与发行":
                    try:
                        dd = date.fromisoformat(a["dt"][:10])
                    except Exception:  # noqa: BLE001
                        continue
                    if (TODAY - dd).days <= 90:
                        recent.append({"type": "配售", "text": f"{a['dt'][:10]} {a['title'][:40]}", "link": a.get("link")})
            nb, ns = hs.get("ins_buy_90d") or 0, hs.get("ins_sell_90d") or 0
            if nb or ns:
                recent.append({"type": "增减持", "text": f"近 90 天董事 / 大股东申报：增持 {nb} 次、减持 {ns} 次"})
        _ = di

        cd = cons.get(code, {}) or {}
        r20, r20rel = ret_n(code, bench, 20)
        opt = y.get("opt")
        avg_move = rnd(sum(moves) / len(moves), 1) if moves else None
        row = {
            "code": code, "name": name, "sector": s.get("sector"), "sub": s.get("sub"), "bench": bench,
            "yahoo": yc, "stale": bool(y.get("stale")),
            "next": {k: er.get(k) for k in ("date", "status", "period", "days", "src", "note")} if er else None,
            "eps_q": rnd(y.get("eps_q"), 3), "eps_q_ya": rnd(y.get("eps_q_ya"), 3),
            "eps_q_g": rnd(y["eps_q_g"] * 100, 1) if y.get("eps_q_g") is not None and (y.get("eps_q") or 0) > 0
            and (y.get("eps_q_ya") or 0) > 0 else None,
            "eps_q_n": y.get("eps_q_n"), "eps_q_lo": rnd(y.get("eps_q_lo"), 3), "eps_q_hi": rnd(y.get("eps_q_hi"), 3),
            "rev_q": y.get("rev_q"), "rev_q_g": rnd((y.get("rev_q_g") or 0) * 100, 1) if y.get("rev_q_g") is not None else None,
            "eps_q_rv7": rnd(y.get("eps_q_rv7"), 1), "eps_q_rv30": rnd(y.get("eps_q_rv30"), 1),
            "eps_q_rv90": rnd(y.get("eps_q_rv90"), 1), "q_up30": y.get("q_up30"), "q_dn30": y.get("q_dn30"),
            "fy1_rv30": rnd(((cd.get("eps_fy1") or 0) / cd["eps_fy1_30d"] - 1) * 100, 1)
            if cd.get("eps_fy1") and cd.get("eps_fy1_30d") and cd["eps_fy1_30d"] > 0 else None,
            "n_analysts": cd.get("n_analysts"),
            "r20": r20, "r20_rel": r20rel,
            "last": last or None,
            "n_q": len(qs8), "n_surp": len(surps), "beats": sum(1 for x in surps if x > 0),
            "avg_surp": rnd(sum(surps) / len(surps), 1) if surps else None,
            "avg_move": avg_move, "avg_rel": rnd(sum(rels) / len(rels), 1) if rels else None,
            "ups": sum(1 for x in rels if x > 0),
            "opt": opt,
            "opt_ratio": rnd(opt["move"] / avg_move, 2) if opt and avg_move else None,
            "quarters": qs[:8], "events": ev, "recent": recent,
        }
        row["flags"] = flags(row)
        rows.append(row)

    # 全市场事件（恒指季检、港股通调整等，不属于单只股票）
    market_ev = [{"date": e["date"], "type": cal.get("types", {}).get(e["type"], e["type"]), "title": e["title"],
                  "conf": e.get("confidence"), "days": e.get("days")}
                 for e in cal.get("events", []) if not e.get("code") and 0 <= (e.get("days") or 0) <= 120]

    if not offline:
        MKT.mkdir(parents=True, exist_ok=True)
        cache_p.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        yq_p.write_text(json.dumps(ycache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    out = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "today": TODAY.isoformat(),
        "rows": rows, "market_events": market_ev,
        "warnings": WARN,
    }
    (DATA / "catalysts.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n_q = sum(1 for r in rows if r["eps_q"] is not None)
    n_h = sum(1 for r in rows if r["n_surp"])
    n_o = sum(1 for r in rows if r["opt"])
    print(f"催化剂与预期差：{len(rows)} 只；Yahoo 调用 {n_y}、失败 {n_fail}；有本季预期 {n_q}、有历次意外 {n_h}、有期权 {n_o}")


def flags(r):
    """规则提示（写在页面口径说明里）。"""
    f = []
    rv = r.get("eps_q_rv30")
    if rv is not None and rv >= 2:
        f.append(["本季预期上修", "up"])
    elif rv is not None and rv <= -2:
        f.append(["本季预期下修", "dn"])
    if r.get("n_surp", 0) >= 4 and r["beats"] >= r["n_surp"] - 1 and r["n_surp"] >= 4:
        f.append(["惯常超预期", "up"])
    if r.get("n_surp", 0) >= 4 and r["beats"] <= 1:
        f.append(["惯常不及预期", "dn"])
    last = r.get("last") or {}
    if last.get("surp") is not None and last.get("r2_rel") is not None:
        if last["surp"] > 0 and last["r2_rel"] < -3:
            f.append(["上次超预期但下跌", "dn"])
        elif last["surp"] < 0 and last["r2_rel"] > 3:
            f.append(["上次不及预期但上涨", "up"])
    if r.get("r20_rel") is not None and r.get("next") and (r["next"].get("days") or 999) <= 30:
        if r["r20_rel"] >= 10:
            f.append(["业绩前已大涨", "warn"])
        elif r["r20_rel"] <= -10:
            f.append(["业绩前已大跌", "warn"])
    o = r.get("opt_ratio")
    if o is not None:
        if o >= 1.3:
            f.append(["期权定价波动偏大", "warn"])
        elif o <= 0.7:
            f.append(["期权定价波动偏小", "warn"])
    return f


if __name__ == "__main__":
    build(yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")), offline="--offline" in sys.argv)
