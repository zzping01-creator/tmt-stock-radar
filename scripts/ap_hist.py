#!/usr/bin/env python3
"""
回测用：Alpha派 研报 / 点评 / 纪要的历史列表（只用列表接口，不调 PaiPai，不取正文）→ data/mkt/ap_hist.json

  只在回测分支上跑；样本股票在 SAMPLE。按月分窗口、逐页取。
  研值保护：每只股票前后查余额，累计消耗超过 MAX_POINTS 立即停止。
  公开日志只打印数量、日期和研值，不打印标题或内容。
"""
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alphapai_intel as A  # noqa: E402

ROOT = A.ROOT
OUT = ROOT / "data" / "mkt" / "ap_hist.json"
MAX_POINTS = float(os.environ.get("AP_HIST_MAX_POINTS", "40"))
START = date.fromisoformat(os.environ.get("AP_HIST_START", "2025-08-01"))
END = date.fromisoformat(os.environ.get("AP_HIST_END", "2026-12-15"))
SAMPLE = ["0700.HK", "9988.HK", "3690.HK", "9618.HK", "9888.HK", "9999.HK", "9961.HK", "1024.HK", "0941.HK",
          "9626.HK", "1698.HK", "2076.HK", "6618.HK", "9901.HK", "0241.HK", "0762.HK", "0728.HK", "0780.HK",
          "2400.HK", "2618.HK"]
PS = 50
KEYS = {}


def months(a, b):
    cur = a
    while cur <= b:
        nxt = (cur.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield cur, min(nxt - timedelta(days=1), b)
        cur = nxt


def paged(path, base, page_key):
    out = []
    for p in range(1, 41):
        d = A.ap(path, dict(base, **{page_key: p}), pause=0.6) or {}
        if not KEYS.get(path):
            KEYS[path] = sorted(d.keys()) if isinstance(d, dict) else type(d).__name__
            items0 = (d.get("data") or []) if isinstance(d, dict) else []
            if items0:
                KEYS[path + "#item"] = sorted(items0[0].keys())
        items = d.get("data") or []
        out += items
        if len(items) < PS:
            break
    return out


POS = ["超预期", "好于预期", "超出预期", "改善", "提速", "加速", "回暖", "修复", "拐点", "上修", "上调", "强劲", "亮眼",
       "景气", "突破", "高增", "扭亏", "向好", "利好", "优于", "稳健", "份额提升", "beat", "upside", "accelerat", "improv"]
NEG = ["不及预期", "低于预期", "承压", "放缓", "下滑", "下降", "恶化", "疲弱", "拖累", "下修", "下调", "竞争加剧", "压力",
       "亏损", "减速", "走弱", "收缩", "不确定", "担忧", "利空", "低迷", "miss", "downside", "decelerat", "weak", "pressure"]


def tone(txt):
    """正文只在运行时打分，不入库：返回 (正面词数, 负面词数)。"""
    t = (txt or "").lower()
    return sum(t.count(w.lower()) for w in POS), sum(t.count(w.lower()) for w in NEG)


def content_text(it):
    for k in ("content", "summary", "abstract", "brief", "contentCn", "summaryCn", "aiSummary"):
        v = it.get(k)
        if isinstance(v, str) and len(v) > 10:
            return v
    return ""


def one_stock(s, symcache):
    syms = A.symbols(s, symcache.get(s["code"]))
    rec = {"reports": [], "comments": [], "meetings": []}
    for a, b in months(START, END):
        for scope in ("domestic", "foreign"):
            base = {"reportScope": scope, "pageSize": PS, "startDate": a.isoformat(), "endDate": b.isoformat(),
                    "stockCombSymbol": syms}
            for it in paged("/alpha/open-api/v1/report/list", base, "page"):
                rec["reports"].append({
                    "t": (it.get("titleCn") or it.get("title") or "").strip()[:140],
                    "d": str(it.get("reportTime") or "")[:10], "sc": "F" if scope == "foreign" else "D",
                    "ty": it.get("reportTypeLabel") or "", "i": (A.tags(it, "institutionTag") or [""])[0],
                    "deep": any("深度" in t for t in A.tags(it, "reportFeatureTag")),
                    "n": len(it.get("stockTag") or []),
                })
        base = {"pageSize": PS, "commentScope": "all", "startDate": a.isoformat(), "endDate": b.isoformat(),
                "stockCombSymbol": syms}
        for it in paged("/alpha/open-api/v1/comments/list", base, "page"):
            rec["comments"].append({
                "t": (it.get("title") or "").strip()[:140], "d": str(it.get("commentTime") or "")[:10],
                "i": (A.tags(it, "institutionTag") or [""])[0], "v": it.get("commentScope") == "valuable",
                "n": len(it.get("stockTag") or []),
            })
            ct = content_text(it)
            if ct:
                rec["comments"][-1].update(dict(zip(("cp", "cn"), tone(ct)), cl=len(ct)))
        for mk in A.markets(s):
            base = {"meetingMarketType": mk, "pageSize": PS, "stockCombSymbol": syms,
                    "beginTime": a.isoformat() + " 00:00:00", "endTime": b.isoformat() + " 23:59:59"}
            try:
                items = paged("/alpha/open-api/v1/summary/list", base, "pageNum")
            except A.APError as e:
                if e.code == 42900:
                    raise
                continue
            for it in items:
                ct = [A.MEET_TYPES.get((t or {}).get("code"), (t or {}).get("name") or "") for t in it.get("meetingContentType") or []]
                rec["meetings"].append({
                    "id": it.get("summaryId"), "t": (it.get("title") or "").strip()[:140],
                    "d": str(it.get("meetingTime") or it.get("publishTime") or "")[:10], "ty": "、".join([c for c in ct if c][:2]),
                    "ex": any(((t or {}).get("code") == "executive_attended") for t in it.get("meetingTag") or []),
                    "m": round((it.get("durationSeconds") or 0) / 60), "n": len(it.get("stockTag") or []),
                })
    seen, uniq = set(), []
    for m in rec["meetings"]:
        k = m.pop("id", None) or (m["t"], m["d"])
        if k not in seen:
            seen.add(k)
            uniq.append(m)
    rec["meetings"] = uniq
    return rec


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    if not A.AP_KEY:
        print("未配置 ALPHAPAI_API_KEY")
        return
    cache = json.loads((ROOT / "data" / "intel_cache.json").read_text(encoding="utf-8"))
    symcache = {k: (v if isinstance(v, list) else [v]) for k, v in (cache.get("symbols") or {}).items()}
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"stocks": {}}
    by = {s["code"]: s for s in cfg["stocks"]}
    p0 = A.points()
    print(f"研值余额读取：{'成功' if p0 is not None else '失败'}；窗口 {START} ~ {END}；上限 {MAX_POINTS:.0f}", flush=True)
    if p0 is None:
        print("读不到研值余额，不运行")
        return
    used = 0.0
    sample = SAMPLE if os.environ.get("AP_HIST_ALL") != "1" else [s["code"] for s in cfg["stocks"]]
    for code in sample:
        if code in old["stocks"] and os.environ.get("AP_HIST_FORCE") != "1":
            continue
        t0 = time.time()
        c0 = A.STATS["calls"]
        try:
            rec = one_stock(by[code], symcache)
        except A.APError as e:
            print(f"  {code}: 错误 {e}", flush=True)
            continue
        old["stocks"][code] = rec
        p = A.points()
        used = p0 - p if p is not None else used
        print(f"  {code}: 研报 {len(rec['reports'])}、点评 {len(rec['comments'])}、纪要 {len(rec['meetings'])}；"
              f"请求 {A.STATS['calls'] - c0} 次，{time.time() - t0:.0f} 秒；累计研值 {used:.1f}", flush=True)
        old["meta"] = {"start": START.isoformat(), "end": END.isoformat(), "points_used": used, "keys": KEYS,
                       "calls": A.STATS["calls"]}
        OUT.write_text(json.dumps(old, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        if used >= MAX_POINTS:
            print(f"研值消耗 {used:.1f} 达到上限，停止", flush=True)
            break
    print(f"完成：{len(old['stocks'])} 只；请求 {A.STATS['calls']} 次，限流 {A.STATS['throttled']}，错误 {A.STATS['errors']}；研值 {used:.1f}")


if __name__ == "__main__":
    main()
