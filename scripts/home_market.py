"""首页「市场总览」：把各模块已生成的数据汇总成一个小文件 data/home_market.json。

不联网、不调用任何接口，只读 data/ 下其他脚本的输出（macro / market_crowding / southbound_module /
hk_short / margin / etf / etf_cn / macro_events / calendar / earnings_calendar），所以放在 workflow 最后跑。
2026-12-17 首页重新设计（用户：首页要一下子看清楚市场主要情况，象限图保留）。
"""
import json
import math
from datetime import date, datetime, timedelta, timezone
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


def main():
    today = datetime.now(HKT).strftime("%Y-%m-%d")
    mc, hs, mg = load("market_crowding.json"), load("hk_short.json"), load("margin.json")
    macro_raw = load("macro.json")
    markets = build_markets(mc, hs, mg, macro_raw)
    flows = build_flows(load("southbound_module.json"), hs, mg, load("etf.json"), load("etf_cn.json"))
    mac = build_macro(macro_raw)
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "today": today,
           "markets": markets, "flows": flows, "macro": mac, "events": build_events(today),
           "summary": summary(markets, flows, mac)}
    (DATA / "home_market.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"首页市场总览：{len(markets)} 个市场、{len(flows)} 项资金、{len(mac['assets'])} 项资产、{len(out['events'])} 个事件")


if __name__ == "__main__":
    main()
