#!/usr/bin/env python3
"""同花顺 iFinD HTTP 接口的小封装。refresh_token 只从环境变量 IFIND_REFRESH_TOKEN 读取（GitHub Secrets）。"""
import json
import os
import time

import pandas as pd
import requests

BASE = "https://quantapi.51ifind.com/api/v1"
_TOKEN = {"v": None, "t": 0}
STATS = {"calls": 0, "cells": 0}


def enabled():
    return bool(os.environ.get("IFIND_REFRESH_TOKEN", "").strip())


def token():
    if _TOKEN["v"] and time.time() - _TOKEN["t"] < 3600:
        return _TOKEN["v"]
    r = requests.post(f"{BASE}/get_access_token",
                      headers={"Content-Type": "application/json", "refresh_token": os.environ["IFIND_REFRESH_TOKEN"].strip()}, timeout=30)
    v = (r.json().get("data") or {}).get("access_token")
    if not v:
        raise RuntimeError("iFinD 换取访问凭证失败")
    _TOKEN.update(v=v, t=time.time())
    return v


def post(ep, body, tries=2):
    for i in range(tries):
        STATS["calls"] += 1
        r = requests.post(f"{BASE}/{ep}", headers={"Content-Type": "application/json", "access_token": token()},
                          data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=60)
        j = r.json()
        if j.get("errorcode", 0) == 0:
            return j
        if i + 1 < tries:
            time.sleep(2)
    raise RuntimeError(f"iFinD {ep} errorcode={j.get('errorcode')}")


def _long(j, value_cols=None):
    rows = []
    for t in j.get("tables") or []:
        code = t.get("thscode")
        times = t.get("time") or []
        tb = t.get("table") or {}
        for i, d in enumerate(times):
            row = {"code": code, "date": str(d)[:10]}
            for k, v in tb.items():
                row[k] = v[i] if isinstance(v, list) and i < len(v) else None
            rows.append(row)
    STATS["cells"] += sum(len(r) - 2 for r in rows)
    return pd.DataFrame(rows)


def history(codes, indicators, start, end, chunk=20):
    """日线行情：codes 列表，indicators 如 "close,amount"。返回 long 表 [code, date, 指标...]。"""
    out = []
    for i in range(0, len(codes), chunk):
        j = post("cmd_history_quotation", {"codes": ",".join(codes[i:i + chunk]), "indicators": indicators,
                                            "startdate": str(start), "enddate": str(end)})
        out.append(_long(j))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def series(codes, indicator, start, end, params=None, chunk=30):
    """日期序列（基础指标按日）：如 ths_fund_shares_fund。"""
    out = []
    for i in range(0, len(codes), chunk):
        j = post("date_sequence", {"codes": ",".join(codes[i:i + chunk]), "startdate": str(start), "enddate": str(end),
                                    "functionpara": {"Fill": "Blank"},
                                    "indipara": [{"indicator": indicator, "indiparams": params or [""]}]})
        out.append(_long(j))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()
