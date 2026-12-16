#!/usr/bin/env python3
"""一次性：用 iFinD 按历史截止日补港股一致预期（EPS FY0/FY1、收入 FY0/FY1、覆盖家数），供四象限回测还原横轴。
采样日与信号验证一致（0700.HK 交易日倒数 230 到 20 天，每 5 天一个）。输出 data/mkt/ifind_cons_hist.csv。
日志只打印数量，不打印数值。"""
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import consensus_ifind as C  # noqa: E402
import ifind  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
codes = [s["code"] for s in cfg["stocks"] if str(s["code"]).endswith(".HK")]
px = pd.read_csv(ROOT / "data" / "prices" / "0700.HK.csv", parse_dates=["date"])
days = list(px["date"])
samples = [d.date() for d in days[-230:-20:5]]
by_ic = {C.ifind_code(c): c for c in codes}
ics = list(by_ic)
PLAN = [("eps_fy1", "eps", 1, 0), ("eps_fy1_30d", "eps", 1, 30), ("eps_fy1_90d", "eps", 1, 90), ("eps_fy0", "eps", 0, 0),
        ("rev_fy1", "rev", 1, 0), ("rev_fy0", "rev", 0, 0), ("n_analysts", "n", 1, 0)]
if not ifind.enabled():
    print("iFinD 未配置")
    sys.exit(1)
rows, fails = [], 0
for d in samples:
    fy0, fy1 = C.fiscal_years(d)
    rec = {}
    for field, ind, off, lb in PLAN:
        name = C.IND[ind] + "_hks"
        para = [str(fy1 if off else fy0), (d - timedelta(days=lb)).isoformat()]
        for i in range(0, len(ics), 25):
            part = ics[i:i + 25]
            try:
                j = ifind.post("basic_data_service", {"codes": ",".join(part),
                                                      "indipara": [{"indicator": name, "indiparams": para}]})
            except Exception:  # noqa: BLE001
                fails += 1
                continue
            for t in j.get("tables") or []:
                v = (t.get("table") or {}).get(name)
                v = v[0] if isinstance(v, list) and v else v
                x = C._num(v)
                if t.get("thscode") in by_ic and x is not None:
                    rec.setdefault(t["thscode"], {})[field] = x
    for ic, r in rec.items():
        rows.append({"date": d.isoformat(), "code": by_ic[ic], "fy1": fy1, **r})
    print(f"  {d}: {len(rec)} 只有值")
out = ROOT / "data" / "mkt" / "ifind_cons_hist.csv"
pd.DataFrame(rows).to_csv(out, index=False)
print(f"完成：{len(samples)} 个采样日，{len(rows)} 行，失败调用 {fails} 次")
