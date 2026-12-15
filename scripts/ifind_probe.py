#!/usr/bin/env python3
"""iFinD 接口探测（第二轮）：融资余额、港股通持股、基金持仓。只打印"有值 / 空 / 错误码"和列名，不打印数值。"""
import json
import os
from datetime import date, timedelta

import requests

BASE = "https://quantapi.51ifind.com/api/v1"
acc = requests.post(f"{BASE}/get_access_token", headers={"Content-Type": "application/json",
                    "refresh_token": os.environ["IFIND_REFRESH_TOKEN"].strip()}, timeout=30).json()["data"]["access_token"]
H = {"Content-Type": "application/json", "access_token": acc}
end = date.today()
d1 = end - timedelta(days=1)
while d1.weekday() >= 5:
    d1 -= timedelta(days=1)
st = (end - timedelta(days=12)).isoformat()


def post(ep, body):
    try:
        return requests.post(f"{BASE}/{ep}", headers=H, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=60).json()
    except Exception as e:  # noqa: BLE001
        return {"errorcode": "EXC", "errmsg": str(e)[:60]}


def summarize(j, cols=False):
    if j.get("errorcode", 0) != 0:
        return f"失败 {j.get('errorcode')} {str(j.get('errmsg'))[:40]}"
    t = j.get("tables") or []
    if not t:
        return "空"
    tb = t[0].get("table") or {}
    parts = []
    for k, v in tb.items():
        vals = v if isinstance(v, list) else [v]
        nn = sum(1 for x in vals if x not in (None, "", "--"))
        parts.append(f"{k}:{nn}/{len(vals)}")
    return f"成功（{len(t)} 个代码）" + "，".join(parts[:12])


def bd(code, ind, par):
    return summarize(post("basic_data_service", {"codes": code, "indipara": [{"indicator": ind, "indiparams": par}]}))


def ds(code, ind, par=None):
    return summarize(post("date_sequence", {"codes": code, "startdate": st, "enddate": end.isoformat(), "functionpara": {"Fill": "Blank"},
                                            "indipara": [{"indicator": ind, "indiparams": par or [""]}]}))


print("== 1. 融资余额")
for code in ("000001.SH", "399001.SZ", "000002.SH"):
    print(f"  {code} basic T-1:", bd(code, "ths_margin_trading_balance_index", [d1.isoformat()]))
    print(f"  {code} 序列:", ds(code, "ths_margin_trading_balance_index"))
for ind in ("ths_mt_balance_sh_index", "ths_margin_trading_sell_balance_index", "ths_margin_trade_balance_index", "ths_short_selling_balance_index"):
    print(f"  000001.SH {ind} 序列:", ds("000001.SH", ind))

print("== 2. 港股通持股（候选指标名，序列）")
for ind in ("ths_hk_connect_hold_shares_stock", "ths_hksc_hold_shares_stock", "ths_shsc_hold_shares_stock", "ths_sh_hk_hold_shares_stock",
            "ths_hkconnect_hold_num_stock", "ths_mutual_market_hold_shares_stock", "ths_ggt_hold_shares_stock", "ths_ggt_hold_ratio_stock",
            "ths_hk_connect_hold_ratio_stock", "ths_southbound_hold_shares_stock", "ths_stock_connect_hold_shares_stock",
            "ths_hk_stock_connect_hold_shares_stock", "ths_hk_stock_connect_hold_ratio_stock"):
    print(f"  0700.HK {ind}:", ds("0700.HK", ind))

print("== 3. 基金持仓（候选指标名）")
q = "2026-09-30"
for ind, par in (("ths_top_ten_stock_code_fund", [q, "1"]), ("ths_heavy_holding_stock_code_fund", [q, "1"]), ("ths_top10_stock_code_fund", [q, "1"]),
                 ("ths_stock_hold_code_fund", [q, "1"]), ("ths_hold_stock_code_fund", [q, "1"]), ("ths_top_stock_code_fund", [q, "1"]),
                 ("ths_fund_shares_fund", [q]), ("ths_fund_scale_fund", [q]), ("ths_fund_manager_current_fund", [""]),
                 ("ths_stock_mv_to_nav_fund", [q]), ("ths_hk_stock_mv_to_nav_fund", [q])):
    print(f"  005827.OF {ind}:", bd("005827.OF", ind, par))

print("== 4. 问财（smart_stock_picking）")
for qs, t in (("腾讯控股 港股通持股比例", "hkstock"), ("港股通持股比例 港股通持股数量", "hkstock"), ("南向资金净买入", "hkstock"),
              ("易方达蓝筹精选 前十大重仓股", "fund"), ("基金重仓股 2026年三季报", "fund"), ("融资余额", "stock")):
    print(f"  {qs}（{t}）:", summarize(post("smart_stock_picking", {"searchstring": qs, "searchtype": t})))
