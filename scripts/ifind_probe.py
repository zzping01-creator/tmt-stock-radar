#!/usr/bin/env python3
"""iFinD 接口探测：看哪些接口 / 指标名能取到数据。只打印"有值 / 空 / 错误码"，不打印数值。"""
import json
import os
import sys
from datetime import date, timedelta

import requests

BASE = "https://quantapi.51ifind.com/api/v1"
tok = os.environ["IFIND_REFRESH_TOKEN"].strip()
acc = requests.post(f"{BASE}/get_access_token", headers={"Content-Type": "application/json", "refresh_token": tok}, timeout=30).json()["data"]["access_token"]
H = {"Content-Type": "application/json", "access_token": acc}
end = date.today()
st = (end - timedelta(days=12)).isoformat()


def post(ep, body):
    try:
        r = requests.post(f"{BASE}/{ep}", headers=H, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=40)
        return r.json()
    except Exception as e:  # noqa: BLE001
        return {"errorcode": "EXC", "errmsg": str(e)[:60]}


def summarize(j):
    if j.get("errorcode", 0) != 0:
        return f"失败 errorcode={j.get('errorcode')} {str(j.get('errmsg'))[:50]}"
    t = j.get("tables") or []
    if not t:
        return "空（无 tables）"
    tb = t[0].get("table") or {}
    parts = []
    for k, v in tb.items():
        vals = v if isinstance(v, list) else [v]
        nn = sum(1 for x in vals if x not in (None, "", "--"))
        parts.append(f"{k}:{'有值' if nn else '空'}({nn}/{len(vals)})")
    return "成功 " + "，".join(parts)


print("== 1. 申万一级行业指数历史行情（.SL）")
print("  801010.SL,801780.SL amount/close:", summarize(post("cmd_history_quotation", {"codes": "801010.SL,801780.SL", "indicators": "amount,close", "startdate": st, "enddate": end.isoformat()})))
print("  同花顺行业指数 881101.TI:", summarize(post("cmd_history_quotation", {"codes": "881101.TI", "indicators": "amount,close", "startdate": st, "enddate": end.isoformat()})))
print("  沪深两市 000001.SH,399001.SZ amount:", summarize(post("cmd_history_quotation", {"codes": "000001.SH,399001.SZ", "indicators": "amount", "startdate": st, "enddate": end.isoformat()})))

print("== 2. ETF 份额（date_sequence，候选指标名）")
for ind in ("ths_fund_shares_fund", "ths_fund_share_fund", "ths_fund_total_shares_fund", "ths_total_shares_fund", "ths_etf_shares_fund",
            "ths_fund_scale_fund", "ths_fund_share_total_fund", "ths_floor_shares_fund"):
    j = post("date_sequence", {"codes": "159919.SZ,510300.SH", "startdate": st, "enddate": end.isoformat(), "functionpara": {"Fill": "Blank"},
                               "indipara": [{"indicator": ind, "indiparams": [""]}]})
    print(f"  {ind}:", summarize(j))

print("== 3. A股涨跌家数 / 融资余额（basic_data_service，候选指标名）")
for code in ("000001.SH", "000002.SH"):
    for ind in ("ths_up_num_index", "ths_rise_num_index", "ths_down_num_index", "ths_fall_num_index", "ths_limit_up_num_index",
                "ths_margin_trading_balance_index", "ths_mt_balance_index", "ths_margin_balance_index"):
        j = post("basic_data_service", {"codes": code, "indipara": [{"indicator": ind, "indiparams": [end.isoformat()]}]})
        print(f"  {code} {ind}:", summarize(j))

print("== 4. 港股一致预期（basic_data_service，候选指标名）")
y = str(end.year + 1)
for ind, par in (("ths_eps_forecast_avg_stock", [y]), ("ths_fore_eps_avg_stock", [y]), ("ths_eps_fy1_stock", [end.isoformat()]),
                 ("ths_target_price_avg_stock", [end.isoformat()]), ("ths_rating_avg_stock", [end.isoformat()]),
                 ("ths_fore_np_avg_stock", [y]), ("ths_np_forecast_avg_stock", [y]), ("ths_consensus_eps_stock", [y])):
    j = post("basic_data_service", {"codes": "0700.HK,600519.SH", "indipara": [{"indicator": ind, "indiparams": par}]})
    print(f"  {ind}:", summarize(j))

print("== 5. 问财（smart_stock_picking）")
for q, t in (("沪深300ETF 基金份额", "fund"), ("今日上涨家数 下跌家数", "stock"), ("腾讯控股 一致预期每股收益", "hkstock")):
    j = post("smart_stock_picking", {"searchstring": q, "searchtype": t})
    print(f"  {q}（{t}）:", summarize(j))
