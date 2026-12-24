"""观点跟踪：把用户口述的个股观点（逻辑、改观条件、牛熊目标价）加密入库，页面在浏览器里解密并检查触发条件。

源文件是明文 YAML，**不入库**（默认放在项目文件夹 /mnt/project-files/views/views.yaml，可用 --src 指定）。
本脚本：校验条件写法 → 补建立观点时的股价 / 基准价 → 内容变化时记 updated 和变更记录 → 写回源文件 →
用 data/industry_db/vault.json 的公钥加密成 data/views.enc.json（加密不需要口令）。

data/views.enc.json（v2）按股票分别加密：{"v": 2, "items": {代码: {key, iv, ct, at, src}}}。
网页上也能编辑（views.html「编辑」，浏览器加密后用用户自己的 GitHub 令牌提交，src = "web"）。
**以密文为准**：本脚本看不到网页改过的内容（没有口令），所以某只股票在网页上改过（at 晚于源文件里记的 _synced）时，
默认跳过这只、保留网页版本，只更新其他股票；确认要用源文件覆盖时加 --force 代码。源文件里没有的股票原样保留，删除用 --delete 代码。

    python3 -I scripts/views.py                  # 校验 + 加密
    python3 -I scripts/views.py --check          # 只校验，不写文件
    python3 -I scripts/views.py --template 0700.HK   # 打印一只股票的空模板

改观条件 when 的写法：「指标 比较符 数值」，如 "price < 300"、"eps30 < -5"、"kpi:dom_games < 0"。
指标（页面 assets/views.js 里同名计算）：
  price 现价 · ret 建立观点以来涨跌 % · rel 相对基准 % · eps30 / eps90 EPS 预期 30 / 90 天修正 % ·
  breadth 上调广度 % · pe 下一年 PE · pe_z PE 相对 5 年均值的标准差 · score 综合分 · crowd 拥挤度 ·
  short 淡仓占流通股 % · short_chg4 淡仓 4 周变化 % · kpi:<行业跟踪指标 id> 近 3 月同比 % · kpi1:<id> 单月同比 %
没有 when 的条件只展示，靠自己判断。
深度底稿的可选字段：bear_case（看空理由，列表）、debates（关键分歧：q / bull / bear / watch）、
scenarios（情景：name 牛 / 基准 / 熊，assume 假设，calc 目标价算法；目标价本身仍写在 bull_tp / tp / bear_tp）。
自动检查（不用写）：到牛 / 熊 / 基准目标价、到复核日期、两周内有业绩、观点超过 90 天没更新、打分信号与观点方向相反。
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
DEFAULT_SRC = Path("/mnt/project-files/views/views.yaml")
OUT = ROOT / "data" / "views.enc.json"

METRICS = {"price", "ret", "rel", "eps30", "eps90", "breadth", "pe", "pe_z", "score", "crowd", "short", "short_chg4"}
RULE = re.compile(r"^\s*([a-z_][a-z0-9_]*(?::[A-Za-z0-9_]+)?)\s*(<=|>=|<|>)\s*(-?\d+(?:\.\d+)?)\s*%?\s*$")
STANCES = {"多", "空", "中性", "观察"}
CONTENT = ["summary", "stance", "rating", "conviction", "tp", "bull_tp", "bear_tp", "horizon", "review", "thesis", "catalysts", "risks", "change_mind", "note"]
# 深度底稿的可选字段：有内容才计入摘要，避免没有这些字段的股票被当成改过
DEEP = ["bear_case", "debates", "scenarios"]
HIST = ["stance", "rating", "tp", "bull_tp", "bear_tp"]

TEMPLATE = """{code}:
  stance: 多            # 多 / 空 / 中性 / 观察
  rating: ""            # 可选，如 买入 / 增持
  conviction: 中        # 高 / 中 / 低
  tp: null              # 基准目标价（不填则用我的模型 SOTP）
  bull_tp: null
  bear_tp: null
  horizon: 12 个月
  review: null          # 复核日期 YYYY-MM-DD，可选
  summary: ""           # 简短 thesis，一两句话，显示在个股拆解页的观点卡片
  thesis:
    - ""
  catalysts:
    - ""
  risks:
    - ""
  change_mind:
    - text: ""
      when: ""          # 可选，如 "eps30 < -5"
"""


def today():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date().isoformat()


def close_on(code, day):
    """data/prices/<code>.csv 里 day 当天或之前最近的收盘价"""
    p = ROOT / "data" / "prices" / f"{code}.csv"
    if not p.exists():
        return None
    best = None
    with p.open() as f:
        for r in csv.DictReader(f):
            if r["date"] <= day and r.get("close"):
                best = float(r["close"])
    return best


def kpi_ids():
    try:
        cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    except Exception:
        return {}
    out = {}
    for code, c in (cfg.get("industry_db") or {}).items():
        ids = {k.get("id") for k in c.get("kpis") or []}
        ids |= {m["kpi"]["id"] for m in c.get("mixes") or [] if isinstance(m.get("kpi"), dict)}
        out[code] = ids
    return out


def check(views, latest):
    errs, warns = [], []
    stocks = {s["code"]: s for s in latest.get("stocks", [])}
    kids = kpi_ids()
    for code, v in views.items():
        if code not in stocks:
            warns.append(f"{code}: 不在自选股里，页面只显示文字，不检查条件")
        if not isinstance(v, dict):
            errs.append(f"{code}: 格式不对")
            continue
        if v.get("summary") is not None and not isinstance(v["summary"], str):
            errs.append(f"{code}: summary 写成一段文字")
        elif len(v.get("summary") or "") > 160:
            warns.append(f"{code}: summary 有 {len(v['summary'])} 字，个股卡片里建议 80 字以内")
        if v.get("stance") and v["stance"] not in STANCES:
            errs.append(f"{code}: stance 只能是 {'/'.join(sorted(STANCES))}")
        for k in ("tp", "bull_tp", "bear_tp"):
            if v.get(k) is not None and not isinstance(v[k], (int, float)):
                errs.append(f"{code}: {k} 要填数字")
        if v.get("bull_tp") and v.get("bear_tp") and v["bull_tp"] <= v["bear_tp"]:
            errs.append(f"{code}: 牛市目标价应高于熊市目标价")
        for x in v.get("debates") or []:
            if not isinstance(x, dict) or not x.get("q"):
                errs.append(f"{code}: debates 每条要有 q（分歧），另可写 bull / bear / watch")
        for x in v.get("scenarios") or []:
            if not isinstance(x, dict) or x.get("name") not in ("牛", "基准", "熊"):
                errs.append(f"{code}: scenarios 每条的 name 只能是 牛 / 基准 / 熊，另写 assume / calc")
        for i, c in enumerate(v.get("change_mind") or []):
            if isinstance(c, str):
                continue
            w = (c or {}).get("when")
            if not w:
                continue
            m = RULE.match(str(w))
            if not m:
                errs.append(f"{code}: 第 {i+1} 条改观条件写法不对：{w}（应为「指标 比较符 数值」）")
                continue
            met = m.group(1)
            if met.startswith(("kpi:", "kpi1:")):
                kid = met.split(":", 1)[1]
                if kid not in kids.get(code, set()):
                    warns.append(f"{code}: 行业跟踪里没有指标 {kid}（可用：{', '.join(sorted(kids.get(code, []))) or '无'}）")
            elif met not in METRICS:
                errs.append(f"{code}: 不认识的指标 {met}")
    return errs, warns


def digest(v):
    d = {k: v.get(k) for k in CONTENT}
    d.update({k: v[k] for k in DEEP if v.get(k)})
    return hashlib.sha256(json.dumps(d, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:10]


def us_rel(code):
    """全球股市个股明细里最新的相对基准值（起点 = 100）"""
    try:
        r = (json.loads((ROOT / "data" / "us" / "detail" / f"{code}.json").read_text()).get("chart") or {}).get("rel") or []
        r = [x for x in r if x is not None]
        return r[-1] if r else None
    except (OSError, ValueError):
        return None


def stamp(views, latest):
    """补建立观点时的价格、内容变化日期、变更记录。改动写回源文件。"""
    stocks = {s["code"]: s for s in latest.get("stocks", [])}
    d0 = today()
    for code, v in views.items():
        s = stocks.get(code) or {}
        bench = s.get("benchmark")
        h = digest(v)
        if v.get("_hash") != h:
            v["updated"] = d0
            v["_hash"] = h
        last = (v.get("history") or [{}])[-1]
        cur = {k: v.get(k) for k in HIST}
        new_stance = last.get("stance") is not None and last.get("stance") != v.get("stance")
        if not v.get("set_date") or new_stance:
            v["set_date"] = d0
            v["set_price"] = s.get("price") or close_on(code, d0)
            v["set_bench"] = bench
            v["set_bench_px"] = close_on(bench, d0) if bench else None
            if s.get("_us"):
                v["set_rel"] = us_rel(code)  # 美股等：相对收益 = 现在的相对值 ÷ 建立时 − 1
        elif v.get("set_price") is None:
            v["set_price"] = close_on(code, str(v["set_date"]))
            v["set_bench"] = v.get("set_bench") or bench
            if v["set_bench"]:
                v["set_bench_px"] = close_on(v["set_bench"], str(v["set_date"]))
        if {k: last.get(k) for k in HIST} != cur:
            v.setdefault("history", []).append({"date": d0, **cur, "price": s.get("price")})
    return views


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DEFAULT_SRC))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--template")
    ap.add_argument("--force", nargs="*", default=[], help="网页改过也用源文件覆盖的股票代码")
    ap.add_argument("--delete", nargs="*", default=[], help="从密文里删除的股票代码")
    a = ap.parse_args()
    if a.template:
        print(TEMPLATE.format(code=a.template))
        return
    src = Path(a.src)
    if not src.exists():
        sys.exit(f"源文件不存在：{src}")
    views = yaml.safe_load(src.read_text()) or {}
    views = {str(k): v for k, v in views.items()}
    latest = json.loads((ROOT / "data" / "latest.json").read_text())
    # 全球股市（us.json）的股票也可以写观点：价格 / 基准从 us.json 取，相对基准用个股明细里的相对走势
    usp = ROOT / "data" / "us.json"
    if usp.exists():
        have = {s["code"] for s in latest.get("stocks", [])}
        latest["stocks"] = latest.get("stocks", []) + [dict(s, _us=True) for s in json.loads(usp.read_text()).get("stocks", []) if s["code"] not in have]
    errs, warns = check(views, latest)
    for w in warns:
        print("提示：" + w)
    if errs:
        for e in errs:
            print("错误：" + e)
        sys.exit(1)
    if a.check:
        print(f"校验通过：{len(views)} 只")
        return
    views = stamp(views, latest)
    from vault import encrypt_to
    import tempfile
    old = {}
    if OUT.exists():
        try:
            e = json.loads(OUT.read_text())
            old = e.get("items", {}) if e.get("v") == 2 else {}
        except Exception:
            old = {}
    items, skipped = dict(old), []
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for code, v in views.items():
        it = old.get(code)
        if it and it.get("src") == "web" and it.get("at", "") > str(v.get("_synced") or "") and code not in a.force:
            skipped.append(code)
            continue
        with tempfile.NamedTemporaryFile("r+", suffix=".json") as tf:
            body = {kk: vv for kk, vv in v.items() if kk not in ("_hash", "_synced")}
            encrypt_to(json.loads(json.dumps(body, default=str)), tf.name)
            blob = json.loads(Path(tf.name).read_text())
        items[code] = {"key": blob["key"], "iv": blob["iv"], "ct": blob["ct"], "at": now, "src": "claude"}
        v["_synced"] = now
    for code in a.delete:
        items.pop(code, None)
        views.pop(code, None)
    head = "# 观点跟踪源文件（明文，不入库）。改完运行 python3 -I scripts/views.py 加密进 data/views.enc.json。\n# 以密文为准：网页上改过的股票脚本会跳过（--force 代码 才覆盖）。updated / set_* / history / _hash / _synced 由脚本维护。\n"
    src.write_text(head + yaml.safe_dump(views, allow_unicode=True, sort_keys=False, width=200))
    OUT.write_text(json.dumps({"v": 2, "items": dict(sorted(items.items()))}, separators=(",", ":")))
    print(f"已加密 {len(views) - len(skipped)} 只，密文共 {len(items)} 只 → {OUT.relative_to(ROOT)}")
    for c in skipped:
        print(f"跳过 {c}：网页上改过（{old[c]['at']}），源文件是旧的。以网页为准；确认要覆盖加 --force {c}")
    extra = sorted(set(items) - set(views))
    if extra:
        print("只在密文里（网页上新增）：" + "、".join(extra))

if __name__ == "__main__":
    main()
