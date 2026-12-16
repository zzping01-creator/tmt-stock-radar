#!/usr/bin/env python3
"""回测：Alpha派 关注度变化 / 标题与点评情绪 → 未来收益（截面 Spearman IC）。读 data/mkt/ap_hist.json、data/prices。"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
H = json.loads((ROOT / "data/mkt/ap_hist.json").read_text())
sys.path.insert(0, str(ROOT / "scripts"))
from ap_hist import POS, NEG  # noqa: E402

RX_EARN = re.compile(r"业绩|财报|季报|年报|中报|半年报|季度|[1-4]Q\d{2}|Q[1-4]|FY\d{2}|1H|2H|results|earnings|quarter|guidance|点评.*(季|年)", re.I)


def tone(t):
    t = (t or "").lower()
    return sum(t.count(w.lower()) for w in POS), sum(t.count(w.lower()) for w in NEG)


# ---- 事件表
rows = []
earn = {}
for code, rec in H["stocks"].items():
    for kind in ("reports", "comments", "meetings"):
        for it in rec[kind]:
            if not it.get("d"):
                continue
            d = pd.Timestamp(it["d"][:10])
            p, n = tone(it.get("t"))
            p += it.get("cp", 0)
            n += it.get("cn", 0)
            isearn = bool(RX_EARN.search(it.get("t") or "")) or ("业绩会" in (it.get("ty") or ""))
            if kind == "meetings" and "业绩会" in (it.get("ty") or ""):
                earn.setdefault(code, set()).add(d)
            rows.append(dict(code=code, d=d, kind=kind, earn=isearn, p=p, n=n, inst=it.get("i") or "",
                             multi=(it.get("n") or 1) > 3, sc=it.get("sc", "")))
ev = pd.DataFrame(rows)
# 业绩日：Alpha派 业绩会 + earnings_history
eh = json.loads((ROOT / "data/earnings_history.json").read_text())
for code, q in eh.items():
    for v in q.values():
        if v.get("date"):
            earn.setdefault(code, set()).add(pd.Timestamp(v["date"]))
# 业绩会同一季度可能多场（港 / 美），按 30 天合并
for c in earn:
    s = sorted(earn[c])
    keep = []
    for x in s:
        if not keep or (x - keep[-1]).days > 30:
            keep.append(x)
    earn[c] = keep

# ---- 价格
codes = sorted(H["stocks"])
px = {}
for c in codes:
    f = ROOT / "data/prices" / f"{c}.csv"
    df = pd.read_csv(f, parse_dates=["date"]).set_index("date")["close"]
    px[c] = df
P = pd.DataFrame(px).sort_index().ffill()
dates = P.index[(P.index >= pd.Timestamp(H["meta"]["start"]) + pd.Timedelta(days=120))]
dates = dates[::5]  # 每周一个截面


def window_count(sub, t, a, b):
    m = (sub.d > t - pd.Timedelta(days=a)) & (sub.d <= t - pd.Timedelta(days=b))
    return sub[m]


def near_earn(c, t, pre=10, post=21):
    return any(-pre <= (t - e).days <= post for e in earn.get(c, []))


feat = []
for t in dates:
    for c in codes:
        sub = ev[ev.code == c]
        r = {"date": t, "code": c, "earnwin": near_earn(c, t)}
        for name, s in (("all", sub), ("noearn", sub[~sub.earn]), ("rep", sub[(sub.kind == "reports") & ~sub.earn]),
                        ("com", sub[(sub.kind == "comments") & ~sub.earn]), ("meet", sub[(sub.kind == "meetings") & ~sub.earn]),
                        ("single", sub[~sub.earn & ~sub.multi])):
            rec_ = len(window_count(s, t, 14, 0))
            base = len(window_count(s, t, 98, 14)) / 6.0  # 前 12 周每两周均值
            r[f"attn_{name}"] = np.log((rec_ + 1) / (base + 1))
            if name == "noearn":
                r["inst_chg"] = np.log((window_count(s, t, 14, 0).inst.nunique() + 1) /
                                       (window_count(s, t, 98, 14).inst.nunique() / 6.0 + 1))
                r["n14"] = rec_
        w = window_count(sub, t, 28, 0)
        w0 = window_count(sub, t, 112, 28)
        def net(x):
            return (x.p.sum() - x.n.sum()) / (x.p.sum() + x.n.sum() + 1)
        r["tone_lvl"] = net(w)
        r["tone_chg"] = net(w) - net(w0)
        wn = w[~w.earn]; w0n = w0[~w0.earn]
        r["tone_chg_ne"] = net(wn) - net(w0n)
        feat.append(r)
F = pd.DataFrame(feat)

# 未来收益 + 控制变量
for h in (5, 20, 60):
    fr = P.shift(-h) / P - 1
    F[f"fwd{h}"] = [fr.at[t, c] if t in fr.index else np.nan for t, c in zip(F.date, F.code)]
mom = P / P.shift(20) - 1
vol = P.pct_change().rolling(60).std()
F["mom20"] = [mom.at[t, c] for t, c in zip(F.date, F.code)]
F["vol60"] = [vol.at[t, c] for t, c in zip(F.date, F.code)]

FACT = ["attn_all", "attn_noearn", "attn_rep", "attn_com", "attn_meet", "attn_single", "inst_chg",
        "tone_lvl", "tone_chg", "tone_chg_ne"]


def ic_table(df, label):
    out = []
    for f in FACT:
        for h in (5, 20, 60):
            ics = []
            for t, g in df.groupby("date"):
                g = g[[f, f"fwd{h}"]].dropna()
                if len(g) >= 8 and g[f].nunique() > 2:
                    ics.append((t, g[f].rank().corr(g[f"fwd{h}"].rank())))
            if not ics:
                continue
            s = pd.Series(dict(ics))
            step = max(1, h // 5)
            nov = s.iloc[::step]
            half = len(s) // 2
            out.append(dict(sample=label, factor=f, h=h, n=len(s), ic=s.mean(), t_nov=nov.mean() / (nov.std() / np.sqrt(len(nov))) if len(nov) > 2 else np.nan,
                            hit=(s > 0).mean(), ic_h1=s.iloc[:half].mean(), ic_h2=s.iloc[half:].mean()))
    return pd.DataFrame(out)


res = pd.concat([ic_table(F, "全部"), ic_table(F[~F.earnwin], "剔除业绩窗口")])
pd.set_option("display.width", 200)
print(res.round(3).to_string(index=False))
print("\n与动量 / 波动的截面相关（均值）")
for f in FACT:
    cs = F.groupby("date").apply(lambda g: pd.Series({"mom20": g[f].rank().corr(g.mom20.rank()), "vol60": g[f].rank().corr(g.vol60.rank())}))
    print(f, cs.mean().round(2).to_dict())
print("\n截面数", F.date.nunique(), "业绩窗口占比", round(F.earnwin.mean(), 2))
F.to_csv("/tmp/ap_feat.csv", index=False)
