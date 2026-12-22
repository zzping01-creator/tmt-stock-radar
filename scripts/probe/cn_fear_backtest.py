"""中国恐慌温度：新旧两版回测（一次性，分支上跑）。

事先定好（跑之前写死，不按结果改）：
旧版：QVIX、VXFXI、恒生科技 20 日波动、沪深300 20 日波动、USDCNH 水平；等权；三年滚动分位。
新版：QVIX、VXFXI、恒生科技 20 日下行波动、沪深300 20 日下行波动、恒生科技距 52 周高点回撤、
      沪深300 距 52 周高点回撤、上交所两融余额 20 日变化（降得越快越恐慌）各 1 份；
      USDCNH 20 日涨幅（贬值越快越恐慌）固定占 10%。
评估区间 2021-07 起（恒生科技 ETF 历史够算分位之后），两版用同一批日期。
大跌日 = 恒生科技或沪深300 的 20 日涨跌幅落在区间内最低 10%；大涨日 = 任一落在最高 10% 且不是大跌日。
指标：M1 大跌日平均温度（高好）、M2 大涨日平均温度（低好）、M3 大涨日误报率 温度≥70（低好）、
      M4 大跌日命中率 温度≥70（高好）、M5 与过去 20 日涨跌的秩相关（负得多好，带循环性，只参考）、
      M6 温度≥70 与 ≤30 之后 60 日平均涨跌之差（高好，不带循环性）。
判定：M1–M4 至少赢 3 项，且 M6 不比旧版差 2 个百分点以上，才算新版更好。
"""
import json, math, os, sys, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np, pandas as pd
import macro as M

START = "2016-01-01"
EVAL0 = pd.Timestamp("2021-07-01")

def yh(t, alts=()):
    import yfinance as yf
    for x in (t, *alts):
        try:
            s = yf.Ticker(x).history(start=START, auto_adjust=True)["Close"]
            s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
            if len(s) > 500:
                print(f"  {t}: 用 {x}，{len(s)} 天，至 {s.index[-1]:%Y-%m-%d}")
                return s.dropna()
        except Exception as e:
            print(f"  {x} 失败 {type(e).__name__}")
    return None

print("== 数据")
hst = yh("3033.HK"); csi = yh("000300.SS", ("510300.SS", "ASHR")); vxfxi = yh("^VXFXI"); cnh = yh("CNH=X", ("USDCNH=X", "CNY=X"))
import akshare as ak
qvix = None
for fn in ("index_option_50etf_qvix", "index_option_300etf_qvix", "index_option_300index_qvix", "index_option_1000index_qvix"):
    try:
        df = getattr(ak, fn)()
        s = pd.Series(pd.to_numeric(df["close"], errors="coerce").values, index=pd.to_datetime(df["date"])).dropna()
        print(f"  {fn}: {len(s)} 天，至 {s.index[-1]:%Y-%m-%d}")
        if fn == "index_option_50etf_qvix":
            qvix = s
    except Exception as e:
        print(f"  {fn} 失败 {type(e).__name__}")
margin = None
try:
    parts = []
    for y0 in range(2016, 2027, 2):
        df = ak.stock_margin_sse(start_date=f"{y0}0101", end_date=f"{y0 + 1}1231")
        parts.append(pd.Series(pd.to_numeric(df["融资融券余额"], errors="coerce").values, index=pd.to_datetime(df["信用交易日期"].astype(str))))
    margin = pd.concat(parts).sort_index(); margin = margin[~margin.index.duplicated()].dropna()
    print(f"  上交所两融: {len(margin)} 天，{margin.index[0]:%Y-%m-%d} 至 {margin.index[-1]:%Y-%m-%d}")
except Exception as e:
    print("  上交所两融失败", type(e).__name__, str(e)[:80])

def down_vol(px, n=20):
    r = np.log(px).diff()
    return np.sqrt((r.clip(upper=0) ** 2).rolling(n).mean() * 252) * 100

def drawdown(px, n=252):
    return -(px / px.rolling(n, min_periods=60).max() - 1) * 100  # 正数 = 回撤越深

def temp(comps):
    """comps: [(序列, 权重)]，序列越大越恐慌。"""
    P, W = [], []
    for s, w in comps:
        if s is None:
            continue
        s = s.dropna(); s = s[~s.index.duplicated()]
        P.append(M.rolling_pct(s).rename(len(P))); W.append(w)
    X = pd.concat(P, axis=1).sort_index().ffill(limit=5)
    w = pd.Series(W, index=X.columns)
    num = (X * w).sum(axis=1, skipna=True); den = X.notna().mul(w).sum(axis=1)
    out = (num / den).where(X.notna().sum(axis=1) >= max(2, len(P) // 2))
    return out.dropna()

old = temp([(qvix, 1), (vxfxi, 1), (M.realized_vol(hst), 1), (M.realized_vol(csi), 1), (cnh, 1)])
new_core = [(qvix, 1), (vxfxi, 1), (down_vol(hst), 1), (down_vol(csi), 1), (drawdown(hst), 1), (drawdown(csi), 1),
            (-(margin.pct_change(20) * 100) if margin is not None else None, 1)]
n_core = sum(1 for s, _ in new_core if s is not None)
new = temp(new_core + [(cnh.pct_change(20) * 100, n_core / 9)])  # 占 10%：w/(n+w)=0.1

idx = old.index.intersection(new.index)
idx = idx[idx >= EVAL0]
r20 = pd.DataFrame({"hst": hst.pct_change(20) * 100, "csi": csi.pct_change(20) * 100}).reindex(idx, method="ffill")
f60 = pd.DataFrame({"hst": hst.shift(-60) / hst - 1, "csi": csi.shift(-60) / csi - 1}).mean(axis=1).reindex(idx, method="ffill") * 100
sell = (r20["hst"] <= r20["hst"].quantile(0.1)) | (r20["csi"] <= r20["csi"].quantile(0.1))
rally = ((r20["hst"] >= r20["hst"].quantile(0.9)) | (r20["csi"] >= r20["csi"].quantile(0.9))) & ~sell
print(f"== 评估 {idx[0]:%Y-%m-%d} 至 {idx[-1]:%Y-%m-%d}，{len(idx)} 天；大跌日 {int(sell.sum())}，大涨日 {int(rally.sum())}")

def metrics(t):
    t = t.reindex(idx)
    hi, lo = t >= 70, t <= 30
    fv = f60.dropna()
    return {"M1 大跌日均温": round(t[sell].mean(), 1), "M2 大涨日均温": round(t[rally].mean(), 1),
            "M3 大涨误报%": round((t[rally] >= 70).mean() * 100, 1), "M4 大跌命中%": round((t[sell] >= 70).mean() * 100, 1),
            "M5 秩相关": round(t.corr(r20.mean(axis=1), method="spearman"), 2),
            "M6 ≥70减≤30后60日%": round(fv[hi.reindex(fv.index)].mean() - fv[lo.reindex(fv.index)].mean(), 1),
            "≥70 天数": int(hi.sum()), "≤30 天数": int(lo.sum()), "当前": round(t.iloc[-1], 0)}
mo, mn = metrics(old), metrics(new)
for k in mo:
    print(f"  {k}: 旧 {mo[k]}  新 {mn[k]}")
wins = sum([mn["M1 大跌日均温"] > mo["M1 大跌日均温"], mn["M2 大涨日均温"] < mo["M2 大涨日均温"],
            mn["M3 大涨误报%"] < mo["M3 大涨误报%"], mn["M4 大跌命中%"] > mo["M4 大跌命中%"]])
ok6 = mn["M6 ≥70减≤30后60日%"] >= mo["M6 ≥70减≤30后60日%"] - 2
print(f"== 判定：M1–M4 新版赢 {wins} 项；M6 {'通过' if ok6 else '不通过'} → {'新版更好' if wins >= 3 and ok6 else '新版不够好'}")

# 大跌区间（大跌日相隔超过 10 个交易日算新的一段）
ep, cur = [], []
pos = {d: i for i, d in enumerate(idx)}
for d in idx[sell.values]:
    if cur and pos[d] - pos[cur[-1]] > 10:
        ep.append(cur); cur = []
    cur.append(d)
if cur: ep.append(cur)
rows = []
for e in ep:
    a, b = e[0], e[-1]
    rows.append({"起": f"{a:%Y-%m-%d}", "止": f"{b:%Y-%m-%d}", "恒科20日最差": round(r20.loc[a:b, "hst"].min(), 1),
                 "沪深300 20日最差": round(r20.loc[a:b, "csi"].min(), 1),
                 "旧版峰值": round(old.loc[a:b].max(), 0), "新版峰值": round(new.loc[a:b].max(), 0)})
print("== 大跌区间")
for r in rows:
    print("  ", r)
os.makedirs("data/probe", exist_ok=True)
json.dump({"old": mo, "new": mn, "wins": wins, "m6_ok": bool(ok6), "episodes": rows,
           "series": {"d": [f"{d:%Y-%m-%d}" for d in idx], "old": [round(x, 1) for x in old.reindex(idx)], "new": [round(x, 1) for x in new.reindex(idx)],
                      "hst": [round(x, 2) for x in hst.reindex(idx, method="ffill")], "csi": [round(x, 2) for x in csi.reindex(idx, method="ffill")]}},
          open("data/probe/cn_fear_backtest.json", "w"), ensure_ascii=False)
