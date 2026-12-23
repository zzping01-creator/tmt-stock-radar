"""空头候选（自选股）：从已有模块的数据里筛出基本面和供给面在变差的股票 → data/short_candidates.json

2026-12-17 加（用户同意做"空头候选"页，和首页象限图并列看）。研究看板用，不改综合分打分，未做回测。
不联网，只读其他脚本已生成的 data/*.json，所以放在 workflow 末尾（首页汇总之前）跑。

五个维度，每项 0–100，越高越值得研究做空：
  预期下修   latest.json 的 EPS 30 天修正、上调广度、EPS 90 天修正（越负越高），截面百分位；覆盖券商 <5 家不计
  估值偏高   pe_band.json 下一年 PE 在自身 5 年历史的 z 值（没有时用 PE 相对 5 年均值）+ PE 相对同板块，截面百分位；亏损股不计
  空头加仓   港股：证监会淡仓 4 周变化、每日卖空比例 5 日 vs 60 日均值；美股：空头股数月变化。截面百分位
  内部人减持 港交所权益披露（董事 / 高管、大股东，不含投行资管）近 90 天净卖出天数（每天 15，最多 60）+ 持股比例下降（≥0.2pp 加 30，≥0.5pp 加 60）；美股暂无
  股本供给   解禁临近（calendar.json）+ 近 180 天配售 / 可转债 / 供股次数（披露易公告），按规则打分
「估值偏高」这一项和综合分、排名在浏览器里会用全站统一的下一年 PE（BBG，assets/peband_bbg.js）重算（assets/shorts_val.js），
这里按 iFinD / Yahoo 算的只作没解锁时的退回值；改这里的算法要同步改 shorts_val.js。
权重在 config.yaml 的 short_screen。缺数据的百分位维度按 50 计；规则维度没有事件就是 0。
另外给两个提示，不计分：逼空风险（港股淡仓占实际流通股、回补天数；美股沽空占流通股）、流动性不足（日均成交 <3000 万港元，难借券）。
"""
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
TODAY = datetime.now(HKT).date()

DEFAULT_W = {"rev": 30, "val": 20, "short": 15, "insider": 15, "supply": 20}
DIMS = [("rev", "预期下修"), ("val", "估值偏高"), ("short", "空头加仓"), ("insider", "内部人减持"), ("supply", "股本供给")]
# 配售 / 发行：披露易分类里的这些字样算一次"融资"；股权激励用的特别授权发行不算
ISSUE = re.compile(r"配售|根據一般性授權發行股份|供股|可換股|發行可轉換證券|發行權證")
MASK = re.compile(r"ICBC|INDUSTRIAL AND COMMERCIAL BANK|工銀|工银|工商銀行|工商银行", re.I)


def load(name, default=None):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default if default is not None else {}


def num(v):
    return isinstance(v, (int, float)) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def rnd(v, d=1):
    return round(float(v), d) if num(v) else None


def mask(s):
    return "某中资机构" if MASK.search(s or "") else (s or "")


def pct_rank(vals, sign=1):
    """{code: 原始值} → {code: 百分位 0–100}，sign=1 时数值越大分越高；并列取平均名次。"""
    items = [(k, v * sign) for k, v in vals.items() if num(v)]
    n = len(items)
    if n < 5:
        return {}
    items.sort(key=lambda x: x[1])
    out, i = {}, 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        p = ((i + j) / 2) / (n - 1) * 100
        for k in range(i, j + 1):
            out[items[k][0]] = p
        i = j + 1
    return out


def wavg(parts):
    """[(分数或 None, 权重)] → 有值部分的加权平均。"""
    s = sum(w for v, w in parts if num(v))
    return sum(v * w for v, w in parts if num(v)) / s if s else None


def hk5(s):
    if s.get("hk_code"):
        return str(s["hk_code"]).zfill(5)
    if s["code"].endswith(".HK"):
        return s["code"][:-3].zfill(5)
    return ""


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
    sc = cfg.get("short_screen") or {}
    W = {**DEFAULT_W, **(sc.get("weights") or {})}
    min_cov = int(sc.get("min_analysts", 5))
    adv_min = float((cfg.get("signal") or {}).get("liquidity_min_hkd", 3e7)) / 1e6  # latest.json 的 adv_hkd_m 单位是百万港元

    lt = load("latest.json")
    stocks = lt.get("stocks") or []
    if not stocks:
        print("short_candidates: latest.json 没有股票，跳过")
        return
    hs = {x["code"]: x for x in (load("hk_short.json").get("stocks") or [])}
    pb = load("pe_band.json").get("stocks") or {}
    ev = load("hk_events.json")
    cal = load("calendar.json").get("events") or []
    ann_cache = load("mkt/hk_ann.json")
    ec = {r["code"]: r for r in (load("earnings_calendar.json").get("rows") or []) if r.get("code")}
    rv = {r.get("code"): r for r in (load("revisions.json").get("rows") or [])}

    def fac(s, layer, key):
        for f in (s.get("layers") or {}).get(layer, {}).get("factors") or []:
            if f.get("key") == key:
                return f.get("raw")
        return None

    ffs = load("free_float.json").get("stocks") or {}

    def sfc_float(h, s):
        if not num(h.get("sfc_hkd")):
            return None
        ff = ffs.get(hk5(s)) or {}
        if num(ff.get("float_sh")) and num(s.get("price")) and s.get("currency") == "HKD" and ff["float_sh"] > 0:
            return h["sfc_hkd"] * 1e8 / (ff["float_sh"] * s["price"]) * 100
        if num(s.get("mcap_hkd_b")) and s["mcap_hkd_b"] > 0:
            return h["sfc_hkd"] / s["mcap_hkd_b"] * 100
        return None

    raw = {}
    for s in stocks:
        c = s["code"]
        h = hs.get(hk5(s)) or {}
        cov = s.get("n_analysts") or 0
        okc = cov >= min_cov
        band = pb.get(c) or {}
        r = {
            "eps30": fac(s, "fundamental", "eps_rev_30d") if okc else None,
            "breadth": fac(s, "fundamental", "rev_breadth") if okc else None,
            "eps90": fac(s, "fundamental", "eps_rev_90d") if okc else None,
            "z": band.get("z"), "pctile": band.get("pctile"), "pe_cur": band.get("cur"),
            "pe5y": fac(s, "fundamental", "pe_vs_5y"), "pesec": fac(s, "fundamental", "pe_vs_sector"),
            "sfc4": h.get("sfc_chg4"),
            "ss_trend": (h["ma5"] - h["ma60"]) if num(h.get("ma5")) and num(h.get("ma60")) and (h.get("days") or 0) >= 20 else None,
            "us_chg": fac(s, "flow", "short_chg_1m"),
            "short_float": fac(s, "flow", "short_float"),
            "sfc_mcap": sfc_float(h, s),  # 淡仓占实际流通市值（free_float.json；没有时退回总市值）
            "dtc": h.get("dtc"), "ss_ratio": h.get("ma5"),
        }
        raw[c] = r

    def col(k):
        return {c: r[k] for c, r in raw.items()}

    P = {
        "eps30": pct_rank(col("eps30"), -1), "breadth": pct_rank(col("breadth"), -1), "eps90": pct_rank(col("eps90"), -1),
        "z": pct_rank(col("z"), 1), "pe5y": pct_rank(col("pe5y"), 1), "pesec": pct_rank(col("pesec"), 1),
        "sfc4": pct_rank(col("sfc4"), 1), "ss_trend": pct_rank(col("ss_trend"), 1), "us_chg": pct_rank(col("us_chg"), 1),
        "sfc_mcap": pct_rank(col("sfc_mcap"), 1), "dtc": pct_rank(col("dtc"), 1), "short_float": pct_rank(col("short_float"), 1),
    }

    # 内部人：董事 / 高管、大股东的好仓买卖（不含投行资管、借贷）。
    # 同一天同股数一买一卖是关联主体之间的转移（如创始人与其持股公司），不算；
    # 按"只卖不买的日子"减"只买不卖的日子"计，另看持股比例 90 天内降了多少。
    d90 = (TODAY - timedelta(days=90)).isoformat()
    recs = [x for x in ev.get("di") or [] if x.get("kind") != "机构" and x.get("ls") == "L"
            and (x.get("date") or "") >= d90 and x.get("dir") in ("买入", "增持", "卖出")]
    sides = {}
    for x in recs:
        sides.setdefault((x.get("hk"), x.get("date"), x.get("shares")), set()).add("S" if x["dir"] == "卖出" else "B")
    ins = {}
    for x in recs:
        if sides[(x.get("hk"), x.get("date"), x.get("shares"))] == {"S", "B"}:
            continue
        k = str(x.get("hk") or "").zfill(5)
        e = ins.setdefault(k, {"days": {}, "stake": {}, "items": []})
        e["days"].setdefault(x["date"], set()).add("S" if x["dir"] == "卖出" else "B")
        if num(x.get("pct_after")):
            e["stake"].setdefault(x.get("who"), []).append((x["date"], x["pct_after"]))
        e["items"].append({"date": x.get("date"), "who": mask(x.get("who")), "kind": x.get("kind"), "dir": x.get("dir"),
                           "shares": x.get("shares"), "avg": x.get("avg"), "pct_after": x.get("pct_after")})
    for e in ins.values():
        e["sell"] = sum(1 for v in e["days"].values() if v == {"S"})
        e["buy"] = sum(1 for v in e["days"].values() if v == {"B"})
        drop = 0.0
        for lst in e["stake"].values():
            lst.sort()
            drop += min(0.0, lst[-1][1] - lst[0][1])
        e["drop"] = round(drop, 2)
        e["items"].sort(key=lambda z: z["date"] or "", reverse=True)

    # 配售 / 发行：同一只股票 14 天内的公告算一次
    d180 = (TODAY - timedelta(days=180)).isoformat()
    deals, ann_from = {}, None
    for k, lst in (ann_cache or {}).items():
        items = lst.get("items") if isinstance(lst, dict) else lst
        hits = []
        for a in items or []:
            dt = (a.get("dt") or "")[:10]
            if dt and (ann_from is None or dt < ann_from):
                ann_from = dt
            if dt >= d180 and ISSUE.search(a.get("cat") or ""):
                hits.append(a)
        hits.sort(key=lambda a: a["dt"])
        groups = []
        for a in hits:
            d = date.fromisoformat(a["dt"][:10])
            if groups and (d - groups[-1]["_d"]).days <= 14:
                groups[-1]["_d"] = d
                continue
            groups.append({"_d": d, "date": a["dt"][:10], "title": a.get("title", "")[:80], "link": a.get("link")})
        if groups:
            deals[str(k).zfill(5)] = [{kk: v for kk, v in g.items() if kk != "_d"} for g in groups]
    win_start = max(d180, ann_from) if ann_from else d180

    lock = {}
    for e in cal:
        if e.get("type") == "lockup" and e.get("code") and num(e.get("days")) and 0 <= e["days"] <= 90:
            lock.setdefault(e["code"], []).append({"date": e["date"], "days": e["days"], "title": e.get("title"), "confidence": e.get("confidence")})

    rows, thin = [], []
    for s in stocks:
        c, r, k = s["code"], raw[s["code"]], hk5(s)
        is_hk = c.endswith(".HK")
        dim, why = {}, {}

        dim["rev"] = wavg([(P["eps30"].get(c), 40), (P["breadth"].get(c), 30), (P["eps90"].get(c), 30)])
        w = []
        if num(r["eps30"]):
            w.append(f"EPS 30天 {r['eps30']:+.1f}%")
        if num(r["breadth"]):
            w.append(f"上调广度 {r['breadth']:+.0f}%")
        if num(r["eps90"]):
            w.append(f"90天 {r['eps90']:+.1f}%")
        why["rev"] = "、".join(w) if w else (f"覆盖 {int(s.get('n_analysts') or 0)} 家，不足 {min_cov} 家" if s.get("n_analysts") is not None else "无一致预期")

        zp = P["z"].get(c) if c in P["z"] else P["pe5y"].get(c)
        dim["val"] = wavg([(zp, 50), (P["pesec"].get(c), 50)])
        w = []
        if num(r["pe_cur"]):
            w.append(f"下一年 PE {r['pe_cur']:.1f}x")
        if num(r["z"]):
            w.append(f"5 年 z {r['z']:+.1f}")
        elif num(r["pe5y"]):
            w.append(f"较 5 年均值 {r['pe5y']:+.0f}%")
        if num(r["pesec"]):
            w.append(f"较同板块 {r['pesec']:+.0f}%")
        why["val"] = "、".join(w) if w else "亏损或无 PE"

        if is_hk:
            dim["short"] = wavg([(P["sfc4"].get(c), 60), (P["ss_trend"].get(c), 40)])
            w = []
            if num(r["sfc4"]):
                w.append(f"淡仓 4 周 {r['sfc4']:+.0f}%")
            if num(r["ss_trend"]):
                w.append(f"卖空比例 5日较60日 {r['ss_trend']:+.1f}pp")
            why["short"] = "、".join(w) if w else "无数据"
        else:
            dim["short"] = P["us_chg"].get(c)
            why["short"] = f"空头股数月变化 {r['us_chg']:+.0f}%" if num(r["us_chg"]) else "无数据"

        e = ins.get(k) if is_hk else None
        if is_hk:
            net = (e["sell"] - e["buy"]) if e else 0
            drop = -(e["drop"]) if e else 0
            dim["insider"] = min(100, min(60, max(0, 15 * net)) + (60 if drop >= 0.5 else (30 if drop >= 0.2 else 0)))
            if e and (e["sell"] or e["buy"]):
                why["insider"] = f"90 天净卖出 {e['sell']} 天、净买入 {e['buy']} 天" + (f"，持股比例 −{drop:.2f}pp" if drop >= 0.01 else "")
            else:
                why["insider"] = "90 天无董事 / 大股东买卖"
        else:
            dim["insider"] = None
            why["insider"] = "美股暂无（SEC 对 GitHub 返回 403）"

        lk = sorted(lock.get(c, []), key=lambda x: x["days"])
        dl = deals.get(k, []) if is_hk else []
        sup_l = (100 if lk[0]["days"] <= 30 else 70) if lk else 0
        sup_d = 0 if not dl else (60 if len(dl) == 1 else 100)
        dim["supply"] = max(sup_l, sup_d)
        w = []
        if lk:
            w.append(f"{lk[0]['days']} 天后解禁" + ("（推算）" if lk[0].get("confidence") == "推算" else ""))
        if dl:
            w.append(f"{win_start[5:7].lstrip('0')} 月以来融资 {len(dl)} 次")
        why["supply"] = "、".join(w) if w else "无解禁、无配售"

        parts = []
        for key, _ in DIMS:
            v = dim[key]
            if v is None and key in ("rev", "val", "short"):
                v = 50
            if v is None:  # 美股内部人：不计，权重分给其他项
                continue
            parts.append((v, W[key]))
        score = wavg(parts)

        # 提示：逼空风险、流动性
        if is_hk:
            sq = wavg([(P["sfc_mcap"].get(c), 50), (P["dtc"].get(c), 50)])
            sq_txt = "、".join(t for t in [
                f"淡仓占流通股 {r['sfc_mcap']:.1f}%" if num(r["sfc_mcap"]) else "",
                f"回补 {r['dtc']:.1f} 天" if num(r["dtc"]) else ""] if t)
        else:
            sq = P["short_float"].get(c)
            sq_txt = f"沽空占流通股 {r['short_float']:.1f}%" if num(r["short_float"]) else ""
        tags = []
        if num(sq) and sq >= 80:
            tags.append("逼空风险")
        adv = s.get("adv_hkd_m")
        if num(adv) and adv < adv_min:
            tags.append("流动性不足")
        er = ec.get(c) or {}
        if num(er.get("days")) and 0 <= er["days"] <= 14:
            tags.append(f"{er['days']} 天后业绩" + ("（推算）" if er.get("status") == "预测" else ""))
        tech = (s.get("layers") or {}).get("technical", {}).get("score")
        if num(tech) and tech >= 70:
            tags.append("走势仍强")

        rvr = rv.get(c) or {}
        row = {
            "code": c, "hk": k, "name": s.get("name"), "sector": s.get("sector"),
            "price": s.get("price"), "ccy": s.get("currency"), "chg_20d": rnd(s.get("chg_20d")),
            "score": rnd(score), "dims": {kk: rnd(v) for kk, v in dim.items()}, "why": why,
            "long_score": rnd(s.get("score")), "signal": s.get("signal"), "tech": rnd(tech),
            "rs_60d": rnd(fac(s, "technical", "rs_60d")), "dist_high": rnd(fac(s, "technical", "dist_high")),
            "squeeze": rnd(sq), "squeeze_txt": sq_txt, "tags": tags,
            "n_analysts": s.get("n_analysts"), "adv_hkd_m": rnd(adv, 0),
            "ifd_30d": rvr.get("ifd_30d"), "down30": rvr.get("down30"), "up30": rvr.get("up30"),
            "insider": (e or {}).get("items", [])[:8], "deals": dl, "lockups": lk,
        }
        if num(adv) and adv < adv_min:
            thin.append(row)
        rows.append(row)

    rows.sort(key=lambda x: -(x["score"] or 0))
    for i, x in enumerate(rows):
        x["rank"] = i + 1
    ok = [x for x in rows if "流动性不足" not in x["tags"]]
    med_sq = sorted(x["squeeze"] for x in ok if num(x["squeeze"]))
    out = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "as_of": lt.get("as_of"),
        "weights": W, "dims": [{"key": k2, "name": n} for k2, n in DIMS],
        "min_analysts": min_cov, "adv_min": adv_min, "ann_from": win_start,
        "squeeze_mid": med_sq[len(med_sq) // 2] if med_sq else 50,
        "rows": rows,
    }
    (DATA / "short_candidates.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"short_candidates: {len(rows)} 只，其中流动性不足 {len(thin)} 只")


if __name__ == "__main__":
    main()
