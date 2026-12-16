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

p(f"# iFinD 一致预期探测（第五轮：港股 / 美股指标名、问财港股） {D0}")
HK = "0700.HK,1024.HK,3690.HK,9988.HK,0772.HK"
US = "BABA.N,PDD.O,NVDA.O"
p("== 1. 港股 / 美股后缀变体")
for base in ("ths_fore_eps_mean_consensus", "ths_eps_fore_org_num_consensus", "ths_fore_np_mean_consensus",
             "ths_fore_mob_income_mean_consensus", "ths_fore_eps_mean", "ths_fore_np_mean"):
    for suf, codes in (("_hks", HK), ("_hk", HK), ("_hkstock", HK), ("_us", US), ("_usstock", US), ("_stock", HK)):
        for par in ([Y2, D0], [Y2]):
            p(f"  {base}{suf} {par}:", bd(codes, base + suf, par))
p("== 2. 问财港股 / 美股：一致预期列（只数有值个数）")
for qs, t in (("腾讯控股 快手 美团 阅文集团 一致预期每股收益 2027 一致预期净利润 2027 预测机构家数", "hkstock"),
              ("港股 恒生科技指数成分股 一致预期每股收益 2027", "hkstock"),
              ("阿里巴巴 拼多多 一致预期每股收益 2027", "usstock"),
              ("腾讯控股 一致预期目标价 一致预期评级 预测机构家数", "hkstock")):
    j = post("smart_stock_picking", {"searchstring": qs, "searchtype": t})
    if j.get("errorcode", 0) != 0:
        p(f"  {qs}（{t}）: 失败 {j.get('errorcode')} {str(j.get('errmsg'))[:40]}")
        continue
    tb = ((j.get("tables") or [{}])[0].get("table") or {})
    desc = [f"{k}:{sum(1 for x in (v if isinstance(v, list) else [v]) if filled(x))}/{len(v) if isinstance(v, list) else 1}" for k, v in tb.items()]
    p(f"  {qs}（{t}）: " + "；".join(desc[:16]))
p("== 3. A 股季度：报告期参数是否改变结果（只比是否相同）")
A = "300308.SZ,688256.SH,601138.SH"
for ind in ("ths_fore_np_mean_consensus_stock", "ths_fore_mob_income_mean_consensus_stock"):
    y, _ = bd_raw(A, ind, ["2027", D0])
    for par in (["2027-03-31", D0], ["2027Q1", D0], ["2027", D0, "1"]):
        q, err = bd_raw(A, ind, par)
        if err:
            p(f"  {ind} {par}: {err}")
        else:
            p(f"  {ind} {par}: 与年度值相同 {sum(1 for c in q if q[c] == (y or {}).get(c))}/{len(q)}")

Path("probe_out").mkdir(exist_ok=True)
Path("probe_out/ifind_consensus.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
