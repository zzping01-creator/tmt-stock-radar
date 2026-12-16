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

p(f"# iFinD 一致预期探测（第六轮：consensus_ifind.fetch 与 Yahoo 对比，只打印汇总统计） {D0}")
import statistics
sys.path.insert(0, "scripts")
import consensus_ifind  # noqa: E402
cfg = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
hk = [s["code"] for s in cfg["stocks"] if (s.get("consensus_code") or s["code"]).endswith(".HK")]
a_codes = [s["code"] for s in (cfg.get("earnings_calendar") or {}).get("a_tech", [])]
import ifind  # noqa: E402
res = consensus_ifind.fetch(hk + a_codes)
p(f"  调用 {ifind.STATS['calls']} 次；港股 {sum(1 for c in hk if c in res)}/{len(hk)}，A 股 {sum(1 for c in a_codes if c in res)}/{len(a_codes)}")
for f in ("eps_fy1", "eps_fy1_7d", "eps_fy1_30d", "eps_fy1_90d", "eps_fy0", "eps_fy0_30d", "eps_fy0_90d", "np_fy1", "rev_fy1", "rev_fy0", "rev_growth_fy1", "n_analysts"):
    p(f"  {f}: 港股 {sum(1 for c in hk if f in res.get(c, {}))}，A 股 {sum(1 for c in a_codes if f in res.get(c, {}))}")
y = json.loads(Path("data/consensus_cache.json").read_text(encoding="utf-8"))["items"]
ratios, nd, agree, tot, gr = [], [], 0, 0, []
for c in hk:
    a, b = res.get(c) or {}, y.get(c) or {}
    if a.get("eps_fy1") and b.get("eps_fy1") and b["eps_fy1"] > 0 and a["eps_fy1"] > 0:
        ratios.append(a["eps_fy1"] / b["eps_fy1"])
    if a.get("n_analysts") is not None and b.get("n_analysts") is not None:
        nd.append(a["n_analysts"] - b["n_analysts"])
    if all(a.get(k) for k in ("eps_fy1", "eps_fy1_30d")) and all(b.get(k) for k in ("eps_fy1", "eps_fy1_30d")):
        ra, rb = a["eps_fy1"] / a["eps_fy1_30d"] - 1, b["eps_fy1"] / b["eps_fy1_30d"] - 1
        tot += 1
        agree += (ra > 0) == (rb > 0) or (abs(ra) < 0.005 and abs(rb) < 0.005)
    if a.get("rev_growth_fy1") is not None and b.get("rev_growth_fy1") is not None:
        gr.append(a["rev_growth_fy1"] - b["rev_growth_fy1"])
if ratios:
    p(f"  EPS FY1 iFinD/Yahoo：{len(ratios)} 只，中位数 {statistics.median(ratios):.2f}，±10% 以内 {sum(1 for r in ratios if abs(r - 1) <= 0.1)} 只，"
      f"在 1.05–1.15（像港元口径）{sum(1 for r in ratios if 1.05 <= r <= 1.15)} 只")
if nd:
    p(f"  覆盖家数 iFinD−Yahoo：中位数 {statistics.median(nd):+.0f}，iFinD 多 {sum(1 for d in nd if d > 0)} 只，少 {sum(1 for d in nd if d < 0)} 只")
p(f"  30 天修正方向一致：{agree}/{tot}")
if gr:
    p(f"  收入增速差（百分点）中位数 {statistics.median(gr):+.1f}，绝对差 >5pp 的 {sum(1 for d in gr if abs(d) > 5)} 只")

Path("probe_out").mkdir(exist_ok=True)
Path("probe_out/ifind_consensus.txt").write_text("\n".join(OUT) + "\n", encoding="utf-8")
