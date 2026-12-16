"""一次性：用独立信源抽样核对工作台数据（结果写 verify_out.json，作为 artifact 上传；日志只打印条数）。"""
import json
import re
import traceback
from pathlib import Path

import requests

D = Path("data")
OUT = {}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def J(name):
    return json.load(open(D / name, encoding="utf-8"))


def run(name):
    def deco(fn):
        try:
            OUT[name] = fn()
            print(f"{name}: ok", flush=True)
        except Exception as e:  # noqa: BLE001
            OUT[name] = {"error": f"{type(e).__name__}: {str(e)[:300]}", "tb": traceback.format_exc()[-800:]}
            print(f"{name}: 失败", flush=True)
        return fn
    return deco


def get(url, **kw):
    h = dict(UA)
    h.update(kw.pop("headers", {}))
    return requests.get(url, headers=h, timeout=kw.pop("timeout", 30), **kw)


# ---------------------------------------------------------------- 1. 行情：腾讯行情 vs latest.json（Yahoo）
@run("prices_tencent")
def _():
    lt = J("latest.json")
    syms = {}
    for s in lt["stocks"]:
        if s["code"].endswith(".HK"):
            syms["hk" + s["hk_code"]] = s
        else:
            syms["us" + s["code"]] = s
        if s.get("cons_code") and not s["cons_code"].endswith(".HK") and s["cons_code"] != s["code"]:
            syms["us" + s["cons_code"]] = {"code": s["cons_code"], "name": s["name"] + " ADR", "price": s.get("cons_price"), "chg_1d": None, "as_of": s["as_of"]}
    out = []
    keys = list(syms)
    for i in range(0, len(keys), 30):
        r = get("https://qt.gtimg.cn/q=" + ",".join(keys[i:i + 30]))
        r.encoding = "gbk"
        for line in r.text.split(";"):
            m = re.search(r"v_(\w+)=\"(.*)\"", line)
            if not m:
                continue
            k, f = m.group(1), m.group(2).split("~")
            s = syms.get(k)
            if not s or len(f) < 33:
                continue
            out.append({"sym": k, "name": s["name"], "zz_price": s.get("price"), "zz_chg": s.get("chg_1d"), "zz_asof": s.get("as_of"),
                        "tx_last": f[3], "tx_prev": f[4], "tx_time": f[30], "tx_chg_pct": f[32]})
    # 腾讯日 K（带日期）
    kl = []
    for k in [x for x in keys if x.startswith("hk")][:47]:
        try:
            r = get(f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={k},day,,,6,")
            dd = r.json()["data"][k]
            rows = dd.get("day") or dd.get("qfqday") or []
            kl.append({"sym": k, "rows": rows[-4:]})
        except Exception as e:  # noqa: BLE001
            kl.append({"sym": k, "error": str(e)[:100]})
    return {"quotes": out, "kline": kl}


# ---------------------------------------------------------------- 2. 一致预期：Nasdaq 目标价 vs latest.json
@run("consensus_nasdaq")
def _():
    lt = J("latest.json")
    out = []
    for s in lt["stocks"]:
        c = s.get("cons_code") or ""
        if c.endswith(".HK") or not c:
            continue
        row = {"code": c, "name": s["name"], "zz_tp": s.get("tp_mean"), "zz_n": s.get("n_analysts"), "zz_cons_price": s.get("cons_price")}
        try:
            r = get(f"https://api.nasdaq.com/api/analyst/{c}/targetprice", headers={"Accept": "application/json", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}, timeout=15)
            row["nq"] = (r.json().get("data") or {}).get("consensusOverview")
        except Exception as e:  # noqa: BLE001
            row["nq_err"] = str(e)[:120]
        out.append(row)
    return out


# ---------------------------------------------------------------- 3. 南向：港交所每日统计 vs southbound_module
@run("southbound_hkex")
def _():
    sb = J("southbound_module.json")["market"]
    res = {"zz_latest": sb["latest"], "zz_tail": sb["series"][-5:], "hkex": {}}
    for d in [x["date"] for x in sb["series"][-5:]]:
        r = get(f"https://www.hkex.com.hk/eng/csm/DailyStat/data_tab_daily_{d.replace('-', '')}e.js")
        t = re.sub(r"\s+", " ", r.text)
        res["hkex"][d] = {m.group(1): m.group(2)[:400] for m in re.finditer(r'"market": "(S[HZ]SE Southbound)".*?"tr": \[(.*?)\] \}', t)} if r.status_code == 200 else f"HTTP {r.status_code}"
    return res


# ---------------------------------------------------------------- 4. 港股通持股：披露易「中华通/港股通持股」vs southbound_module / ccass
@run("sb_holding_hkexnews")
def _():
    sb = J("southbound_module.json")["universe"]
    cc = {s["hk_code"]: s for s in J("ccass.json")["stocks"]}
    out = {"zz": [], "hkex": {}}
    for s in sb:
        c = cc.get(s["hk_code"], {})
        out["zz"].append({"code": s["hk_code"], "name": s["name"], "date": s["date"], "sb_pct": s["pct"],
                          "ccass_sb_pct": ((c.get("cats") or {}).get("港股通") or {}).get("pct"), "ccass_date": c.get("date")})
    for t in ["hk"]:
        r = get(f"https://www3.hkexnews.hk/sdw/search/mutualmarket_c.aspx?t={t}")
        html = r.text
        dm = re.search(r"(\d{4}/\d{2}/\d{2})", html)
        rows = re.findall(r'<td[^>]*>\s*<div class="mobile-list-heading">[^<]*</div>\s*<div class="mobile-list-body">([^<]*)</div>', html)
        want = {z["code"] for z in out["zz"]}
        keep = []
        for i in range(0, len(rows) - 3, 4):
            if rows[i].strip().zfill(5) in want:
                keep.append(rows[i:i + 4])
        out["hkex"][t] = {"date": dm.group(1) if dm else None, "rows": keep, "n": len(rows) // 4}
    return out


# ---------------------------------------------------------------- 5. 卖空：港交所 ASHTMAIN vs hk_short.json
@run("short_hkex")
def _():
    hs = J("hk_short.json")
    zz = {s["code"]: {"name": s.get("name"), "date": s.get("date"), "ss": s.get("ss"), "ratio": s.get("ratio")} for s in hs["stocks"]}
    r = get("https://www.hkex.com.hk/eng/stat/smstat/ssturnover/ncms/ASHTMAIN.HTM")
    txt = r.text
    hd = txt[:3000]
    picks = {}
    for code in list(zz)[:40]:
        m = re.search(r"^\s*%s\s+.*$" % int(code), txt, re.M)
        if m:
            picks[code] = m.group(0).strip()
    tot = re.findall(r".*(?:TOTAL|Total).*", txt)[:6]
    return {"zz": zz, "zz_market": {k: hs["market"].get(k) for k in ["date", "ratio", "ss", "tv"]}, "head": hd, "rows": picks, "total": tot,
            "top_ratio": hs.get("top_ratio", {}).get("rows", [])[:5]}


# ---------------------------------------------------------------- 6. 两融：上交所官方 vs margin.json（东方财富）
@run("margin_sse")
def _():
    import akshare as ak
    mg = J("margin.json")
    res = {"zz_market": {k: mg["market"][k] for k in ["date", "total", "fin", "sec"]}, "zz_by_market": mg["by_market"],
           "zz_tech": [{k: t[k] for k in ["code", "name", "fin", "sec", "date"]} for t in mg["tech"] if t["code"].endswith(".SH")]}
    d = mg["market"]["date"].replace("-", "")
    try:
        s = ak.stock_margin_sse(start_date=str(int(d) - 10), end_date=d)
        res["sse_total"] = s.head(5).astype(str).to_dict("records")
    except Exception as e:  # noqa: BLE001
        res["sse_total_err"] = str(e)[:200]
    for dt in sorted({t["date"].replace("-", "") for t in mg["tech"] if t["code"].endswith(".SH")}):
        try:
            det = ak.stock_margin_detail_sse(date=dt)
            codes = [t["code"][:6] for t in mg["tech"] if t["code"].endswith(".SH")]
            col = [c for c in det.columns if "代码" in c][0]
            res[f"sse_detail_{dt}"] = det[det[col].astype(str).isin(codes)].astype(str).to_dict("records")
        except Exception as e:  # noqa: BLE001
            res[f"sse_detail_{dt}_err"] = str(e)[:200]
    try:
        s = ak.stock_margin_szse(date=d)
        res["szse_total"] = s.astype(str).to_dict("records")
    except Exception as e:  # noqa: BLE001
        res["szse_err"] = str(e)[:200]
    return res


# ---------------------------------------------------------------- 7. ETF 份额：上交所官方 vs etf_cn.json（iFinD）
@run("etf_sse")
def _():
    import akshare as ak
    ec = J("etf_cn.json")
    zz = [{k: r[k] for k in ["code", "name", "exch", "shares", "aum", "last"]} for r in ec["rows"]]
    res = {"zz": zz}
    d = ec["rows"][0]["last"].replace("-", "")
    try:
        df = ak.fund_etf_scale_sse(date=d)
        col = [c for c in df.columns if "代码" in c][0]
        res["sse"] = df[df[col].astype(str).isin([r["code"] for r in zz])].astype(str).to_dict("records")
        res["sse_cols"] = list(df.columns)
    except Exception as e:  # noqa: BLE001
        res["sse_err"] = str(e)[:200]
    try:
        df = ak.fund_etf_scale_szse()
        col = [c for c in df.columns if "代码" in c][0]
        res["szse"] = df[df[col].astype(str).isin([r["code"] for r in zz])].astype(str).to_dict("records")
    except Exception as e:  # noqa: BLE001
        res["szse_err"] = str(e)[:200]
    return res


# ---------------------------------------------------------------- 8. A 股成交额：上交所官方 vs market_crowding（申万）
@run("a_turnover")
def _():
    import akshare as ak
    m = J("market_crowding.json")["markets"]["A"]
    res = {"zz_tail": list(zip(m["turnover"]["dates"][-5:], m["turnover"]["values"][-5:]))}
    for d in m["dates"][-3:]:
        try:
            df = ak.stock_deal_daily_sse(date=d.replace("-", ""))
            res[f"sse_{d}"] = df.astype(str).to_dict("records")
        except Exception as e:  # noqa: BLE001
            res[f"sse_{d}_err"] = str(e)[:200]
    return res


# ---------------------------------------------------------------- 9. 美国宏观：财政部 / 纽约联储 / Cboe vs macro.json（FRED）
@run("macro_us")
def _():
    mc = J("macro.json")
    res = {"zz": [r for r in mc["us"]["table"]], "zz_fear": [{k: f.get(k) for k in ["key", "name", "v", "date"]} for f in mc["fear"]]}
    try:
        r = get("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/2026/all?type=daily_treasury_yield_curve&field_tdr_date_value=2026&page&_format=csv")
        res["treasury"] = r.text[:1500]
    except Exception as e:  # noqa: BLE001
        res["treasury_err"] = str(e)[:200]
    try:
        r = get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/3.json")
        res["effr"] = r.json()
    except Exception as e:  # noqa: BLE001
        res["effr_err"] = str(e)[:200]
    for nm in ["VIX", "VXN"]:
        try:
            r = get(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{nm}_History.csv")
            res[nm] = r.text.strip().splitlines()[-4:]
        except Exception as e:  # noqa: BLE001
            res[nm + "_err"] = str(e)[:200]
    return res


# ---------------------------------------------------------------- 10. 中国利率：中债官网 vs macro.json
@run("macro_cn_bond")
def _():
    import akshare as ak
    mc = J("macro.json")
    res = {"zz": [r for r in mc["cn"]["table"] if "中债" in r["name"]]}
    try:
        df = ak.bond_china_yield(start_date="20261201", end_date="20261216")
        res["chinabond"] = df[df.iloc[:, 0].astype(str).str.contains("国债")].tail(6).astype(str).to_dict("records")
    except Exception as e:  # noqa: BLE001
        res["chinabond_err"] = str(e)[:200]
    return res


# ---------------------------------------------------------------- 11. 港股 ETF：港交所/腾讯 vs etf.json
@run("etf_hk")
def _():
    e = J("etf.json")
    return {"zz": [{k: r.get(k) for k in ["code", "name", "aum", "basis", "shares_days"]} for r in e["rows"]]}


Path("verify_out.json").write_text(json.dumps(OUT, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print("done", {k: ("err" if isinstance(v, dict) and "error" in v else "ok") for k, v in OUT.items()})
