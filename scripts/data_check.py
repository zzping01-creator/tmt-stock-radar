#!/usr/bin/env python3
"""每日自动核对（2026-12-24 加）→ data/data_check.json：信号验证页「数据核对」列明细，首页只在有问题时提示。
只读已有数据文件，不联网，不花研值；放在 home_market.py 之前跑。

核对依据是港交所公告（data/mkt/hk_facts.json、hk_buyback.csv，events_hk.py 每次更新）和各数据之间的互相印证：
  业绩日  网站日期 vs 港交所业绩公告 / 董事会通告；推算日已过仍没有公告；只在美国上市的 vs Yahoo 已公布 EPS 的日期
  回购    网站近 12 个月回购 vs 翌日披露报表合计；手工核对过的金额在新业绩后是否还没更新；有没有没解析的报表、历史记录有没有丢
  分红    Yahoo 派息 vs 港交所派息表格（漏记、金额不符）
  股本    市值 ÷ 股价 vs 月报表已发行股数；没有月报表的看隐含股数有没有突变
  EPS     业绩出来后有没有实际值；实际值离预期太远；下一财年预期 7 天内跳变但没有新业绩
  行情    单日涨跌过大（可能是拆股没复权）、个股行情落后
  更新    各数据文件和其中的日期有没有停住
级别：错 = 基本可以确定网站数字不对或停更，首页提示；看 = 需要看一眼，不一定错。
确认没问题的写进 config.yaml `data_check.mute`（key、until、why），到期前不再提示。日志只打印数量。
"""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

import hkex_facts

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
OUT = DATA / "data_check.json"
FX = hkex_facts.fx_hkd()


def load(p, d=None):
    try:
        return json.loads((DATA / p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {} if d is None else d


def D(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


class Check:
    def __init__(self, today):
        self.today, self.items, self.areas = today, [], {}

    def ran(self, area, n=1):
        """登记查了多少项，页面上能看到"查过、没问题"。"""
        self.areas[area] = self.areas.get(area, 0) + n

    def add(self, area, key, level, name, text, code=""):
        self.items.append({"key": f"{area}:{key}", "area": area, "level": level, "name": name, "code": code, "text": text})


def last_result(hist, code):
    ds = [D(v["date"]) for v in (hist.get(code) or {}).values()]
    return max([d for d in ds if d], default=None)


def check_dates(k, stocks, facts, hist, cal, yh):
    rows = {r["code"]: r for r in cal.get("rows") or []}
    for s in stocks:
        c, nm, hk = s["code"], s["name"], s["hk"]
        k.ran("业绩日")
        r, last = rows.get(c) or {}, last_result(hist, c)
        if hk:
            res = (facts.get(hk) or {}).get("results") or []
            if res and D(res[0]["pub"]) != last:
                k.add("业绩日", c, "错", nm, f"网站最近一次业绩日 {last}，港交所公告是 {res[0]['pub'][:10]}", c)
            b = hkex_facts.next_board(facts, hk, k.today)
            if b and r.get("date") != b[0].isoformat():
                k.add("业绩日", c + ":next", "错", nm, f"网站下次业绩日 {r.get('date')}，公司已公告 {b[0]}", c)
        else:
            y = [D(d) for d, v in (yh.get(c) or {}).items() if v.get("act") is not None and D(d)]
            if y and last and (max(y) - last).days > 5:
                k.add("业绩日", c, "看", nm, f"Yahoo 已有 {max(y)} 的业绩，网站最近一次还是 {last}", c)
        if "推算日已过" in (r.get("note") or "") and last and (k.today - last).days > 130:
            k.add("业绩日", c + ":late", "看", nm, "推算的业绩日已过，仍没有看到公告", c)


def check_buyback(k, stocks, bb, bb_en, sh, cfg, hist, old):
    ref = dict(old)
    man = {b["code"]: b for b in (cfg.get("shareholder") or {}).get("buybacks") or []}
    d0 = (k.today - timedelta(days=365)).isoformat()
    hkd = lambda a, c: a * FX.get(str(c), 1.0)  # noqa: E731
    parsed = set(bb["news_id"].astype(str))
    x = hkex_facts.clean_buybacks(bb)
    x["hk"] = x["hk"].str.zfill(5)
    x = x[x["date"].astype(str) >= d0]
    for s in stocks:
        c, nm = s["code"], s["name"]
        o = sh.get(c)
        if not o or not s["watch"]:
            continue
        k.ran("回购")
        if s["hk"]:
            y = x[x["hk"] == s["hk"]]
            n = sum(hkd(a, q) for a, q in zip(y["amount"], y["ccy"])) / 1e8
            shown = hkd(o.get("bb") or 0, o.get("bb_ccy"))
            # 滚动合计只会慢慢变；一次少掉三成多半是历史记录丢了（2026-12-24 出过）。报错期间参照值不更新
            if ref.get(c, 0) - n > 1 and n < ref[c] * 0.7:
                k.add("回购", c + ":lost", "错", nm, f"近 12 个月披露合计从 {ref[c]:.1f} 亿港元掉到 {n:.1f} 亿，回购记录可能丢了", c)
            else:
                ref[c] = round(n, 2)
            if n > shown * 1.1 and n - shown > 0.3:
                k.add("回购", c, "错", nm, f"网站近 12 个月回购约 {shown:.1f} 亿港元，港交所披露合计 {n:.1f} 亿", c)
            late = [a for a in bb_en.get(s["hk"], []) if a["id"] not in parsed and str(a.get("ftype", "")).upper() == "PDF"
                    and (k.today - D(a["dt"])).days > 3]
            if late:
                k.add("回购", c + ":pdf", "错", nm, f"有 {len(late)} 份翌日披露报表没解析出来，回购可能少算", c)
        m, last = man.get(c), last_result(hist, c)
        if m and last and last > D(m["end"]) + timedelta(days=70) and not m.get("ndd_after"):
            k.add("回购", c + ":man", "看", nm, f"{last} 已发新业绩，手工核对的回购金额还停在 {m['end']}，要更新", c)
    return ref


def check_dividend(k, stocks, facts, raw):
    for s in stocks:
        c, hk, r = s["code"], s["hk"], raw.get(s["code"])
        if not hk or not r:
            continue
        ys = {D(d): v for d, v in (r.get("div") or {}).items() if v}
        by_ex = {}
        for x in hkex_facts.dividends(facts, hk):  # 同一天除净的普通 + 特别合并
            ex = D(x["ex"])
            if 5 < (k.today - ex).days <= 365 and ex < D(r["date"]) - timedelta(days=2):
                amt = x["pay"] if x.get("pay") and x.get("pay_ccy") == r["ccy"] else x["amt"] * FX.get(x["ccy"], 1.0) / FX.get(r["ccy"], 1.0)
                by_ex[ex] = by_ex.get(ex, 0) + amt
        for ex, amt in by_ex.items():
            k.ran("分红")
            v = [q for d, q in ys.items() if abs((d - ex).days) <= 7]
            if not v:
                k.add("分红", f"{c}:{ex}", "错", s["name"], f"港交所有 {ex} 除净的派息（每股约 {amt:.3g} {r['ccy']}），网站没有记到", c)
            elif min(abs(q / amt - 1) for q in v + [sum(v)]) > 0.06:
                k.add("分红", f"{c}:{ex}", "错", s["name"], f"{ex} 除净的派息：网站每股 {v[0]:.3g}，港交所约 {amt:.3g} {r['ccy']}", c)


def check_shares(k, stocks, facts, latest, old):
    now = {}
    for s in stocks:
        c, x = s["code"], latest.get(s["code"]) or {}
        if not (x.get("price") and x.get("mcap_hkd_b")):
            continue
        k.ran("股本")
        n = x["mcap_hkd_b"] * 1e8 / x["price"] / (1.0 if c.endswith(".HK") else 7.8)
        now[c] = round(n)
        m = hkex_facts.month_shares(facts, s["hk"], k.today, 400) if s["hk"] else None
        if m and (k.today - D(m["pub"])).days > 50:
            k.add("股本", c + ":old", "看", s["name"], f"月报表停在 {m['month']}，股数可能偏旧", c)
        if m and abs(n / m["net"] - 1) > 0.03:
            k.add("股本", c, "错", s["name"], f"网站市值对应 {n / 1e8:.2f} 亿股，港交所月报表（{m['month']}）是 {m['net'] / 1e8:.2f} 亿股", c)
        elif not m and old.get(c) and abs(n / old[c] - 1) > 0.05:
            k.add("股本", c + ":jump", "看", s["name"], f"市值对应的股数从 {old[c] / 1e8:.2f} 亿变成 {n / 1e8:.2f} 亿，看是否拆股 / 增发或数据源出错", c)
    return now


def check_eps(k, stocks, hist, yh, rev):
    for s in stocks:
        c, nm = s["code"], s["name"]
        h, last = yh.get(c) or {}, last_result(hist, c)
        acts = sorted((D(d), v) for d, v in h.items() if v.get("act") is not None and D(d))
        if last and 7 <= (k.today - last).days <= 60 and len(acts) >= 3 and (last - acts[-1][0]).days <= 200:
            k.ran("EPS")
            if (last - acts[-1][0]).days > 5:
                k.add("EPS", c, "看", nm, f"{last} 已公布业绩，Yahoo 还没有实际 EPS", c)
        if acts and (k.today - acts[-1][0]).days <= 30:
            e, a = acts[-1][1].get("est"), acts[-1][1]["act"]
            if e and abs(e) >= 0.02 and abs(a / e - 1) > 0.6:
                k.add("EPS", c + ":gap", "看", nm, f"{acts[-1][0]} 实际 EPS {a:.3g}，预期 {e:.3g}，差得太多，看两边口径是否一致", c)
    for r in rev.get("rows") or []:
        k.ran("EPS")
        v, last = r.get("fy1_7d"), last_result(hist, r["code"])
        if v is not None and abs(v) >= 25 and (r.get("n") or 0) >= 5 and not (last and (k.today - last).days <= 14):
            k.add("EPS", r["code"] + ":jump", "看", r["name"], f"下一财年 EPS 预期 7 天内变了 {v:+.0f}%，期间没有业绩，可能是数据源换口径", r["code"])


def check_px(k, latest):
    mk = {}
    for x in latest.values():
        mk.setdefault(x["code"].endswith(".HK"), []).append(x)
    for xs in mk.values():
        top = max(x["as_of"] for x in xs)
        for x in xs:
            k.ran("行情")
            if (D(top) - D(x["as_of"])).days >= 3:
                k.add("行情", x["code"], "错", x["name"], f"行情停在 {x['as_of']}，同市场其他股票已到 {top}（停牌或取数失败）", x["code"])
            if abs(x.get("chg_1d") or 0) >= 25:
                k.add("行情", x["code"] + ":chg", "看", x["name"], f"{x['as_of']} 单日 {x['chg_1d']:+.0f}%，看是否拆股没有复权", x["code"])


# (显示名, 文件, 取日期的路径, 最多落后几个自然日)；路径 None = 文件生成时间
FRESH = [
    ("自选股打分", "latest.json", ("as_of",), 5), ("港股通", "southbound_module.json", ("market", "latest", "date"), 7),
    ("CCASS", "ccass.json", ("date",), 7), ("港股卖空", "hk_short.json", ("market", "date"), 7),
    ("证监会淡仓", "hk_short.json", ("sfc", "total", "date"), 24), ("两融", "margin.json", ("market", "date"), 10),
    ("A 股 ETF", "etf_cn.json", ("signal", "date"), 10), ("拥挤度", "crowding.json", ("as_of",), 7),
    ("美股空头头寸", "squeeze.json", ("si_date",), 45), ("全球股市", "us.json", ("as_of",), 5),
    ("iFinD 一致预期", "consensus_ifind.json", ("date",), 4), ("Yahoo 一致预期", "consensus_cache.json", ("date",), 4),
    ("PE band", "pe_band.json", ("as_of",), 9), ("周汇率", "fx_weekly.json", ("as_of",), 9), ("BBG 一致预期（每周上传）", "bbg/index.json", ("as_of",), 14),
    ("业绩日历完整更新", "earnings_calendar.json", ("full_at",), 9)]
FRESH += [(n, f, ("generated_at",), 4) for n, f in (
    ("宏观", "macro.json"), ("Alpha派", "intel.json"), ("公司事件", "hk_events.json"), ("催化剂", "catalysts.json"),
    ("业绩事件研究", "event_study.json"), ("分红与回购", "shareholder.json"), ("修正广度", "rev_breadth.json"), ("周线", "weekly.json"),
    ("空头候选", "short_candidates.json"), ("半导体景气", "semi.json"), ("互联网", "internet.json"), ("AI 行业", "ai_industry.json"),
    ("宏观日历", "macro_events.json"), ("全市场拥挤度", "market_crowding.json"), ("实际流通股", "free_float.json"))]


def check_fresh(k):
    for nm, f, path, lim in FRESH:
        k.ran("更新")
        v = load(f)
        for p in path:
            v = v.get(p) if isinstance(v, dict) else None
        d = D(v)
        if not d:
            k.add("更新", nm, "错", nm, "读不到数据日期，文件可能缺失或改了格式")
        elif (k.today - d).days > lim:
            k.add("更新", nm, "错", nm, f"停在 {d}，已经 {(k.today - d).days} 天没有更新")


def main():
    now = datetime.now(HKT)
    today = now.date()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = [{"code": s["code"], "name": s["name"], "watch": True,
               "hk": str(s.get("hk_code") or "").zfill(5) if s["code"].endswith(".HK") else None} for s in cfg["stocks"]]
    facts, hist, prev = hkex_facts.load(), load("earnings_history.json"), load("data_check.json")
    yh = load("mkt/catalyst_hist.json")
    latest = {s["code"]: s for s in load("latest.json").get("stocks") or []}
    bb = pd.read_csv(DATA / "mkt" / "hk_buyback.csv", dtype={"hk": str, "news_id": str})
    k, shares, bb12 = Check(today), prev.get("shares") or {}, prev.get("bb12") or {}
    failed = []

    def run(name, fn):
        nonlocal shares, bb12
        try:
            r = fn()
            if name == "股本":
                shares = {**shares, **r}
            if name == "回购":
                bb12 = r
        except Exception as e:  # noqa: BLE001  一项出错不影响其他项
            failed.append(name)
            k.add(name, "check", "错", "核对脚本", f"「{name}」这一项没跑成（{type(e).__name__}）")

    run("业绩日", lambda: check_dates(k, stocks, facts, hist, load("earnings_calendar.json"), yh))
    run("回购", lambda: check_buyback(k, stocks, bb, load("mkt/hk_bb_en.json"), load("shareholder.json").get("stocks") or {}, cfg, hist, bb12))
    run("分红", lambda: check_dividend(k, stocks, facts, load("mkt/shareholder_raw.json")))
    run("股本", lambda: check_shares(k, stocks, facts, latest, shares))
    run("EPS", lambda: check_eps(k, stocks, hist, yh, load("revisions.json")))
    run("行情", lambda: check_px(k, latest))
    run("更新", lambda: check_fresh(k))

    mute = {m["key"]: m for m in (cfg.get("data_check") or {}).get("mute") or [] if D(m.get("until")) and D(m["until"]) >= today}
    since = {i["key"]: i["since"] for i in (prev.get("items") or [])}
    items = []
    for i in k.items:
        if i["key"] not in mute:
            items.append({**i, "since": since.get(i["key"], today.isoformat())})
    items.sort(key=lambda i: (i["level"] != "错", i["since"]), reverse=False)
    muted = [{"key": i["key"], "name": i["name"], "text": i["text"], "why": mute[i["key"]].get("why", "")} for i in k.items if i["key"] in mute]
    n = {lv: sum(1 for i in items if i["level"] == lv) for lv in ("错", "看")}
    OUT.write_text(json.dumps({"generated_at": now.strftime("%Y-%m-%d %H:%M"), "counts": n,
                               "areas": [{"area": a, "n": c, "bad": sum(1 for i in items if i["area"] == a)} for a, c in k.areas.items()],
                               "items": items, "muted": muted, "shares": shares, "bb12": bb12}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"数据核对：查 {sum(k.areas.values())} 项，错 {n['错']}，看 {n['看']}，已忽略 {len(muted)}，没跑成 {len(failed)}", flush=True)


if __name__ == "__main__":
    main()
