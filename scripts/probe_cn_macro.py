"""临时探测：中国宏观 出口 / 社融 数据源（只打印日期和数字，都是公开宏观数据）。用完删除。"""
import json, sys, traceback
import pandas as pd
import akshare as ak
from akshare.macro import macro_china_nbs as nb

def sec(t): print(f"\n===== {t}", flush=True)

sec("NBS 目录")
try:
    cfg = nb._KIND_CONFIG["月度数据"]; code = int(cfg["code"]); route = str(cfg["route"])
    root = nb._get_nbs_root_id(code, route)
    top = nb._get_nbs_tree(root, code, route)
    print([n.get("name") for n in top])
    for n in top:
        nm = n.get("name", "")
        if any(k in nm for k in ("金融", "对外", "贸易")):
            kids = nb._get_nbs_tree(n["_id"], code, route)
            print(nm, "->", [k.get("name") for k in kids])
            for k in kids:
                try:
                    ind = nb._get_nbs_indicators(k["_id"], route)
                    print("   ", k.get("name"), ":", [nb._format_nbs_indicator_name(i) for i in ind][:20])
                except Exception as e:
                    print("   ", k.get("name"), "指标失败", e)
except Exception:
    traceback.print_exc()

sec("NBS 货物进出口")
try:
    df = ak.macro_china_nbs_nation(kind="月度数据", path="对外经济 > 货物进出口总额", period="2025-")
    print(df.iloc[:, -14:].to_string())
except Exception:
    traceback.print_exc()

sec("东方财富 海关")
try:
    df = ak.macro_china_customs_trade()
    print(df.head(14)[["月份", "当月出口额-金额", "当月出口额-同比增长", "当月进口额-金额", "当月进口额-同比增长"]].to_string())
except Exception:
    traceback.print_exc()

sec("商务部 社融")
try:
    df = ak.macro_china_social_financing()
    print(df.tail(4)[["月份", "社会融资规模增量", "其中-人民币贷款"]].to_string())
except Exception:
    traceback.print_exc()

sec("东方财富 社融候选 reportName")
import requests
for rn in ("RPT_ECONOMY_SOCIAL_FINANCE", "RPT_ECONOMY_SOCIETY_FINANCE", "RPT_ECONOMY_FINANCING_SCALE",
           "RPT_ECONOMY_SOCIAL_FINANCING", "RPT_ECONOMY_SOCIETYFINANCE", "RPT_ECONOMY_SFS"):
    try:
        r = requests.get("https://datacenter-web.eastmoney.com/api/data/v1/get",
                         params={"reportName": rn, "columns": "ALL", "pageSize": "3", "sortColumns": "REPORT_DATE", "sortTypes": "-1",
                                 "source": "WEB", "client": "WEB"}, timeout=20)
        j = r.json()
        res = j.get("result") or {}
        print(rn, j.get("success"), j.get("message"), (res.get("data") or [None])[0])
    except Exception as e:
        print(rn, "ERR", type(e).__name__)

sec("人民银行官网")
for u in ("http://www.pbc.gov.cn/diaochatongjisi/116219/116319/index.html",
          "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/index.html"):
    try:
        r = requests.get(u, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        print(u, r.status_code, len(r.text))
    except Exception as e:
        print(u, "ERR", type(e).__name__)
