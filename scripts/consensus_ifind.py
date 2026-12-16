#!/usr/bin/env python3
"""同花顺 iFinD 一致预期（年度）：港股用 *_hks 指标，A 股用 *_stock 指标；美股、中概 ADR 没有，继续用 Yahoo。

指标参数是 [财年, 截止日]，截止日可以取历史时点，所以 7 / 30 / 90 天前的一致预期直接取，不用自己攒历史。
iFinD 没有季度一致预期（报告期参数会被忽略，返回年度值），也没有上调 / 下调家数、目标价。
日志只打印数量，不打印数值（仓库公开）。
"""
from datetime import date, timedelta

import ifind

# 字段名 → 指标名主干；后缀按市场加 _hks / _stock
IND = {
    "eps": "ths_fore_eps_mean_consensus",
    "np": "ths_fore_np_mean_consensus",
    "rev": "ths_fore_mob_income_mean_consensus",
    "n": "ths_eps_fore_org_num_consensus",
}
# (输出字段, 指标, 财年偏移 0=FY0 1=FY1, 回看天数)
PLAN = [
    ("eps_fy1", "eps", 1, 0), ("eps_fy1_7d", "eps", 1, 7), ("eps_fy1_30d", "eps", 1, 30), ("eps_fy1_90d", "eps", 1, 90),
    ("eps_fy0", "eps", 0, 0), ("eps_fy0_30d", "eps", 0, 30), ("eps_fy0_90d", "eps", 0, 90),
    ("np_fy1", "np", 1, 0), ("np_fy0", "np", 0, 0),
    ("rev_fy1", "rev", 1, 0), ("rev_fy0", "rev", 0, 0),
    ("n_analysts", "n", 1, 0),
]


def fiscal_years(today=None):
    """与 Yahoo 的 0y / +1y 对齐：年报（3 月底前）出来之前，FY0 仍是上一年。"""
    today = today or date.today()
    fy0 = today.year if today.month >= 4 else today.year - 1
    return fy0, fy0 + 1


def ifind_code(code):
    """0700.HK → 0700.HK；300308.SZ 原样；美股返回 None。"""
    c = str(code).upper()
    if c.endswith(".HK"):
        return c.split(".")[0].lstrip("0").zfill(4) + ".HK"
    if c.endswith((".SZ", ".SH", ".BJ")):
        return c
    return None


def _num(v):
    try:
        f = float(v)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def fetch(codes, today=None, chunk=25):
    """codes：港股 / A 股代码列表。返回 {原代码: {字段: 值}}，取不到的字段不出现。"""
    today = today or date.today()
    fy0, fy1 = fiscal_years(today)
    by_ic = {}
    for c in codes:
        ic = ifind_code(c)
        if ic:
            by_ic[ic] = c
    recs = {}
    groups = {"_hks": [k for k in by_ic if k.endswith(".HK")], "_stock": [k for k in by_ic if not k.endswith(".HK")]}
    for suf, ics in groups.items():
        for i in range(0, len(ics), chunk):
            part = ics[i:i + chunk]
            # 每个（指标, 财年, 时点）单独一次调用：同一指标多组参数放在一次请求里，返回的列名会重复
            for field, ind, off, lb in PLAN:
                name = IND[ind] + suf
                para = [str(fy1 if off else fy0), (today - timedelta(days=lb)).isoformat()]
                try:
                    j = ifind.post("basic_data_service", {"codes": ",".join(part),
                                                          "indipara": [{"indicator": name, "indiparams": para}]})
                except Exception as e:  # noqa: BLE001
                    print(f"  iFinD 一致预期 {field}{suf}: 失败 {str(e)[:60]}")
                    continue
                for t in j.get("tables") or []:
                    ic = t.get("thscode")
                    v = (t.get("table") or {}).get(name)
                    v = v[0] if isinstance(v, list) and v else v
                    x = _num(v)
                    if ic in by_ic and x is not None:
                        recs.setdefault(ic, {})[field] = x
    out = {}
    for ic, rec in recs.items():
        if rec.get("eps_fy1") is None and rec.get("np_fy1") is None:
            continue
        if rec.get("rev_fy1") and rec.get("rev_fy0") and rec["rev_fy0"] > 0:
            rec["rev_growth_fy1"] = (rec["rev_fy1"] / rec["rev_fy0"] - 1) * 100
        rec["fy1"], rec["fy0"] = fy1, fy0
        out[by_ic[ic]] = rec
    return out
