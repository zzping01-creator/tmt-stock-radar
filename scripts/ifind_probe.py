#!/usr/bin/env python3
"""iFinD 接口探测（第三轮）：业绩披露日期（预约 / 实际）。只打印"有值 / 空 / 错误码"、列名和日期，不打印其他数值。"""
import json
import os
import re

import requests

BASE = "https://quantapi.51ifind.com/api/v1"
acc = requests.post(f"{BASE}/get_access_token", headers={"Content-Type": "application/json",
                    "refresh_token": os.environ["IFIND_REFRESH_TOKEN"].strip()}, timeout=30).json()["data"]["access_token"]
H = {"Content-Type": "application/json", "access_token": acc}
DATE = re.compile(r"^(19|20)\d{2}-?\d{2}-?\d{2}")


def post(ep, body):
    try:
        return requests.post(f"{BASE}/{ep}", headers=H, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=60).json()
    except Exception as e:  # noqa: BLE001
        return {"errorcode": "EXC", "errmsg": str(e)[:60]}


def dates_only(v):
    vals = v if isinstance(v, list) else [v]
    return [str(x)[:10] for x in vals if x not in (None, "", "--") and DATE.match(str(x))][:3]


def summarize(j):
    if j.get("errorcode", 0) != 0:
        return f"失败 {j.get('errorcode')} {str(j.get('errmsg'))[:40]}"
    t = j.get("tables") or []
    if not t:
        return "空"
    parts = []
    for tt in t[:4]:
        tb = tt.get("table") or {}
        for k, v in tb.items():
            vals = v if isinstance(v, list) else [v]
            nn = sum(1 for x in vals if x not in (None, "", "--"))
            parts.append(f"{tt.get('thscode', '')}:{k}:{nn}/{len(vals)}{dates_only(v)}")
    return f"成功（{len(t)} 表）" + "，".join(parts[:10])


def bd(code, ind, par):
    return summarize(post("basic_data_service", {"codes": code, "indipara": [{"indicator": ind, "indiparams": par}]}))


CODES = "300308.SZ,0700.HK,NVDA.O,BABA.N"
print("== 1. 实际披露日期（basic_data_service）")
for ind in ("ths_regular_report_actual_dd_stock", "ths_actual_disclosure_date_stock", "ths_report_actual_dd_stock",
            "ths_regular_report_disclosure_date_stock"):
    for par in (["2026-09-30"], ["2026-06-30"], ["2025-12-31"], ["2026", "103"], ["2026", "3"]):
        print(f"  {ind} {par}:", bd(CODES, ind, par))

print("== 2. 预约披露日期（候选指标名）")
for ind in ("ths_regular_report_appoint_dd_stock", "ths_appoint_disclosure_date_stock", "ths_regular_report_plan_dd_stock",
            "ths_reserve_disclosure_date_stock", "ths_scheduled_disclosure_date_stock", "ths_pre_disclosure_date_stock",
            "ths_first_appoint_dd_stock", "ths_latest_appoint_dd_stock", "ths_regular_report_first_appoint_dd_stock",
            "ths_regular_report_change_appoint_dd_stock", "ths_next_report_date_stock", "ths_earnings_announcement_date_stock",
            "ths_expected_report_date_stock", "ths_next_earnings_date_stock"):
    for par in (["2026-12-31"], ["2027-03-31"], [""]):
        print(f"  {ind} {par}:", bd(CODES, ind, par))

print("== 3. 问财（smart_stock_picking）")
for qs, t in (("预约披露日期 2026年报", "stock"), ("中际旭创 预约披露日期", "stock"),
              ("腾讯控股 业绩公布日期", "hkstock"), ("港股 业绩公告日期", "hkstock"), ("港股 董事会会议日期", "hkstock"),
              ("英伟达 财报发布日期", "usstock"), ("美股 下一次财报日期", "usstock"), ("美股 财报发布日期 科技", "usstock")):
    j = post("smart_stock_picking", {"searchstring": qs, "searchtype": t})
    if j.get("errorcode", 0) != 0:
        print(f"  {qs}（{t}）: 失败 {j.get('errorcode')} {str(j.get('errmsg'))[:40]}")
        continue
    tbs = j.get("tables") or []
    if not tbs:
        print(f"  {qs}（{t}）: 空")
        continue
    tb = tbs[0].get("table") or {}
    n = max((len(v) for v in tb.values() if isinstance(v, list)), default=0)
    cols = list(tb.keys())
    dcols = {k: dates_only(v) for k, v in tb.items() if re.search(r"日|date", k, re.I)}
    print(f"  {qs}（{t}）: 成功 {n} 行；列 {cols[:14]}；日期列样例 {dcols}")
