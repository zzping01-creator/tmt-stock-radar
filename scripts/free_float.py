#!/usr/bin/env python3
"""自选港股的实际流通股（自由流通）估算 → data/free_float.json。

用户 2026-12-18 要求：做空 / 淡仓占比、港股通持股占比等都按实际流通股算（如智谱大量内资股未上市、H 股全流通股份未解禁）。

两个独立估算，取较小的一个（都偏保守地扣掉不流通部分）：
  A. CCASS：存入中央结算系统的股份 − 中国结算 A00005「H 股全流通」户口（内资股东转 H 股，基本是原股东持有）。
     不在 CCASS 的股份（实物股票、控股股东登记在册）自动不算；未上市内资股不在 H 股总数里，也自动不算。
     数据来自 data/ccass/<代码>.csv（modules_ext 每天抓，含"其余"合并行，合计 = CCASS 总持股）。
  B. Yahoo floatShares（剔除大股东、董事等战略持股）。只有当它与港股已发行股数口径一致（≤ 已发行 × 1.05）时才用；
     A+H 公司的 Yahoo 流通股含 A 股，不用。
同时在美国上市（有 ADR）的公司：港美股份可互换，CCASS 只看到港股登记部分，所以只用 B（全部流通股）。
两个都没有时退回总股本（标注）。基石、Pre-IPO 禁售股如果已存入 CCASS 且 Yahoo 也没剔除，会被算成流通，页面注明。

日志只打印数量。
"""
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
YF_CACHE = MKT / "yf_float.json"
REFRESH_DAYS = 7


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


def is_dual(s):
    cc = s.get("consensus_code") or ""
    return bool(cc) and not cc.endswith(".HK")


def yahoo_float(codes):
    cache = load_json(YF_CACHE, {})
    today = datetime.now(HKT).date()
    need = [c for c in codes if not cache.get(c) or
            (today - datetime.strptime(cache[c].get("date", "2000-01-01"), "%Y-%m-%d").date()).days >= REFRESH_DAYS]
    ok = 0
    if need:
        try:
            import yfinance as yf
        except Exception:  # noqa: BLE001
            yf = None
        for c in need:
            if yf is None:
                break
            try:
                i = yf.Ticker(c).info or {}
                rec = {k: num(i.get(k)) for k in ("sharesOutstanding", "floatShares", "impliedSharesOutstanding", "heldPercentInsiders")}
                if rec.get("floatShares") or rec.get("sharesOutstanding"):
                    rec["date"] = today.isoformat()
                    cache[c] = rec
                    ok += 1
            except Exception:  # noqa: BLE001
                continue
        YF_CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"Yahoo 流通股：需要更新 {len(need)}，成功 {ok}，缓存 {len(cache)}", flush=True)
    return cache


def ccass_float(hk):
    p = DATA / "ccass" / f"{hk}.csv"
    if not p.exists():
        return None
    try:
        d = pd.read_csv(p, dtype={"pid": str})
    except Exception:  # noqa: BLE001
        return None
    d = d[d["date"] == d["date"].max()]
    big = d[(d["pct"] > 0.5) & (d["shares"] > 0)]
    if big.empty:
        return None
    issued = float((big["shares"] / big["pct"] * 100).median())
    in_ccass = float(d["shares"].sum())
    a5 = float(d.loc[d["pid"] == "A00005", "shares"].sum())
    return {"date": str(d["date"].iloc[0]), "issued": issued, "in_ccass": in_ccass, "a5": a5, "free": max(in_ccass - a5, 0.0)}


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    latest = {s["code"]: s for s in load_json(DATA / "latest.json", {}).get("stocks", [])}
    hk_stocks = [s for s in cfg.get("stocks", []) if s.get("hk_code")]
    yfc = yahoo_float([s["code"] for s in hk_stocks])
    out = {}
    for s in hk_stocks:
        hk = str(s["hk_code"]).zfill(5)
        ls = latest.get(s["code"], {})
        total = None
        if num(ls.get("mcap_hkd_b")) and num(ls.get("price")) and ls.get("currency") == "HKD":
            total = ls["mcap_hkd_b"] * 1e8 / ls["price"]  # Yahoo 市值 ÷ 股价，含未上市内资股 / 其他类别
        y = yfc.get(s["code"]) or {}
        yf_float = num(y.get("floatShares"))
        total = total or num(y.get("impliedSharesOutstanding")) or num(y.get("sharesOutstanding"))
        cc = ccass_float(hk)
        cand, src = [], []
        if is_dual(s):
            if yf_float:
                cand.append(yf_float); src.append("Yahoo")
            elif total and num(y.get("heldPercentInsiders")) is not None:
                cand.append(total * (1 - y["heldPercentInsiders"])); src.append("Yahoo 内部人比例")
        else:
            if cc and cc["free"] > 0:
                cand.append(cc["free"]); src.append("CCASS")
            if yf_float and (cc is None or yf_float <= cc["issued"] * 1.05):
                cand.append(yf_float); src.append("Yahoo")
        if cand:
            fl = min(cand)
            used = src[cand.index(fl)]
        else:
            fl, used = total, "总股本"
        if fl and total:
            fl = min(fl, total)
        rec = {"code": s["code"], "name": s.get("name"), "float_sh": fl, "total_sh": total,
               "ratio": round(fl / total * 100, 1) if fl and total else None, "src": used,
               "dual": is_dual(s), "yf_float": yf_float}
        if cc:
            rec.update({"ccass_date": cc["date"], "h_issued": cc["issued"], "in_ccass": cc["in_ccass"], "h_full_circ": cc["a5"]})
        notes = []
        if cc and cc["a5"] > 0:
            notes.append(f"H 股全流通户口 {cc['a5'] / cc['issued'] * 100:.0f}% 已扣除")
        if total and cc and cc["issued"] < total * 0.9 and not is_dual(s):
            notes.append(f"港股（H 股）只占总股本 {cc['issued'] / total * 100:.0f}%")
        rec["note"] = "；".join(notes)
        out[hk] = rec
    res = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "stocks": out}
    (DATA / "free_float.json").write_text(json.dumps(res, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"free_float.json：{len(out)} 只；来源 " + "、".join(f"{k} {v}" for k, v in
          pd.Series([r["src"] for r in out.values()]).value_counts().items()), flush=True)


if __name__ == "__main__":
    main()
