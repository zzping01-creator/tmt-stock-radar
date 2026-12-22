"""首页「市场总览」：把各模块已生成的数据汇总成一个小文件 data/home_market.json。

不联网、不调用任何接口，只读 data/ 下其他脚本的输出（macro / market_crowding / southbound_module /
hk_short / margin / etf / etf_cn / macro_events / calendar / earnings_calendar），所以放在 workflow 最后跑。
2026-12-17 首页重新设计（用户：首页要一下子看清楚市场主要情况，象限图保留）。
"""
import json
import math
from datetime import date, datetime, timedelta, timezone  # noqa: F401
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
HKT = timezone(timedelta(hours=8))


def load(name, default=None):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default if default is not None else {}


def num(v):
    return isinstance(v, (int, float)) and not (isinstance(v, float) and math.isnan(v))


def rnd(v, d=1):
    return round(float(v), d) if num(v) else None


def ret(vals, n):
    """最后一个值相对 n 个交易日前的涨跌幅（%）。"""
    v = [x for x in vals if num(x)]
    if len(v) <= n or not v[-1 - n]:
        return None
    return round((v[-1] / v[-1 - n] - 1) * 100, 2)


def tail(vals, n, d=2):
    return [rnd(x, d) for x in (vals or [])[-n:]]


def ytd(dates, vals):
    """年初至今：用上一年最后一个交易日收盘作基数。"""
    if not dates or not vals:
        return None
    y = dates[-1][:4]
    base = None
    for d, v in zip(dates, vals):
        if d[:4] < y and num(v):
            base = v
    if base and num(vals[-1]):
        return round((vals[-1] / base - 1) * 100, 2)
    return None


def build_markets(mc, hs, mg, mac):
    out = []
    fresh = {a.get("code"): a for a in (mac.get("assets") or [])}
    for key in ("HK", "A", "US"):
        b = (mc.get("markets") or {}).get(key)
        if not b:
            continue
        idx = []
        for name, i in (b.get("index") or {}).items():
            if name == "VIX":
                continue
            d, v = list(i.get("dates") or []), list(i.get("values") or [])
            a = fresh.get(i.get("code"))
            use = a if (a and num(a.get("v")) and d and (a.get("date") or "") > d[-1] and a["v"] > 100) else None
            if use:
                d.append(a["date"]); v.append(a["v"])  # 港股全市场一天只算一次，macro.json 的点位更新时用它（涨跌幅也用它的）
            idx.append({"name": {"恒生科技(3033)": "恒生科技 ETF", "纳斯达克100": "纳指 100", "标普500": "标普 500"}.get(name, name), "last": rnd(v[-1] if v else i.get("last"), 2), "date": d[-1] if d else None,
                        "r1": use["c1"] if use else ret(v, 1), "r5": use["c5"] if use else ret(v, 5),
                        "r20": use["c20"] if use else ret(v, 20), "r60": ret(v, 60), "ytd": use["ytd"] if use else ytd(d, v),
                        "spark": tail(v, 120), "spark_d": d[-120:]})
        to, br, cc = b.get("turnover") or {}, b.get("breadth") or {}, b.get("conc") or {}
        m = {"key": key, "label": b.get("label"), "as_of": b.get("as_of"), "index": idx,
             "heat": (b.get("heat") or {}).get("score"),
             "turnover": {"cur": rnd(to.get("cur"), 0), "unit": b.get("unit"), "pct": to.get("pct")},
             "breadth": {"label": br.get("label"), "cur": rnd(br.get("cur"), 1), "pct": br.get("pct"),
                         "spark": tail(br.get("values"), 120, 1) if (br.get("days") or 0) >= 20 else []},
             "conc": {"cur": rnd(cc.get("cur"), 1), "pct": cc.get("pct")}}
        extra = []
        if key == "HK" and hs.get("market"):
            h = hs["market"]
            extra.append({"name": "卖空比例", "v": h.get("ratio"), "unit": "%", "sub": f"20 日均 {h.get('ma20')}%",
                          "pct": h.get("pct"), "date": h.get("date"), "link": "hkshort.html"})
        if key == "A" and mg.get("market"):
            g = mg["market"]
            extra.append({"name": "两融余额", "v": rnd(g.get("total"), 0), "unit": "亿元",
                          "sub": f"5 日 {g.get('net5'):+.0f} 亿" if num(g.get("net5")) else "",
                          "pct": g.get("pct"), "date": g.get("date"), "link": "margin.html"})
        if key == "US":
            vx = (b.get("index") or {}).get("VIX")
            if vx:
                extra.append({"name": "VIX", "v": rnd(vx.get("last"), 1), "unit": "", "sub": f"5 日 {vx.get('ret5'):+.0f}%" if num(vx.get("ret5")) else "",
                              "pct": None, "date": (vx.get("dates") or [None])[-1], "link": "risk.html"})
        m["extra"] = extra
        # 行业轮动：20 日涨跌前后各 5，附成交占比一年分位
        inds = [x for x in (b.get("industries") or []) if num(x.get("ret20"))]
        inds.sort(key=lambda x: x["ret20"], reverse=True)
        pick = lambda xs: [{"name": x["name"], "ret20": rnd(x["ret20"], 1), "pct": x.get("pct20"), "share": rnd(x.get("share20"), 1)} for x in xs]
        m["rot"] = {"top": pick(inds[:5]), "bottom": pick(inds[-5:][::-1]) if len(inds) > 5 else [], "n": len(inds)}
        hot = sorted([x for x in inds if num(x.get("pct20"))], key=lambda x: -x["pct20"])[:3]
        m["hot"] = pick(hot)
        out.append(m)
    return out


def build_flows(sb, hs, mg, etf, ecn):
    f = {}
    m = sb.get("market") or {}
    if m:
        ser = (m.get("series") or [])[-60:]
        top = sb.get("market_top") or {}
        f["south"] = {"unit": m.get("unit"), "latest": m.get("latest"), "sum5": m.get("sum5"), "sum20": m.get("sum20"),
                      "sum60": m.get("sum60"), "streak": m.get("streak"),
                      "dates": [x["date"] for x in ser], "net": [rnd(x.get("net"), 1) for x in ser],
                      "top": {"from": top.get("from"), "to": top.get("to"),
                              "buy": [{"name": x["name"], "net": x["net"], "w": x.get("in_watchlist")} for x in (top.get("buy") or [])[:5]],
                              "sell": [{"name": x["name"], "net": x["net"], "w": x.get("in_watchlist")} for x in (top.get("sell") or [])[:5]]}}
    h = hs.get("market") or {}
    if h:
        f["short"] = {"date": h.get("date"), "ratio": h.get("ratio"), "ma5": h.get("ma5"), "ma20": h.get("ma20"), "pct": h.get("pct"),
                      "days": h.get("days"), "dates": (h.get("dates") or [])[-60:], "vals": (h.get("ratio_s") or [])[-60:]}
        sfc = (hs.get("sfc") or {}).get("total") or {}
        if sfc:
            f["short"]["sfc"] = {"date": sfc.get("date"), "hkd": sfc.get("hkd"), "chg4": sfc.get("chg4")}
    g = mg.get("market") or {}
    if g:
        f["margin"] = {"date": g.get("date"), "total": g.get("total"), "net1": g.get("net1"), "net5": g.get("net5"), "net20": g.get("net20"),
                       "pct": g.get("pct"), "dates": (g.get("dates") or [])[-60:], "net": (g.get("net_s") or [])[-60:]}
    sig = ecn.get("signal") or {}
    if sig:
        f["national"] = {k: sig.get(k) for k in ("date", "today", "avg20", "sum5", "sum20")}
    hk = ecn.get("hkcn") or {}
    if hk.get("dates"):
        tot = hk.get("total") or []
        f["xborder"] = {"date": hk["dates"][-1], "today": rnd(tot[-1], 1) if tot else None,
                        "sum5": rnd(sum(x for x in tot[-5:] if num(x)), 1), "sum20": rnd(sum(x for x in tot[-20:] if num(x)), 1)}
    rows = etf.get("rows") or []
    for mk, key in (("港股", "etf_hk"), ("美股", "etf_us")):
        r = [x for x in rows if x.get("market") == mk]
        k = "flow5" if any(num(x.get("flow5")) for x in r) else "flow1"
        v = [x[k] for x in r if num(x.get(k))]
        if v:
            f[key] = {"basis": "5 日" if k == "flow5" else "1 日", "sum": rnd(sum(v), 2), "unit": r[0].get("ccy"),
                      "rows": [{"name": x["name"], "v": x.get(k)} for x in r if num(x.get(k))]}
    return f


def build_macro(mac):
    out = {"temps": {}, "gates": mac.get("gates") or [], "assets": []}
    for reg, t in (mac.get("temps") or {}).items():
        h = t.get("hist") or {}
        out["temps"][reg] = {"v": t.get("v"), "level": t.get("level"), "chg5": t.get("chg5"), "chg20": t.get("chg20"),
                             "spark": tail(h.get("v"), 120, 0), "spark_d": (h.get("d") or [])[-120:]}
    skip = {"^GSPC", "^NDX", "^HSI", "^HSTECH", "000300.SS"}
    for a in mac.get("assets") or []:
        if a.get("code") in skip:
            continue
        out["assets"].append({"name": a["name"], "v": a.get("v"), "date": a.get("date"), "c1": a.get("c1"), "c5": a.get("c5"),
                              "c20": a.get("c20"), "ytd": a.get("ytd"), "spark": (a.get("spark") or [])[-60:], "u": "%"})
    # 利率：变化用 bp
    tbl = {r["name"]: r for r in ((mac.get("us") or {}).get("table") or []) + ((mac.get("cn") or {}).get("table") or [])}
    for nm in ("美债 10Y", "美债 2Y", "中债 10Y", "中美 10Y 利差"):
        r = tbl.get(nm)
        if not r:
            continue
        c20 = r.get("c20")
        if num(c20) and r.get("c20u") != "bp":
            c20 = c20 * 100
        c1 = (r["v"] - r["prev"]) * 100 if num(r.get("v")) and num(r.get("prev")) else None
        out["assets"].append({"name": nm, "v": r.get("v"), "date": r.get("date"), "c1": rnd(c1, 0), "c5": None, "c20": rnd(c20, 0),
                              "ytd": None, "spark": [], "u": "bp", "lvl": "%"})
    return out


def build_events(today):
    end = (date.fromisoformat(today) + timedelta(days=14)).isoformat()
    ev = []
    for e in (load("macro_events.json").get("events") or []):
        if today <= e.get("date", "") <= end:
            ev.append({"date": e["date"], "kind": "宏观", "title": e["title"], "region": e.get("region"), "time": e.get("time"),
                       "conf": e.get("confidence")})
    for e in (load("calendar.json").get("events") or []):
        if today <= e.get("date", "") <= end:
            t = (load("calendar.json").get("types") or {}).get(e.get("type"), "其他")
            ev.append({"date": e["date"], "kind": t, "title": e["title"], "conf": e.get("confidence")})
    for r in (load("earnings_calendar.json").get("rows") or []):
        if r.get("date") and today <= r["date"] <= end and r.get("status") in ("确定", "预约", "预测"):
            ev.append({"date": r["date"], "kind": "业绩", "title": f"{r['name']} {r.get('period') or ''} 业绩".replace("  ", " "),
                       "conf": r.get("status")})
    seen, out = set(), []
    for e in sorted(ev, key=lambda x: (x["date"], x["kind"] != "宏观")):
        k = (e["date"], e["title"])
        if k not in seen:
            seen.add(k)
            out.append(e)
    return out


def summary(markets, flows, mac):
    s = []
    for m in markets:
        i = (m.get("index") or [{}])[0]
        if not i:
            continue
        bits = [f"{i['name']} 5 日 {i['r5']:+.1f}%、20 日 {i['r20']:+.1f}%" if num(i.get("r5")) and num(i.get("r20")) else i["name"]]
        if num(m["breadth"].get("cur")) and num(m["breadth"].get("pct")):
            bits.append(f"{m['breadth']['label']} {m['breadth']['cur']:.0f}%（一年 {m['breadth']['pct']} 分位）")
        if num(m["turnover"].get("pct")):
            bits.append(f"成交额一年 {m['turnover']['pct']} 分位")
        s.append(f"{m['label']}：" + "，".join(bits))
    so = flows.get("south")
    if so and so.get("latest"):
        st = so.get("streak") or 0
        s.append(f"南向 {so['latest']['date'][5:]} 净买入 {so['latest']['net']:+.0f} 亿港元" +
                 (f"，连续 {abs(st)} 日净{'流入' if st > 0 else '流出'}" if abs(st) >= 2 else "") +
                 (f"，近 20 日 {so['sum20']:+.0f} 亿" if num(so.get("sum20")) else ""))
    t = mac.get("temps") or {}
    if t:
        s.append("恐慌温度：" + "、".join(f"{k} {v['v']}（{v['level']}）" for k, v in t.items() if num(v.get("v"))))
    red = [g["name"] for g in mac.get("gates") or [] if g.get("state") == "red"]
    yel = [g["name"] for g in mac.get("gates") or [] if g.get("state") == "yellow"]
    if red or yel:
        s.append("风险闸门" + (f"红灯：{'、'.join(red)}" if red else "") + ("；" if red and yel else "") + (f"黄灯：{'、'.join(yel)}" if yel else ""))
    return s


# ---------------------------------------------------------------- 今日市场要点（2026-12-22 用户：三组 bullet）
# 用户要求：不写 5 日数据；①前一天 A 股、港股和隔夜美股，简单讲；②工作台的重要变化；③重要股票或机会。
# 全部按规则从已有数据生成（不调用任何付费接口、不花研值）；涨跌原因没有数据支持就不写；没有变化就少写，不凑数。
WD = "一二三四五六日"


def dlabel(d):
    try:
        return f"{d[5:]} 周{WD[date.fromisoformat(d).weekday()]}"
    except Exception:  # noqa: BLE001
        return d or ""


def pct(v, d=1):
    return f"{v:+.{d}f}%" if num(v) else "—"


def temp_level(v):
    if not num(v):
        return ""
    return "极度恐慌" if v >= 85 else "恐慌" if v >= 70 else "中性" if v >= 45 else "平静" if v >= 25 else "过度乐观"


def session_tag(d, now, close_hm):
    """数据日期是今天、但生成时还没收盘 → 盘中。"""
    if d == now.strftime("%Y-%m-%d") and now.strftime("%H:%M") < close_hm and now.weekday() < 5:
        return f"盘中，截至 {now.strftime('%H:%M')}"
    return ""


def load_state():
    return load("mkt/home_state.json", {})


def save_state(st):
    keep = dict(sorted(st.items())[-15:])
    (DATA / "mkt").mkdir(exist_ok=True)
    (DATA / "mkt" / "home_state.json").write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")


def build_brief(macro_raw, mc, flows, now):
    A = {a.get("code"): a for a in (macro_raw.get("assets") or [])}
    L = load("latest.json")
    H = load("home.json")
    R = load("revisions.json")
    stocks = L.get("stocks") or []
    min_n = (L.get("signal") or {}).get("min_analysts", 5)
    mkt, chg, opp = [], [], []

    # ---- ① 市场：只写最近一个「已收盘」的交易日（用户 12-22：不写盘中），美股写隔夜
    today = now.strftime("%Y-%m-%d")
    hk_open = now.weekday() < 5 and "09:15" <= now.strftime("%H:%M") < "16:10"
    a_open = now.weekday() < 5 and "09:15" <= now.strftime("%H:%M") < "15:05"
    so = flows.get("south") or {}
    hk_days = sorted(set((so.get("dates") or []) + ((flows.get("short") or {}).get("dates") or [])))

    def closed(asset, is_open, days):
        """(日期, 1 日涨跌%)：交易时段内用前一收盘日（spark 倒数第 2、3 个点）。"""
        if not num(asset.get("c1")):
            return None, None
        if asset.get("date") == today and is_open:
            sp = [x for x in (asset.get("spark") or []) if num(x)]
            prev = [d for d in days if d < today]
            if len(sp) >= 3 and sp[-3] and prev:
                return prev[-1], round((sp[-2] / sp[-3] - 1) * 100, 2)
            return None, None
        return asset.get("date"), asset["c1"]

    hk_d, hk1 = closed(A.get("^HSI") or {}, hk_open, hk_days)
    if hk_d:
        bits = [f"恒指 {pct(hk1)}"]
        _, ht1 = closed(A.get("^HSTECH") or {}, hk_open, hk_days)
        if num(ht1):
            bits.append(f"恒生科技 {pct(ht1)}")
        lt = so.get("latest") or {}
        if num(lt.get("net")) and lt.get("date") == hk_d:
            st = so.get("streak") or 0
            bits.append(f"南向净买入 {lt['net']:+.0f} 亿港元" + (f"（连续 {abs(st)} 日净{'流入' if st > 0 else '流出'}）" if abs(st) >= 3 else ""))
        sh = flows.get("short") or {}
        if num(sh.get("ratio")) and sh.get("date") == hk_d and num(sh.get("ma20")) and abs(sh["ratio"] - sh["ma20"]) >= 2:
            bits.append(f"卖空比例 {sh['ratio']:.1f}%（20 日均 {sh['ma20']:.1f}%）")
        mkt.append(f"港股（{dlabel(hk_d)}）：" + "，".join(bits))
    a_blk = (mc.get("markets") or {}).get("A") or {}
    sh_i = (a_blk.get("index") or {}).get("上证指数") or {}
    a_d_all = [d for d in (sh_i.get("dates") or [])]
    cut = [i for i, d in enumerate(a_d_all) if not (d == today and a_open)]
    a_bits, a_date = [], None
    if len(cut) >= 2:
        i1, i0 = cut[-1], cut[-2]
        v = sh_i["values"]
        if num(v[i1]) and num(v[i0]) and v[i0]:
            a_date = a_d_all[i1]
            a_bits.append(f"上证 {pct((v[i1] / v[i0] - 1) * 100)}")
    if a_date:
        h3d, h31 = closed(A.get("000300.SS") or {}, a_open, a_d_all)
        if h3d == a_date and num(h31):
            a_bits.append(f"沪深 300 {pct(h31)}")
        br = a_blk.get("breadth") or {}
        bd, bv = br.get("dates") or [], br.get("values") or []
        if a_date in bd and num(bv[bd.index(a_date)]):
            a_bits.append(f"上涨家数占比 {bv[bd.index(a_date)]:.0f}%")
        mg = flows.get("margin") or {}
        if mg.get("date") == a_date and num(mg.get("net1")) and abs(mg["net1"]) >= 50:
            a_bits.append(f"两融余额 {mg['net1']:+.0f} 亿元")
        mkt.append(f"A 股（{dlabel(a_date)}）：" + "，".join(a_bits))
    spx, ndx = A.get("^GSPC") or {}, A.get("^NDX") or {}
    if num(spx.get("c1")):
        d = spx.get("date")
        bits = [f"标普 500 {pct(spx['c1'])}"]
        if num(ndx.get("c1")):
            bits.append(f"纳指 100 {pct(ndx['c1'])}")
        vix = next((f for f in macro_raw.get("fear") or [] if f.get("key") == "vix"), None)
        if vix and num(vix.get("v")):
            bits.append(f"VIX {vix['v']:.1f}")
        U = load("us.json")
        big = [x for x in (U.get("stocks") or []) if (x.get("mcap_usd_b") or 0) >= 300 and num(x.get("chg_1d")) and x.get("as_of") == d and abs(x["chg_1d"]) >= 3]
        big.sort(key=lambda x: -abs(x["chg_1d"]))
        if big:
            bits.append("大市值异动：" + "、".join(f"{x.get('cn') or x['name']} {pct(x['chg_1d'])}" for x in big[:3]))
        adr = [x for x in stocks if not str(x.get("code", "")).endswith(".HK") and num(x.get("chg_1d")) and x.get("as_of") == d]
        if adr:
            bits.append(f"自选中概 ADR {len(adr)} 只平均 {pct(sum(x['chg_1d'] for x in adr) / len(adr))}")
        mkt.append(f"隔夜美股（{dlabel(d)}）：" + "，".join(bits))

    def last_close_ret(code, cutoff):
        """自选股最近一个已收盘交易日的涨跌（data/prices，日期不晚于 cutoff）。"""
        try:
            rows = (DATA / "prices" / f"{code}.csv").read_text().strip().splitlines()[1:]
        except Exception:  # noqa: BLE001
            return None, None
        rows = [r.split(",") for r in rows if r.split(",")[0] <= cutoff]
        if len(rows) < 2:
            return None, None
        try:
            c1, c0 = float(rows[-1][1]), float(rows[-2][1])
        except ValueError:
            return None, None
        return rows[-1][0], (c1 / c0 - 1) * 100 if c0 else None

    # ---- ② 工作台变化（对比上一个交易日的状态）
    as_of = L.get("as_of") or now.strftime("%Y-%m-%d")
    st = load_state()
    prev_key = max([k for k in st if k < as_of], default=None)
    prev = st.get(prev_key) or {}
    ok = lambda s: (s.get("n_analysts") or 0) >= min_n and (s.get("adv_hkd_m") or 0) >= 30
    pts = [s for s in stocks if ok(s) and num(s.get("score")) and num(s.get("crowd"))]

    def med(v):
        v = sorted(v)
        return (v[len(v) // 2] + v[(len(v) - 1) // 2]) / 2 if v else None
    xm, ym = med([s["score"] for s in pts]), med([s["crowd"] for s in pts])
    q1 = sorted([s for s in pts if s["score"] >= xm and s["crowd"] <= ym], key=lambda s: -s["score"])
    gates = {g["name"]: g.get("state") for g in macro_raw.get("gates") or []}
    temps = {k: v.get("v") for k, v in (macro_raw.get("temps") or {}).items()}
    st[as_of] = {"q1": [s["name"] for s in q1], "gates": gates, "temps": temps,
                 "signal": {s["name"]: s.get("signal") for s in stocks}}
    save_state(st)

    ch = H.get("changes") or []
    up = [c["name"] for c in ch if c.get("new") == "积极"]
    dn = [c["name"] for c in ch if c.get("new") == "谨慎"]
    other = [c for c in ch if c.get("new") == "中性"]
    if up or dn:
        chg.append("信号变化：" + "；".join(x for x in [("新进积极 " + "、".join(up)) if up else "", ("转为谨慎 " + "、".join(dn)) if dn else ""] if x)
                   + (f"（另有 {len(other)} 只回到中性）" if other else ""))
    if prev:
        newq = [n for n in st[as_of]["q1"] if n not in (prev.get("q1") or [])]
        outq = [n for n in (prev.get("q1") or []) if n not in st[as_of]["q1"]]
        if newq or outq:
            chg.append("象限右上（高分不拥挤）" + "；".join(x for x in [("新进 " + "、".join(newq)) if newq else "", ("移出 " + "、".join(outq)) if outq else ""] if x))
        for k, v in temps.items():
            pv = (prev.get("temps") or {}).get(k)
            if temp_level(v) and temp_level(pv) and temp_level(v) != temp_level(pv):
                chg.append(f"{k}恐慌温度换档：{temp_level(pv)} → {temp_level(v)}（{pv} → {v}）")
        nm = {"red": "红灯", "yellow": "黄灯", "green": "绿灯"}
        gc = [f"{k} {nm.get(pg, pg)} → {nm.get(g, g)}" for k, g in gates.items() if (pg := (prev.get("gates") or {}).get(k)) and pg != g]
        if gc:
            chg.append("风险闸门：" + "；".join(gc))
    big_rev = [r for r in (R.get("rows") or []) if (r.get("n") or 0) >= min_n and num(r.get("fy1_7d")) and abs(r["fy1_7d"]) >= 5]
    big_rev.sort(key=lambda r: -abs(r["fy1_7d"]))
    if big_rev:
        chg.append("一致预期 7 天内大幅修正：" + "、".join(f"{r['name']} {pct(r['fy1_7d'])}" for r in big_rev[:4]) + "（下一财年 EPS）")

    # ---- ③ 重要股票 / 机会
    if q1:
        opp.append("高分不拥挤（象限右上）前 3：" + "、".join(f"{s['name']}（综合分 {s['score']:.0f}）" for s in q1[:3]))
    mv = []
    for x in stocks:
        if (x.get("adv_hkd_m") or 0) < 30:
            continue
        hk = str(x.get("code", "")).endswith(".HK")
        d1, r1 = last_close_ret(x["code"], (hk_d or today) if hk else (spx.get("date") or today))
        if num(r1) and abs(r1) >= 5:
            mv.append((x, d1, r1))
    mv.sort(key=lambda t: -abs(t[2]))
    if mv:
        def ev(x, d1):
            e = [e for e in (x.get("events") or []) if e.get("date") == d1]
            return f"（当天有{e[0].get('tag')}：{e[0].get('title')}）" if e else ""
        opp.append("自选股大涨大跌（最近一个收盘日 ±5% 以上，日均成交额 ≥3000 万港元）：" + "、".join(
            f"{x['name']} {pct(r1)}{'' if d1 == (hk_d if str(x['code']).endswith('.HK') else spx.get('date')) else '（' + d1[5:] + '）'}{ev(x, d1)}" for x, d1, r1 in mv[:5]))
    rv = [r for r in (R.get("rows") or []) if (r.get("n") or 0) >= min_n and num(r.get("fy1_30d"))]
    ups = sorted([r for r in rv if r["fy1_30d"] >= 3], key=lambda r: -r["fy1_30d"])[:3]
    if ups:
        opp.append("预期上修最多（30 天，下一财年 EPS，覆盖 ≥5 家）：" + "、".join(f"{r['name']} {pct(r['fy1_30d'])}" for r in ups))
    sd = load("southbound_module.json").get("sub_daily") or {}
    if sd.get("dates"):
        dd = sd["dates"][-1]
        rows = [(x["name"], x["values"][-1]) for x in sd.get("stocks") or [] if x.get("values") and num(x["values"][-1])]
        buy = sorted([r for r in rows if r[1] >= 1], key=lambda r: -r[1])[:3]
        sell = sorted([r for r in rows if r[1] <= -1], key=lambda r: r[1])[:2]
        if buy or sell:
            opp.append(f"南向（{dlabel(dd)}）自选股" + "；".join(x for x in [("净买入最多 " + "、".join(f"{n} {v:+.1f} 亿" for n, v in buy)) if buy else "",
                                                                       ("净卖出最多 " + "、".join(f"{n} {v:+.1f} 亿" for n, v in sell)) if sell else ""] if x) + "（港元）")
    soon = [e for e in (H.get("catalysts") or []) if (e.get("days") or 99) <= 7 and e.get("type") in ("earnings", "lockup", "index", "connect")]
    if soon:
        opp.append("7 天内事件：" + "；".join(f"{e['date'][5:]} {e['title']}" for e in soon[:4]))
    return {"market": mkt, "changes": chg, "stocks": opp, "prev": prev_key, "as_of": as_of}


def main():
    today = datetime.now(HKT).strftime("%Y-%m-%d")
    mc, hs, mg = load("market_crowding.json"), load("hk_short.json"), load("margin.json")
    macro_raw = load("macro.json")
    markets = build_markets(mc, hs, mg, macro_raw)
    flows = build_flows(load("southbound_module.json"), hs, mg, load("etf.json"), load("etf_cn.json"))
    mac = build_macro(macro_raw)
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "today": today,
           "markets": markets, "flows": flows, "macro": mac, "events": build_events(today),
           "summary": summary(markets, flows, mac),
           "brief": build_brief(macro_raw, mc, flows, datetime.now(HKT))}
    (DATA / "home_market.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"首页市场总览：{len(markets)} 个市场、{len(flows)} 项资金、{len(mac['assets'])} 项资产、{len(out['events'])} 个事件")


if __name__ == "__main__":
    main()
