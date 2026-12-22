#!/usr/bin/env python3
"""技术面以周线为主：自选股周 K、周线状态、日周冲突、关键价位。

输出（只展示，不进打分，2026-12-22 用户定）：
  data/weekly.json            每只股票的周线状态、日线时机、支撑 / 阻力、状态改变位
  data/weekly/<代码>.json      个股页周 K 图用的 OHLCV（约 6 年，页面最多显示 5 年）

口径：
  周线 = Yahoo 日线（拆股复权、不含股息，和页面收盘价一致）按周合成；状态只看已收完的周。
  上升 = 周收盘在 30 周线上方且 30 周线比 4 周前高；下降 = 两项都相反；其余为震荡。
  日线时机 = 收盘相对 20 日线、MACD(12,26,9) 的 DIF 相对 DEA：两项都强 / 都弱 / 不一致。
  支撑 / 阻力 = 近 3 年周线波段高低点（前后各 3 周内最高 / 最低），相距 3% 以内合并，取离现价最近的。

用法：python scripts/weekly.py            联网取数
      python scripts/weekly.py --src x.csv  用本地日线（列 date,code,Open,High,Low,Close,Volume）
"""
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "weekly"
HKT = ZoneInfo("Asia/Hong_Kong")
MA_S, MA_L = 10, 30     # 周均线
SLOPE = 4               # 30 周线和几周前比
PIVOT = 3               # 波段高低点：前后各几周
MERGE = 0.03            # 相距多少以内算同一个价位
KEEP_WEEKS = 320


def load_yahoo(codes):
    import yfinance as yf

    out = {}
    for _ in range(2):
        miss = [c for c in codes if c not in out]
        if not miss:
            break
        df = yf.download(miss, period="7y", interval="1d", auto_adjust=False, progress=False, group_by="ticker")
        for c in miss:
            try:
                d = df[c][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
            except KeyError:
                continue
            if len(d):
                d.index = pd.to_datetime(d.index).tz_localize(None)
                out[c] = d
    return out


def load_csv(path):
    df = pd.read_csv(path, parse_dates=["date"]).set_index("date")
    return {c: g[["Open", "High", "Low", "Close", "Volume"]] for c, g in df.groupby("code")}


def to_weekly(d):
    w = d.resample("W-FRI").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return w.dropna(subset=["Close"])


def week_done(friday, code, now=None):
    """这一周是否已收完：当地时间过了周五收盘（留 20 分钟）。"""
    tz, hh, mm = (ZoneInfo("Asia/Hong_Kong"), 16, 30) if code.endswith(".HK") else (ZoneInfo("America/New_York"), 16, 20)
    end = datetime(friday.year, friday.month, friday.day, hh, mm, tzinfo=tz)
    return (now or datetime.now(tz)) >= end


def ema(x, n):
    return x.ewm(span=n, adjust=False).mean()


def states(w):
    """每周的状态：1 上升、-1 下降、0 震荡；30 周线和斜率不够历史时为空。"""
    c = w["Close"]
    ma = c.rolling(MA_L).mean()
    prev = ma.shift(SLOPE)
    s = pd.Series(np.where((c > ma) & (ma > prev), 1, np.where((c < ma) & (ma < prev), -1, 0)), index=c.index, dtype=float)
    return s.where(prev.notna()), ma


def pivots(w):
    """已确认的波段高低点 [(价位, 日期, 'H'/'L')]。"""
    h, lo, out = w["High"].values, w["Low"].values, []
    for i in range(PIVOT, len(w) - PIVOT):
        if h[i] == h[i - PIVOT:i + PIVOT + 1].max():
            out.append((float(h[i]), w.index[i], "H"))
        if lo[i] == lo[i - PIVOT:i + PIVOT + 1].min():
            out.append((float(lo[i]), w.index[i], "L"))
    return out


def levels(w, price):
    """离现价最近的支撑和阻力：{p, n（触及次数）, last（最近一次）}。"""
    zones = []
    for p, dt, _ in sorted(pivots(w.iloc[-156:])):
        if zones and p / zones[-1]["ps"][0] - 1 <= MERGE:
            zones[-1]["ps"].append(p)
            zones[-1]["ds"].append(dt)
        else:
            zones.append({"ps": [p], "ds": [dt]})
    zs = [{"p": float(np.mean(z["ps"])), "n": len(z["ps"]), "last": max(z["ds"]).strftime("%Y-%m-%d")} for z in zones]
    sup = [z for z in zs if z["p"] < price * 0.99]
    res = [z for z in zs if z["p"] > price * 1.01]
    return (sup[-1] if sup else None), (res[0] if res else None)


def daily_timing(c):
    if len(c) < 40:
        return None
    m20 = c.rolling(20).mean().iloc[-1]
    dif = ema(c, 12) - ema(c, 26)
    a, b = bool(c.iloc[-1] > m20), bool(dif.iloc[-1] > ema(dif, 9).iloc[-1])
    return {"k": 1 if a and b else (-1 if not a and not b else 0), "above20": a, "macd_up": b, "ma20": float(m20)}


def combine(ws, dk):
    """周线 × 日线 → (文字, 是否相反)"""
    if dk is None:
        return "", False
    if ws == 1:
        return {1: ("日线同向", False), 0: ("日线不明", False), -1: ("日线回调", True)}[dk]
    if ws == -1:
        return {1: ("日线反弹", True), 0: ("日线不明", False), -1: ("日线同向", False)}[dk]
    return {1: ("日线偏强", False), 0: ("日线不明", False), -1: ("日线偏弱", False)}[dk]


def analyse(code, d, now=None):
    w = to_weekly(d)
    done = w if week_done(w.index[-1], code, now) else w.iloc[:-1]
    price = float(d["Close"].iloc[-1])
    out = {"as_of": d.index[-1].strftime("%Y-%m-%d"), "price": price, "n_weeks": len(done),
           "week_end": done.index[-1].strftime("%Y-%m-%d") if len(done) else None}
    s, ma = states(done)
    if not len(done) or math.isnan(s.iloc[-1]):
        out["state"] = None
        out["why"] = f"上市以来只有 {len(done)} 周，不足 {MA_L + SLOPE} 周"
    else:
        cur = int(s.iloc[-1])
        run = 0
        for x in s.values[::-1]:
            if x != cur:
                break
            run += 1
        c = done["Close"]
        out.update(state=cur, weeks=run, ma30=float(ma.iloc[-1]), dist30=float((c.iloc[-1] / ma.iloc[-1] - 1) * 100),
                   ma30_chg4=float((ma.iloc[-1] / ma.iloc[-1 - SLOPE] - 1) * 100), week_close=float(c.iloc[-1]))
        prev = s.iloc[:-run].dropna()
        out["prev"] = int(prev.iloc[-1]) if len(prev) else None
        dif = ema(c, 12) - ema(c, 26)
        dea = ema(dif, 9)
        out["macd_up"], out["macd_pos"] = bool(dif.iloc[-1] > dea.iloc[-1]), bool(dif.iloc[-1] > 0)
        v = done["Volume"]
        if len(v) > 10 and v.iloc[-11:-1].mean() > 0:
            out["vol_x"] = float(v.iloc[-1] / v.iloc[-11:-1].mean())
    out["daily"] = daily_timing(d["Close"])
    if out.get("state") is not None:
        out["combo"], out["conflict"] = combine(out["state"], (out["daily"] or {}).get("k"))
    out["support"], out["resist"] = levels(done, price)
    return out, w


def rnd(x, k=4):
    if isinstance(x, float):
        return None if math.isnan(x) else round(x, k)
    if isinstance(x, dict):
        return {a: rnd(b, k) for a, b in x.items()}
    return x


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    codes = [s["code"] for s in cfg["stocks"]]
    px = load_csv(sys.argv[sys.argv.index("--src") + 1]) if "--src" in sys.argv else load_yahoo(codes)
    OUT.mkdir(parents=True, exist_ok=True)
    path = DATA / "weekly.json"
    old = json.loads(path.read_text(encoding="utf-8")).get("stocks", {}) if path.exists() else {}
    stocks, fail = {}, 0
    for c in codes:
        d = px.get(c)
        if d is None or not len(d):
            fail += 1
            if c in old:        # 这次没取到就沿用上次，as_of 会显示旧日期
                stocks[c] = old[c]
            continue
        r, w = analyse(c, d)
        stocks[c] = rnd(r)
        w = w.iloc[-KEEP_WEEKS:]
        js = {"code": c, "partial": bool(r["week_end"] != w.index[-1].strftime("%Y-%m-%d")),
              "d": [x.strftime("%Y-%m-%d") for x in w.index]}
        for k, col in (("o", "Open"), ("h", "High"), ("l", "Low"), ("c", "Close")):
            js[k] = [None if math.isnan(x) else round(float(x), 3) for x in w[col]]
        js["v"] = [int(x) for x in w["Volume"].fillna(0)]
        (OUT / f"{c}.json").write_text(json.dumps(js, separators=(",", ":")), encoding="utf-8")
    if not stocks:
        raise SystemExit("周线：一只都没取到，保留旧文件")
    path.write_text(json.dumps({"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "stocks": stocks},
                               ensure_ascii=False, indent=0), encoding="utf-8")
    n = {k: sum(1 for x in stocks.values() if x.get("state") == k) for k in (1, 0, -1)}
    print(f"周线：{len(stocks)} 只（没取到 {fail}）；上升 {n[1]} / 震荡 {n[0]} / 下降 {n[-1]}")


if __name__ == "__main__":
    main()
