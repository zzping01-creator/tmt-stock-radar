#!/usr/bin/env python3
"""
滚动 IC 跟踪（实盘存档）→ data/ic_track.json

只读 data/factors_history.csv（update.py 每天存的全部因子原始值与层分）和 data/prices/，不联网。
每个存档日 d：各股票从 d 的收盘到之后第 5 / 20 个交易日收盘的涨跌，减去当日股票池平均 = 相对收益；
因子值与相对收益的 Spearman 秩相关 = 当日 IC。汇总：
  - 全部存档期的 IC 均值、IR、胜率、t（按重叠调整：每日采样、h 日收益，t × √(1/h)）
  - 按信号月份的月度 IC（每月一次看变化）
  - 不重叠 IC（每 h 个存档日取一次）
  - Yahoo vs iFinD 一致预期修正：只在两家都有值的股票上比（同一批样本）
结论门槛：20 日 IC 可评估期数 ≥40（约两个月存档 + 20 个交易日等收益）才标"可下结论"。
不改打分，只给调权重 / 选数据源时参考。日志只打印数量。
"""
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
HORIZONS = (5, 20)
MIN_N = 8          # 当日至少 8 只股票有值才算 IC
TARGET = 40        # 20 日 IC 可评估期数达到这个数才算"可下结论"

# 合成分 / 层分：预期方向（+1 = 越高越该跑赢；拥挤度越高越该跑输）
COMBOS = [
    ("score", "综合分", "合成", 1), ("x", "象限横轴（预期分）", "合成", 1), ("y", "象限纵轴（市场确认 + 资金）", "合成", 1),
    ("crowd", "拥挤度（越高越拥挤）", "合成", -1),
    ("L_fundamental", "预期层", "层", 1), ("L_technical", "市场确认层", "层", 1), ("L_flow", "资金面层", "层", 1),
    ("L_crowd", "拥挤度层", "层", -1),
]
LAYER_CN = {"fundamental": "预期", "technical": "市场确认", "flow": "资金面", "crowd": "拥挤度"}
EXTRA = {  # factors_history 里存档但不在 factor_defs 的列
    "ifd_eps_rev_30d": ("iFinD EPS 30天修正", "iFinD", 1), "ifd_eps_rev_90d": ("iFinD EPS 90天修正", "iFinD", 1),
    "ifd_rev_growth": ("iFinD 下一财年收入增速", "iFinD", 1), "ifd_n": ("iFinD 覆盖家数", "iFinD", None),
    "max_ret_20d": ("20日最大单日涨幅", "参考项", None), "idio_vol": ("60日特质波动", "参考项", None),
    "beta_120": ("120日 beta", "参考项", None), "pe_fy1": ("下一财年 PE", "参考项", None), "boll": ("布林位置", "参考项", None),
}
# Yahoo vs iFinD：同口径的两个因子（只在两家都有值的样本上比）
COMBO_KEYS = {c[0] for c in COMBOS}
PAIRS = [("eps_rev_30d", "ifd_eps_rev_30d", "EPS 30天修正"), ("eps_rev_90d", "ifd_eps_rev_90d", "EPS 90天修正"),
         ("growth_fy1", "ifd_rev_growth", "下一财年收入增速")]


def spearman(a, b):
    s = pd.concat([pd.Series(a).reset_index(drop=True), pd.Series(b).reset_index(drop=True)], axis=1).dropna()
    if len(s) < MIN_N or s.iloc[:, 0].nunique() < 3:
        return None
    v = s.iloc[:, 0].rank().corr(s.iloc[:, 1].rank())
    return None if v is None or math.isnan(v) else float(v)


def stats(xs, h):
    x = [v for v in xs if v is not None]
    if not x:
        return {"n": 0}
    m = float(np.mean(x))
    out = {"n": len(x), "mean": round(m, 3), "hit": round(float(np.mean([v > 0 for v in x])) * 100)}
    if len(x) >= 5:
        sd = float(np.std(x, ddof=1)) or 1e-9
        out["ir"] = round(m / sd, 2)
        # 每日采样、h 日收益：相邻样本重叠，有效样本约 n / h
        out["t"] = round(m / sd * math.sqrt(max(len(x) / h, 1)), 2)
    return out


def load_px(code):
    for name in (f"{code}.csv", f"ETF_{code}.csv"):
        p = DATA / "prices" / name
        if p.exists():
            try:
                df = pd.read_csv(p, parse_dates=["date"])
                return df.set_index("date")["close"].dropna().sort_index()
            except Exception:  # noqa: BLE001
                return None
    return None


def build(cfg):
    fp = DATA / "factors_history.csv"
    if not fp.exists():
        print("滚动 IC：没有 factors_history.csv")
        return
    F = pd.read_csv(fp)
    F["date"] = pd.to_datetime(F["date"])
    tcfg = cfg.get("ic_track", {}) or {}
    start = pd.Timestamp(str(tcfg.get("start", "2026-12-16")))  # 合成分 / 层分从新方案上线日起算
    latest = json.loads((DATA / "latest.json").read_text(encoding="utf-8")) if (DATA / "latest.json").exists() else {}
    fdefs = latest.get("factor_defs") or []

    # ---- 前瞻相对收益 ----
    px = {c: load_px(c) for c in F["code"].unique()}
    fwd = {h: [] for h in HORIZONS}
    last_px = None
    for _, r in F[["date", "code"]].iterrows():
        s = px.get(r["code"])
        for h in HORIZONS:
            v = None
            if s is not None and len(s):
                i = s.index.searchsorted(r["date"], side="right") - 1  # ≤ d 的最后收盘
                if i >= 0 and i + h < len(s):
                    v = float(s.iloc[i + h] / s.iloc[i] - 1) * 100
            fwd[h].append(v)
        if s is not None and len(s):
            last_px = max(last_px, s.index[-1]) if last_px is not None else s.index[-1]
    for h in HORIZONS:
        F[f"r{h}"] = pd.to_numeric(pd.Series(fwd[h], index=F.index), errors="coerce")
        F[f"rel{h}"] = F[f"r{h}"] - F.groupby("date")[f"r{h}"].transform("mean")

    dates = sorted(F["date"].unique())
    G = {d: g for d, g in F.groupby("date")}

    # ---- 因子清单 ----
    items = [(k, lab, kind, d) for k, lab, kind, d in COMBOS]
    for f in fdefs:
        lay = f["layer"]
        exp = None if f.get("ref") else (-1 if lay == "crowd" else f.get("dir", 1))
        items.append((f["key"], f["label"], "参考项" if f.get("ref") else LAYER_CN.get(lay, lay), exp))
    for k, (lab, kind, d) in EXTRA.items():
        items.append((k, lab, kind, d))

    def daily_ic(key, h, mask=None):
        out = []
        for d in dates:
            g = G[d]
            if key in COMBO_KEYS and d < start:
                out.append((d, None))
                continue
            if mask is not None:
                g = g[mask(g)]
            out.append((d, spearman(g[key], g[f"rel{h}"]) if key in g else None))
        return out

    rows, series = [], {}
    for key, lab, kind, exp in items:
        if key not in F or F[key].notna().sum() == 0:
            continue
        row = {"key": key, "label": lab, "kind": kind, "exp": exp,
               "cover": round(float(F.loc[F["date"] == dates[-1], key].notna().mean()) * 100) if dates else 0}
        for h in HORIZONS:
            ic = daily_ic(key, h)
            vals = [v for _, v in ic]
            row[f"ic{h}"] = stats(vals, h)
            nov = [v for _, v in ic if v is not None][::h]
            row[f"nov{h}"] = stats(nov, 1)
            mon = {}
            for d, v in ic:
                if v is not None:
                    mon.setdefault(pd.Timestamp(d).strftime("%Y-%m"), []).append(v)
            row[f"m{h}"] = {m: round(float(np.mean(v)), 3) for m, v in sorted(mon.items())}
            if h == 20 or key in ("score", "x", "y", "L_fundamental", "L_technical", "L_flow"):
                series.setdefault(key, {})[f"ic{h}"] = [None if v is None else round(v, 3) for _, v in ic]
        rows.append(row)

    # ---- Yahoo vs iFinD ----
    cmp_ = []
    for a, b, lab in PAIRS:
        if a not in F or b not in F:
            continue
        both = F[a].notna() & F[b].notna()
        sub = F[both]
        ent = {"label": lab, "yahoo": a, "ifind": b, "n_obs": int(both.sum()),
               "n_stocks": int(sub["code"].nunique()) if len(sub) else 0}
        # 两家截面排名的一致程度、方向一致占比
        rc = [spearman(g[a], g[b]) for _, g in sub.groupby("date")]
        rc = [x for x in rc if x is not None]
        ent["rank_corr"] = round(float(np.mean(rc)), 2) if rc else None
        sg = sub[(sub[a] != 0) & (sub[b] != 0)]
        ent["same_sign"] = round(float((np.sign(sg[a]) == np.sign(sg[b])).mean()) * 100) if len(sg) else None
        for h in HORIZONS:
            for src, k in (("y", a), ("i", b)):
                ic = []
                for d in dates:
                    g = G[d]
                    g = g[g[a].notna() & g[b].notna()]
                    ic.append(spearman(g[k], g[f"rel{h}"]))
                ent[f"{src}{h}"] = stats(ic, h)
        cmp_.append(ent)

    # ---- 进度 ----
    n20 = max((r["ic20"]["n"] for r in rows if r["key"] == "score"), default=0)
    n5 = max((r["ic5"]["n"] for r in rows if r["key"] == "score"), default=0)
    n_fund20 = max((r["ic20"]["n"] for r in rows if r["key"] == "L_fundamental"), default=0)
    first = pd.Timestamp(dates[0]) if dates else None
    # 预计：从新方案上线起算 TARGET 个存档交易日 + 20 个交易日等收益
    s0 = max(first, start) if first is not None else start
    eta = (s0 + pd.offsets.BDay(TARGET + 20)).strftime("%Y-%m-%d")
    out = {
        "generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"),
        "first": first.strftime("%Y-%m-%d") if first is not None else None,
        "last": pd.Timestamp(dates[-1]).strftime("%Y-%m-%d") if dates else None,
        "last_px": last_px.strftime("%Y-%m-%d") if last_px is not None else None,
        "start": start.strftime("%Y-%m-%d"),
        "n_days": len(dates), "n_stocks": int(F["code"].nunique()),
        "n_eval5": n5, "n_eval20": n20, "n_fund20": n_fund20, "target": TARGET,
        "ready": n_fund20 >= TARGET, "eta": eta,
        "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in dates],
        "rows": rows, "series": series, "compare": cmp_,
    }
    (DATA / "ic_track.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"滚动 IC：存档 {len(dates)} 天、{out['n_stocks']} 只；可评估 5 日 {n5} 期、20 日 {n20} 期（预期层 {n_fund20}）；因子 {len(rows)} 个")


if __name__ == "__main__":
    build(yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")))
