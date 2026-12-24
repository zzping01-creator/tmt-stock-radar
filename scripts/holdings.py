#!/usr/bin/env python3
"""
机构持仓
  13F：美国 SEC EDGAR 13F-HR 申报（知名对冲基金 / 长线机构）→ data/13f.json、data/13f_stocks.json
  公募基金：天天基金季报前十大重仓（A股规模前 300 的主动权益基金 + 港股重仓≥20% 的基金）→ data/funds.json、data/funds_stocks.json

  原始持仓缓存：data/13f/<cik>.csv.gz、data/funds/holdings.csv.gz（只在有新申报时变化）
  公开日志只打印数量。
"""
import gzip
import io
import json
import math
import re
import sys
import time
import traceback
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
OFFLINE = "--offline" in sys.argv
WARN = []
SEC_UA = {"User-Agent": "ZZ Research zzping01-creator@users.noreply.github.com", "Accept-Encoding": "gzip, deflate"}
WEB_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"}


def warn(m):
    print("WARN:", m, flush=True)
    WARN.append(m)


def now_str():
    return datetime.now(HKT).strftime("%Y-%m-%d %H:%M")


def num(x):
    try:
        v = float(x)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def r(x, d=2):
    v = num(x)
    return None if v is None else round(v, d)


def write_json(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str), encoding="utf-8")
    print(f"  写出 data/{name}（{(DATA / name).stat().st_size // 1024} KB）", flush=True)


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def qlabel(d):
    d = pd.Timestamp(d)
    return f"{d.year}Q{(d.month - 1) // 3 + 1}"


# ============================================================ 行业（GICS 一级）映射
GICS = ["信息技术", "通信服务", "可选消费", "必需消费", "医疗保健", "金融", "工业", "原材料", "能源", "公用事业", "房地产"]
SW_TO_GICS = {"农林牧渔": "必需消费", "基础化工": "原材料", "钢铁": "原材料", "有色金属": "原材料", "电子": "信息技术",
              "家用电器": "可选消费", "食品饮料": "必需消费", "纺织服饰": "可选消费", "轻工制造": "可选消费", "医药生物": "医疗保健",
              "公用事业": "公用事业", "交通运输": "工业", "房地产": "房地产", "商贸零售": "可选消费", "社会服务": "可选消费",
              "综合": "工业", "建筑材料": "原材料", "建筑装饰": "工业", "电力设备": "工业", "国防军工": "工业",
              "计算机": "信息技术", "传媒": "通信服务", "通信": "信息技术", "银行": "金融", "非银金融": "金融",
              "汽车": "可选消费", "机械设备": "工业", "煤炭": "能源", "石油石化": "能源", "环保": "工业", "美容护理": "必需消费"}
HK_TO_GICS = {"药品及生物科技": "医疗保健", "工业工程": "工业", "软件服务": "信息技术", "地产": "房地产", "资讯科技器材": "信息技术",
              "食物饮品": "必需消费", "公用事业": "公用事业", "工用运输": "工业", "其他金融": "金融", "其他医疗保健": "医疗保健",
              "半导体": "信息技术", "旅游及消闲设施": "可选消费", "银行": "金融", "汽车": "可选消费", "一般金属及矿石": "原材料",
              "媒体及娱乐": "通信服务", "家庭电器及用品": "可选消费", "纺织及服饰": "可选消费", "专业零售": "可选消费",
              "保险": "金融", "建筑": "工业", "原材料": "原材料", "石油及天然气": "能源", "电讯": "通信服务",
              "黄金及贵金属": "原材料", "煤炭": "能源", "综合企业": "工业", "消费者主要零售商": "必需消费", "支援服务": "工业",
              "农业产品": "必需消费", "工用支援": "工业"}
# 中国互联网龙头按 GICS 口径覆盖（东方财富港股行业把它们多归到软件服务）
HK_OVERRIDE = {"00700": "通信服务", "09988": "可选消费", "03690": "可选消费", "09618": "可选消费", "01024": "通信服务",
               "09999": "通信服务", "09888": "通信服务", "09961": "可选消费", "09626": "通信服务", "01698": "通信服务",
               "09898": "通信服务", "02518": "通信服务", "09626": "通信服务", "00020": "信息技术", "02513": "信息技术",
               "00100": "信息技术", "06618": "必需消费", "00241": "医疗保健", "00780": "可选消费", "02015": "可选消费",
               "09868": "可选消费", "02015": "可选消费", "00981": "信息技术", "01810": "信息技术", "09866": "可选消费"}

# 13F 里的中概股（按发行人名称识别）；ticker 对应自选股或常见中概
CHINA_ADR = [
    ("BABA", "阿里巴巴", r"ALIBABA GROUP", "可选消费"), ("PDD", "拼多多", r"^PDD HOLDINGS|PINDUODUO", "可选消费"),
    ("JD", "京东", r"^JD\.?COM", "可选消费"), ("BIDU", "百度", r"^BAIDU", "通信服务"), ("NTES", "网易", r"^NETEASE", "通信服务"),
    ("TCOM", "携程", r"^TRIP\.?COM|CTRIP", "可选消费"), ("TME", "腾讯音乐", r"TENCENT MUSIC", "通信服务"),
    ("BILI", "哔哩哔哩", r"^BILIBILI", "通信服务"), ("BEKE", "贝壳", r"^KE HOLDINGS", "房地产"), ("YUMC", "百胜中国", r"^YUM CHINA", "可选消费"),
    ("NIO", "蔚来", r"^NIO INC", "可选消费"), ("LI", "理想汽车", r"^LI AUTO", "可选消费"), ("XPEV", "小鹏汽车", r"^XPENG", "可选消费"),
    ("TAL", "好未来", r"^TAL EDUCATION", "可选消费"), ("EDU", "新东方", r"NEW ORIENTAL EDU", "可选消费"),
    ("VIPS", "唯品会", r"^VIPSHOP", "可选消费"), ("ZTO", "中通快递", r"^ZTO EXPRESS", "工业"), ("BZ", "BOSS直聘", r"^KANZHUN", "工业"),
    ("FUTU", "富途", r"^FUTU HLDGS|^FUTU HOLDINGS", "金融"), ("ATHM", "汽车之家", r"^AUTOHOME", "通信服务"), ("IQ", "爱奇艺", r"^IQIYI", "通信服务"),
    ("WB", "微博", r"^WEIBO", "通信服务"), ("HUYA", "虎牙", r"^HUYA", "通信服务"), ("DOYU", "斗鱼", r"^DOUYU", "通信服务"),
    ("MOMO", "挚文集团", r"^HELLO GROUP|^JOYY|^MOMO", "通信服务"), ("GDS", "万国数据", r"^GDS HLDGS|^GDS HOLDINGS", "信息技术"),
    ("YMM", "满帮", r"^FULL TRUCK ALLIANCE", "工业"), ("ZH", "知乎", r"^ZHIHU", "通信服务"), ("GCT", "大健云仓", r"^GIGACLOUD", "可选消费"),
    ("PONY", "小马智行", r"^PONY AI", "工业"), ("WRD", "文远知行", r"^WERIDE", "工业"), ("HSAI", "禾赛", r"^HESAI", "可选消费"),
    ("TIGR", "老虎证券", r"^UP FINTECH", "金融"), ("QFIN", "奇富科技", r"^QIFU|^360 DIGITECH", "金融"), ("LU", "陆金所", r"^LUFAX", "金融"),
    ("HTHT", "华住", r"^H WORLD|^HUAZHU", "可选消费"), ("ATAT", "亚朵", r"^ATOUR", "可选消费"), ("MNSO", "名创优品", r"^MINISO", "可选消费"),
    ("KC", "金山云", r"^KINGSOFT CLOUD", "信息技术"), ("TUYA", "涂鸦智能", r"^TUYA", "信息技术"), ("ONC", "百济神州", r"^BEONE|^BEIGENE", "医疗保健"),
    ("LEGN", "传奇生物", r"^LEGEND BIOTECH", "医疗保健"), ("ZK", "极氪", r"^ZEEKR", "可选消费"), ("TAL", "好未来", r"^TAL EDUCATION", "可选消费"),
    ("KWEB", "中概互联网 ETF", r"KRANESHARES.*CSI CHINA INTERNET|KRANESHARES TR.*CHINA INTERNET", "ETF"),
    ("FXI", "iShares 中国大盘 ETF", r"ISHARES.*CHINA LARGE", "ETF"), ("MCHI", "iShares MSCI 中国 ETF", r"ISHARES.*MSCI CHINA", "ETF"),
]
CHINA_RX = [(t, n, re.compile(p), s) for t, n, p, s in CHINA_ADR]
RX_ETF = re.compile(r"\bETF\b|ISHARES|SPDR|INVESCO QQQ|VANGUARD|SELECT SECTOR|PROSHARES|DIREXION|\bTRUST\b.*SER|FUND\b")
YF_SECTOR = {"Technology": "信息技术", "Healthcare": "医疗保健", "Financial Services": "金融", "Consumer Cyclical": "可选消费",
             "Consumer Defensive": "必需消费", "Communication Services": "通信服务", "Industrials": "工业", "Energy": "能源",
             "Utilities": "公用事业", "Real Estate": "房地产", "Basic Materials": "原材料"}
STOP = {"INC", "CORP", "CORPORATION", "CO", "LTD", "LIMITED", "PLC", "HLDGS", "HOLDINGS", "HLDG", "GROUP", "GRP", "THE", "CL", "CLASS",
        "A", "B", "C", "NEW", "COM", "SA", "NV", "AG", "LP", "LLC", "N", "V", "DEL", "CAP", "SHS", "ORD", "ADR", "SPONSORED"}


def norm_name(s):
    s = re.sub(r"\(.*?\)", " ", str(s).upper()).replace("&", " AND ")
    toks = [t for t in re.split(r"[^A-Z0-9]+", s) if t and t not in STOP]
    return toks


# ============================================================ 通用分析：持仓面板 → 页面数据
def analyze(H, holders_name, periods, sector_of, label_of, cur_unit, top_lookup=800, extra_rows=None):
    """
    H：DataFrame[holder, period, key, name, shares, value]（period 为季度末 Timestamp，value 为本币）
    返回 overview / sector / adds / reduces / skill / lookup
    """
    H = H[H["period"].isin(periods)].copy()
    H["price"] = H["value"] / H["shares"].replace(0, np.nan)
    px = H.groupby(["period", "key"])["price"].median().unstack("key").sort_index()
    names = H.sort_values("period").drop_duplicates("key", keep="last").set_index("key")["name"].to_dict()
    sec = {k: sector_of(k, names.get(k, "")) for k in H["key"].unique()}
    H["sector"] = H["key"].map(sec)
    P = sorted(periods)
    out = {"periods": [qlabel(p) for p in P]}
    # 每季度合计
    agg = H.groupby(["period", "key"]).agg(value=("value", "sum"), shares=("shares", "sum"), n=("holder", "nunique")).reset_index()
    tot = agg.groupby("period")["value"].sum().reindex(P)
    out["total"] = [r(v / 1e8, 1) for v in tot]
    out["holders"] = [int(H[H["period"] == p]["holder"].nunique()) for p in P]
    # 行业权重走势
    sw = H.groupby(["period", "sector"])["value"].sum().unstack("sector").reindex(P).fillna(0)
    sw_pct = sw.div(sw.sum(axis=1).replace(0, np.nan), axis=0) * 100
    out["sector_trend"] = {c: [r(v, 2) for v in sw_pct[c]] for c in sw_pct.columns}
    out["sector_value"] = {c: [r(v / 1e8, 1) for v in sw[c]] for c in sw.columns}
    # 最新一季 vs 上一季：只比两季都申报的持有人，拆交易效应与价格效应
    if len(P) >= 2:
        q1, q0 = P[-1], P[-2]
        both = set(H[H["period"] == q1]["holder"]) & set(H[H["period"] == q0]["holder"])
        a = H[(H["period"] == q1) & H["holder"].isin(both)].groupby(["holder", "key"])["shares"].sum()
        b = H[(H["period"] == q0) & H["holder"].isin(both)].groupby(["holder", "key"])["shares"].sum()
        d = pd.concat([a.rename("s1"), b.rename("s0")], axis=1).fillna(0).reset_index()
        d["p1"] = d["key"].map(px.loc[q1]) if q1 in px.index else np.nan
        d["p0"] = d["key"].map(px.loc[q0]) if q0 in px.index else np.nan
        d["p1"] = d["p1"].fillna(d["p0"])
        d["p0"] = d["p0"].fillna(d["p1"])
        d["trade"] = (d["s1"] - d["s0"]) * d["p1"]
        d["price"] = d["s0"] * (d["p1"] - d["p0"])
        d["sector"] = d["key"].map(sec)
        by_sec = d.groupby("sector")[["trade", "price"]].sum()
        out["sector_change"] = [{"sector": s, "trade": r(x["trade"] / 1e8, 2), "price": r(x["price"] / 1e8, 2),
                                 "total": r((x["trade"] + x["price"]) / 1e8, 2),
                                 "weight": r(sw_pct[s].iloc[-1], 2) if s in sw_pct.columns else None,
                                 "weight_prev": r(sw_pct[s].iloc[-2], 2) if s in sw_pct.columns else None}
                                for s, x in by_sec.iterrows()]
        out["sector_change"].sort(key=lambda x: -(x["trade"] or 0))
        out["trade_total"] = r(d["trade"].sum() / 1e8, 1)
        out["price_total"] = r(d["price"].sum() / 1e8, 1)
        out["matched_holders"] = len(both)
        # 个股加减仓
        st = d.groupby("key").agg(trade=("trade", "sum"), s1=("s1", "sum"), s0=("s0", "sum")).reset_index()
        st = st[st["key"].map(lambda k: sec.get(k) != "ETF")]
        cnt1 = d[d["s1"] > d["s0"]].groupby("key")["holder"].nunique()
        cnt0 = d[d["s1"] < d["s0"]].groupby("key")["holder"].nunique()
        newp = d[(d["s0"] == 0) & (d["s1"] > 0)].groupby("key")["holder"].nunique()
        exitp = d[(d["s1"] == 0) & (d["s0"] > 0)].groupby("key")["holder"].nunique()

        def ret(k, a_, b_):
            try:
                return r((px.loc[a_, k] / px.loc[b_, k] - 1) * 100, 1)
            except Exception:  # noqa: BLE001
                return None

        def row(x):
            k = x["key"]
            top = d[(d["key"] == k) & (d["trade"] != 0)].copy()
            top["abs"] = top["trade"].abs()
            top = top.sort_values("abs", ascending=False).head(12)
            return {"key": k, "name": label_of(k, names.get(k, "")), "sector": sec.get(k), "trade": r(x["trade"] / 1e8, 2),
                    "shchg": r((x["s1"] / x["s0"] - 1) * 100, 1) if x["s0"] > 0 else None,
                    "value": r(x["s1"] * (px.loc[q1, k] if k in px.columns else 0) / 1e8, 2),
                    "buyers": int(cnt1.get(k, 0)), "sellers": int(cnt0.get(k, 0)), "new": int(newp.get(k, 0)), "exit": int(exitp.get(k, 0)),
                    "ret_q": ret(k, q1, q0),
                    "funds": [{"h": holders_name(t["holder"]), "trade": r(t["trade"] / 1e8, 3),
                               "chg": "新进" if t["s0"] == 0 else ("清仓" if t["s1"] == 0 else None)} for _, t in top.iterrows()]}

        st = st.sort_values("trade")
        out["adds"] = [row(x) for _, x in st.iloc[::-1].head(30).iterrows() if x["trade"] > 0]
        out["reduces"] = [row(x) for _, x in st.head(30).iterrows() if x["trade"] < 0]
        out["latest"], out["prev"] = qlabel(q1), qlabel(q0)
    # 调仓能力：持仓收益（下一季价值加权收益）+ 调仓收益（加仓减仓的下一季收益，按交易额加权）
    out["skill"] = skill(H, px, P, holders_name)
    # 个股检索（按最新一季持仓市值取前 top_lookup 只）
    lk = {}
    lastv = agg[agg["period"] == P[-1]].sort_values("value", ascending=False).head(top_lookup)["key"].tolist()
    keys = list(dict.fromkeys(lastv + list(extra_rows or [])))
    piv_v = agg.pivot_table(index="key", columns="period", values="value", aggfunc="sum").reindex(columns=P)
    piv_s = agg.pivot_table(index="key", columns="period", values="shares", aggfunc="sum").reindex(columns=P)
    piv_n = agg.pivot_table(index="key", columns="period", values="n", aggfunc="sum").reindex(columns=P)
    last = H[H["period"] == P[-1]]
    prevH = H[H["period"] == P[-2]] if len(P) >= 2 else H.iloc[0:0]
    for k in keys:
        if k not in piv_v.index:
            continue
        cur = last[last["key"] == k].groupby("holder")[["shares", "value"]].sum()
        prv = prevH[prevH["key"] == k].groupby("holder")["shares"].sum()
        rows = []
        for h in set(cur.index) | set(prv.index):
            s1 = float(cur["shares"].get(h, 0)) if h in cur.index else 0.0
            s0 = float(prv.get(h, 0))
            rows.append({"h": holders_name(h), "v": r((cur["value"].get(h, 0) if h in cur.index else 0) / 1e8, 3),
                         "chg": r((s1 / s0 - 1) * 100, 1) if s0 > 0 and s1 > 0 else ("新进" if s0 == 0 else "清仓")})
        rows.sort(key=lambda x: -(x["v"] or 0))
        lk[k] = {"name": label_of(k, names.get(k, "")), "sector": sec.get(k),
                 "v": [r(x / 1e8, 2) if not pd.isna(x) else None for x in piv_v.loc[k]],
                 "s": [r(x, 0) if not pd.isna(x) else None for x in piv_s.loc[k]],
                 "n": [int(x) if not pd.isna(x) else 0 for x in piv_n.loc[k]],
                 "p": [r(px.loc[p, k], 3) if (p in px.index and k in px.columns and not pd.isna(px.loc[p, k])) else None for p in P],
                 "holders": rows[:40]}
    return out, lk, px, sec, names


def skill(H, px, P, holders_name, half_life=4):
    if len(P) < 3:
        return []
    res = {}
    for i in range(1, len(P) - 1):
        q0, q1, q2 = P[i - 1], P[i], P[i + 1]
        if q1 not in px.index or q2 not in px.index:
            continue
        rnext = (px.loc[q2] / px.loc[q1] - 1)
        cur = H[H["period"] == q1].groupby(["holder", "key"])[["shares", "value"]].sum().reset_index()
        prv = H[H["period"] == q0].groupby(["holder", "key"])["shares"].sum()
        for h, g in cur.groupby("holder"):
            g = g.copy()
            g["r"] = g["key"].map(rnext)
            g = g.dropna(subset=["r"])
            if g["value"].sum() <= 0 or len(g) < 3:
                continue
            hold = float((g["value"] * g["r"]).sum() / g["value"].sum())
            s0 = g.apply(lambda x: prv.get((h, x["key"]), 0.0), axis=1)
            tv = (g["shares"] - s0) * px.loc[q1].reindex(g["key"]).values
            if tv.abs().sum() > 0:
                trade = float((tv * g["r"]).sum() / tv.abs().sum())
            else:
                trade = None
            res.setdefault(h, []).append((i, hold, trade, float(tv.abs().sum())))
    if not res:
        return []
    # 每期在所有机构中排百分位，再按半衰期加权
    rows = []
    for i in sorted({x[0] for v in res.values() for x in v}):
        hs = [(h, x) for h, v in res.items() for x in v if x[0] == i]
        hold = pd.Series({h: x[1] for h, x in hs}).rank(pct=True)
        trd = pd.Series({h: x[2] for h, x in hs if x[2] is not None}).rank(pct=True)
        for h, x in hs:
            rows.append({"h": h, "i": i, "hold": x[1], "trade": x[2], "ph": hold.get(h), "pt": trd.get(h), "tv": x[3]})
    D = pd.DataFrame(rows)
    imax = D["i"].max()
    D["w"] = 0.5 ** ((imax - D["i"]) / half_life)
    out = []
    for h, g in D.groupby("h"):
        if len(g) < 3:
            continue
        sh = float((g["ph"] * g["w"]).sum() / g["w"].sum())
        gt = g.dropna(subset=["pt"])
        stv = float((gt["pt"] * gt["w"]).sum() / gt["w"].sum()) if len(gt) else sh
        out.append({"h": holders_name(h), "score": round((sh * 0.5 + stv * 0.5) * 100, 1),
                    "hold_ret": r(g["hold"].mean() * 100, 1), "trade_ret": r(gt["trade"].mean() * 100, 1) if len(gt) else None,
                    "quarters": int(len(g)), "trade_size": r(g["tv"].mean() / 1e8, 2),
                    "detail": [{"q": qlabel(P[int(x["i"])]), "hold": r(x["hold"] * 100, 1),
                                "trade": r(x["trade"] * 100, 1) if x["trade"] is not None and not pd.isna(x["trade"]) else None}
                               for _, x in g.sort_values("i").iterrows()]})
    out.sort(key=lambda x: -x["score"])
    return out[:20]


# ============================================================ 13F
DEFAULT_13F = [
    ("Berkshire Hathaway", 1067983), ("Bridgewater Associates", 1350694), ("Tiger Global Management", 1167483),
    ("Coatue Management", 1135730), ("Viking Global Investors", 1103804), ("Lone Pine Capital", 1061165),
    ("D1 Capital Partners", 1747057), ("Appaloosa", 1656456), ("Pershing Square Capital", 1336528),
    ("Scion Asset Management", 1649339), ("Duquesne Family Office", 1536411), ("Third Point", 1040273),
    ("Baupost Group", 1061768), ("Himalaya Capital", 1709323), ("HHLR Advisors（高瓴）", 1762304),
    ("Soros Fund Management", 1029160), ("Greenlight Capital", 1079114), ("ARK Investment Management", 1697748),
    ("Baillie Gifford", 1088875), ("Fisher Asset Management", 850529), ("Maverick Capital", 934639),
    ("Altimeter Capital", 1541617), ("Whale Rock Capital", 1387322), ("Oaktree Capital", 949509),
    ("Glenview Capital", 1138995), ("Egerton Capital", 1581811), ("TCI Fund Management", 1647251),
    ("Polen Capital", 1034524), ("Akre Capital", 1112520), ("Fundsmith", 1569205), ("Dodge & Cox", 200217),
    ("Primecap Management", 763212), ("Matrix Capital", 1410830), ("Dragoneer Investment", None),
    ("GQG Partners", None), ("Elliott Investment Management", None), ("Point72 Asset Management", 1603466),
    ("Sculptor Capital", None), ("Light Street Capital", None), ("Aspex Management", None),
    ("Kingdon Capital", None), ("Hillhouse Investment", None), ("Krane Funds Advisors", None),
    ("Ruffer", None), ("Valley Forge Capital", None), ("Durable Capital Partners", None),
]


SEC_LAST = {"status": None, "body": ""}


def sec_get(url, sess, tries=2):
    for i in range(tries):
        try:
            time.sleep(0.15)
            rr = sess.get(url, headers=SEC_UA, timeout=30)
            SEC_LAST["status"] = rr.status_code
            SEC_LAST["body"] = re.sub(r"\s+", " ", rr.text[:160]) if rr.status_code != 200 else ""
            if rr.status_code == 200:
                return rr
            if rr.status_code == 429:
                time.sleep(3 * (i + 1))
                continue
            return rr
        except Exception as e:  # noqa: BLE001
            SEC_LAST["status"], SEC_LAST["body"] = "error", str(e)[:120]
            time.sleep(2 * (i + 1))
    return None


def resolve_cik(name, sess):
    rr = sec_get("https://efts.sec.gov/LATEST/search-index?keysTyped=" + requests.utils.quote(name), sess)
    try:
        hits = rr.json()["hits"]["hits"]
    except Exception:  # noqa: BLE001
        return None
    key = norm_name(name)[:2]
    for h in hits:
        ent = (h.get("_source") or {}).get("entity", "")
        if norm_name(ent)[:len(key)] == key:
            try:
                return int(h["_id"])
            except ValueError:
                continue
    return None


def parse_infotable(xml_bytes, period):
    root = ET.fromstring(xml_bytes)
    rows = []
    for it in root.iter():
        if not it.tag.endswith("infoTable"):
            continue
        g = {c.tag.split("}")[-1]: c for c in it.iter()}

        def t(k):
            return (g[k].text or "").strip() if k in g and g[k].text else ""

        if t("putCall"):
            continue
        if t("sshPrnamtType") and t("sshPrnamtType") != "SH":
            continue
        v = num(t("value")) or 0
        if pd.Timestamp(period) < pd.Timestamp("2022-12-31"):
            v *= 1000  # 2023 年以前申报的市值单位为千美元
        rows.append({"cusip": t("cusip").upper(), "issuer": t("nameOfIssuer"), "cls": t("titleOfClass"),
                     "shares": num(t("sshPrnamt")) or 0, "value": v})
    if not rows:
        return pd.DataFrame(columns=["cusip", "issuer", "cls", "shares", "value"])
    df = pd.DataFrame(rows)
    return df.groupby("cusip").agg(issuer=("issuer", "first"), cls=("cls", "first"), shares=("shares", "sum"),
                                   value=("value", "sum")).reset_index()


RX_13FINFO = re.compile(r'href="/13f/(\d{18})-[^"]*?-q([1-4])-(\d{4})(-restatement|-new-holdings)?"')


def fetch_13finfo(cik, nq, have, sess):
    """备用：13f.info（SEC 13F 数据的公开镜像，开源项目 sec-13f-filings），带 ticker。返回 [DataFrame]。"""
    rr = sess.get(f"https://13f.info/manager/{int(cik):010d}", headers=WEB_UA, timeout=30)
    if rr.status_code != 200:
        return None, f"manager {rr.status_code}"
    per = {}
    for acc, q, y, suf in RX_13FINFO.findall(rr.text):
        period = (pd.Timestamp(year=int(y), month=int(q) * 3, day=1) + pd.offsets.MonthEnd(0)).strftime("%Y-%m-%d")
        if suf == "-new-holdings":
            continue
        cur = per.get(period)
        if cur is None or suf == "-restatement":
            per[period] = acc
    out = []
    for period in sorted(per)[-nq:]:
        acc = per[period]
        if acc in have:
            continue
        time.sleep(0.4)
        jr = sess.get(f"https://13f.info/data/13f/{acc}", headers={**WEB_UA, "Accept": "application/json"}, timeout=40)
        if jr.status_code != 200:
            continue
        rows = []
        for x in jr.json().get("data") or []:
            if len(x) < 7 or (len(x) > 7 and x[7]):  # 第 8 列为 put / call 时跳过
                continue
            rows.append({"ticker": x[0] or "", "issuer": x[1] or "", "cls": x[2] or "", "cusip": str(x[3] or "").upper(),
                         "value": (num(x[4]) or 0) * 1000, "shares": num(x[6]) or 0})
        if not rows:
            continue
        df = pd.DataFrame(rows).groupby("cusip").agg(ticker=("ticker", "first"), issuer=("issuer", "first"), cls=("cls", "first"),
                                                     shares=("shares", "sum"), value=("value", "sum")).reset_index()
        df["period"], df["acc"] = period, acc
        out.append(df)
    return out, None


def fetch_13f(cfg, budget=420):
    d13 = DATA / "13f"
    d13.mkdir(exist_ok=True)
    meta = load_json(d13 / "managers.json", {})
    conf = (cfg.get("holdings_13f") or {}).get("managers")
    mgrs = [(m["name"], m.get("cik")) for m in conf] if conf else DEFAULT_13F
    nq = int((cfg.get("holdings_13f") or {}).get("quarters", 12)) + 1
    sess = requests.Session()
    t0 = time.time()
    newf = 0
    fails = 0
    # 先探测 SEC 能否访问；被拒（403）就改用 13f.info
    probe = sec_get("https://data.sec.gov/submissions/CIK0001067983.json", sess)
    use_sec = probe is not None and probe.status_code == 200
    print(f"  13F 数据源：{'SEC EDGAR' if use_sec else '13f.info（SEC 返回 ' + str(SEC_LAST['status']) + '）'}", flush=True)
    for name, cik in mgrs:
        if fails >= 4:
            warn(f"13F：数据源连续失败（{SEC_LAST['status']}），本次提前结束")
            break
        if not use_sec:
            if time.time() - t0 > budget:
                warn("13F：达到时间上限，剩余机构下次运行再取")
                break
            m = meta.get(name) or {}
            cik = cik or m.get("cik")
            if not cik or (m.get("checked") == date.today().isoformat()):
                continue
            p = d13 / f"{int(cik)}.csv.gz"
            old = pd.read_csv(p, dtype={"cusip": str}) if p.exists() else pd.DataFrame(columns=["period", "cusip", "ticker", "issuer", "cls", "shares", "value", "acc"])
            try:
                new, err = fetch_13finfo(cik, nq, set(old["acc"].astype(str)) if len(old) else set(), sess)
            except Exception as e:  # noqa: BLE001
                new, err = None, str(e)[:80]
            if new is None:
                fails += 1
                SEC_LAST["status"] = err
                print(f"  13F {name}: 13f.info 获取失败（{err}）", flush=True)
                continue
            fails = 0
            if new:
                allf = pd.concat([old] + new, ignore_index=True).astype({"acc": str}).sort_values("acc").drop_duplicates(["period", "cusip"], keep="last")
                keepp = sorted(allf["period"].unique())[-nq:]
                allf[allf["period"].isin(keepp)].to_csv(p, index=False, compression="gzip")
                newf += len(new)
            allp = pd.read_csv(p) if p.exists() else pd.DataFrame(columns=["period"])
            meta[name] = {"cik": int(cik), "entity": name, "checked": date.today().isoformat(),
                          "last_period": str(allp["period"].max()) if len(allp) else None, "last_filed": None, "src": "13f.info"}
            if not len(allp):
                meta[name]["none"] = True
            continue
        if time.time() - t0 > budget:
            warn("13F：达到时间上限，剩余机构下次运行再取")
            break
        m = meta.get(name) or {}
        cik = cik or m.get("cik")
        if not cik:
            cik = resolve_cik(name, sess)
            if not cik:
                print(f"  13F {name}: 找不到 CIK", flush=True)
                continue
        # 每天最多查一次申报列表
        if m.get("checked") == date.today().isoformat() and m.get("cik") == cik:
            continue
        rr = sec_get(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json", sess)
        if rr is None or rr.status_code != 200:
            fails += 1
            print(f"  13F {name}: 申报列表获取失败（{SEC_LAST['status']}）", flush=True)
            continue
        fails = 0
        js = rr.json()
        rec = js.get("filings", {}).get("recent", {})
        fl = pd.DataFrame({k: rec.get(k, []) for k in ("form", "accessionNumber", "reportDate", "filingDate")})
        fl = fl[fl["form"] == "13F-HR"].sort_values("filingDate")
        if fl.empty:
            print(f"  13F {name}: 没有 13F-HR 申报", flush=True)
            meta[name] = {**m, "cik": cik, "entity": js.get("name"), "checked": date.today().isoformat(), "none": True}
            continue
        fl = fl.drop_duplicates("reportDate", keep="last").tail(nq)
        p = d13 / f"{int(cik)}.csv.gz"
        old = pd.read_csv(p, dtype={"cusip": str}) if p.exists() else pd.DataFrame(columns=["period", "cusip", "issuer", "cls", "shares", "value", "acc"])
        have = set(old["acc"].astype(str)) if len(old) else set()
        new = []
        for _, f in fl.iterrows():
            acc = f["accessionNumber"]
            if acc in have:
                continue
            idx = sec_get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/index.json", sess)
            try:
                items = [x["name"] for x in idx.json()["directory"]["item"]]
            except Exception:  # noqa: BLE001
                continue
            xmls = [x for x in items if x.lower().endswith(".xml") and "primary_doc" not in x.lower()]
            if not xmls:
                continue
            xr = sec_get(f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{xmls[0]}", sess)
            if xr is None or xr.status_code != 200:
                continue
            try:
                df = parse_infotable(xr.content, f["reportDate"])
            except Exception:  # noqa: BLE001
                continue
            df["period"], df["acc"] = f["reportDate"], acc
            new.append(df)
            newf += 1
        if new:
            allf = pd.concat([old] + new, ignore_index=True)
            allf = allf.sort_values("acc").drop_duplicates(["period", "cusip"], keep="last")
            keepp = sorted(allf["period"].unique())[-nq:]
            allf[allf["period"].isin(keepp)].to_csv(p, index=False, compression="gzip")
        meta[name] = {"cik": int(cik), "entity": js.get("name"), "checked": date.today().isoformat(),
                      "last_period": fl["reportDate"].iloc[-1], "last_filed": fl["filingDate"].iloc[-1]}
    (d13 / "managers.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  13F：机构 {sum(1 for v in meta.values() if not v.get('none'))} 家，本次新取申报 {newf} 份，用时 {time.time() - t0:.0f} 秒", flush=True)
    return meta


def build_13f(cfg):
    print("== 13F 机构持仓", flush=True)
    meta = fetch_13f(cfg) if not OFFLINE else load_json(DATA / "13f" / "managers.json", {})
    frames = []
    cik2name = {}
    for name, m in meta.items():
        if m.get("none") or not m.get("cik"):
            continue
        p = DATA / "13f" / f"{int(m['cik'])}.csv.gz"
        if not p.exists():
            continue
        df = pd.read_csv(p, dtype={"cusip": str})
        df["holder"] = int(m["cik"])
        cik2name[int(m["cik"])] = name
        frames.append(df)
    if not frames:
        warn("13F：没有可用数据")
        return None
    H = pd.concat(frames, ignore_index=True)
    H["issuer"] = H["issuer"].fillna("").astype(str)
    H["cusip"] = H["cusip"].fillna("").astype(str)
    H = H[H["cusip"] != ""]
    H["period"] = pd.to_datetime(H["period"])
    # 季度末对齐（个别机构报告日不是季末）
    H["period"] = H["period"] + pd.offsets.QuarterEnd(0)
    if "ticker" not in H.columns:
        H["ticker"] = ""
    H["ticker"] = H["ticker"].fillna("").astype(str).str.strip()
    # 同一 CUSIP 有 ticker 的统一补上；有 ticker 的按 ticker 合并（公司重组换 CUSIP 时不会被拆成一卖一买）
    t_by_cusip = H[H["ticker"] != ""].drop_duplicates("cusip", keep="last").set_index("cusip")["ticker"].to_dict()
    H["ticker"] = H["cusip"].map(t_by_cusip).fillna(H["ticker"])
    H["k2"] = np.where(H["ticker"] != "", H["ticker"], H["cusip"])
    # 去掉机构持有自身（如 Pershing Square 持有自己的上市主体）
    first_tok = {c: (norm_name(n) or [""])[0] for c, n in cik2name.items()}
    self_hold = H.apply(lambda x: bool(first_tok.get(x["holder"])) and (norm_name(x["issuer"]) or [""])[0] == first_tok.get(x["holder"]), axis=1)
    H = H[~self_hold]
    tick_of = {k: k for k in H.loc[H["ticker"] != "", "k2"].unique()}
    H = H.groupby(["holder", "period", "k2"]).agg(issuer=("issuer", "last"), shares=("shares", "sum"), value=("value", "sum")).reset_index()
    H = H.rename(columns={"k2": "key", "issuer": "name"})
    # 只用大部分机构已申报的季度（最新一季申报截止前可能只有少数机构）
    cnt = H.groupby("period")["holder"].nunique()
    full = cnt[cnt >= max(3, cnt.max() * 0.6)].index
    periods = sorted(full)[-int((cfg.get("holdings_13f") or {}).get("quarters", 12)):]
    # 行业：标普 500（GICS）按名称匹配 + 中概股名单 + ETF
    uni = load_json(DATA / "mkt" / "us_universe.json", {})
    sp = {}
    first = {}
    for sym, nm in (uni.get("names") or {}).items():
        toks = norm_name(nm)
        if not toks:
            continue
        sp[" ".join(toks)] = (sym, (uni.get("industry") or {}).get(sym))
        first.setdefault(toks[0], []).append((sym, (uni.get("industry") or {}).get(sym)))
    china_of = {}

    def china(nm):
        if nm in china_of:
            return china_of[nm]
        hit = None
        for t, n, rx, s in CHINA_RX:
            if rx.search(nm.upper()):
                hit = (t, n, s)
                break
        china_of[nm] = hit
        return hit

    china_tick = {t: (t, n, s) for t, n, rx, s in CHINA_RX}
    sp_tick = {sym.replace(".", "-"): sec_ for sym, sec_ in (uni.get("industry") or {}).items()}
    # 标普 500 和中概名单之外、持仓较大的股票：用 Yahoo Finance sector 补（缓存）
    yp = DATA / "13f" / "sectors.json"
    ysec = load_json(yp, {})
    if not OFFLINE:
        lastq = H[H["period"] == H["period"].max()].groupby("key")["value"].sum().sort_values(ascending=False)
        need = [k for k in lastq.index[:400] if k in tick_of and k.replace(".", "-") not in sp_tick and k not in china_tick and k not in ysec][:200]
        if need:
            import yfinance as yf

            def look(t):
                try:
                    info = yf.Ticker(t.replace(".", "-")).get_info()
                    return t, ("ETF" if info.get("quoteType") == "ETF" else YF_SECTOR.get(info.get("sector") or "", "其他"))
                except Exception:  # noqa: BLE001
                    return t, None

            with ThreadPoolExecutor(max_workers=4) as ex:
                for fut in as_completed([ex.submit(look, t) for t in need]):
                    t, s_ = fut.result()
                    if s_:
                        ysec[t] = s_
            yp.write_text(json.dumps(ysec, ensure_ascii=False), encoding="utf-8")
            print(f"  13F 行业补充 {len(need)} 只（Yahoo）", flush=True)

    def sector_of(k, nm):
        t = tick_of.get(k, "").replace(".", "-")
        if t in china_tick:
            return china_tick[t][2]
        if t in sp_tick:
            return sp_tick[t] or "其他"
        if t and ysec.get(t.replace("-", ".")) or ysec.get(t):
            return ysec.get(t) or ysec.get(t.replace("-", "."))
        c = china(nm)
        if c:
            return c[2]
        if RX_ETF.search(nm.upper()):
            return "ETF"
        toks = norm_name(nm)
        if not toks:
            return "其他"
        hit = sp.get(" ".join(toks))
        if hit:
            return hit[1] or "其他"
        f = first.get(toks[0])
        if f and len(f) == 1:
            return f[0][1] or "其他"
        if f and len(f) > 1 and len(toks) > 1:
            for sym, s in f:
                return s or "其他"
        return "其他"

    def label_of(k, nm):
        t = tick_of.get(k, "")
        if t in china_tick:
            return f"{china_tick[t][1]}（{t}）"
        c = china(nm)
        if c:
            return f"{c[1]}（{c[0]}）"
        return f"{nm.title()}（{t}）" if t else nm.title()

    out, lk, px, sec, names = analyze(H, lambda h: cik2name.get(h, str(h)), periods, sector_of, label_of, "亿美元")
    # 中概股追踪
    rows = []
    P = sorted(periods)
    for k in H["key"].unique():
        t = tick_of.get(k, "")
        c = china_tick.get(t) or china(names.get(k, ""))
        if not c:
            continue
        g = H[H["key"] == k]
        series = g.groupby("period")["value"].sum().reindex(P)
        n = g.groupby("period")["holder"].nunique().reindex(P)
        q1, q0 = P[-1], P[-2]
        s1 = g[g["period"] == q1]["shares"].sum()
        s0 = g[g["period"] == q0]["shares"].sum()
        both = set(g[g["period"] == q1]["holder"]) & set(g[g["period"] == q0]["holder"])
        rows.append({"key": k, "ticker": c[0], "name": c[1], "sector": c[2], "value": r(series.iloc[-1] / 1e8, 2) if not pd.isna(series.iloc[-1]) else 0,
                     "holders": int(n.iloc[-1]) if not pd.isna(n.iloc[-1]) else 0, "holders_prev": int(n.iloc[-2]) if not pd.isna(n.iloc[-2]) else 0,
                     "shchg": r((s1 / s0 - 1) * 100, 1) if s0 > 0 else None,
                     "trade": r((s1 - s0) * (px.loc[q1, k] if k in px.columns and q1 in px.index else 0) / 1e8, 2),
                     "series": [r(v / 1e8, 2) if not pd.isna(v) else None for v in series]})
    # 同一只股票可能有多个 CUSIP（ADR / 普通股），按 ticker 合并
    byt = {}
    for x in rows:
        y = byt.get(x["ticker"])
        if not y:
            byt[x["ticker"]] = x
            continue
        y["value"] = r((y["value"] or 0) + (x["value"] or 0), 2)
        y["trade"] = r((y["trade"] or 0) + (x["trade"] or 0), 2)
        y["holders"] = max(y["holders"], x["holders"])
        y["series"] = [r((a or 0) + (b or 0), 2) for a, b in zip(y["series"], x["series"])]
    china_rows = sorted(byt.values(), key=lambda x: -(x["value"] or 0))
    ch_tot = [r(sum((x["series"][i] or 0) for x in china_rows if x["sector"] != "ETF"), 1) for i in range(len(P))]
    managers = []
    for name, m in meta.items():
        if m.get("none") or not m.get("cik"):
            continue
        g = H[(H["holder"] == int(m["cik"])) & (H["period"] == P[-1])]
        if g.empty:
            g = H[H["holder"] == int(m["cik"])]
            g = g[g["period"] == g["period"].max()] if len(g) else g
        tv = g["value"].sum()
        top = g.sort_values("value", ascending=False).head(5)
        chv = sum(v for k, v in zip(g["key"], g["value"])
                  if (china_tick.get(tick_of.get(k, "")) or china(names.get(k, ""))) and sector_of(k, names.get(k, "")) != "ETF")
        managers.append({"name": name, "entity": m.get("entity"), "period": qlabel(g["period"].max()) if len(g) else None,
                         "filed": m.get("last_filed"), "value": r(tv / 1e8, 1), "n": int(len(g)),
                         "china_pct": r(chv / tv * 100, 1) if tv else None,
                         "top": [label_of(k, names.get(k, "")) for k in top["key"]]})
    managers.sort(key=lambda x: -(x["value"] or 0))
    out.update({"generated_at": now_str(), "unit": "亿美元", "managers": managers, "china": china_rows, "china_total": ch_tot,
                "pending": [m["name"] for m in managers if m["period"] and m["period"] != out.get("latest")],
                "warnings": WARN})
    write_json("13f.json", out)
    write_json("13f_stocks.json", {"periods": out["periods"], "stocks": lk})
    return out


# ============================================================ 公募基金
RX_PASSIVE = re.compile(r"ETF|指数|联接|增强|量化|债|货币|中证|沪深300|上证50|创业板50|科创50|红利低波")
RX_HKNAME = re.compile(r"港|恒生|沪港深|香港|中概|大中华|海外中国")
RX_SHARECLS = re.compile(r"[A-Za-z]$|[(（][A-Za-z人民币美元港元]+[)）]$")


def quarter_of(text):
    m = re.search(r"(\d{4})年(\d)季度", str(text))
    if not m:
        return None
    y, q = int(m.group(1)), int(m.group(2))
    return pd.Timestamp(year=y, month=q * 3, day=1) + pd.offsets.MonthEnd(0)


def fund_universe(cfg):
    import akshare as ak
    fc = cfg.get("funds") or {}
    up = DATA / "funds" / "universe.json"
    uni = load_json(up, {})
    today = date.today()
    if uni.get("date") and (today - date.fromisoformat(uni["date"])).days < 30 and uni.get("funds"):
        return uni
    frames = []
    for t in ("股票型基金", "混合型基金", "QDII基金"):
        try:
            x = ak.fund_scale_open_sina(symbol=t)
            x["类型"] = t
            frames.append(x)
        except Exception as e:  # noqa: BLE001
            print(f"  基金列表 {t} 获取失败：{str(e)[:60]}", flush=True)
    if not frames:
        return uni
    F = pd.concat(frames, ignore_index=True)
    F["基金代码"] = F["基金代码"].astype(str).str.zfill(6)
    F["scale"] = pd.to_numeric(F["最近总份额"], errors="coerce") * pd.to_numeric(F["单位净值"], errors="coerce")
    F = F.dropna(subset=["scale"])
    F = F[~F["基金简称"].astype(str).str.contains(RX_PASSIVE)]
    F["base"] = F["基金简称"].astype(str).str.replace(RX_SHARECLS, "", regex=True).str.strip()
    # 同一基金的 A / C 等份额合并规模，用规模最大的份额代码取持仓
    g = F.sort_values("scale", ascending=False).groupby("base").agg(code=("基金代码", "first"), name=("基金简称", "first"),
                                                                     scale=("scale", "sum"), typ=("类型", "first"),
                                                                     mgr=("基金经理", "first")).reset_index()
    eq = g[g["typ"] != "QDII基金"].sort_values("scale", ascending=False).head(int(fc.get("top_a", 300)))
    hk = g[g["base"].str.contains(RX_HKNAME)].sort_values("scale", ascending=False).head(int(fc.get("hk_candidates", 150)))
    funds = {}
    for _, x in pd.concat([eq, hk]).iterrows():
        funds[x["code"]] = {"name": x["base"], "scale": r(x["scale"] / 1e8, 1), "type": x["typ"], "mgr": x["mgr"],
                            "in_top": bool(x["code"] in set(eq["code"])), "hk_name": bool(RX_HKNAME.search(x["base"]))}
    uni = {"date": today.isoformat(), "funds": funds}
    up.parent.mkdir(exist_ok=True)
    up.write_text(json.dumps(uni, ensure_ascii=False), encoding="utf-8")
    print(f"  基金池 {len(funds)} 只（规模前 {len(eq)} + 港股相关候选 {len(hk)}）", flush=True)
    return uni


def fetch_funds(cfg, uni, budget=480):
    import akshare as ak
    fd = DATA / "funds"
    fd.mkdir(exist_ok=True)
    hp = fd / "holdings.csv.gz"
    H = pd.read_csv(hp, dtype={"fund": str, "stock": str}) if hp.exists() else pd.DataFrame(
        columns=["fund", "period", "stock", "name", "pct", "shares", "value"])
    st = load_json(fd / "fetch_state.json", {})
    years = [date.today().year - i for i in range(4)]
    tasks = []
    for code in uni["funds"]:
        for y in years:
            k = f"{code}:{y}"
            last = st.get(k)
            cur = y >= date.today().year - (1 if date.today().month <= 4 else 0)  # 当年（及年初时的上一年）每周刷新
            if last and (not cur or (date.today() - date.fromisoformat(last)).days < 7):
                continue
            tasks.append((code, y))
    t0 = time.time()

    def work(t):
        code, y = t
        if time.time() - t0 > budget:
            return t, None
        try:
            return t, ak.fund_portfolio_hold_em(symbol=code, date=str(y))
        except Exception:  # noqa: BLE001
            return t, "err"

    new, ok, err = [], 0, 0
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in as_completed([ex.submit(work, t) for t in tasks]):
            (code, y), df = fut.result()
            if df is None:
                continue
            if isinstance(df, str):
                err += 1
                continue
            st[f"{code}:{y}"] = date.today().isoformat()
            ok += 1
            if df.empty:
                continue
            df = df.copy()
            df["period"] = df["季度"].map(quarter_of)
            df = df.dropna(subset=["period"])
            df["pct"] = pd.to_numeric(df["占净值比例"], errors="coerce")
            # 季报只披露前十大；半年报 / 年报的全部持仓也只取前十大，保持口径一致
            df = df.sort_values("pct", ascending=False).groupby("period").head(10)
            for _, x in df.iterrows():
                new.append({"fund": code, "period": x["period"].strftime("%Y-%m-%d"), "stock": str(x["股票代码"]).strip(),
                            "name": str(x["股票名称"]).strip(), "pct": num(x["pct"]),
                            "shares": (num(x["持股数"]) or 0) * 1e4, "value": (num(x["持仓市值"]) or 0) * 1e4})
    if new:
        N = pd.DataFrame(new)
        done = set(zip(N["fund"], N["period"]))
        H = H[~H.apply(lambda x: (x["fund"], x["period"]) in done, axis=1)] if len(H) else H
        H = pd.concat([H, N], ignore_index=True)
        keep = sorted(H["period"].unique())[-13:]
        H = H[H["period"].isin(keep)]
        H.to_csv(hp, index=False, compression="gzip")
    (fd / "fetch_state.json").write_text(json.dumps(st), encoding="utf-8")
    print(f"  基金持仓：待取 {len(tasks)}，成功 {ok}，失败 {err}，用时 {time.time() - t0:.0f} 秒", flush=True)
    if err and not ok:
        warn("基金持仓：天天基金接口全部失败")
    return H


def sw_map():
    """A 股代码 → 申万一级行业（每月刷新）。"""
    p = DATA / "funds" / "sw1_map.json"
    m = load_json(p, {})
    if m.get("date") and (date.today() - date.fromisoformat(m["date"])).days < 30 and len(m.get("map", {})) > 3000:
        return m["map"]
    import akshare as ak
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from market_ext import SW1
    mp = {}
    for code, name in SW1.items():
        try:
            df = ak.index_component_sw(symbol=code)
            for c in df["证券代码"].astype(str):
                mp[c.zfill(6)] = name
        except Exception:  # noqa: BLE001
            continue
        time.sleep(0.3)
    if len(mp) > 1000:
        p.write_text(json.dumps({"date": date.today().isoformat(), "map": mp}, ensure_ascii=False), encoding="utf-8")
        print(f"  申万一级成分 {len(mp)} 只", flush=True)
        return mp
    return m.get("map") or mp


def build_funds(cfg):
    print("== 基金持仓", flush=True)
    (DATA / "funds").mkdir(exist_ok=True)
    if OFFLINE:
        uni = load_json(DATA / "funds" / "universe.json", {})
        hp = DATA / "funds" / "holdings.csv.gz"
        H = pd.read_csv(hp, dtype={"fund": str, "stock": str}) if hp.exists() else pd.DataFrame()
        swm = load_json(DATA / "funds" / "sw1_map.json", {}).get("map", {})
    else:
        uni = fund_universe(cfg)
        if not uni.get("funds"):
            warn("基金持仓：基金池为空")
            return None
        H = fetch_funds(cfg, uni)
        try:
            swm = sw_map()
        except Exception as e:  # noqa: BLE001
            print(f"  申万成分获取失败：{str(e)[:60]}", flush=True)
            swm = load_json(DATA / "funds" / "sw1_map.json", {}).get("map", {})
    if H is None or H.empty:
        warn("基金持仓：没有可用数据")
        return None
    hkind = load_json(DATA / "mkt" / "hk_universe.json", {}).get("industry", {})
    funds = uni["funds"]
    H = H[H["fund"].isin(funds.keys())].copy()
    H["period"] = pd.to_datetime(H["period"])
    H["hk"] = H["stock"].str.len() == 5
    # 港股重仓（最新一季前十大中港股占净值 ≥ 20%）
    lastp = H["period"].max()
    hkpct = H[(H["period"] == lastp) & H["hk"]].groupby("fund")["pct"].sum()
    hk_heavy = set(hkpct[hkpct >= float((cfg.get("funds") or {}).get("hk_threshold", 20))].index)
    keep = {c for c, f in funds.items() if f.get("in_top")} | hk_heavy
    H = H[H["fund"].isin(keep)]
    H = H.rename(columns={"fund": "holder", "stock": "key"})
    cnt = H.groupby("period")["holder"].nunique()
    full = cnt[cnt >= max(10, cnt.max() * 0.6)].index
    periods = sorted(full)[-12:]

    def sector_of(k, nm):
        if len(k) == 5:
            if k in HK_OVERRIDE:
                return HK_OVERRIDE[k]
            return HK_TO_GICS.get(hkind.get(k, ""), "其他")
        return SW_TO_GICS.get(swm.get(k, ""), "其他")

    def label_of(k, nm):
        return nm

    mine = []
    for s in cfg["stocks"]:
        if s.get("hk_code"):
            mine.append(str(s["hk_code"]).zfill(5))
    out, lk, px, sec, names = analyze(H[["holder", "period", "key", "name", "shares", "value"]],
                                      lambda h: funds.get(h, {}).get("name", h), periods, sector_of, label_of, "亿元",
                                      top_lookup=800, extra_rows=mine)
    P = sorted(periods)
    # 港股配置比例（前十大中港股市值占比）
    hk_ratio = []
    for p in P:
        g = H[H["period"] == p]
        tv = g["value"].sum()
        hk_ratio.append(r(g[g["hk"]]["value"].sum() / tv * 100, 1) if tv else None)
    # 自选股的基金持仓
    my = []
    for s in cfg["stocks"]:
        if not s.get("hk_code"):
            continue
        k = str(s["hk_code"]).zfill(5)
        x = lk.get(k)
        if not x:
            my.append({"code": s["code"], "key": k, "name": s["name"], "value": 0, "funds": 0})
            continue
        v, n, sh = x["v"], x["n"], x["s"]
        my.append({"code": s["code"], "key": k, "name": s["name"], "value": v[-1] or 0, "funds": n[-1],
                   "funds_prev": n[-2] if len(n) > 1 else None,
                   "shchg": r((sh[-1] / sh[-2] - 1) * 100, 1) if len(sh) > 1 and sh[-1] and sh[-2] else None,
                   "series": v})
    my.sort(key=lambda x: -(x["value"] or 0))
    flist = []
    for c in keep:
        f = funds.get(c, {})
        g = H[(H["holder"] == c) & (H["period"] == P[-1])]
        flist.append({"code": c, "name": f.get("name"), "mgr": f.get("mgr"), "scale": f.get("scale"),
                      "hk_pct": r(hkpct.get(c, 0), 1), "group": "港股重仓" if c in hk_heavy else "A股规模前列",
                      "top": g.sort_values("value", ascending=False)["name"].head(5).tolist()})
    flist.sort(key=lambda x: -(x["scale"] or 0))
    out.update({"generated_at": now_str(), "unit": "亿元", "hk_ratio": hk_ratio, "mine": my, "funds": flist,
                "n_top": sum(1 for c in keep if funds.get(c, {}).get("in_top")), "n_hk": len(hk_heavy), "warnings": WARN})
    write_json("funds.json", out)
    write_json("funds_stocks.json", {"periods": out["periods"], "stocks": lk})
    return out


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    for fn in (build_13f, build_funds):
        try:
            fn(cfg)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            warn(f"{fn.__name__} 失败：{e}")


if __name__ == "__main__":
    main()
