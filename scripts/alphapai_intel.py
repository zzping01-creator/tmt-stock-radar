#!/usr/bin/env python3
"""
私有情报（Alpha派 Open API）→ data/intel.json

  每只股票近 30 天：
    研报（内资 / 外资）、机构点评、会议纪要（业绩会 / 公司交流 / 专家交流等）的数量和最新标题（不转载正文）
    评级与目标价变动：从研报 / 点评标题里识别（首次覆盖、上调 / 下调评级、目标价调整）
  AI 观点简报：PaiPai 问答按股票生成"主流看法 / 分歧 / 催化剂 / 与上次相比的变化"

  列表每天只拉一次（香港时间），同一天后续运行复用；简报每只股票 brief_refresh_days 天更新一次。
  单次运行消耗研值达到 max_points_per_run（默认 1000）即停止所有 Alpha派 调用。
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
BUDGET = {"p0": None, "max": 1000, "stopped": False, "used": None}


def ap_stocks(cfg):
    """本次允许调用 Alpha派 的股票。scope=test 只跑 test_tickers（测试阶段省研值），full 跑全部，off 不调用。
    环境变量 ALPHAPAI_SCOPE 可临时覆盖（手动运行时选择）。"""
    ac = cfg.get("alphapai") or {}
    scope = (os.environ.get("ALPHAPAI_SCOPE") or ac.get("scope") or "test").strip().lower()
    if scope == "off":
        return scope, []
    if scope == "full":
        return scope, list(cfg["stocks"])
    keep = set(ac.get("test_tickers") or ["0700.HK", "9988.HK", "3690.HK"])
    return "test", [s for s in cfg["stocks"] if s["code"] in keep]


def warn(m):
    print("WARN:", m, flush=True)
    WARN.append(m)


class APError(Exception):
    def __init__(self, code):
        super().__init__(f"code {code}")
        self.code = code


class BudgetStop(Exception):
    pass


# ------------------------------------------------------------ 调用与研值上限
def _raw(path, body=None, method="POST", pause=1.0):
    for attempt in range(3):
        time.sleep(pause)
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
    """研值余额（查询本身不消耗研值）。"""
    try:
        d = _raw("/alpha/open-api/v1/points/saas/account", method="GET", pause=0.2) or {}
        for k in ("totalPoints", "points", "availablePoints", "balance", "totalBalance"):
            if isinstance(d.get(k), (int, float)):
                return float(d[k])
        return float((d.get("neverExpirePoints") or 0) + sum(b.get("points") or 0 for b in d.get("expiringBatches") or []))
    except Exception:  # noqa: BLE001
        return None


def check_budget(force=False):
    if BUDGET["stopped"]:
        raise BudgetStop()
    if BUDGET["p0"] is None or not (force or STATS["calls"] % 20 == 0):
        return
    p = points()
    if p is None:
        return
    BUDGET["used"] = BUDGET["p0"] - p
    if BUDGET["used"] >= BUDGET["max"]:
        BUDGET["stopped"] = True
        warn(f"私有情报：本次运行已消耗研值 {BUDGET['used']:.0f}，达到上限 {BUDGET['max']:.0f}，暂停 Alpha派 调用")
        raise BudgetStop()


def ap(path, body=None, method="POST", pause=1.0):
    check_budget()
    STATS["calls"] += 1
    return _raw(path, body, method, pause)


# ------------------------------------------------------------ 股票代码
def tags(x, key):
    return [t.get("name") for t in (x.get(key) or []) if isinstance(t, dict) and t.get("name")]


def symbols(s, learned=None):
    """一只股票在 Alpha派 里可能的代码写法（数组内为"或"）：港股、美股 ADR、A 股都带上。"""
    out = []
    if s.get("hk_code"):
        hk = str(s["hk_code"]).zfill(5)
        out += [hk + ".HK", hk[1:] + ".HK", str(int(hk)) + ".HK"]
    cc = s.get("consensus_code") or s["code"]
    if not cc.endswith(".HK"):
        out += [cc, cc + ".O", cc + ".N", cc + ".US"]
    if s.get("a_code"):
        out.append(s["a_code"])
    if isinstance(learned, str):
        learned = [learned]
    return list(dict.fromkeys(out + list(learned or [])))


def list_items(path, base, s, symcache):
    """按全部代码写法查；没结果再按股票名查。记住返回里出现的代码写法。"""
    key = s["code"]
    try:
        d = ap(path, dict(base, stockCombSymbol=symbols(s, symcache.get(key)))) or {}
    except APError as e:
        if e.code == 42900:
            raise
        d = {}
    items = d.get("data") or []
    if not items:
        nm = s["name"]
        try:
            d = ap(path, dict(base, stockName=[nm, nm + "-W", nm + "-SW", nm + "-S"])) or {}
            items = d.get("data") or []
        except APError as e:
            if e.code == 42900:
                raise
    if items:
        known = set(symbols(s)) | set(symcache.get(key) or [])
        learned = set(symcache.get(key) or [])
        for it in items:
            for t in it.get("stockTag") or []:
                c = (t or {}).get("code")
                if c and (c in known or (t.get("name") or "").startswith(s["name"])):
                    learned.add(c)
        if learned:
            symcache[key] = sorted(learned)
    return items


def days_ago(ts, today):
    try:
        return (today - date.fromisoformat(str(ts)[:10])).days
    except ValueError:
        return 999


# ------------------------------------------------------------ 评级与目标价（从标题识别）
R_BULL = r"买入|增持|强烈推荐|强推|推荐|跑赢大盘|跑赢行业|跑赢|优于大市|\bOW\b|\bBuy\b|Overweight|Outperform|Accumulate"
R_NEU = r"中性|持有|同步大市|\bEW\b|\bHold\b|Neutral|Equal[- ]?weight|Market Perform|In-Line"
R_BEAR = r"减持|卖出|跑输|\bUW\b|\bSell\b|Underweight|Underperform"
RX_RATING = re.compile(f"({R_BULL})|({R_NEU})|({R_BEAR})")
RX_NORATING = re.compile(r"未评级|无评级|未予评级|Not Rated|\bNR\b")
RX_INIT = re.compile(r"首次覆盖|首予|首次给予|首次评级|Initiat", re.I)
RX_UP = re.compile(r"上调评级|评级上调|上调至.{0,6}(评级|买入|增持|跑赢|推荐|优于)|升级至|Upgrade", re.I)
RX_DOWN = re.compile(r"下调评级|评级下调|下调至.{0,6}(评级|持有|中性|减持|卖出|跑输)|降级至|Downgrade", re.I)
RX_RESUME = re.compile(r"恢复.{0,4}(覆盖|评级)|恢复买入|Resum|Reinstat", re.I)
RX_TP_UP = re.compile(r"上调目标价|目标价上调|提高目标价|目标价提高|(Raise|Lift|Up)s?\s+(our\s+)?(TP|PT|target)|(TP|PT)\s+(raised|up)", re.I)
RX_TP_DN = re.compile(r"下调目标价|目标价下调|降低目标价|目标价降|(Cut|Lower|Trim|Reduce)s?\s+(our\s+)?(TP|PT|target)|(TP|PT)\s+(cut|lowered|down)", re.I)
RX_TP_KEEP = re.compile(r"目标价维持|维持目标价|Maintain\s+(TP|PT)", re.I)
RX_TP_VAL = re.compile(r"目标价[^0-9；;，,。]{0,8}?(\d+(?:\.\d+)?)\s*(美元|港元|港币|元)?|(?:TP|PT|target)\s*(?:to|of|at)?\s*(US\$|HK\$|\$)\s*(\d+(?:\.\d+)?)", re.I)
RX_TP_PCT = re.compile(r"(?:TP|PT|target|目标价)\D{0,12}?by\s*(\d+(?:\.\d+)?)\s*%", re.I)


def parse_rating(title):
    t = title or ""
    out = {}
    ms = list(RX_RATING.finditer(t))
    if ms and not RX_NORATING.search(t):
        m = ms[-1]
        out["rating_word"] = m.group(0)
        out["stance"] = "看多" if m.group(1) else ("中性" if m.group(2) else "看空")
    if RX_INIT.search(t):
        out["action"] = "首次覆盖"
    elif RX_UP.search(t):
        out["action"] = "上调评级"
    elif RX_DOWN.search(t):
        out["action"] = "下调评级"
    elif RX_RESUME.search(t):
        out["action"] = "恢复覆盖"
    if RX_TP_UP.search(t):
        out["tp_dir"] = "上调"
    elif RX_TP_DN.search(t):
        out["tp_dir"] = "下调"
    elif RX_TP_KEEP.search(t):
        out["tp_dir"] = "维持"
    m = RX_TP_VAL.search(t)
    if m:
        g = 1 if m.group(1) else 4
        if t[m.end(g):m.end(g) + 2].lstrip().startswith("%"):  # "下调目标价26%" 是幅度不是价格
            if out.get("tp_dir"):
                out["tp_pct"] = ("+" if out["tp_dir"] == "上调" else "-") + m.group(g) + "%"
        else:
            out["tp"] = (m.group(1) + (m.group(2) or "")) if m.group(1) else ((m.group(3) or "") + m.group(4))
    m = RX_TP_PCT.search(t)
    if m and out.get("tp_dir") and not out.get("tp_pct"):
        out["tp_pct"] = ("+" if out["tp_dir"] == "上调" else "-") + m.group(1) + "%"
    return out if (out.get("stance") or out.get("action") or out.get("tp_dir") or out.get("tp")) else None


def rating_events(rec):
    ev = []
    for kind, items in (("研报", rec.get("reports") or []), ("点评", rec.get("comments") or [])):
        for x in items:
            r = parse_rating(x.get("title"))
            if r:
                ev.append({"time": x["time"][:10], "inst": x.get("inst") or "", "src": kind, "title": x.get("title"), **r})
    ev.sort(key=lambda e: e["time"], reverse=True)
    return ev


# ------------------------------------------------------------ 列表
MEET_TYPES = {"performance_meeting": "业绩会", "company_communication": "公司交流", "expert_communication": "专家交流",
              "company_analysis": "公司分析", "industry_analysis": "行业分析", "conference": "会议", "fund_manager_view": "基金经理"}


def markets(s):
    m = []
    if s.get("hk_code"):
        m.append("HK")
    cc = s.get("consensus_code") or s["code"]
    if not cc.endswith(".HK"):
        m.append("US")
    return m or ["HK"]


def collect_lists(cfg, today, symcache, stocks):
    start = (today - timedelta(days=30)).isoformat()
    out = {}
    t0 = time.time()
    budget = float((cfg.get("alphapai") or {}).get("list_budget_sec", 600))
    for s in stocks:
        if time.time() - t0 > budget:
            warn("私有情报：列表达到时间上限，未完成的股票沿用上次数据")
            break
        rec = {"reports": [], "comments": [], "meetings": []}
        try:
            for scope in ("domestic", "foreign"):
                base = {"reportScope": scope, "page": 1, "pageSize": 50, "startDate": start, "endDate": today.isoformat()}
                items = list_items("/alpha/open-api/v1/report/list", base, s, symcache)
                if not items and scope == "domestic" and s.get("a_code"):  # A+H 股：再单用 A 股代码查一次
                    items = (ap("/alpha/open-api/v1/report/list", dict(base, stockCombSymbol=[s["a_code"]])) or {}).get("data") or []
                for it in items:
                    rec["reports"].append({
                        "title": (it.get("titleCn") or it.get("title") or "").strip()[:140],
                        "time": str(it.get("reportTime") or "")[:10],
                        "scope": "外资" if scope == "foreign" else "内资",
                        "type": it.get("reportTypeLabel") or "",
                        "inst": (tags(it, "institutionTag") or [""])[0],
                        "deep": any("深度" in t for t in tags(it, "reportFeatureTag")),
                    })
            for it in list_items("/alpha/open-api/v1/comments/list",
                                 {"page": 1, "pageSize": 50, "commentScope": "all", "startDate": start,
                                  "endDate": today.isoformat()}, s, symcache):
                rec["comments"].append({
                    "title": (it.get("title") or "").strip()[:140],
                    "time": str(it.get("commentTime") or "")[:16],
                    "inst": (tags(it, "institutionTag") or [""])[0],
                    "valuable": it.get("commentScope") == "valuable",
                })
            for mk in markets(s):
                try:
                    d = ap("/alpha/open-api/v1/summary/list",
                           {"meetingMarketType": mk, "pageNum": 1, "pageSize": 30,
                            "stockCombSymbol": symbols(s, symcache.get(s["code"])),
                            "beginTime": start + " 00:00:00", "endTime": today.isoformat() + " 23:59:59"}) or {}
                except APError as e:
                    if e.code == 42900:
                        raise
                    continue
                for it in d.get("data") or []:
                    ct = [MEET_TYPES.get((t or {}).get("code"), (t or {}).get("name") or "") for t in it.get("meetingContentType") or []]
                    rec["meetings"].append({
                        "title": (it.get("title") or "").strip()[:140],
                        "time": str(it.get("meetingTime") or it.get("publishTime") or "")[:16],
                        "type": "、".join([c for c in ct if c][:2]),
                        "inst": (tags(it, "institutionTag") or [""])[0],
                        "exec": any(((t or {}).get("code") == "executive_attended") for t in it.get("meetingTag") or []),
                        "mins": round((it.get("durationSeconds") or 0) / 60),
                        "id": it.get("summaryId"),
                    })
            seen, uniq = set(), []  # 同一会议在港股、美股下可能各出现一次
            for m in rec["meetings"]:
                k = m.pop("id", None) or (m["title"], m["time"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(m)
            rec["meetings"] = uniq
        except BudgetStop:
            break
        except APError as e:
            print(f"  {s['code']}: Alpha派 {e}", flush=True)
            continue
        except Exception as e:  # noqa: BLE001
            print(f"  {s['code']}: 请求失败 {str(e)[:60]}", flush=True)
            continue
        out[s["code"]] = rec
    return out


# ------------------------------------------------------------ AI 观点简报
QUESTION = ("{name}（{code}）最近两周卖方研报、机构点评和调研纪要里的核心观点是什么？请用中文分四部分回答，每部分用"
            "“1）”“2）”“3）”“4）”开头单独成段：1）主流看法，以及评级、盈利预测或目标价的变化；2）主要分歧和担忧；"
            "3）近期值得关注的催化剂和时间点；4）与上次观点相比的变化。前三部分每部分 2 到 3 条要点。{prev}"
            "总共不超过 450 字。")
PREV = "上次（{date}）的观点摘要如下：「{text}」。第 4 部分请对照它，指出主流看法、分歧或催化剂有没有实质变化；没有就写“无明显变化”。"
NOPREV = "第 4 部分：这是第一次生成，请写“首次生成，暂无对比”。"
RX_PART = re.compile(r"(?:^|\n)\s*(?:#+\s*)?(?:\*\*)?\s*([1-4])\s*[）)]")
RX_NOCHANGE = re.compile(r"无明显变化|没有明显变化|无实质变化|没有实质变化|基本一致|变化不大|首次生成")


def clean_answer(ans):
    """去掉答案前面混进来的过程文字（如"问题分析阶段……{...}"），从第 1 部分开始。"""
    ans = (ans or "").strip()
    m = RX_PART.search(ans)
    if m and m.group(1) == "1" and m.start() > 0:
        ans = ans[m.start():].strip()
    else:
        m = re.search(r"1\s*[）)]", ans)
        if m and m.start() > 0 and re.search(r"阶段|\{", ans[:m.start()]):
            ans = ans[m.start():].strip()
    # 去掉结尾附带的"可能延伸的思考维度"之类
    ans = re.split(r"\n\s*-{3,}\s*\n|\n\s*#*\s*【?可能延伸|\n\s*#*\s*【?延伸(思考|阅读)", ans)[0]
    return ans.strip()


def split_change(ans):
    ms = list(RX_PART.finditer(ans))
    for i, m in enumerate(ms):
        if m.group(1) == "4":
            end = ms[i + 1].start() if i + 1 < len(ms) else len(ans)
            body = ans[m.end():end].strip().lstrip("：:").strip()
            body = re.sub(r"^(与上次(观点)?相比的?(变化)?|观点变化)\**[：:]?\s*", "", body)
            return body.strip("* ")
    return ""


def make_briefs(cfg, today, rank, old_briefs, allowed):
    ac = cfg.get("alphapai") or {}
    n_max = int(ac.get("qa_per_run", 47))
    refresh = int(ac.get("brief_refresh_days", 5))
    names = {s["code"]: s for s in cfg["stocks"]}
    todo = [c for c in rank if c in allowed and not (old_briefs.get(c) and days_ago(old_briefs[c].get("date"), today) < refresh)][:n_max]
    if not todo:
        return old_briefs, 0
    print(f"  AI 简报：需要生成 {len(todo)} 只", flush=True)
    briefs = dict(old_briefs)
    pend = {}
    for code in todo:
        s = names[code]
        ob = old_briefs.get(code)
        if ob and ob.get("answer"):
            core = re.split(r"(?:^|\n)\s*(?:\*\*)?\s*4\s*[）)]", ob["answer"])[0]
            prev = PREV.format(date=ob.get("date"), text=re.sub(r"\[\d+(?:[,，]\s*\d+)*\]", "", core)[:700].replace("\n", " "))
        else:
            prev = NOPREV
        try:
            check_budget(force=True)
            d = ap("/alpha/open-api/v1/paipai/qa-text/add",
                   {"question": QUESTION.format(name=s["name"], code=code, prev=prev), "mode": "Flash", "isAutoRoute": True,
                    "requestSelectStartTime": (today - timedelta(days=14)).isoformat(),
                    "requestSelectEndTime": today.isoformat()}, pause=1.5) or {}
            if d.get("questionId"):
                pend[code] = d["questionId"]
        except BudgetStop:
            break
        except Exception as e:  # noqa: BLE001
            print(f"  {code}: 简报提交失败 {str(e)[:60]}", flush=True)
    done = 0
    t0 = time.time()
    while pend and time.time() - t0 < float(ac.get("qa_wait_sec", 600)):
        time.sleep(8)
        for code, qid in list(pend.items()):
            try:
                d = _raw("/alpha/open-api/v1/paipai/qa-text/status", {"questionId": qid}, pause=0.3) or {}
            except Exception:  # noqa: BLE001
                continue
            st = d.get("status")
            if st == 1:
                ans = clean_answer(d.get("answer"))
                refs = [{"n": r.get("rank"), "title": (r.get("title") or "")[:100], "type": r.get("type"),
                         "inst": r.get("instShortName") or "", "date": str(r.get("publishDate") or "")[:10]}
                        for r in (d.get("references") or [])[:10]]
                if ans:
                    ch = split_change(ans)
                    ob = old_briefs.get(code) or {}
                    briefs[code] = {"date": today.isoformat(), "answer": ans[:3000], "refs": refs, "change": ch[:400],
                                    "changed": bool(ch) and not RX_NOCHANGE.search(ch) and bool(ob.get("answer")),
                                    "prev_date": ob.get("date")}
                    done += 1
                pend.pop(code)
            elif st in (0, 5):
                pend.pop(code)
    if pend:
        print(f"  AI 简报：{len(pend)} 只等待超时，下次再生成", flush=True)
    return briefs, done


# ------------------------------------------------------------ 汇总
def build(cfg):
    print("== 私有情报（Alpha派）", flush=True)
    p = DATA / "intel.json"
    cp = DATA / "intel_cache.json"  # 当天的完整列表和代码写法，页面不读
    old = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    cache = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    if not AP_KEY:
        print("  未配置 ALPHAPAI_API_KEY，跳过")
        return old or None
    ac = cfg.get("alphapai") or {}
    scope, stocks = ap_stocks(cfg)
    allowed = {s["code"] for s in stocks}
    print(f"  范围：{scope}，本次调用 Alpha派 的股票 {len(stocks)} 只（其余沿用已有数据）", flush=True)
    if not stocks:
        return old or None
    BUDGET["max"] = float(ac.get("max_points_per_run", 1000))
    BUDGET["p0"] = points()
    if BUDGET["p0"] is None:
        warn("私有情报：读不到研值余额，无法控制单次消耗，本次跳过 AI 简报")
    today = datetime.now(HKT).date()
    lists = cache.get("lists") or {}
    symcache = {k: (v if isinstance(v, list) else [v]) for k, v in (cache.get("symbols") or {}).items()}
    lists_date = old.get("lists_date")
    dates = cache.get("dates") or {}  # 每只股票列表最后更新日
    try:
        need = [s for s in stocks if FORCE or dates.get(s["code"]) != today.isoformat()
                or "meetings" not in (lists.get(s["code"]) or {})]
        if need:
            new = collect_lists(cfg, today, symcache, need)
            lists = {**lists, **new}
            for k in new:
                dates[k] = today.isoformat()
            lists_date = today.isoformat() if new else lists_date
            print(f"  研报/点评/纪要列表更新 {len(new)} 只", flush=True)
        else:
            print("  研报/点评/纪要列表今天已更新，复用", flush=True)
    except BudgetStop:
        pass

    rows, all_ev = [], []
    for s in cfg["stocks"]:
        L = lists.get(s["code"]) or {}
        rep, com, mt = L.get("reports") or [], L.get("comments") or [], L.get("meetings") or []
        r7 = sum(1 for x in rep if days_ago(x["time"], today) <= 7)
        r30 = len(rep)
        ev = rating_events(L)
        for e in ev:
            all_ev.append({"code": s["code"], "name": s["name"], **e})
        latest = {}  # 每家机构最新的评级立场
        for e in ev:
            if e.get("stance") and e["inst"] and e["inst"] not in latest:
                latest[e["inst"]] = e["stance"]
        st = list(latest.values())
        rows.append({"code": s["code"], "name": s["name"], "sector": s.get("sector"), "sub": s.get("sub"),
                     "r7": r7, "r30": r30, "foreign30": sum(1 for x in rep if x["scope"] == "外资"),
                     "deep30": sum(1 for x in rep if x.get("deep")), "inst30": len(set(x["inst"] for x in rep if x["inst"])),
                     "c7": sum(1 for x in com if days_ago(x["time"], today) <= 7), "c30": len(com),
                     "m30": len(mt), "m_exec": sum(1 for x in mt if x.get("exec")),
                     "m_expert": sum(1 for x in mt if "专家" in (x.get("type") or "")),
                     "heat": round(r7 / (r30 / 30 * 7), 2) if r30 >= 4 else None,
                     "bull": st.count("看多"), "neutral": st.count("中性"), "bear": st.count("看空"),
                     "up30": sum(1 for e in ev if e.get("action") == "上调评级" or e.get("tp_dir") == "上调"),
                     "down30": sum(1 for e in ev if e.get("action") == "下调评级" or e.get("tp_dir") == "下调"),
                     "ratings": ev[:12],
                     "reports": sorted(rep, key=lambda x: x["time"], reverse=True)[:8],
                     "comments": sorted(com, key=lambda x: x["time"], reverse=True)[:8],
                     "meetings": sorted(mt, key=lambda x: x["time"], reverse=True)[:10]})
    rank = [r["code"] for r in sorted(rows, key=lambda r: -(r["r7"] * 2 + r["c7"] + r["m30"] * 0.5 + r["r30"] * 0.2))]
    briefs = old.get("briefs") or {}
    done = 0
    if BUDGET["p0"] is not None and not BUDGET["stopped"]:
        try:
            briefs, done = make_briefs(cfg, today, rank, briefs, allowed)
        except BudgetStop:
            pass
    for b in briefs.values():  # 旧简报补一遍清洗
        b["answer"] = clean_answer(b.get("answer"))
        b["change"] = split_change(b["answer"])[:400]
        b.setdefault("changed", False)
    for r in rows:
        b = briefs.get(r["code"])
        r["brief_date"] = b.get("date") if b else None
        r["changed"] = bool(b and b.get("changed"))
    moves = [e for e in all_ev if e.get("action") or e.get("tp_dir") in ("上调", "下调")]
    moves.sort(key=lambda e: e["time"], reverse=True)
    if BUDGET["p0"] is not None:
        p1 = points()
        if p1 is not None:
            BUDGET["used"] = BUDGET["p0"] - p1
    cp.write_text(json.dumps({"lists": lists, "symbols": symcache, "dates": dates}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    out = {"generated_at": datetime.now(HKT).strftime("%Y-%m-%d %H:%M"), "lists_date": lists_date,
           "rows": rows, "briefs": briefs, "moves": moves[:80],
           "stats": {"briefs": len(briefs), "new_briefs": done, "budget_stopped": BUDGET["stopped"], "scope": scope,
                     "max_points": BUDGET["max"]},
           "warnings": WARN}
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    used = BUDGET["used"]
    print(f"  写出 data/intel.json：研报 {sum(r['r30'] for r in rows)} 篇、点评 {sum(r['c30'] for r in rows)} 条、"
          f"纪要 {sum(r['m30'] for r in rows)} 场、评级/目标价变动 {len(moves)} 条、简报 {len(briefs)} 只（本次新增 {done}）；"
          f"请求 {STATS['calls']} 次，限流 {STATS['throttled']} 次，错误 {STATS['errors']} 次"
          + (f"，消耗研值 {used:.0f}" if used is not None else ""), flush=True)
    return out


if __name__ == "__main__":
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    build(cfg)
