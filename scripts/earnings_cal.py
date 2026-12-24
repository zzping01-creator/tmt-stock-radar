#!/usr/bin/env python3
"""
科技公司业绩日历 → data/earnings_calendar.json（页面 earnings.html）

覆盖：自选股（47 只，港股 / 中概）+ config.yaml 里 earnings_calendar.a_tech 的 A 股科技公司。
日期来源与状态：
  确定  港交所披露易的董事会会议通告（hkex_facts.py，每天更新；同一期优先于其他来源）
        Alpha派 公告（董事会会议通告 / 业绩发布公告，modules.py 已解析进 earnings_dates.json）
        Alpha派 会议日程里的"业绩会 / 业绩电话会"（intel.json，日期在今天之后）
  预约  同花顺 iFinD 定期报告预约（预计）披露日期（A 股为交易所预约披露时间表）
  预测  以上都没有时推算：有去年同期业绩日 → 去年同期 + 52 周（同一星期几）；
        否则 → 上次业绩日 + 典型间隔（季报公司 9–16 周，半年报公司 22–29 周）。A 股不晚于法定截止日。
港股已发布的业绩日以港交所披露易公告为准（近两年半，缺的补、错的改）；只在美国上市的用 config `earnings_calendar.us_history`
（公司公告核对过的）。整体每周更新一次；events_hk.py 每次运行后另做一次轻量更新（light：不调 iFinD，只重算自选股，A 股行沿用）。
历史业绩日（已发布）累积保存在 data/earnings_history.json，用来推算明年同期。
日志只打印数量，不打印接口返回内容。
"""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
HKT = timezone(timedelta(hours=8))
sys.path.insert(0, str(Path(__file__).resolve().parent))

MEET_PAT = re.compile(r"业绩(电话|说明)?会|業績|earnings call|results call", re.I)
A_DEADLINE = {4: (1, 4, 30), 1: (0, 4, 30), 2: (0, 8, 31), 3: (0, 10, 31)}  # (年份偏移, 月, 日)


def load(name, default):
    p = DATA / name
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
    except Exception:  # noqa: BLE001
        return default


def save(name, obj):
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# ---------- 报告期 ----------
def plabel(y, q, semi=False):
    if semi:
        return f"{'1H' if q == 2 else 'FY'}{y % 100:02d}"
    return f"{q}Q{y % 100:02d}"


def pparse(lb):
    m = re.match(r"(\d)Q(\d{2})$", lb)
    if m:
        return 2000 + int(m.group(2)), int(m.group(1))
    m = re.match(r"(1H|FY)(\d{2})$", lb)
    if m:
        return 2000 + int(m.group(2)), 2 if m.group(1) == "1H" else 4
    return None


def pnext(y, q, step=1):
    q += step
    while q > 4:
        q -= 4
        y += 1
    return y, q


def period_of(d, semi=False, fye=12):
    """港股 / 中概：发布日期 → 报告期 (年, 季)。取发布日至少 10 天前结束的最近一个财季（按财年结束月 fye 对齐）。
    季报公司标自然季度（3 月年结的阿里 9 月季 = 3Q）；半年报公司标财年：中期 = 1H、全年 = FY（东方甄选 5 月年结，11 月止半年 = 1H27）。"""
    step = 6 if semi else 3
    y, m = d.year, d.month
    for _ in range(12):
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        if (m - fye) % step == 0 and (d - _month_end(y, m)).days >= 10:
            break
    if not semi:
        return y, (m + 2) // 3
    return (y if m <= fye else y + 1), 4 if m == fye else 2


def weekday_adj(d):
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def gap_weeks(last, semi):
    if semi:
        return 29 if last.month >= 7 else 22
    if last.month <= 4:
        return 9
    if last.month <= 9:
        return 13
    return 16


# ---------- iFinD ----------
def ifind_a_dates(codes, periods):
    """A 股：各报告期实际披露日期 + 预约披露日期。返回 {code: {"actual": {label: date}, "appoint": {label: date}}}。"""
    import ifind
    out = {c: {"actual": {}, "appoint": {}} for c in codes}
    if not ifind.enabled() or not codes:
        return out, False

    def bd(ind, par):
        j = ifind.post("basic_data_service", {"codes": ",".join(codes), "indipara": [{"indicator": ind, "indiparams": par}]})
        res = {}
        for t in j.get("tables") or []:
            v = (t.get("table") or {}).get(ind)
            v = v[0] if isinstance(v, list) and v else v
            s = str(v or "")
            m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", s)
            if m:
                res[t.get("thscode")] = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return res

    for (y, q), kind in periods:
        pe = f"{y}-{('03-31', '06-30', '09-30', '12-31')[q - 1]}"
        try:
            ind = "ths_regular_report_actual_dd_stock" if kind == "actual" else "ths_pre_disclosure_date_stock"
            for c, d in bd(ind, [pe]).items():
                if c in out:
                    out[c][kind][plabel(y, q)] = d
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD {kind} {pe} 失败：{str(e)[:60]}")
    # 问财：定期报告预计披露日期（交易所预约时间表），作为预约日期的补充
    for (y, q), kind in periods:
        if kind != "appoint":
            continue
        pe = f"{y}{('0331', '0630', '0930', '1231')[q - 1]}"
        try:
            j = ifind.post("smart_stock_picking", {"searchstring": f"定期报告预计披露日期 {pe}", "searchtype": "stock"}, tries=1)
            tb = ((j.get("tables") or [{}])[0].get("table")) or {}
            cc = tb.get("股票代码") or []
            col = next((k for k in tb if "预计披露日期" in k), None)
            if not col:
                continue
            for c, v in zip(cc, tb[col]):
                m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", str(v or ""))
                if c in out and m and plabel(y, q) not in out[c]["appoint"]:
                    out[c]["appoint"][plabel(y, q)] = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD 问财 {pe} 失败：{str(e)[:60]}")
    return out, True


def ifind_hk_appoint(codes, periods):
    """港股：iFinD 预计披露日期（目前多数为空，有值就用）。"""
    import ifind
    out = {}
    if not ifind.enabled() or not codes:
        return out
    for (y, q) in periods:
        pe = f"{y}-{('03-31', '06-30', '09-30', '12-31')[q - 1]}"
        try:
            j = ifind.post("basic_data_service", {"codes": ",".join(codes), "indipara": [
                {"indicator": "ths_pre_disclosure_date_stock", "indiparams": [pe]}]}, tries=1)
            for t in j.get("tables") or []:
                v = (t.get("table") or {}).get("ths_pre_disclosure_date_stock")
                v = v[0] if isinstance(v, list) and v else v
                m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", str(v or ""))
                if m:
                    out.setdefault(t.get("thscode"), []).append(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except Exception as e:  # noqa: BLE001
            print(f"  iFinD 港股预计披露日期 {pe} 失败：{str(e)[:60]}")
    return out


# ---------- 港交所公告核对 ----------
def fix_by_hkex(h, results, per):
    """披露易业绩公告（hk_facts.json）→ 历史业绩日：缺的补、不一致的以港交所为准。返回改了几条已有记录。"""
    off, n = {}, 0
    for x in results or []:
        d = date.fromisoformat(x["pub"][:10])
        lb = per(d)
        off[lb] = min(off.get(lb, d), d)
    for lb, d in off.items():
        n += lb in h and h[lb]["date"] != d.isoformat()
        h[lb] = {"date": d.isoformat(), "src": "港交所公告"}
    return n


def sync_dates(cfg, facts, today):
    """港交所的业绩日写进 earnings_dates.json（催化剂日历、打分页「刚发业绩」用）：有未来通告用通告日，否则近 45 天已发布的用实际发布日。"""
    earn, n = load("earnings_dates.json", {}) or {}, 0
    import hkex_facts
    for s in cfg["stocks"]:
        if not s["code"].endswith(".HK"):
            continue
        hk = str(s.get("hk_code") or "").zfill(5)
        b = hkex_facts.next_board(facts, hk, today)
        res = (facts.get(hk) or {}).get("results") or []
        if b:
            new = {"date": b[0].isoformat(), "published": b[1], "kind": "董事会会议通告"}
        elif res and (today - date.fromisoformat(res[0]["pub"][:10])).days <= 45:
            new = {"date": res[0]["pub"][:10], "published": res[0]["pub"][:10], "kind": "业绩公告"}
        else:
            continue
        old = earn.get(s["code"]) or {}
        if old.get("date") != new["date"]:
            earn[s["code"]] = {**new, "checked": today.isoformat(), "source": "港交所公告"}
            n += 1
    save("earnings_dates.json", earn)
    print(f"  业绩日期按港交所更新 {n} 只")


# ---------- 主流程 ----------
def due(cfg, today):
    """每周只更新一次：每周 run_weekday（默认周一，0=周一）当天的第一次运行；文件缺失或设置 EARNINGS_FORCE=1 时也运行。"""
    import os
    if os.environ.get("EARNINGS_FORCE") == "1":
        return True
    old = load("earnings_calendar.json", None)
    if not old:
        return True
    wd = int((cfg.get("earnings_calendar") or {}).get("run_weekday", 0))
    if today.weekday() != wd:
        return False
    return not str(old.get("full_at") or old.get("generated_at", "")).startswith(today.isoformat())


def build(cfg, offline=False, light=False):
    print("== 科技公司业绩日历" + ("（轻量更新）" if light else ""))
    import hkex_facts
    today = datetime.now(HKT).date()
    old = load("earnings_calendar.json", {}) or {}
    if light and not old:
        return None
    if not light and not due(cfg, today):
        print("  每周更新一次，本次跳过")
        return None
    ec = cfg.get("earnings_calendar") or {}
    semis = set(ec.get("semiannual") or [])
    fye = {k: int(v) for k, v in (ec.get("fiscal_year_end") or {}).items()}
    hist = load("earnings_history.json", {}) or {}
    earn = load("earnings_dates.json", {}) or {}
    facts = hkex_facts.load()
    us_hist = ec.get("us_history") or {}
    n_fix = 0
    intel = load("intel.json", {}) or {}
    meets = {r["code"]: r.get("meetings") or [] for r in intel.get("rows") or []}

    def add_hist(code, lb, d, src):
        h = hist.setdefault(code, {})
        if lb not in h:
            h[lb] = {"date": d.isoformat(), "src": src}

    # 公司清单
    comps = []
    for s in cfg["stocks"]:
        comps.append({"code": s["code"], "name": s["name"], "group": "自选股", "market": "港股" if s["code"].endswith(".HK") else "美股",
                      "sector": s.get("sector"), "sub": s.get("sub"), "a_code": s.get("a_code"), "semi": s["code"] in semis,
                      "hk_code": str(s.get("hk_code") or "").zfill(5) if s["code"].endswith(".HK") else None})
    for s in [] if light else ec.get("a_tech") or []:
        comps.append({"code": s["code"], "name": s["name"], "group": "A股科技", "market": "A股", "sector": "A股科技",
                      "sub": s.get("sub"), "a_code": s["code"], "semi": False})

    # A 股（含两地上市的 A 股代码）：iFinD 实际 + 预约
    a_codes = sorted({c["a_code"] for c in comps if c.get("a_code")})
    cur = period_of(today)  # 最近一个已结束、可能已披露的季度
    past = [cur]
    for _ in range(6):
        past.append(_prev(past[-1]))
    fut = [pnext(*cur), pnext(*cur, step=2)]
    periods = [(p, "actual") for p in past] + [(p, "appoint") for p in [cur] + fut]
    a_data, ifind_on = ({}, False) if offline or light else ifind_a_dates(a_codes, periods)
    hk_appoint = {} if offline or light else ifind_hk_appoint([c["code"] for c in comps if c["market"] == "港股"], [cur] + fut)

    oldrow = {r["code"]: r for r in old.get("rows") or []}
    rows, n_src = [], {"确定": 0, "预约": 0, "预测": 0, "暂无": 0}
    for c in comps:
        code, semi = c["code"], c["semi"]
        upcoming = []  # (date, status, src, period_label)

        def per(d, semi=semi, m=fye.get(code, 12)):
            return plabel(*period_of(d, semi, m), semi)

        if c["market"] != "A股":  # 报告期按发布日重算一遍（财年口径改过，旧标签会错位）
            hist[code] = {per(date.fromisoformat(v["date"])): v for v in (hist.get(code) or {}).values()}
            for x in us_hist.get(code) or []:
                hist[code][per(date.fromisoformat(str(x)))] = {"date": str(x), "src": "公司公告"}
        # 1) Alpha派 业绩会（会议日即业绩日，最可靠）
        for m in meets.get(code) or []:
            if not (MEET_PAT.search(m.get("title") or "") or "业绩会" in (m.get("type") or "")):
                continue
            try:
                d = date.fromisoformat((m.get("time") or "")[:10])
            except ValueError:
                continue
            lb = per(d)
            if d < today:
                add_hist(code, lb, d, "Alpha派 业绩会")
            else:
                upcoming.append((d, "确定", "Alpha派 会议日程（业绩会）", lb))
        # 2) Alpha派 公告（同一期以业绩会日期为准）
        e = earn.get(code) or {}
        if e.get("date"):
            d = date.fromisoformat(e["date"])
            lb = per(d)
            if d < today:
                add_hist(code, lb, d, "Alpha派 公告")
            else:
                upcoming.append((d, "确定", f"Alpha派 公告（{e.get('kind') or '业绩公告'}，{e.get('published', '')} 发布）", lb))
        # 3) iFinD（A 股）
        ad = a_data.get(c.get("a_code")) if c.get("a_code") else None
        if ad:
            for lb, d in ad["actual"].items():
                if d <= today:
                    add_hist(code, lb, d, "同花顺 iFinD 实际披露日")
            for lb, d in ad["appoint"].items():
                if d >= today and lb not in (hist.get(code) or {}):
                    upcoming.append((d, "预约", "同花顺 iFinD 预约披露日期", lb))
        for d in hk_appoint.get(code) or []:
            if d >= today:
                upcoming.append((d, "预约", "同花顺 iFinD 预计披露日期", per(d)))

        if light:  # iFinD 预约日期沿用上次完整更新的结果
            o = oldrow.get(code) or {}
            if o.get("status") == "预约" and o["date"] >= today.isoformat():
                upcoming.append((date.fromisoformat(o["date"]), "预约", o["src"], o["period"]))
        h = hist.setdefault(code, {})
        if c.get("hk_code"):
            n_fix += fix_by_hkex(h, (facts.get(c["hk_code"]) or {}).get("results"), per)
            b = hkex_facts.next_board(facts, c["hk_code"], today)
            if b:  # 交易所通告最权威：同一期的其他来源不再用
                lb = per(b[0])
                upcoming = [u for u in upcoming if u[3] != lb] + [(b[0], "确定", f"港交所公告（董事会会议通告，{b[1]} 发布）", lb)]
        hd = sorted(((date.fromisoformat(v["date"]), lb, v["src"]) for lb, v in h.items()), reverse=True)
        last = hd[0] if hd else None
        row = {"code": code, "name": c["name"], "group": c["group"], "market": c["market"], "sector": c["sector"], "sub": c["sub"],
               "freq": "半年报" if semi else "季报",
               "last_date": last[0].isoformat() if last else None, "last_period": last[1] if last else None,
               "last_src": last[2] if last else None}
        # 同一期已经发布的预约 / 公告不再算"即将"
        upcoming = [u for u in upcoming if u[3] not in h]
        if upcoming:
            upcoming.sort(key=lambda u: (u[0], {"确定": 0, "预约": 1}[u[1]]))
            d, st, src, lb = upcoming[0]
            row.update(date=d.isoformat(), status=st, src=src, period=lb, note="")
        elif last:
            ly, lq = pparse(last[1]) or period_of(last[0], semi, fye.get(code, 12))
            ny, nq = pnext(ly, lq, 2 if semi else 1)
            lb = plabel(ny, nq, semi)
            same = h.get(plabel(ny - 1, nq, semi))
            if same:
                base = date.fromisoformat(same["date"])
                d = base + timedelta(days=364)
                note = f"按去年同期（{base.isoformat()}）推算"
            else:
                d = weekday_adj(last[0] + timedelta(weeks=gap_weeks(last[0], semi)))
                note = f"按上次业绩日（{last[0].isoformat()}）+ 约 {gap_weeks(last[0], semi)} 周推算，误差可能 ±2–3 周"
            if c["market"] == "A股":
                yo, mm, dd = A_DEADLINE[nq]
                dl = date(ny + yo, mm, dd)
                if d > dl:
                    d, note = dl, note + f"；不晚于法定截止日 {dl.isoformat()}"
            if d < today:
                note += "；推算日已过、尚未见公告，预计近期发布"
                d = today
            row.update(date=d.isoformat(), status="预测", src="推算", period=lb, note=note)
        elif c["market"] == "港股":
            d, lb, note = hk_deadline(today, fye.get(code, 12))
            row.update(date=d.isoformat(), status="预测", src="推算", period=lb, note=note)
        else:
            row.update(date=None, status="暂无", src="", period=None, note="暂无历史业绩日，无法推算")
        row["days"] = (date.fromisoformat(row["date"]) - today).days if row.get("date") else None
        n_src[row["status"]] += 1
        rows.append(row)

    if light:
        for r in old.get("rows") or []:
            if r["group"] == "A股科技":
                r["days"] = (date.fromisoformat(r["date"]) - today).days if r.get("date") else None
                n_src[r["status"]] = n_src.get(r["status"], 0) + 1
                rows.append(r)
        ifind_on = old.get("ifind", False)
    rows.sort(key=lambda r: (r["date"] or "9999", r["status"] != "确定", r["name"]))
    recent = sorted([r for r in rows if r.get("last_date") and (today - date.fromisoformat(r["last_date"])).days <= 45],
                    key=lambda r: r["last_date"], reverse=True)
    save("earnings_history.json", hist)
    print(f"  按港交所公告更正历史业绩日 {n_fix} 条")
    now = datetime.now(HKT).strftime("%Y-%m-%d %H:%M")
    out = {"generated_at": now, "full_at": (old.get("full_at") or old.get("generated_at")) if light else now, "today": today.isoformat(),
           "rows": rows, "recent": [{k: r[k] for k in ("code", "name", "group", "market", "last_date", "last_period", "last_src")}
                                    for r in recent],
           "counts": n_src, "groups": sorted({r["group"] for r in rows}, key=lambda g: g != "自选股"),
           "ifind": ifind_on, "alphapai_n": sum(1 for v in earn.values() if v.get("date"))}
    save("earnings_calendar.json", out)
    print(f"  公司 {len(rows)} 家：确定 {n_src['确定']}，预约 {n_src['预约']}，预测 {n_src['预测']}，暂无 {n_src['暂无']}；"
          f"iFinD {'已用' if ifind_on else '未用'}")
    return out


def _month_end(y, m):
    from calendar import monthrange
    while m > 12:
        m -= 12
        y += 1
    return date(y, m, monthrange(y, m)[1])


def hk_deadline(today, fy_m):
    """没有任何历史业绩日的港股：按港交所规定列示下一个法定截止日（年度业绩：年结后 3 个月内；中期：半年结后 2 个月内）。"""
    cands = []
    for y in (today.year - 1, today.year, today.year + 1):
        cands.append((_month_end(y, fy_m + 3), f"FY{y % 100:02d}", "年度业绩"))
        cands.append((_month_end(y, fy_m + 6 + 2), f"1H{(y + (1 if fy_m < 12 else 0)) % 100:02d}", "中期业绩"))
    d, lb, kind = min((c for c in cands if c[0] >= today), key=lambda c: c[0])
    fy = "" if fy_m == 12 else f"（财年截至 {fy_m} 月）"
    return weekday_adj(d) if weekday_adj(d) <= d else d - timedelta(days=2), lb, \
        f"暂无历史业绩日；按港交所规定，{kind}须在 {d.isoformat()} 前公布{fy}，以截止日列示，实际多数会提前"


def _prev(p):
    y, q = p
    return (y - 1, 4) if q == 1 else (y, q - 1)


if __name__ == "__main__":
    import yaml
    build(yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")), offline="--offline" in sys.argv,
          light="--light" in sys.argv)
