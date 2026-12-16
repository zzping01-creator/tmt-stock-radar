#!/usr/bin/env python3
"""iFinD 接口探测（第四轮，重置 access token 后重试）：一致预期（A 股 / 港股，年度和季度，历史时点）。
只打印"有值个数 / 空 / 错误码"和列名，不打印任何数值（仓库公开，日志所有人可见）。"""
import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import requests
import yaml

BASE = "https://quantapi.51ifind.com/api/v1"
acc = requests.post(f"{BASE}/get_access_token", headers={"Content-Type": "application/json",
                    "refresh_token": os.environ["IFIND_REFRESH_TOKEN"].strip()}, timeout=30).json()["data"]["access_token"]
H = {"Content-Type": "application/json", "access_token": acc}
OUT = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    OUT.append(s)


def post(ep, body):
    try:
        return requests.post(f"{BASE}/{ep}", headers=H, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=90).json()
    except Exception as e:  # noqa: BLE001
        return {"errorcode": "EXC", "errmsg": str(e)[:60]}


def filled(x):
    return x not in (None, "", "--") and not (isinstance(x, float) and x != x)


def bd_raw(codes, ind, par):
    j = post("basic_data_service", {"codes": codes, "indipara": [{"indicator": ind, "indiparams": par}]})
    if j.get("errorcode", 0) != 0:
        return None, f"失败 {j.get('errorcode')} {str(j.get('errmsg'))[:50]}"
    vals = {}
    for t in j.get("tables") or []:
        v = (t.get("table") or {}).get(ind)
        v = v[0] if isinstance(v, list) and v else v
        vals[t.get("thscode")] = v
    return vals, None


def bd(codes, ind, par):
    vals, err = bd_raw(codes, ind, par)
    if err:
        return err
    n = sum(1 for v in vals.values() if filled(v))
    miss = [c for c, v in vals.items() if not filled(v)]
    return f"{n}/{len(vals)} 有值" + (f"（空：{','.join(miss[:8])}）" if miss and n else "")


today = date.today()
D0 = today.isoformat()
D30 = (today - timedelta(days=30)).isoformat()
D90 = (today - timedelta(days=90)).isoformat()
D365 = (today - timedelta(days=365)).isoformat()
Y1, Y2 = str(today.year), str(today.year + 1)   # 2026 / 2027
SAMPLE = "0700.HK,1024.HK,3690.HK,300308.SZ,688256.SH,BABA.N"

p(f"# iFinD 一致预期探测 {D0}")
p("== 1. 年度一致预期（已知指标名，参数 [年份, 截止日]）")
KNOWN = ["ths_fore_eps_mean_consensus_stock", "ths_fore_eps_median_consensus_stock", "ths_fore_eps_max_consensus_stock",
         "ths_fore_eps_min_consensus_stock", "ths_fore_eps_sd_consensus_stock", "ths_eps_fore_org_num_consensus_stock",
         "ths_fore_np_mean_consensus_stock", "ths_fore_np_median_consensus_stock",
         "ths_fore_mob_income_mean_consensus_stock", "ths_fore_mobi_median_consensus_stock"]
for ind in KNOWN:
    for y in (Y1, Y2):
        p(f"  {ind} [{y},{D0}]:", bd(SAMPLE, ind, [y, D0]))

p("== 2. 参数格式（日期无横线 / 只给年份）")
for par in ([Y2, D0.replace("-", "")], [Y2], [Y2, ""]):
    p(f"  ths_fore_eps_mean_consensus_stock {par}:", bd(SAMPLE, "ths_fore_eps_mean_consensus_stock", par))

p("== 3. 历史时点（30 / 90 / 365 天前）")
for d in (D30, D90, D365):
    for ind in ("ths_fore_eps_mean_consensus_stock", "ths_fore_np_mean_consensus_stock", "ths_eps_fore_org_num_consensus_stock"):
        p(f"  {ind} [{Y2},{d}]:", bd(SAMPLE, ind, [Y2, d]))
a, _ = bd_raw(SAMPLE, "ths_fore_eps_mean_consensus_stock", [Y2, D0])
b, _ = bd_raw(SAMPLE, "ths_fore_eps_mean_consensus_stock", [Y2, D90])
if a and b:
    same = sum(1 for c in a if filled(a.get(c)) and filled(b.get(c)) and a[c] == b[c])
    diff = sum(1 for c in a if filled(a.get(c)) and filled(b.get(c)) and a[c] != b[c])
    p(f"  今天 vs 90 天前 EPS 均值：{diff} 只变化、{same} 只相同（只看是否变化，判断历史是否真实回溯）")

p("== 4. 季度预测（猜参数）")
for ind in ("ths_fore_eps_mean_consensus_stock", "ths_fore_np_mean_consensus_stock", "ths_fore_mob_income_mean_consensus_stock"):
    for par in (["2027-03-31", D0], ["20270331", D0], ["2027Q1", D0], ["2027", D0, "1"], ["2027", D0, "Q1"], ["2026-12-31", D0]):
        p(f"  {ind} {par}:", bd(SAMPLE, ind, par))
for ind in ("ths_fore_eps_mean_consensus_q_stock", "ths_fore_sq_eps_mean_consensus_stock", "ths_sq_fore_eps_mean_consensus_stock",
            "ths_fore_np_mean_consensus_q_stock", "ths_sq_fore_np_mean_consensus_stock", "ths_fore_quarter_np_mean_consensus_stock"):
    p(f"  {ind} [2027-03-31,{D0}]:", bd(SAMPLE, ind, ["2027-03-31", D0]))

p("== 5. 目标价、评级、上调下调家数（猜名字）")
CAND = ["ths_target_price_mean_consensus_stock", "ths_fore_target_price_mean_consensus_stock", "ths_tp_mean_consensus_stock",
        "ths_target_price_avg_consensus_stock", "ths_fore_tp_mean_consensus_stock", "ths_target_price_consensus_stock",
        "ths_rating_mean_consensus_stock", "ths_fore_rating_mean_consensus_stock", "ths_rating_consensus_stock",
        "ths_comprehensive_rating_consensus_stock", "ths_rating_num_consensus_stock", "ths_buy_rating_num_consensus_stock",
        "ths_fore_eps_up_num_consensus_stock", "ths_eps_up_org_num_consensus_stock", "ths_fore_eps_down_num_consensus_stock",
        "ths_fore_roe_mean_consensus_stock", "ths_fore_pe_mean_consensus_stock", "ths_fore_ebitda_mean_consensus_stock",
        "ths_fore_ebit_mean_consensus_stock", "ths_fore_gross_profit_mean_consensus_stock", "ths_fore_op_mean_consensus_stock"]
for ind in CAND:
    for par in ([D0], [Y2, D0]):
        p(f"  {ind} {par}:", bd(SAMPLE, ind, par))

p("== 6. 自选股 + A 股科技覆盖（EPS 均值 / 家数 / 收入均值，下一财年）")
cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
hk = [s["code"] for s in cfg["stocks"] if s["code"].endswith(".HK")]
hk = [c.split(".")[0].zfill(4) + ".HK" for c in hk]
a_codes = [s["code"] for s in (cfg.get("earnings_calendar") or {}).get("a_tech", [])]
for label, codes in (("港股自选", hk), ("A 股科技", a_codes)):
    for ind in ("ths_fore_eps_mean_consensus_stock", "ths_eps_fore_org_num_consensus_stock", "ths_fore_mob_income_mean_consensus_stock"):
        res = []
        for i in range(0, len(codes), 30):
            vals, err = bd_raw(",".join(codes[i:i + 30]), ind, [Y2, D0])
            res.append(err or f"{sum(1 for v in vals.values() if filled(v))}/{len(vals)}")
        p(f"  {label}（{len(codes)} 只）{ind}:", "；".join(res))
    vals, err = bd_raw(",".join(codes[:30]), "ths_eps_fore_org_num_consensus_stock", [Y2, D0])
    if vals:
        thin = [c for c, v in vals.items() if not filled(v) or (isinstance(v, (int, float)) and v < 3)]
        p(f"  {label} 覆盖不足 3 家：{','.join(thin)}")

p("== 7. 问财列名（只看列名，找季度 / 目标价 / 评级指标）")
for qs, t in (("腾讯控股 一致预期每股收益 2027 一致预期目标价 一致预期评级", "hkstock"),
              ("中际旭创 一致预期每股收益 2027 一致预期目标价 评级", "stock"),
              ("腾讯控股 季度一致预期 营业收入 净利润", "hkstock")):
    j = post("smart_stock_picking", {"searchstring": qs, "searchtype": t})
    if j.get("errorcode", 0) != 0:
        p(f"  {qs}（{t}）: 失败 {j.get('errorcode')} {str(j.get('errmsg'))[:40]}")
        continue
    tbs = j.get("tables") or []
    cols = list(((tbs[0] if tbs else {}).get("table") or {}).keys())
    p(f"  {qs}（{t}）: 列 {cols[:20]}")

Path("probe_out").mkdir(exist_ok=True)
Path("probe_out/ifind_consensus.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
