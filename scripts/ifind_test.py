#!/usr/bin/env python3
"""iFinD HTTP 接口连通测试：只打印成功 / 失败和行数，不打印数据（仓库公开，日志所有人可见）。"""
import json
import os
import sys
from datetime import date, timedelta

import requests

BASE = "https://quantapi.51ifind.com/api/v1"
tok = os.environ.get("IFIND_REFRESH_TOKEN", "").strip()
if not tok:
    print("未配置 IFIND_REFRESH_TOKEN（仓库 Settings → Secrets and variables → Actions）")
    sys.exit(1)

r = requests.post(f"{BASE}/get_access_token", headers={"Content-Type": "application/json", "refresh_token": tok}, timeout=30)
try:
    j = r.json()
except ValueError:
    print(f"换取访问凭证失败：HTTP {r.status_code}，返回不是 JSON")
    sys.exit(1)
acc = (j.get("data") or {}).get("access_token")
if not acc:
    print(f"换取访问凭证失败：HTTP {r.status_code}，errorcode={j.get('errorcode')}，{str(j.get('errmsg'))[:80]}")
    sys.exit(1)
print("换取访问凭证：成功")

H = {"Content-Type": "application/json", "access_token": acc}
end = date.today()
start = end - timedelta(days=10)
ok = 0
for code, label in (("510300.SH", "沪深300ETF"), ("0700.HK", "腾讯控股"), ("000300.SH", "沪深300指数")):
    body = {"codes": code, "indicators": "close,volume,amount", "startdate": start.isoformat(), "enddate": end.isoformat()}
    try:
        rr = requests.post(f"{BASE}/cmd_history_quotation", headers=H, data=json.dumps(body), timeout=30)
        jj = rr.json()
        tables = jj.get("tables") or []
        n = len(((tables[0] if tables else {}).get("time")) or [])
        if jj.get("errorcode", 0) == 0 and n:
            ok += 1
            print(f"{label}（{code}）历史行情：成功，{n} 个交易日")
        else:
            print(f"{label}（{code}）历史行情：失败，errorcode={jj.get('errorcode')}，{str(jj.get('errmsg'))[:80]}")
    except Exception as e:  # noqa: BLE001
        print(f"{label}（{code}）历史行情：请求出错 {str(e)[:80]}")
print(f"结果：{ok}/3 项成功")
sys.exit(0 if ok else 1)
