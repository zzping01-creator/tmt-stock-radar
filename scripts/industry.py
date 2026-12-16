#!/usr/bin/env python3
"""
行业景气与事件（只用免费公开数据，不调用 Alpha派）

  data/semi.json          半导体景气：台湾月营收（证交所 / 柜买中心 OpenAPI，历史用 FinMind 回补）+ 统计局电子产品产量
  data/ai_heat.json       AI 模型热度：OpenRouter 调用量排行 / 厂商份额，Hugging Face 下载量
  data/internet.json      互联网景气：游戏版号（新闻出版署）、iOS 中国游戏畅销榜、统计局网上零售 / 快递 / 通信 / 软件
  data/macro_events.json  宏观事件日历：美联储议息、BLS（手动维护）、BEA、统计局发布日程

累积的历史放在 data/mkt/ 下。日志只打印数量和日期。
用法：python scripts/industry.py [semi|ai|internet|macro ...]（不写参数 = 全部）
"""
import json
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from html import unescape
from pathlib import Path

import pandas as pd
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MKT = DATA / "mkt"
HKT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36",
      "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
TODAY = datetime.now(HKT).date()
WARN = []
import os  # noqa: E402
DEBUG = Path(os.environ["DEBUG_DIR"]) if os.environ.get("DEBUG_DIR") else None
if DEBUG:
    DEBUG.mkdir(parents=True, exist_ok=True)


def warn(m):
    WARN.append(m)
    print("  ! " + m, flush=True)


def now_str():
    return datetime.now(HKT).strftime("%Y-%m-%d %H:%M")


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def write_json(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False, default=str), encoding="utf-8")


def get(url, tries=3, timeout=40, **kw):
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=timeout, **kw)
            if r.status_code == 200:
                if r.encoding and r.encoding.lower() == "iso-8859-1":
                    r.encoding = r.apparent_encoding
                return r
        except Exception:  # noqa: BLE001
            pass
        time.sleep(2 + 3 * i)
    return None


def num(x):
    try:
        v = float(str(x).replace(",", "").strip())
        return v if v == v and abs(v) != float("inf") else None
    except Exception:  # noqa: BLE001
        return None


def rd(x, d=1):
    return None if x is None or x != x else round(float(x), d)


def text(html):
    html = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()


def cells(tr):
    return [text(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]


# ---------- 统计局（akshare 新站接口；与 macro.py 同一来源） ----------
def nbs(path, rows, period="2019-"):
    """rows={输出名: (指标名关键字...)} → {输出名: pd.Series(index=月末 Timestamp)}"""
    import akshare as ak
    df = ak.macro_china_nbs_nation(kind="月度数据", path=path, period=period)
    out = {}
    if df is None or df.empty:
        return out
    idx = []
    for c in df.columns:
        m = re.match(r"(\d{4})年(\d{1,2})月", str(c))
        idx.append(pd.Timestamp(int(m.group(1)), int(m.group(2)), 1) + pd.offsets.MonthEnd(0) if m else pd.NaT)
    for name, keys in rows.items():
        hit = next((i for i in df.index if all(k in str(i) for k in keys)), None)
        if hit is None:
            continue
        s = pd.Series(pd.to_numeric(df.loc[hit].values, errors="coerce"), index=idx).dropna()
        s = s[s.index.notna()].sort_index()
        s = s[~s.index.duplicated(keep="last")]
        if len(s):
            out[name] = s
    return out


def nbs_jobs(jobs):
    out, src = {}, {}
    for path, rows, label in jobs:
        try:
            got = nbs(path, rows)
            for k, s in got.items():
                out[k] = s
                src[k] = label
        except Exception as e:  # noqa: BLE001
            warn(f"统计局 {path.split('>')[-1].strip()} 失败：{type(e).__name__}")
        time.sleep(0.5)
    print(f"  统计局：取到 {len(out)} 个序列", flush=True)
    return out, src


def packm(s, n=60, d=1):
    if s is None or not len(s):
        return None
    s = s.iloc[-n:]
    return {"d": [x.strftime("%Y-%m") for x in s.index], "v": [rd(v, d) for v in s.values]}


def last(s, d=1):
    if s is None or not len(s):
        return None, None
    return rd(s.iloc[-1], d), s.index[-1].strftime("%Y-%m")


def series_rows(S, src, spec):
    """spec=[(key, 名称, 单位, 说明)] → 表格行 + 图表数据"""
    rows = []
    for key, name, unit, why in spec:
        s = S.get(key)
        if s is None or not len(s):
            continue
        v, m = last(s)
        prev = rd(s.iloc[-2]) if len(s) > 1 else None
        rows.append({"key": key, "name": name, "unit": unit, "v": v, "prev": prev, "month": m, "why": why,
                     "src": src.get(key, "国家统计局"), "hist": packm(s, 60), "spark": [rd(x) for x in s.iloc[-24:].values]})
    return rows


# ============================================================ 2 半导体景气
def tw_openapi(market):
    url = "https://openapi.twse.com.tw/v1/opendata/t187ap05_L" if market == "L" else "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"
    r = get(url, timeout=60)
    return r.json() if r else []


def finmind(code, start):
    r = get(f"https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockMonthRevenue&data_id={code}&start_date={start}", timeout=60)
    if not r:
        return []
    js = r.json()
    return js.get("data", []) if js.get("status") == 200 else []


def build_semi(cfg):
    print("== 半导体景气", flush=True)
    lst = cfg.get("tw_revenue") or []
    p = MKT / "tw_revenue.csv"
    df = pd.read_csv(p, dtype={"code": str}) if p.exists() else pd.DataFrame(columns=["code", "ym", "rev"])
    # 每月最新：证交所 / 柜买中心 OpenAPI（单位：千元新台币）
    new = []
    for mk in ("L", "O"):
        codes = {x["code"] for x in lst if x.get("market", "L") == mk}
        if not codes:
            continue
        rows = tw_openapi(mk)
        if not rows:
            warn(f"台湾 OpenAPI（{'上市' if mk == 'L' else '上柜'}）取数失败")
        for x in rows:
            c = str(x.get("公司代號", "")).strip()
            if c not in codes:
                continue
            ym = str(x.get("資料年月", ""))
            if len(ym) < 4:
                continue
            y, m = int(ym[:-2]) + 1911, int(ym[-2:])
            cur, prev_y = num(x.get("營業收入-當月營收")), num(x.get("營業收入-去年當月營收"))
            if cur is not None:
                new.append({"code": c, "ym": f"{y}-{m:02d}", "rev": cur / 1e5})  # 亿元新台币
            if prev_y is not None:
                new.append({"code": c, "ym": f"{y - 1}-{m:02d}", "rev": prev_y / 1e5, "_weak": 1})
    # 历史回补：不足 36 个月的公司用 FinMind
    have = df.groupby("code")["ym"].nunique().to_dict() if len(df) else {}
    n_fm = 0
    for x in lst:
        if have.get(x["code"], 0) >= 36:
            continue
        rows = finmind(x["code"], f"{TODAY.year - 5}-01-01")
        for r in rows:
            y, m = int(r.get("revenue_year", 0)), int(r.get("revenue_month", 0))
            if y and m and r.get("revenue") is not None:
                new.append({"code": x["code"], "ym": f"{y}-{m:02d}", "rev": float(r["revenue"]) / 1e8, "_weak": 1})
        n_fm += 1 if rows else 0
        time.sleep(1.2)
    if new:
        nd = pd.DataFrame(new)
        nd["_weak"] = nd.get("_weak", 0).fillna(0) if "_weak" in nd else 0
        old = df.assign(_weak=0.5)
        allr = pd.concat([old, nd], ignore_index=True)
        # 同一月份：当月 OpenAPI 值（_weak=0）优先，其次已有缓存，最后 FinMind / 去年同月字段
        allr = allr.sort_values("_weak").drop_duplicates(["code", "ym"], keep="first")
        df = allr[["code", "ym", "rev"]].sort_values(["code", "ym"])
        df.to_csv(p, index=False)
    print(f"  台湾月营收：{df['code'].nunique() if len(df) else 0} 家，FinMind 回补 {n_fm} 家，最新月份 {df['ym'].max() if len(df) else '-'}", flush=True)

    df["rev"] = pd.to_numeric(df["rev"], errors="coerce")
    df = df.dropna(subset=["rev"])
    comp, groups = [], {}
    latest_ym = df["ym"].max() if len(df) else None
    for x in lst:
        d = df[df["code"] == x["code"]].set_index("ym")["rev"].sort_index()
        if not len(d):
            continue
        d.index = pd.PeriodIndex(d.index, freq="M")
        d = d[~d.index.duplicated()].asfreq("M")
        yoy = (d / d.shift(12) - 1) * 100
        mom = (d / d.shift(1) - 1) * 100
        r3 = d.rolling(3).sum()
        yoy3 = (r3 / r3.shift(12) - 1) * 100
        ytd = d.groupby(d.index.year).cumsum()
        ytd_yoy = (ytd / ytd.shift(12) - 1) * 100
        lm = d.dropna().index[-1]
        comp.append({"code": x["code"], "name": x["name"], "group": x["group"], "ym": str(lm), "rev": rd(d[lm], 1),
                     "yoy": rd(yoy.get(lm)), "mom": rd(mom.get(lm)), "yoy3": rd(yoy3.get(lm)), "ytd_yoy": rd(ytd_yoy.get(lm)),
                     "stale": str(lm) != latest_ym,
                     "spark": [rd(v) for v in yoy.iloc[-24:].values],
                     "hist": {"d": [str(i) for i in d.index[-60:]], "v": [rd(v, 1) for v in d.values[-60:]]},
                     "yoy_hist": {"d": [str(i) for i in yoy.index[-48:]], "v": [rd(v) for v in yoy.values[-48:]]}})
        groups.setdefault(x["group"], []).append(d)
    gout = []
    for g, ss in groups.items():
        tot = pd.concat(ss, axis=1)
        # 只在所有成员都有数据的月份求和，避免缺数造成假波动
        tot = tot.dropna().sum(axis=1)
        if len(tot) < 13:
            continue
        tot = tot.asfreq("M")
        r3 = tot.rolling(3).sum()
        yoy = (tot / tot.shift(12) - 1) * 100
        y3 = (r3 / r3.shift(12) - 1) * 100
        gout.append({"name": g, "n": len(ss), "ym": str(tot.dropna().index[-1]), "yoy": rd(yoy.iloc[-1]), "yoy3": rd(y3.iloc[-1]),
                     "yoy3_hist": {"d": [str(i) for i in y3.index[-48:]], "v": [rd(v) for v in y3.values[-48:]]}})

    S, src = nbs_jobs([
        ("工业 > 工业主要产品产量 > 集成电路", {"ic": ("集成电路产量_当期值",), "ic_yoy": ("集成电路产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 智能手机", {"phone_yoy": ("智能手机产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 微型计算机设备", {"pc_yoy": ("微型计算机设备产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 光电子器件", {"opto_yoy": ("光电子器件产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 移动通信基站设备", {"bs_yoy": ("移动通信基站设备产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 工业机器人", {"irobot_yoy": ("工业机器人产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业主要产品产量 > 服务机器人", {"srobot_yoy": ("服务机器人产量_同比增长",)}, "国家统计局"),
        ("工业 > 工业分大类行业增加值增长速度 (2018-至今) ", {"elec_va_yoy": ("计算机、通信和其他电子设备制造业增加值_同比增长",)}, "国家统计局"),
        ("工业 > 工业分大类行业出口交货值 (2018-至今)  > 计算机、通信和其他电子设备制造业",
         {"elec_ex_yoy": ("出口交货值_同比增长",)}, "国家统计局"),
    ])
    nrows = series_rows(S, src, [
        ("ic_yoy", "集成电路产量 同比", "%", "国产芯片需求与国产替代"),
        ("elec_va_yoy", "电子行业增加值 同比", "%", "计算机、通信和其他电子设备制造业"),
        ("elec_ex_yoy", "电子行业出口交货值 同比", "%", "外需"),
        ("phone_yoy", "智能手机产量 同比", "%", "手机链"),
        ("pc_yoy", "微型计算机产量 同比", "%", "PC / 服务器整机"),
        ("opto_yoy", "光电子器件产量 同比", "%", "光模块等"),
        ("bs_yoy", "移动通信基站设备产量 同比", "%", "运营商资本开支"),
        ("irobot_yoy", "工业机器人产量 同比", "%", "机器人"),
        ("srobot_yoy", "服务机器人产量 同比", "%", "机器人"),
    ])
    ic = S.get("ic")
    out = {"generated_at": now_str(), "latest_ym": latest_ym, "companies": comp, "groups": gout, "nbs": nrows,
           "ic": packm(ic, 60), "warnings": [w for w in WARN]}
    write_json("semi.json", out)
    print(f"  写入 semi.json：{len(comp)} 家公司，{len(gout)} 个分组，统计局 {len(nrows)} 项", flush=True)


# ============================================================ 5 AI 模型热度
CN_AUTHORS = {"deepseek": "DeepSeek", "qwen": "通义千问（阿里）", "alibaba": "阿里", "z-ai": "智谱", "thudm": "智谱", "moonshotai": "月之暗面",
              "minimax": "MiniMax", "tencent": "腾讯", "baidu": "百度", "bytedance": "字节跳动", "bytedance-seed": "字节跳动",
              "xiaomi": "小米", "stepfun-ai": "阶跃星辰", "stepfun": "阶跃星辰", "meituan": "美团", "kwaipilot": "快手", "inclusionai": "蚂蚁",
              "baichuan": "百川", "01-ai": "零一万物"}
HF_ORGS = [("deepseek-ai", "DeepSeek", "中国"), ("Qwen", "通义千问（阿里）", "中国"), ("zai-org", "智谱", "中国"), ("THUDM", "智谱", "中国"),
           ("MiniMaxAI", "MiniMax", "中国"), ("moonshotai", "月之暗面", "中国"), ("tencent", "腾讯", "中国"), ("baidu", "百度", "中国"),
           ("XiaomiMiMo", "小米", "中国"), ("ByteDance-Seed", "字节跳动", "中国"), ("meituan-longcat", "美团", "中国"),
           ("meta-llama", "Meta", "美国"), ("google", "谷歌", "美国"), ("openai", "OpenAI", "美国"), ("microsoft", "微软", "美国"),
           ("nvidia", "英伟达", "美国"), ("mistralai", "Mistral", "欧洲")]


def or_parse(html):
    chunks = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', html, re.S)
    s = "".join(json.loads('"' + c + '"') for c in chunks)
    cellp = r'\["\$","\$L\w+",null,\{"children":%s\}\]'
    model = re.compile(r'"\$L\w+","([^"]+)",\{"children":\[' + cellp % r'(\d+)' + "," + cellp % r'"([^"]*)"' + "," + cellp % r'"([^"]*)"'
                       + "," + cellp % r'"([^"]*)"' + "," + cellp % r'"([^"]*)"')
    author = re.compile(r'"\$L\w+","([^"]+)",\{"children":\[' + cellp % r'(\d+)' + "," + cellp % r'"([^"]*)"' + r',null,'
                        + cellp % r'"([^"]*)"' + "," + cellp % r'"([^"]*)"')
    out = {"models": [], "authors": [], "week": None}
    i = s.find("Top models this month, as text")
    if i >= 0:
        seg = s[i:i + 30000]
        j = seg.find("as text", 40)
        seg = seg[:j] if j > 0 else seg
        for slug, rk, name, au, tok, chg in model.findall(seg)[:20]:
            out["models"].append({"rank": int(rk), "slug": slug, "name": name, "author": au, "tokens": tok, "chg": chg,
                                  "cn": CN_AUTHORS.get(au, "")})
        # 同一表里第二组是"新上榜"等，只取第一组（rank 从 1 递增）
        ms, seen = [], 0
        for m in out["models"]:
            if m["rank"] <= seen:
                break
            ms.append(m)
            seen = m["rank"]
        out["models"] = ms
    i = s.find("Market share by model author, as text")
    if i >= 0:
        seg = s[i:i + 30000]
        mw = re.search(r"week beginning (\w+ \d{1,2}, \d{4})", seg)
        if mw:
            out["week"] = datetime.strptime(mw.group(1), "%b %d, %Y").date().isoformat()
        for slug, rk, name, share, chg in author.findall(seg)[:40]:
            out["authors"].append({"rank": int(rk), "slug": slug, "name": name, "share": num(share.rstrip("%")), "chg": chg,
                                   "cn": CN_AUTHORS.get(slug, "")})
    return out


def to_tokens(t):
    m = re.match(r"([\d.]+)\s*([KMBT]?)", t or "")
    if not m:
        return None
    return float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}[m.group(2)]


def build_ai_heat(cfg):
    print("== AI 模型热度", flush=True)
    out = {"generated_at": now_str(), "or": None, "or_hist": None, "hf": None, "hf_hist": None}
    # OpenRouter
    r = get("https://openrouter.ai/rankings", timeout=60)
    p = MKT / "openrouter_share.csv"
    hist = pd.read_csv(p) if p.exists() else pd.DataFrame(columns=["week", "author", "name", "share"])
    if r:
        try:
            o = or_parse(r.text)
            if o["week"] and o["authors"]:
                nd = pd.DataFrame([{"week": o["week"], "author": a["slug"], "name": a["name"], "share": a["share"]} for a in o["authors"]])
                hist = pd.concat([hist, nd], ignore_index=True).drop_duplicates(["week", "author"], keep="last")
                hist.to_csv(p, index=False)
            cn_share = sum(a["share"] or 0 for a in o["authors"] if a["cn"])
            mt = sum(to_tokens(m["tokens"]) or 0 for m in o["models"])
            cn_tok = sum(to_tokens(m["tokens"]) or 0 for m in o["models"] if m["cn"])
            out["or"] = {**o, "cn_share": rd(cn_share), "cn_top_tok_share": rd(cn_tok / mt * 100) if mt else None}
            print(f"  OpenRouter：模型 {len(o['models'])} 个，厂商 {len(o['authors'])} 家，周 {o['week']}", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"OpenRouter 解析失败：{type(e).__name__}")
    else:
        warn("OpenRouter 取数失败")
    if len(hist):
        hist["cn"] = hist["author"].map(lambda a: 1 if a in CN_AUTHORS else 0)
        wk = sorted(hist["week"].unique())[-52:]
        h = hist[hist["week"].isin(wk)]
        cn = h[h["cn"] == 1].groupby("week")["share"].sum().reindex(wk).fillna(0)
        top = h.groupby("name")["share"].mean().sort_values(ascending=False).index[:8]
        out["or_hist"] = {"weeks": wk, "cn": [rd(v) for v in cn.values],
                          "authors": [{"name": n, "v": [rd(v) for v in h[h["name"] == n].set_index("week")["share"].reindex(wk).values]} for n in top]}
    # Hugging Face：每个机构下载量最高的 50 个模型的近 30 天下载量之和
    rows = []
    for org, name, region in HF_ORGS:
        rr = get(f"https://huggingface.co/api/models?author={org}&sort=downloads&direction=-1&limit=50", timeout=40)
        if not rr:
            continue
        try:
            ms = rr.json()
        except Exception:  # noqa: BLE001
            continue
        dl = sum(m.get("downloads", 0) or 0 for m in ms)
        top = max(ms, key=lambda m: m.get("downloads", 0) or 0) if ms else {}
        rows.append({"org": org, "name": name, "region": region, "dl30": dl, "top": top.get("id", ""), "top_dl": top.get("downloads", 0),
                     "likes": sum(m.get("likes", 0) or 0 for m in ms)})
        time.sleep(0.4)
    print(f"  Hugging Face：{len(rows)} 个机构", flush=True)
    hp = MKT / "hf_downloads.csv"
    hh = pd.read_csv(hp) if hp.exists() else pd.DataFrame(columns=["date", "org", "dl30"])
    if rows:
        nd = pd.DataFrame([{"date": TODAY.isoformat(), "org": x["org"], "dl30": x["dl30"]} for x in rows])
        hh = pd.concat([hh, nd], ignore_index=True).drop_duplicates(["date", "org"], keep="last")
        hh.to_csv(hp, index=False)
        agg = {}
        for x in rows:
            a = agg.setdefault(x["name"], {"name": x["name"], "region": x["region"], "dl30": 0, "top": x["top"], "top_dl": 0})
            a["dl30"] += x["dl30"]
            if x["top_dl"] > a["top_dl"]:
                a["top"], a["top_dl"] = x["top"], x["top_dl"]
        tot = sum(a["dl30"] for a in agg.values()) or 1
        lst = sorted(agg.values(), key=lambda a: -a["dl30"])
        for a in lst:
            a["share"] = rd(a["dl30"] / tot * 100)
            a["dl30_m"] = rd(a["dl30"] / 1e6, 1)
        out["hf"] = {"rows": lst, "cn_share": rd(sum(a["dl30"] for a in lst if a["region"] == "中国") / tot * 100)}
    if len(hh):
        reg = {o: r for o, _, r in HF_ORGS}
        hh["region"] = hh["org"].map(reg)
        piv = hh.pivot_table(index="date", columns="region", values="dl30", aggfunc="sum").sort_index().iloc[-180:]
        share = (piv.get("中国", 0) / piv.sum(axis=1) * 100)
        out["hf_hist"] = {"d": list(piv.index), "cn_share": [rd(v) for v in share.values]}
    out["warnings"] = [w for w in WARN if "OpenRouter" in w or "Hugging" in w]
    write_json("ai_heat.json", out)


# ============================================================ 3 互联网景气
NPPA = {"domestic": "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/gcwlyxspxx/", "import": "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/jkwlyxspxx/"}


def nppa_month_links(kind, pages=3):
    out = []
    for pg in range(pages):
        u = NPPA[kind] + ("index.html" if pg == 0 else f"index_{pg}.html")
        r = get(u)
        if not r:
            break
        if DEBUG:
            (DEBUG / f"nppa_{kind}_{pg}.html").write_text(r.text, encoding="utf-8")
        for a, t in re.findall(r'href="([^"]+\.html?)"[^>]*>([^<]{4,60})', r.text):
            m = re.search(r"(\d{4})年(\d{1,2})月", t)
            if m and "审批" in t:
                out.append((f"{m.group(1)}-{int(m.group(2)):02d}", requests.compat.urljoin(u, a), t.strip()))
        time.sleep(0.5)
    return out


def nppa_parse(html):
    games = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        c = cells(tr)
        if len(c) >= 7 and c[0].isdigit():
            # 序号 名称 申报类别（页面脚本填写，抓到的是占位符）出版单位 运营单位 批复文号 出版物号 批准时间：从右往左取
            games.append({"name": c[1], "pub": c[-5], "op": c[-4], "no": c[-3], "date": c[-1]})
    return games


def match_co(text_, comps):
    for c in comps:
        if any(k.lower() in (text_ or "").lower() for k in c["kw"]):
            return c["name"]
    return ""


def build_internet(cfg):
    print("== 互联网景气", flush=True)
    icfg = cfg.get("internet") or {}
    comps = icfg.get("game_companies") or []
    out = {"generated_at": now_str(), "companies": [{"name": c["name"], "code": c.get("code", "")} for c in comps]}

    # ---------- 版号 ----------
    cache = load_json(MKT / "nppa.json", {"domestic": {}, "import": {}})
    cache.setdefault("import", {})
    n_new = 0
    # 国产：每月一页
    for ym, u, t in nppa_month_links("domestic", pages=3 if len(cache["domestic"]) < 12 else 1):
        if ym in cache["domestic"] and ym < (TODAY.replace(day=1) - timedelta(days=40)).strftime("%Y-%m"):
            continue
        r = get(u, timeout=60)
        if not r:
            continue
        g = nppa_parse(r.text)
        if g:
            if ym not in cache["domestic"] or len(cache["domestic"][ym]) != len(g):
                n_new += 1
            cache["domestic"][ym] = g
        time.sleep(0.5)
    # 进口：每年一页，全年在同一页里陆续追加；按批准时间归到月份
    r = get(NPPA["import"])
    years = []
    if r:
        for a, t in re.findall(r'href="([^"]+\.html?)"[^>]*>\s*([^<]{4,60})', r.text):
            m = re.match(r"(\d{4})年进口网络游戏审批信息", t.strip())
            if m and int(m.group(1)) >= TODAY.year - 2:
                years.append((int(m.group(1)), requests.compat.urljoin(NPPA["import"], a)))
    done_years = set(cache.get("import_years", []))
    for y, u in years:
        if y in done_years and y < TODAY.year:
            continue
        rr = get(u, timeout=60)
        if not rr:
            continue
        gs = nppa_parse(rr.text)
        for ym in [k for k in cache["import"] if k.startswith(str(y))]:
            del cache["import"][ym]
        for g in gs:
            m = re.match(r"(\d{4})年(\d{1,2})月", g["date"])
            if m:
                cache["import"].setdefault(f"{m.group(1)}-{int(m.group(2)):02d}", []).append(g)
        done_years.add(y)
        n_new += 1
        time.sleep(0.5)
    cache["import_years"] = sorted(done_years)
    (MKT / "nppa.json").write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    months = sorted(set(cache["domestic"]) | set(cache["import"]))[-36:]
    print(f"  版号：国产 {len(cache['domestic'])} 个月、进口 {len(cache['import'])} 个月，本次更新 {n_new} 个月，最新 {months[-1] if months else '-'}", flush=True)
    by_co = {}
    for kind in ("domestic", "import"):
        for ym, gs in cache[kind].items():
            for g in gs:
                co = match_co(g["pub"] + " " + g["op"], comps)
                g["co"] = co
                if co:
                    by_co.setdefault(co, {}).setdefault(ym, 0)
                    by_co[co][ym] += 1
    last12 = months[-12:]
    latest = months[-1] if months else None
    out["games"] = {
        "months": months,
        "domestic": [len(cache["domestic"].get(m, [])) for m in months],
        "import": [len(cache["import"].get(m, [])) for m in months],
        "latest": latest,
        "latest_list": ([{**g, "kind": "国产"} for g in cache["domestic"].get(latest, [])] + [{**g, "kind": "进口"} for g in cache["import"].get(latest, [])]) if latest else [],
        "by_co": [{"name": c["name"], "code": c.get("code", ""), "n12": sum(by_co.get(c["name"], {}).get(m, 0) for m in last12),
                   "n_latest": by_co.get(c["name"], {}).get(latest, 0),
                   "list": [g["name"] for k in ("domestic", "import") for m in last12[::-1] for g in cache[k].get(m, []) if g.get("co") == c["name"]][:30]}
                  for c in comps],
    }

    # ---------- iOS 中国游戏畅销榜 ----------
    r = get("https://itunes.apple.com/cn/rss/topgrossingapplications/limit=200/genre=6014/json", timeout=60)
    hp = MKT / "ios_grossing.csv"
    hist = pd.read_csv(hp, dtype={"id": str}) if hp.exists() else pd.DataFrame(columns=["date", "rank", "id", "name", "artist", "co"])
    if r:
        try:
            es = r.json()["feed"]["entry"]
            rows = []
            for k, e in enumerate(es, 1):
                nm = e["im:name"]["label"]
                art = e.get("im:artist", {}).get("label", "")
                bid = e.get("id", {}).get("attributes", {}).get("im:bundleId", "")
                rights = e.get("rights", {}).get("label", "")
                rows.append({"date": TODAY.isoformat(), "rank": k, "id": e.get("id", {}).get("attributes", {}).get("im:id", ""),
                             "name": nm, "artist": art, "co": match_co(f"{art} {bid} {rights}", comps)})
            hist = pd.concat([hist[hist["date"] != TODAY.isoformat()], pd.DataFrame(rows)], ignore_index=True)
            keep = sorted(hist["date"].unique())[-400:]
            hist = hist[hist["date"].isin(keep)]
            hist.to_csv(hp, index=False)
            print(f"  iOS 畅销榜：{len(rows)} 款，累计 {hist['date'].nunique()} 天", flush=True)
        except Exception as e:  # noqa: BLE001
            warn(f"iOS 畅销榜解析失败：{type(e).__name__}")
    else:
        warn("iOS 畅销榜取数失败")
    if len(hist):
        hist["id"] = hist["id"].astype(str)
        days = sorted(hist["date"].unique())
        d0 = days[-1]

        def rank_on(n):
            target = (date.fromisoformat(d0) - timedelta(days=n)).isoformat()
            cand = [d for d in days if d <= target]
            if not cand:
                return {}, None
            dd = cand[-1]
            return hist[hist["date"] == dd].set_index("id")["rank"].to_dict(), dd
        r7, d7 = rank_on(7)
        r30, d30 = rank_on(30)
        cur = hist[hist["date"] == d0].sort_values("rank")
        top = []
        for _, x in cur.head(100).iterrows():
            top.append({"rank": int(x["rank"]), "name": x["name"], "artist": x["artist"], "co": x["co"] if isinstance(x["co"], str) else "",
                        "r7": r7.get(x["id"]), "r30": r30.get(x["id"])})
        # 各公司在前 100 名中的款数和得分（第 1 名 100 分，第 100 名 1 分）
        h = hist[hist["rank"] <= 100].copy()
        h["pts"] = 101 - h["rank"]
        h["co"] = h["co"].fillna("")
        piv = h[h["co"] != ""].pivot_table(index="date", columns="co", values="pts", aggfunc="sum").reindex(days).fillna(0)
        cnt = h[h["co"] != ""].pivot_table(index="date", columns="co", values="rank", aggfunc="count").reindex(days).fillna(0)
        cos = list(piv.iloc[-1].sort_values(ascending=False).index) if len(piv) else []
        out["ios"] = {"date": d0, "d7": d7, "d30": d30, "n_days": len(days), "top": top,
                      "co_now": [{"co": c, "n100": int(cnt[c].iloc[-1]), "pts": int(piv[c].iloc[-1]),
                                  "pts7": int(piv[c].loc[d7]) if d7 in piv.index else None,
                                  "pts30": int(piv[c].loc[d30]) if d30 in piv.index else None} for c in cos],
                      "co_hist": {"d": days[-180:], "rows": [{"co": c, "v": [int(v) for v in piv[c].values[-180:]]} for c in cos[:8]]}}

    # ---------- 统计局 ----------
    S, src = nbs_jobs([
        ("国内贸易 > 网上商品和服务零售额", {"online_cum": ("网上商品和服务零售额累计增长",), "online_goods_cum": ("网上商品零售额累计增长",),
                                         "online_food": ("吃类商品网上零售额累计增长",), "online_wear": ("穿类商品网上零售额累计增长",),
                                         "online_use": ("用类商品网上零售额累计增长",), "online_service": ("网上服务零售额累计增长",),
                                         "online_goods_lvl": ("网上商品零售额累计值",)}, "国家统计局"),
        ("国内贸易 > 社会消费品零售总额", {"retail_cum_lvl": ("社会消费品零售总额累计值",), "retail_yoy": ("社会消费品零售总额_同比增长",)}, "国家统计局"),
        ("国内贸易 > 服务零售额", {"service_cum": ("服务零售额累计增长",)}, "国家统计局"),
        ("国内贸易 > 限上单位商品零售类值 > 通讯器材类", {"telecom_eq_yoy": ("通讯器材类商品零售类值_同比增长",)}, "国家统计局"),
        ("邮电通信 > 邮政业务量", {"express_yoy": ("快递量__同比增长",), "express": ("快递量__当期值",), "express_cum": ("快递量_累计增长",)}, "国家统计局（国家邮政局数据）"),
        ("邮电通信 > 邮电业务收入", {"express_rev_yoy": ("快递业务收入__同比增长",), "tel_rev_yoy": ("电信业务收入__同比增长",)}, "国家统计局"),
        ("邮电通信 > 电信业务量", {"mobile_data_yoy": ("移动互联网接入流量__同比增长",), "users_5g": ("5G移动电话用户__期末值",)}, "国家统计局（工信部数据）"),
        ("邮电通信 > 软件业务收入", {"soft_cum": ("软件业务收入_累计增长",), "its_cum": ("信息技术服务收入_累计增长",)}, "国家统计局（工信部数据）"),
    ])
    # 实物商品网上零售额占社零比重（累计值）
    if "online_goods_lvl" in S and "retail_cum_lvl" in S:
        a, b = S["online_goods_lvl"].align(S["retail_cum_lvl"], join="inner")
        S["online_ratio"] = (a / b * 100).dropna()
        src["online_ratio"] = "国家统计局（计算）"
    if "express" in S:
        S["express"] = S["express"] / 1e4  # 亿件
    out["nbs"] = series_rows(S, src, [
        ("online_goods_cum", "实物商品网上零售额 累计同比", "%", "电商大盘（阿里、京东、拼多多、唯品会）"),
        ("online_cum", "网上商品和服务零售额 累计同比", "%", "含线上服务（外卖、旅游等）"),
        ("online_service", "网上服务零售额 累计同比", "%", "美团、携程、同程"),
        ("online_ratio", "实物网上零售占社零比重 累计", "%", "线上渗透率"),
        ("online_food", "吃类网上零售 累计同比", "%", ""), ("online_wear", "穿类网上零售 累计同比", "%", ""),
        ("online_use", "用类网上零售 累计同比", "%", ""),
        ("service_cum", "服务零售额 累计同比", "%", "本地生活与出行"),
        ("express_yoy", "快递业务量 当月同比", "%", "电商件量（京东物流、满帮）"),
        ("express", "快递业务量 当月", "亿件", ""),
        ("express_rev_yoy", "快递业务收入 当月同比", "%", "单价 × 件量"),
        ("telecom_eq_yoy", "限额以上通讯器材零售 当月同比", "%", "手机消费（国补）"),
        ("mobile_data_yoy", "移动互联网流量 当月同比", "%", "流量需求"),
        ("tel_rev_yoy", "电信业务收入 当月同比", "%", "三大运营商"),
        ("users_5g", "5G 移动电话用户", "万户", ""),
        ("soft_cum", "软件业务收入 累计同比", "%", "软件与云"),
        ("its_cum", "信息技术服务收入 累计同比", "%", "云服务、IT 服务"),
    ])
    out["warnings"] = [w for w in WARN if any(k in w for k in ("版号", "iOS", "统计局"))]
    write_json("internet.json", out)
    print(f"  写入 internet.json：版号 {len(months)} 个月，统计局 {len(out['nbs'])} 项", flush=True)


# ============================================================ 4 宏观事件日历
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September",
                                       "October", "November", "December"], 1)}


def fomc_dates():
    r = get("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", timeout=60)
    if not r:
        warn("美联储议息日程取数失败")
        return []
    html = r.text
    ev = []
    parts = re.split(r"<h4[^>]*>\s*<a[^>]*>\s*(\d{4}) FOMC Meetings", html)
    for k in range(1, len(parts) - 1, 2):
        y = int(parts[k])
        if y < TODAY.year:
            continue
        seg = parts[k + 1]
        mons = re.findall(r'fomc-meeting__month[^>]*>\s*(?:<strong>)?\s*([A-Za-z/]+)', seg)
        days = re.findall(r'fomc-meeting__date[^>]*>\s*([^<]+)<', seg)
        for mon, dd in zip(mons, days):
            mon = mon.split("/")[-1]
            m = re.match(r"(\d{1,2})(?:-(\d{1,2}))?(\*?)", dd.strip())
            if mon not in MONTHS or not m:
                continue
            day = int(m.group(2) or m.group(1))
            mi = MONTHS[mon]
            try:
                d = date(y, mi, day)
            except ValueError:
                continue
            ev.append({"date": d.isoformat(), "title": "美联储议息决议" + ("（含点阵图）" if m.group(3) else ""), "region": "美国",
                       "src": "美联储", "confidence": "确定", "time": "北京时间次日 03:00"})
    return ev


def bea_dates():
    r = get("https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics", timeout=60)
    if not r:
        warn("BEA 发布日程取数失败")
        return []
    ev = []
    for blk in r.text.split("BEGIN:VEVENT")[1:]:
        md = re.search(r"DTSTART[^:]*:(\d{8})", blk)
        ms = re.search(r"SUMMARY[^:]*:(.+)", blk)
        if not (md and ms):
            continue
        t = ms.group(1).strip()
        d = datetime.strptime(md.group(1), "%Y%m%d").date()
        name = None
        if t.startswith("GDP"):
            name = "美国 GDP"
        elif "Personal Income and Outlays" in t:
            name = "美国 PCE 物价 / 个人收支"
        elif "International Trade in Goods and Services" in t:
            name = "美国贸易差额"
        if name:
            per = re.search(r"(\d)\w{2} Quarter (\d{4})", t)
            pm = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})", t)
            tag = f"{per.group(2)} 年 Q{per.group(1)}" if per else (f"{pm.group(2)} 年 {MONTHS[pm.group(1)]} 月" if pm else "")
            ev.append({"date": d.isoformat(), "title": name + (f"（{tag}）" if tag else ""), "region": "美国", "src": "BEA",
                       "confidence": "确定", "time": "北京时间 21:30"})
    return ev


NBS_ROWS = [("国民经济运行情况", "中国经济数据（工业、社零、固投、地产）", "10:00"), ("采购经理指数", "中国官方 PMI", "9:30"),
            ("居民消费价格指数", "中国 CPI / PPI", "9:30")]


def nbs_schedule():
    try:
        from curl_cffi import requests as cr  # 统计局官网用 requests 握手失败；akshare 取统计局数据用的也是 curl_cffi
        r = cr.get("https://www.stats.gov.cn/sj/fbrc/bnxxfb/", timeout=40)
        html = r.content.decode("utf-8", "ignore") if r.status_code == 200 else ""
    except Exception:  # noqa: BLE001
        html = ""
    if not html:
        warn("统计局发布日程取数失败")
        return [], None
    my = re.search(r"(\d{4})年国家统计局主要统计信息发布日程表", text(html))
    year = int(my.group(1)) if my else TODAY.year
    found = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        c = cells(tr)
        if len(c) >= 14 and c[0].isdigit():
            for key, title, tm in NBS_ROWS:
                if c[1].startswith(key) and key not in found:
                    found[key] = (title, tm, c[2:14])
    ev = []
    for key, (title, tm, ms) in found.items():
        for mi, v in enumerate(ms, 1):
            m = re.match(r"(\d{1,2})/", v)
            if not m:
                continue
            ev.append({"date": date(year, mi, int(m.group(1))).isoformat(), "title": title, "region": "中国", "src": "国家统计局",
                       "confidence": "确定", "time": tm})
    return ev, year


def build_macro_events(cfg):
    print("== 宏观事件日历", flush=True)
    mc = cfg.get("macro_calendar") or {}
    ev = fomc_dates() + bea_dates()
    for d, t in (mc.get("bls") or []):
        ev.append({"date": d, "title": t, "region": "美国", "src": "BLS 年度日程", "confidence": "确定", "time": "北京时间 21:30"})
    nb, year = nbs_schedule()
    ev += nb
    # 统计局下一年日程通常 12 月底公布；公布前按上一年同月日期推算
    if year and nb:
        for x in list(nb):
            d = date.fromisoformat(x["date"])
            try:
                d2 = date(d.year + 1, d.month, d.day)
            except ValueError:
                continue
            while d2.weekday() >= 5:
                d2 += timedelta(days=1)
            ev.append({**x, "date": d2.isoformat(), "confidence": "推算", "src": "按上一年统计局日程推算"})
    # LPR：每月 20 日（遇节假日顺延），中国人民银行授权全国银行间同业拆借中心公布
    for k in range(0, 13):
        y, m = TODAY.year + (TODAY.month - 1 + k) // 12, (TODAY.month - 1 + k) % 12 + 1
        d = date(y, m, 20)
        while d.weekday() >= 5:
            d += timedelta(days=1)
        ev.append({"date": d.isoformat(), "title": "中国 LPR 报价", "region": "中国", "src": "规则推算（每月 20 日，遇节假日顺延）",
                   "confidence": "推算", "time": "9:00"})
    for d, t in (mc.get("manual") or []):
        ev.append({"date": d, "title": t, "region": "", "src": "手动（config.yaml）", "confidence": "确定", "time": ""})
    lo, hi = (TODAY - timedelta(days=14)).isoformat(), (TODAY + timedelta(days=400)).isoformat()
    ev = [e for e in ev if lo <= e["date"] <= hi]
    # 同一天同一标题去重（确定优先）
    ev.sort(key=lambda e: (e["date"], e["title"], e["confidence"] != "确定"))
    seen, uniq = set(), []
    for e in ev:
        k = (e["date"], e["title"].split("（")[0])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(e)
    write_json("macro_events.json", {"generated_at": now_str(), "events": uniq, "warnings": [w for w in WARN if "日程" in w]})
    print(f"  写入 macro_events.json：{len(uniq)} 项（美联储 {sum(1 for e in uniq if e['src'] == '美联储')}，"
          f"统计局 {sum(1 for e in uniq if '统计局' in e['src'])}，BEA {sum(1 for e in uniq if e['src'] == 'BEA')}）", flush=True)


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    MKT.mkdir(parents=True, exist_ok=True)
    jobs = {"semi": build_semi, "ai": build_ai_heat, "internet": build_internet, "macro": build_macro_events}
    want = [a for a in sys.argv[1:] if a in jobs] or list(jobs)
    bad = 0
    for k in want:
        t0 = time.time()
        try:
            jobs[k](cfg)
        except Exception:  # noqa: BLE001
            bad += 1
            print(f"  ! {k} 失败", flush=True)
            traceback.print_exc()
        print(f"  （{k} 用时 {time.time() - t0:.0f} 秒）", flush=True)
    sys.exit(1 if bad == len(want) else 0)


if __name__ == "__main__":
    main()
