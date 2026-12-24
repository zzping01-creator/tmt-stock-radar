#!/usr/bin/env python3
"""个股分红与股东回报 → data/shareholder.json（自选股 + 全球股市，score.html / us.html 个股拆解用）。只展示，不进打分。

口径（用户 2026-12-23 要求加"分红率"和"股东回报率"）：
  股息率     = 近 12 个月每股派息（按除净日，含特别股息，税前）÷ 现价
  派息比率   = 近 12 个月派息总额 ÷ 近 12 个月归母净利润（报表口径）；亏损不算
  回购收益率 = 最近 12 个月回购金额 ÷ 总市值。金额取现金流量表滚动数；Yahoo 没有的用 config `shareholder.buybacks`
               （从公司公告拼的近 12 个月数）；都没有才用上一财年，页面标红提示偏旧
               港交所翌日披露报表能覆盖全部回购的（只在香港上市的，和 config `shareholder.ndd_extra`）直接用报表逐日合计
  股东回报率 = 股息率 + 回购收益率（回购是毛额，没有扣股权激励带来的增发）
  另给 ROE（Yahoo，归母净利润 ÷ 平均股东权益）和近 4 个财年的现金分红 / 回购 / 净利润。
来源：Yahoo（派息记录、现金流量表、利润表），缓存 data/mkt/shareholder_raw.json，每 6 天刷新；股价、市值每次用最新的重算。
派息用主上市地代码（港股 = 每港股、港元），所以不涉及 ADR 换股比例；现金流是财报货币，按 data/fx_weekly.json 最新汇率折算。
日志只打印数量。
"""
import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

import hkex_facts

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "mkt" / "shareholder_raw.json"
HKT = timezone(timedelta(hours=8))
REFRESH_DAYS = 6
ROWS = {"div": ("Cash Dividends Paid", "Common Stock Dividend Paid"), "rep": ("Repurchase Of Capital Stock",)}


def load_json(p, d):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return d


def num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else v


def _rows(df, names):
    """取第一个存在的行 → {日期: 值}，去掉空值。"""
    for n in names:
        if df is not None and n in getattr(df, "index", []):
            return {str(k)[:10]: num(v) for k, v in df.loc[n].items() if num(v) is not None}
    return {}


def fetch(code):
    import yfinance as yf
    t = yf.Ticker(code)
    i = t.info or {}
    if not i.get("currency"):
        raise ValueError("no info")
    a, ttm = t.cashflow, t.ttm_cashflow
    if a is None or a.empty:
        raise ValueError("no cashflow")
    since = str(date.today().year - 4)
    return {"date": datetime.now(HKT).date().isoformat(), "ccy": i["currency"],
            "fin_ccy": i.get("financialCurrency") or i["currency"],
            "ni_ttm": num(i.get("netIncomeToCommon")), "roe": num(i.get("returnOnEquity")),
            "div": {str(k)[:10]: num(v) for k, v in t.dividends.items() if str(k)[:4] >= since},
            "fy": sorted((str(c)[:10] for c in a.columns), reverse=True),
            "a_div": _rows(a, ROWS["div"]), "a_rep": _rows(a, ROWS["rep"]),
            "a_ni": _rows(t.income_stmt, ("Net Income Common Stockholders", "Net Income")),
            "t_rep": _rows(ttm, ROWS["rep"])}


def load_raw(codes):
    raw = load_json(RAW, {})
    today = datetime.now(HKT).date()
    need = [c for c in codes if c not in raw or (today - date.fromisoformat(raw[c]["date"])).days >= REFRESH_DAYS]

    def one(c):
        try:
            return c, fetch(c)
        except Exception:  # noqa: BLE001
            return c, None

    ok = 0
    if need:
        with ThreadPoolExecutor(max_workers=4) as ex:
            for c, r in ex.map(one, need):
                if r:  # 没取到就沿用上次
                    raw[c] = r
                    ok += 1
        raw = {c: raw[c] for c in codes if c in raw}
        RAW.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"分红与回购：需要更新 {len(need)}，成功 {ok}，缓存 {len(raw)}", flush=True)
    return raw


def ttm_dividends(div, today):
    """近 12 个月的派息 [(日期, 每股)]。同一次年度派息可能因除净日前移在窗口两头各出现一次，去掉旧的。"""
    d0 = today - timedelta(days=365)
    w = sorted((date.fromisoformat(k), v) for k, v in div.items() if v and d0 < date.fromisoformat(k) <= today)
    while len(w) > 1 and (w[-1][0] - w[0][0]).days >= 345:
        w.pop(0)
    return w


def div_notes(div, w, today):
    out = []
    if len(w) >= 3:
        k = max(range(len(w)), key=lambda i: w[i][1])
        rest = statistics.median(v for i, (_, v) in enumerate(w) if i != k)
        if rest and w[k][1] > 3 * rest:
            out.append(f"{w[k][0]} 那次派息是其他几次的 {w[k][1] / rest:.0f} 倍，可能是特别股息，股息率不一定能持续")
    prev = sum(v for _, v in ttm_dividends(div, today - timedelta(days=365)))
    if not out and prev and sum(v for _, v in w) > 1.8 * prev:
        out.append(f"近 12 个月每股派息是之前 12 个月的 {sum(v for _, v in w) / prev:.1f} 倍（提高派息、多派一次或含特别股息）")
    # 去年同期派过、今年同期（±60 天）没有：公司停派，或数据源漏了
    for k in sorted(div):
        exp = date.fromisoformat(k) + timedelta(days=365)
        if today - timedelta(days=305) < exp <= today - timedelta(days=60) and not any(
                abs((date.fromisoformat(x) - exp).days) <= 60 for x in div):
            out.append(f"去年 {int(k[5:7])} 月派过息、今年同期没有（公司停派，或数据源漏记）")
    return out[:2]


def ndd_sum(bb, hk, start, usd):
    """翌日披露报表：start（不含）之后的回购合计，折成亿港元。"""
    x = bb[(bb["hk"] == hk) & (bb["date"] > start)]
    return float(sum(a * usd[{"RMB": "CNY"}.get(c, c)] / usd["HKD"] for a, c in zip(x["amount"], x["ccy"]))) / 1e8


def build(r, price, mcap, usd, today, man=None):
    """mcap = 总市值，单位是股价货币的元。"""
    fx = None
    if r["ccy"] == r["fin_ccy"]:
        fx = 1.0
    elif usd.get(r["ccy"]) and usd.get(r["fin_ccy"]):
        fx = usd[r["fin_ccy"]] / usd[r["ccy"]]  # 财报货币 → 股价货币
    w = ttm_dividends(r["div"], today)
    dps = sum(v for _, v in w)
    o = {"ccy": r["ccy"], "fin_ccy": r["fin_ccy"], "dps": round(dps, 4), "n_div": len(w),
         "last_ex": w[-1][0].isoformat() if w else None, "dy": None, "payout": None, "bb": None, "bb_end": None,
         "bb_ttm": False, "by": None, "sy": None, "roe": round(r["roe"] * 100, 1) if r["roe"] is not None and abs(r["roe"]) <= 2 else None,  # >200% 是净资产接近 0，没有意义
         "notes": div_notes(r["div"], w, today)}
    if price:
        o["dy"] = round(dps / price * 100, 2)
    # 回购：滚动 12 个月 > 最近财年；现金流量表里没有这一项按 0
    fy = r["fy"][0]
    t_end = max(r["t_rep"], default=None)
    if t_end and t_end >= fy:
        bb, o["bb_end"], o["bb_ttm"] = r["t_rep"][t_end], t_end, True
    else:
        bb, o["bb_end"] = r["a_rep"].get(fy, 0.0), fy
    bb = abs(min(bb, 0.0))
    bfx = fx
    o["bb_ccy"] = r["fin_ccy"]
    # 公司公告核对过的近 12 个月回购（config shareholder.buybacks）：Yahoo 没有同样新的滚动数时才用
    if man and man.get("ndd"):
        bb, o["bb_end"], o["bb_ttm"], o["bb_src"] = man["amount"] * 1e8, man["end"], True, "港交所翌日披露报表"
        o["bb_ccy"], o["bb_from"] = "HKD", man["from"]
        bfx = usd["HKD"] / usd[r["ccy"]] if usd.get(r["ccy"]) else None
    elif man and not (o["bb_ttm"] and o["bb_end"] >= str(man["end"])) and (today - date.fromisoformat(str(man["end"]))).days <= 200:
        bb, o["bb_end"], o["bb_ttm"], o["bb_src"] = float(man["amount"]) * 1e8, str(man["end"]), True, "公司公告"
        o["bb_ccy"], o["bb_from"], o["bb_note"] = man["ccy"], str(man["from"]), man.get("text")
        o["bb_min"] = bool(man.get("min"))
        bfx = usd[man["ccy"]] / usd[r["ccy"]] if usd.get(man["ccy"]) and usd.get(r["ccy"]) else None
    o["bb"] = round(bb / 1e8, 2)
    if mcap and bfx is not None:
        o["by"] = round(bb * bfx / mcap * 100, 2)
        if o["dy"] is not None:
            o["sy"] = round(o["dy"] + o["by"], 2)
    ni = r["ni_ttm"] if r["ni_ttm"] is not None else r["a_ni"].get(fy)
    if ni is not None and ni <= 0:
        o["loss"] = True
    elif ni and mcap and fx and price and dps:
        o["payout"] = round(dps / price * mcap / (ni * fx) * 100, 1)
    yi = lambda v: None if v is None else round(v / 1e8, 2)  # noqa: E731
    o["fy"] = [{"end": d, "div": yi(abs(r["a_div"].get(d, 0.0))), "bb": yi(abs(min(r["a_rep"].get(d, 0.0), 0.0))),
                "ni": yi(r["a_ni"].get(d))} for d in r["fy"][:4]]
    return o


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    codes = list(dict.fromkeys([s["code"] for s in cfg.get("stocks", [])] +
                               [s["code"] for s in (cfg.get("us") or {}).get("stocks", [])]))
    raw = load_raw(codes)
    fxw = load_json(DATA / "fx_weekly.json", {}).get("usd_per", {})
    usd = {k: v["v"][-1] for k, v in fxw.items() if v.get("v")}
    usd["USD"] = 1.0
    px = {}  # code → (股价, 市值，美元)
    for s in load_json(DATA / "latest.json", {}).get("stocks", []):
        m = num(s.get("mcap_hkd_b"))
        px[s["code"]] = (num(s.get("price")), m * 1e8 * usd["HKD"] if m and usd.get("HKD") else None)
    for s in load_json(DATA / "us.json", {}).get("stocks", []):
        m = num(s.get("mcap_usd_b"))
        px.setdefault(s["code"], (num(s.get("price")), m * 1e9 if m else None))
    hke = {s["code"]: s for s in load_json(DATA / "hk_events.json", {}).get("stocks", [])}
    today, out = datetime.now(HKT).date(), {}
    bbm = {b["code"]: b for b in (cfg.get("shareholder") or {}).get("buybacks") or []}
    facts = hkex_facts.load()
    try:
        nd = hkex_facts.clean_buybacks(pd.read_csv(DATA / "mkt" / "hk_buyback.csv", dtype={"hk": str, "news_id": str}))
        nd["hk"], nd["date"] = nd["hk"].str.zfill(5), nd["date"].astype(str)
    except Exception:  # noqa: BLE001
        nd = None
    extra = set((cfg.get("shareholder") or {}).get("ndd_extra") or [])
    d0 = (today - timedelta(days=365)).isoformat()
    for s in cfg.get("stocks", []) if nd is not None else []:
        c, hk = s["code"], str(s.get("hk_code") or "").zfill(5)
        if not c.endswith(".HK"):
            continue
        if c in extra or str(s.get("consensus_code") or c).endswith(".HK"):
            bbm[c] = {"ndd": True, "amount": ndd_sum(nd, hk, d0, usd), "from": d0, "end": today.isoformat()}
        elif (bbm.get(c) or {}).get("ndd_after"):  # 公司公告到某日的累计 + 之后的翌日披露
            m = dict(bbm[c])
            m["amount"] = round(m["amount"] + ndd_sum(nd, hk, str(m["ndd_after"]), usd) * usd["HKD"] / usd[m["ccy"]], 3)
            m["end"] = max([str(m["end"])] + list(nd[nd["hk"] == hk]["date"]))
            bbm[c] = m
    hk_of = {s["code"]: str(s.get("hk_code") or "").zfill(5) for s in cfg.get("stocks", []) if s["code"].endswith(".HK")}
    manual = {}
    for n in (cfg.get("shareholder") or {}).get("notes") or []:
        if 0 <= (today - date.fromisoformat(str(n["date"]))).days < 365:
            manual.setdefault(n["code"], []).append(n["text"])
    for c in codes:
        if c not in raw or c not in px:
            continue
        r, (price, mu) = raw[c], px[c]
        mcap = mu / usd[r["ccy"]] if mu and usd.get(r["ccy"]) else None
        out[c] = build(r, price, mcap, usd, today, bbm.get(c))
        if manual.get(c):
            out[c]["notes"] = manual[c]
        nx = [x for x in hkex_facts.dividends(facts, hk_of.get(c)) if x["ex"] > today.isoformat()]
        if nx:  # 已宣派、还没除净的（港交所派息表格）
            out[c]["next_div"] = [{"ex": x["ex"], "amt": x["amt"], "ccy": x["ccy"], "special": x["special"], "payday": x["payday"]} for x in nx[::-1]]
        h = hke.get(c)
        if h and h.get("bb_90d"):
            out[c]["hk90"], out[c]["hk90_last"] = h["bb_90d"], h.get("bb_last")
    (DATA / "shareholder.json").write_text(json.dumps(
        {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "stocks": out},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"shareholder.json：{len(out)}/{len(codes)} 只；有派息 {sum(1 for x in out.values() if x['dps'])}，"
          f"有回购 {sum(1 for x in out.values() if x['bb'])}，算出股东回报率 {sum(1 for x in out.values() if x['sy'] is not None)}", flush=True)


if __name__ == "__main__":
    main()
