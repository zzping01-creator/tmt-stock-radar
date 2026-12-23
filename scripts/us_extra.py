#!/usr/bin/env python3
"""
全球股市板块的补充数据（在 us.py 之后跑）→ data/us/extra.json、data/us/peband/<代码>.json、data/us/peband_px.json、data/us/earnings.json

1. 业绩日期：只放已公布的（用户 2026-12-20：和 A/H 一样只放真实公告）
   ① Alpha派 公告（美国上市代码查近 45 天公告，标题里找 "to report … results" 等，解析日期；只用列表接口、不下载正文，不耗研值）
   ② Yahoo 标记为已确认（isEarningsDateEstimate = False，即公司已公布）的日期
   估计 / 推算的日期一律不放。
2. PE band：复用 pe_band.us_band（已披露财年用实际 EPS 四季相加，未披露完的用 Yahoo 一致预期；往年是事后值），每周全量重算一次
3. 期权（美国上市代码）：约 30 天到期的平值隐含波动率、put/call（成交量、持仓量）、业绩隐含波动（业绩日在 75 天内、
   到期日在业绩后 21 天内的平值跨式 ÷ 股价）；隐含波动率每天存一份 data/us/iv_history.csv，攒够再算分位
4. 13F：读 data/13f_stocks.json（holdings.py 已抓的知名机构 13F），算最新季持有家数变化、持股数变化、主要增减持
日志只打印数量。
"""
import json
import math
import sys
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update as U  # noqa: E402

ROOT, DATA, HKT = U.ROOT, U.DATA, U.HKT
UD = DATA / "us"
TODAY = datetime.now(HKT).date()
OFFLINE = "--offline" in sys.argv


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def save(p, obj):
    Path(p).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")


def us_listed(code):
    return "." not in code


def num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


# ---------------- 1. 业绩日期 ----------------
def earnings(stocks, cons, max_calls=60):
    cp = UD / "earnings_dates.json"
    cache = load(cp, {})
    import modules as M  # Alpha派 公告接口与日期解析（与 A/H 同一套）

    calls = found = 0
    if M.AP_KEY and not OFFLINE:
        start = (TODAY - timedelta(days=45)).isoformat()
        order = sorted([s for s in stocks if us_listed(s["code"])], key=lambda s: (cache.get(s["code"]) or {}).get("checked", ""))
        for s in order:
            code = s["code"]
            c = cache.get(code) or {}
            if c.get("date") and c["date"] >= TODAY.isoformat():
                continue
            if c.get("checked") and (TODAY - date.fromisoformat(c["checked"])).days < 2:
                continue
            if calls >= max_calls:
                break
            try:
                data = M.ap_post("/alpha/open-api/v1/announcement/list",
                                 {"stockCode": [code + ".US"],  # Alpha派 美股代码格式 XXX.US（2026-12-20 探针确认）
                                  "publishFrom": start, "pageNum": 1,
                                  "pageSize": 30, "sortBy": "actual_publish_time", "sortOrder": "desc"})
                calls += 1
                best = None
                for a in (data or {}).get("data") or []:
                    title = a.get("title") or ""
                    if not M.ANN_PAT.search(title):
                        continue
                    pub = (a.get("actualPublishTime") or a.get("publishTime") or "")[:10]
                    try:
                        pubd = date.fromisoformat(pub)
                    except ValueError:
                        pubd = TODAY - timedelta(days=45)
                    ds = [d for d in M.find_dates(title, pubd) if d >= pubd]
                    if ds:
                        best = {"date": min(ds).isoformat(), "published": pub, "src": "Alpha派 公告"}
                        break
                if best:
                    cache[code] = {**best, "checked": TODAY.isoformat()}
                    found += 1
                else:
                    keep = {k: v for k, v in c.items() if k in ("date", "published", "src")} if c.get("date") else {}
                    cache[code] = {**keep, "checked": TODAY.isoformat()}
            except Exception as e:  # noqa: BLE001
                print(f"  Alpha派 查询失败（{type(e).__name__}）")
                if calls == 0:
                    break
        save(cp, cache)
    print(f"  业绩日期：Alpha派 调用 {calls} 次，新找到 {found} 个")
    out = {}
    for s in stocks:
        code = s["code"]
        a = cache.get(code) or {}
        y = cons.get(code) or {}
        if a.get("date") and a["date"] >= (TODAY - timedelta(days=7)).isoformat():
            out[code] = {"date": a["date"], "src": "Alpha派 公告", "published": a.get("published")}
        elif y.get("earn_confirmed") and y.get("next_earnings") and y["next_earnings"] >= (TODAY - timedelta(days=7)).isoformat():
            out[code] = {"date": y["next_earnings"], "src": "公司已公布（Yahoo 确认）"}
    print(f"  已公布的业绩日期：{len(out)} 只（其中 Alpha派 {sum(1 for v in out.values() if v['src'].startswith('Alpha'))}）")
    return out


# ---------------- 2. PE band ----------------
def peband(stocks):
    import pe_band as P

    meta_p = UD / "peband_meta.json"
    meta = load(meta_p, {})
    pd_dir = UD / "peband"
    pd_dir.mkdir(exist_ok=True)
    have = {p.stem for p in pd_dir.glob("*.json")}
    stale = not meta.get("date") or (TODAY - date.fromisoformat(meta["date"])).days >= 6
    todo = [s for s in stocks if stale or s["code"] not in have and s["code"] not in (meta.get("failed") or [])]
    summ = meta.get("summary") or {}
    if todo and not OFFLINE:
        start = (TODAY - timedelta(days=365 * P.YEARS + 10)).isoformat()
        res = {}
        for i in range(0, len(todo), 20):  # 分批，单只失败不影响其他
            try:
                res.update(P.us_band(todo[i:i + 20], start))
            except Exception as e:  # noqa: BLE001
                print(f"  PE band 一批失败（{type(e).__name__}）")
        for code, r in res.items():
            save(pd_dir / f"{code}.json", r)
            summ[code] = {k: r.get(k) for k in ("cur", "mean", "sd", "z", "pctile", "n_weeks", "start", "fy_actual", "fy_est", "eps_fx")}
        failed = sorted({s["code"] for s in todo} - set(res))
        if stale:
            meta = {"date": TODAY.isoformat(), "failed": failed, "summary": summ}
        else:
            meta.update({"failed": sorted(set(meta.get("failed") or []) | set(failed)), "summary": summ})
        save(meta_p, meta)
    n = peband_px(pd_dir, summ)
    print(f"  PE band：{len(summ)} 只有图（本次重算 {len(todo)} 只），合并股价 {n} 只")
    return summ


def peband_px(pd_dir, summ):
    """把各只的周线股价合成一个文件 → data/us/peband_px.json，浏览器一次读完，用 BBG EPS 算全部股票的下一年 PE（assets/peband_bbg.js）。
    {weeks, stocks:{代码:{c:货币, i:起始周序号, p:[股价], o:原口径 Yahoo 摘要}}}"""
    raw = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted(pd_dir.glob("*.json"))}
    weeks = sorted({d for r in raw.values() for d in r["dates"]})
    ix = {d: i for i, d in enumerate(weeks)}
    out = {}
    for code, r in raw.items():
        if not r["dates"]:
            continue
        px = dict(zip(r["dates"], r["price"]))
        i0, i1 = ix[r["dates"][0]], ix[r["dates"][-1]]
        old = summ.get(code) or r
        out[code] = {"c": r["ccy"], "i": i0, "p": [px.get(d) for d in weeks[i0:i1 + 1]],
                     "o": {k: old.get(k) for k in ("cur", "mean", "sd", "z", "pctile")}}
    save(UD / "peband_px.json", {"weeks": weeks, "stocks": out})
    return len(out)


# ---------------- 3. 期权 ----------------
def options(stocks, earn):
    cp = UD / "options_cache.json"
    cache = load(cp, {})
    if cache.get("date") == TODAY.isoformat() or OFFLINE:
        return cache.get("items") or {}
    import yfinance as yf

    items, fails = {}, 0
    for s in stocks:
        code = s["code"]
        if not us_listed(code):
            continue
        try:
            t = yf.Ticker(code)
            exps = list(t.options or [])
            if not exps:
                continue
            h = t.history(period="5d")
            spot = float(h["Close"].dropna().iloc[-1])
            dts = [(date.fromisoformat(x), x) for x in exps]
            # 约 30 天：到期日 ≥ 20 天里最近的一个
            e30 = next((x for d, x in dts if (d - TODAY).days >= 20), dts[-1][1])
            ch = t.option_chain(e30)
            rec = {"exp": e30, "days": (date.fromisoformat(e30) - TODAY).days}

            def atm(df):
                df = df.copy()
                df["dist"] = (df["strike"] - spot).abs()
                r = df.sort_values("dist").iloc[0]
                b, a = num(r.get("bid")), num(r.get("ask"))
                m = (b + a) / 2 if b and a and a >= b else num(r.get("lastPrice"))
                return m, float(r["strike"]), num(r.get("impliedVolatility"))

            c, k, ivc = atm(ch.calls)
            p, _, ivp = atm(ch.puts)
            ivs = [x for x in (ivc, ivp) if x and 0.02 < x < 5]
            rec["iv"] = round(sum(ivs) / len(ivs) * 100, 1) if ivs else None
            cv, pv = ch.calls["volume"].fillna(0).sum(), ch.puts["volume"].fillna(0).sum()
            co, po = ch.calls["openInterest"].fillna(0).sum(), ch.puts["openInterest"].fillna(0).sum()
            rec["pc_vol"] = round(pv / cv, 2) if cv > 0 else None
            rec["pc_oi"] = round(po / co, 2) if co > 0 else None
            ed = (earn.get(code) or {}).get("date")
            if ed:
                ed = date.fromisoformat(ed)
                if 0 <= (ed - TODAY).days <= 75:
                    ex = next((x for d, x in dts if d >= ed), None)
                    if ex and (date.fromisoformat(ex) - ed).days <= 21:
                        ch2 = ch if ex == e30 else t.option_chain(ex)
                        c2, k2, _ = atm(ch2.calls)
                        p2, _, _ = atm(ch2.puts)
                        if c2 and p2:
                            rec["move"] = round((c2 + p2) / spot * 100, 1)
                            rec["move_exp"] = ex
            items[code] = rec
        except Exception:  # noqa: BLE001
            fails += 1
        time.sleep(0.2)
    save(cp, {"date": TODAY.isoformat(), "items": items})
    rows = [{"date": TODAY.isoformat(), "code": c, "iv": v.get("iv"), "pc_vol": v.get("pc_vol"), "pc_oi": v.get("pc_oi")}
            for c, v in items.items() if v.get("iv") is not None]
    if rows:
        U.merge_csv(UD / "iv_history.csv", pd.DataFrame(rows), ["code", "date"])
    print(f"  期权：{len(items)} 只，失败 {fails} 只")
    return items


def iv_pctile(items):
    p = UD / "iv_history.csv"
    if not p.exists():
        return
    h = pd.read_csv(p)
    for code, v in items.items():
        x = h[h["code"] == code]["iv"].dropna()
        v["iv_n"] = int(len(x))
        if len(x) >= 20 and v.get("iv") is not None:
            v["iv_pct"] = round(float((x < v["iv"]).mean() * 100), 0)


# ---------------- 4. 13F ----------------
def f13(stocks):
    d = load(DATA / "13f_stocks.json", {})
    S, per = d.get("stocks") or {}, d.get("periods") or []
    out = {}
    for s in stocks:
        r = S.get(s["code"])
        if not r or not r.get("n"):
            continue
        n, sh, v = r.get("n") or [], r.get("s") or [], r.get("v") or []
        rec = {"period": per[-1] if per else None, "n": n[-1], "dn": (n[-1] - n[-2]) if len(n) >= 2 else None,
               "v": v[-1] if v else None,
               "chg_sh": round((sh[-1] / sh[-2] - 1) * 100, 1) if len(sh) >= 2 and sh[-2] else None,
               "hist_n": n[-8:], "hist_v": v[-8:], "periods": per[-8:]}
        hs = r.get("holders") or []
        rec["buys"] = [h for h in hs if h.get("chg") == "新进" or (isinstance(h.get("chg"), (int, float)) and h["chg"] >= 10)][:5]
        rec["sells"] = [h for h in hs if h.get("chg") == "清仓" or (isinstance(h.get("chg"), (int, float)) and h["chg"] <= -10)][:5]
        rec["top"] = hs[:6]
        out[s["code"]] = rec
    print(f"  13F：{len(out)} 只在跟踪机构的持仓里")
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    stocks = [dict(s, code=str(s["code"]).strip()) for s in (cfg.get("us") or {}).get("stocks") or []]
    if not stocks:
        return
    UD.mkdir(parents=True, exist_ok=True)
    cons = (load(UD / "consensus_cache.json", {}) or {}).get("items") or {}
    print("== 全球股市补充数据")
    parts = {}
    for name, fn in (("earn", lambda: earnings(stocks, cons)), ("pe", lambda: peband(stocks)),
                     ("f13", lambda: f13(stocks))):
        try:
            parts[name] = fn()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            parts[name] = {}
    try:
        parts["opt"] = options(stocks, parts["earn"])
        iv_pctile(parts["opt"])
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        parts["opt"] = {}
    out = {}
    for s in stocks:
        c = s["code"]
        rec = {k: parts[k].get(c) for k in ("earn", "pe", "opt", "f13") if parts[k].get(c)}
        if rec:
            out[c] = rec
    save(DATA / "us" / "extra.json", {"updated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
                                      "f13_periods": (load(DATA / "13f_stocks.json", {}) or {}).get("periods", [])[-8:],
                                      "stocks": out})
    print(f"完成：{len(out)} 只有补充数据 → data/us/extra.json")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
