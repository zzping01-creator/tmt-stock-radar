#!/usr/bin/env python3
"""
私有情报（Alpha派 Open API）→ data/intel.json

  每只股票：近 30 天内资 / 外资研报、机构点评的数量与最新标题（不转载正文）
  AI 简报：用 PaiPai 问答按股票生成"主流看法 / 分歧 / 催化剂"摘要，每次运行最多生成 qa_per_run 只

  研报和点评列表每天只拉一次（香港时间），同一天内的后续运行直接复用；AI 简报按关注度轮换刷新。
  公开日志里只打印数量，不打印标题或内容。
"""
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
AP_BASE = os.environ.get("ALPHAPAI_BASE_URL", "https://open-api.rabyte.cn").rstrip("/")
AP_KEY = os.environ.get("ALPHAPAI_API_KEY", "").strip()
FORCE = "--force" in sys.argv or os.environ.get("INTEL_FORCE") == "1"
WARN = []
STATS = {"calls": 0, "throttled": 0, "errors": 0}


def warn(m):
    print("WARN:", m, flush=True)
    WARN.append(m)


class APError(Exception):
    def __init__(self, code):
        super().__init__(f"code {code}")
        self.code = code


def ap(path, body=None, method="POST", pause=1.0):
    """调 Alpha派；遇到限流（42900 / HTTP 429）退避重试两次。"""
    for attempt in range(3):
        time.sleep(pause)
        STATS["calls"] += 1
        hdr = {"app-agent": AP_KEY}
        if method == "POST":
            hdr["Content-Type"] = "application/json; charset=utf-8"
            r = requests.post(AP_BASE + path, headers=hdr, data=json.dumps(body or {}, ensure_ascii=False).encode("utf-8"),
                              timeout=(10, 60))
        else:
            r = requests.get(AP_BASE + path, headers=hdr, timeout=(10, 30))
        try:
            j = r.json()
        except ValueError:
            j = {"code": r.status_code}
        code = j.get("code") if isinstance(j, dict) else r.status_code
        if code == 200000:
            return j.get("data")
        if code in (42900, 429) or r.status_code == 429:
            STATS["throttled"] += 1
            time.sleep(4 * (attempt + 1))
            continue
        STATS["errors"] += 1
        raise APError(code)
    raise APError(42900)


def points():
    try:
        d = ap("/alpha/open-api/v1/points/saas/account", method="GET", pause=0.2) or {}
        for k in ("totalPoints", "points", "availablePoints", "balance"):
            if isinstance(d.get(k), (int, float)):
                return d[k]
        tot = (d.get("neverExpirePoints") or 0) + sum(b.get("points") or 0 for b in d.get("expiringBatches") or [])
        return tot
    except Exception:  # noqa: BLE001
        return None


def tags(x, key):
    return [t.get("name") for t in (x.get(key) or []) if isinstance(t, dict) and t.get("name")]


def symbols(s):
    """一只股票在 Alpha派 里可能的代码写法（同一数组内是"或"的关系）。"""
    out = []
    if s.get("hk_code"):
        hk = str(s["hk_code"]).zfill(5)
        out += [hk + ".HK", hk[1:] + ".HK", str(int(hk)) + ".HK"]
    cc = s.get("consensus_code") or s["code"]
    if not cc.endswith(".HK"):
        out += [cc, cc + ".O", cc + ".N", cc + ".US"]
    return list(dict.fromkeys(out))


def list_items(path, base, s, symcache):
    """先按代码查；没结果再按股票名查。记住真正返回的代码写法。"""
    key = s["code"]
    known = symcache.get(key)
    body = dict(base, stockCombSymbol=[known] if known else symbols(s))
    try:
        d = ap(path, body) or {}
    except APError as e:
        if e.code == 42900:
            raise
        d = {}  # 代码写法不被接受时，改按名称查
    items = d.get("data") or []
    total = d.get("totalSize")
    if not items and not known:
        nm = s["name"]
        body = dict(base, stockName=[nm, nm + "-W", nm + "-SW", nm + "-S"])
        d = ap(path, body) or {}
        items = d.get("data") or []
        total = d.get("totalSize")
    # 从返回的股票标签里学到代码写法
    if items and not known:
        cands = set(symbols(s))
        for it in items:
            for t in it.get("stockTag") or []:
                c = (t or {}).get("code")
                if c and (c in cands or (t.get("name") or "").startswith(s["name"])):
                    symcache[key] = c
                    break
            if key in symcache:
                break
    return items, total


def days_ago(ts, today):
    try:
        return (today - date.fromisoformat(str(ts)[:10])).days
    except ValueError:
        return 999


def collect_lists(cfg, today, old):
    symcache = old.get("symbols") or {}
    start = (today - timedelta(days=30)).isoformat()
    out = {}
    t0 = time.time()
    budget = float((cfg.get("alphapai") or {}).get("list_budget_sec", 420))
    for s in cfg["stocks"]:
        if time.time() - t0 > budget:
            warn("机构观点：研报/点评列表达到时间上限，未完成的股票沿用上次数据")
            break
        rec = {"reports": [], "comments": []}
        try:
            for scope in ("domestic", "foreign"):
                items, total = list_items("/alpha/open-api/v1/report/list",
                                          {"reportScope": scope, "page": 1, "pageSize": 50, "startDate": start,
                                           "endDate": today.isoformat()}, s, symcache)
                for it in items:
                    rec["reports"].append({
                        "title": (it.get("titleCn") or it.get("title") or "").strip()[:120],
                        "time": str(it.get("reportTime") or "")[:10],
                        "scope": "外资" if scope == "foreign" else "内资",
                        "type": it.get("reportTypeLabel") or "",
                        "inst": (tags(it, "institutionTag") or [""])[0],
                        "pages": it.get("pageCount"),
                        "deep": any("深度" in t for t in tags(it, "reportFeatureTag")),
                    })
            items, _ = list_items("/alpha/open-api/v1/comments/list",
                                  {"page": 1, "pageSize": 50, "commentScope": "all", "startDate": start,
                                   "endDate": today.isoformat()}, s, symcache)
            for it in items:
                rec["comments"].append({
                    "title": (it.get("title") or "").strip()[:120],
                    "time": str(it.get("commentTime") or "")[:16],
                    "inst": (tags(it, "institutionTag") or [""])[0],
                    "valuable": it.get("commentScope") == "valuable",
                })
        except APError as e:
            print(f"  {s['code']}: Alpha派 {e}", flush=True)
            continue
        except Exception as e:  # noqa: BLE001
            print(f"  {s['code']}: 请求失败 {str(e)[:60]}", flush=True)
            continue
        out[s["code"]] = rec
    return out, symcache


QUESTION = ("{name}（{code}）最近两周卖方研报、机构点评和调研纪要里的核心观点是什么？请用中文分三部分简要回答："
            "1）主流看法，以及评级、盈利预测或目标价的变化；2）主要分歧和担忧；3）近期值得关注的催化剂和时间点。"
            "每部分 2 到 3 条要点，总共不超过 350 字。")


def make_briefs(cfg, today, stocks_rank, old_briefs):
    ac = cfg.get("alphapai") or {}
    n_max = int(ac.get("qa_per_run", 6))
    refresh = int(ac.get("brief_refresh_days", 5))
    names = {s["code"]: s for s in cfg["stocks"]}
    todo = []
    for code in stocks_rank:
        b = old_briefs.get(code)
        if b and days_ago(b.get("date"), today) < refresh:
            continue
        todo.append(code)
        if len(todo) >= n_max:
            break
    if not todo:
        return old_briefs, 0
    print(f"  AI 简报：本次生成 {len(todo)} 只", flush=True)
    pend = {}
    for code in todo:
        s = names[code]
        q = QUESTION.format(name=s["name"], code=code)
        try:
            d = ap("/alpha/open-api/v1/paipai/qa-text/add",
                   {"question": q, "mode": "Flash", "isAutoRoute": True,
                    "requestSelectStartTime": (today - timedelta(days=14)).isoformat(),
                    "requestSelectEndTime": today.isoformat()}, pause=1.5) or {}
            if d.get("questionId"):
                pend[code] = d["questionId"]
        except Exception as e:  # noqa: BLE001
            print(f"  {code}: 简报提交失败 {str(e)[:60]}", flush=True)
    briefs = dict(old_briefs)
    done = 0
    t0 = time.time()
    while pend and time.time() - t0 < float(ac.get("qa_wait_sec", 300)):
        time.sleep(8)
        for code, qid in list(pend.items()):
            try:
                d = ap("/alpha/open-api/v1/paipai/qa-text/status", {"questionId": qid}, pause=0.3) or {}
            except Exception:  # noqa: BLE001
                continue
            st = d.get("status")
            if st == 1:
                ans = (d.get("answer") or "").strip()
                refs = []
                for r in (d.get("references") or [])[:10]:
                    refs.append({"n": r.get("rank"), "title": (r.get("title") or "")[:100], "type": r.get("type"),
                                 "inst": r.get("instShortName") or "", "date": str(r.get("publishDate") or "")[:10]})
                if ans:
                    briefs[code] = {"date": today.isoformat(), "answer": ans[:2500], "refs": refs}
                    done += 1
                pend.pop(code)
            elif st in (0, 5):
                pend.pop(code)
    if pend:
        print(f"  AI 简报：{len(pend)} 只等待超时，下次再生成", flush=True)
    return briefs, done


def build(cfg):
    print("== 私有情报（Alpha派）", flush=True)
    p = DATA / "intel.json"
    cp = DATA / "intel_cache.json"  # 当天的完整列表和代码写法，页面不读
    old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    cache = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    old = {**old, "lists": cache.get("lists") or {}, "symbols": cache.get("symbols") or {}}
    if not AP_KEY:
        print("  未配置 ALPHAPAI_API_KEY，跳过")
        return old or None
    today = datetime.now(HKT).date()
    p0 = points()
    lists = old.get("lists") or {}
    symcache = old.get("symbols") or {}
    if FORCE or old.get("lists_date") != today.isoformat():
        new, symcache = collect_lists(cfg, today, old)
        lists = {**lists, **new}
        lists_date = today.isoformat() if new else old.get("lists_date")
        print(f"  研报/点评列表更新 {len(new)} 只", flush=True)
    else:
        lists_date = old.get("lists_date")
        print("  研报/点评列表今天已更新，复用", flush=True)

    rows = []
    for s in cfg["stocks"]:
        L = lists.get(s["code"]) or {"reports": [], "comments": []}
        rep, com = L.get("reports") or [], L.get("comments") or []
        r7 = sum(1 for x in rep if days_ago(x["time"], today) <= 7)
        r30 = len(rep)
        c7 = sum(1 for x in com if days_ago(x["time"], today) <= 7)
        insts = sorted(set(x["inst"] for x in rep if x["inst"]))
        heat = None
        if r30 >= 4:
            heat = round(r7 / (r30 / 30 * 7), 2)  # 近 7 日研报数 ÷ 30 日平均周度数
        rows.append({"code": s["code"], "name": s["name"], "sector": s.get("sector"), "sub": s.get("sub"),
                     "r7": r7, "r30": r30, "foreign30": sum(1 for x in rep if x["scope"] == "外资"),
                     "deep30": sum(1 for x in rep if x.get("deep")), "inst30": len(insts), "c7": c7, "c30": len(com),
                     "heat": heat,
                     "reports": sorted(rep, key=lambda x: x["time"], reverse=True)[:8],
                     "comments": sorted(com, key=lambda x: x["time"], reverse=True)[:8]})
    # 简报优先级：近 7 日研报 + 点评越多越先刷新
    rank = [r["code"] for r in sorted(rows, key=lambda r: -(r["r7"] * 2 + r["c7"] + r["r30"] * 0.2))]
    briefs, done = make_briefs(cfg, today, rank, old.get("briefs") or {})
    for r in rows:
        b = briefs.get(r["code"])
        r["brief_date"] = b.get("date") if b else None
    p1 = points()
    used = (p0 - p1) if isinstance(p0, (int, float)) and isinstance(p1, (int, float)) else None
    cp.write_text(json.dumps({"lists": lists, "symbols": symcache}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "lists_date": lists_date,
           "rows": rows, "briefs": briefs,
           "stats": {"briefs": len(briefs), "new_briefs": done},
           "warnings": WARN}
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  写出 data/intel.json：研报 {sum(r['r30'] for r in rows)} 篇、点评 {sum(r['c30'] for r in rows)} 条、"
          f"简报 {len(briefs)} 只（本次新增 {done}）；请求 {STATS['calls']} 次，限流 {STATS['throttled']} 次，"
          f"错误 {STATS['errors']} 次" + (f"，消耗研值 {used}" if used is not None else ""), flush=True)
    return out


if __name__ == "__main__":
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    build(cfg)
