"""行业跟踪：从定期收到的公司 / 行业数据库（xlsx）里只抽少数关键指标，算出边际信号，加密后入库。

用法（在本地或对话里跑，不在 Actions 里跑）：
    python -I scripts/industry_db.py 0700.HK 数据库.xlsx [--name 原文件名] [--note 说明] [--date 上传日期]
    python -I scripts/industry_db.py --dump 0700.HK      # 解密查看（需要环境变量 ZZ_VAULT_PASS）

设计（用户 2026-12-18）：数据库不全部罗列，只呈现边际变化——游戏流水、广告等的同比加速 / 减速、拐点、
季度至今跟踪值 vs 我的模型季度假设、拉动 / 拖累最大的游戏或渠道、新游 pipeline。

保密（用户 2026-12-18 选定）：数据库来自第三方、不得转发，仓库和网站是公开的，所以
- 抽出的数字只以密文入库：data/industry_db/<代码>.enc.json（随机 AES-256-GCM 密钥加密，密钥用
  data/industry_db/vault.json 里的 RSA 公钥包起来）。加密只需要公钥，不需要口令。
- 私钥用口令（PBKDF2-SHA256）加密后也放在 vault.json；页面输入口令后在浏览器里解密（assets/vault.js）。
- 网站、仓库、日志里不写数据库出处（文件名去掉【…】）。xlsx 原文件不入库。
- 换口令：python -I scripts/vault.py rekey（旧口令、新口令都从环境变量读）。

读哪些工作表 / 行在 config.yaml industry_db.<代码>（按行名称匹配，数据库加删行不影响；格式变了会报出没找到的行）。
"""
import base64
import calendar
import json
import math
import os
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "industry_db"
sys.path.insert(0, str(ROOT / "scripts"))

MONTHS_KEEP = 37  # 页面走势只需要近 3 年


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def col_period(h):
    """表头 → ('M', 'YYYY-MM') / ('Q', 'nQyy') / None。"""
    if isinstance(h, datetime):
        return ("M", f"{h.year}-{h.month:02d}")
    if not isinstance(h, str):
        return None
    s = h.strip().replace(" ", "")
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})(月)?", s) or re.fullmatch(r"(\d{4})年(\d{1,2})月", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return ("M", f"{m.group(1)}-{int(m.group(2)):02d}")
    m = re.fullmatch(r"(\d{2}|\d{4})Q([1-4])", s, re.I)
    if m:
        return ("Q", f"{m.group(2)}Q{int(m.group(1)) % 100:02d}")
    m = re.fullmatch(r"([1-4])Q(\d{2}|\d{4})E?", s, re.I)
    if m:
        return ("Q", f"{m.group(1)}Q{int(m.group(2)) % 100:02d}")
    return None


def header_cols(row):
    """一行表头里的期间列；同一期间只认第一次出现（同一行后面常有 eCPM 等其他块）。"""
    out, seen = {}, set()
    for j, h in enumerate(row):
        p = col_period(h)
        if p and p not in seen:
            seen.add(p)
            out[j] = p
    return out


def labels(r):
    return [x.strip() for x in r[:3] if isinstance(x, str) and x.strip()]


class Sheet:
    def __init__(self, ws):
        self.rows = [list(r) for r in ws.iter_rows(values_only=True)]
        self.hdr = {}
        cur = {}
        for i, r in enumerate(self.rows):
            h = header_cols(r)
            if len(h) >= 4:
                cur = h
            self.hdr[i] = cur

    def find(self, label, after=None, nth=1):
        start = 0
        if after:
            a = self.find(after)
            if a is None:
                return None
            start = a + 1
        k = 0
        for i in range(start, len(self.rows)):
            if label in labels(self.rows[i]):
                k += 1
                if k == nth:
                    return i
        return None

    def series(self, i):
        r, h = self.rows[i], self.hdr.get(i, {})
        m, q = {}, {}
        for j, (f, p) in h.items():
            if j < len(r) and num(r[j]):
                (m if f == "M" else q)[p] = float(r[j])
        return m, q

    def block(self, frm, to=None, after=None, exclude=()):
        """frm 那行之后到 to（不含）或第一个空行之间的各行 → [(名称, 月度, 季度)]。"""
        a = self.find(frm, after=after)
        if a is None:
            return None
        out = []
        for i in range(a + 1, len(self.rows)):
            lb = labels(self.rows[i])
            if to and to in lb:
                break
            if not lb:
                if out:
                    break
                continue
            name = lb[-1] if re.fullmatch(r"[\d+\-.、]+", lb[0]) and len(lb) > 1 else lb[0]
            if name.upper().startswith("YOY") or name in exclude:
                continue
            m, q = self.series(i)
            if m or q:
                out.append((clean(name), m, q))
        return out


def clean(name):
    s = re.sub(r"[《》]", "", name)
    s = re.sub(r"\s*收入\s*\(\$\)\s*$", "", s)
    return s.strip()


# ---------- 期间运算 ----------
def madd(p, k):
    y, m = int(p[:4]), int(p[5:])
    t = y * 12 + (m - 1) + k
    return f"{t // 12}-{t % 12 + 1:02d}"


def mq(p):
    return f"{(int(p[5:]) - 1) // 3 + 1}Q{int(p[2:4]):02d}"


def qadd(p, k):
    n, y = int(p[0]), int(p[2:])
    t = y * 4 + n - 1 + k
    return f"{t % 4 + 1}Q{t // 4:02d}"


def ssum(d, ps):
    vs = [d.get(p) for p in ps]
    return sum(vs) if vs and all(v is not None for v in vs) else None


def gr(a, b):
    return a / b - 1 if a is not None and b not in (None, 0) and b > 0 and a >= 0 else None


def last_key(d):
    return max(d) if d else None


def stats_m(m, upto=None):
    """月度：最新月同比、近 3 月同比、前 3 月同比、季度至今同比。"""
    L = upto or last_key(m)
    if not L:
        return None
    l3 = [madd(L, -k) for k in (2, 1, 0)]
    p3 = [madd(L, -k) for k in (5, 4, 3)]
    y = lambda ps: [madd(p, -12) for p in ps]
    q = mq(L)
    qm = [p for p in (madd(L, -2), madd(L, -1), L) if mq(p) == q]
    return {
        "last": L, "v": m.get(L),
        "yoy1": gr(m.get(L), m.get(madd(L, -12))),
        "yoy3": gr(ssum(m, l3), ssum(m, y(l3))),
        "yoy3p": gr(ssum(m, p3), ssum(m, y(p3))),
        "q": q, "qn": len(qm), "qtd": gr(ssum(m, qm), ssum(m, y(qm))),
        "g3": gr(ssum(m, l3), ssum(m, p3)),  # 近 3 月环比前 3 月（新产品没有同比时看它）
        "d3": (ssum(m, l3) or 0) - (ssum(m, y(l3)) or 0) if ssum(m, l3) is not None and ssum(m, y(l3)) is not None else None,
        "base3": ssum(m, y(l3)),
    }


def stats_q(q):
    L = last_key_q(q)
    if not L:
        return None
    return {"last": L, "v": q.get(L), "yoy1": gr(q.get(L), q.get(qadd(L, -4))),
            "yoy3": gr(q.get(L), q.get(qadd(L, -4))), "yoy3p": gr(q.get(qadd(L, -1)), q.get(qadd(L, -5))), "q": L, "qn": 3,
            "qtd": gr(q.get(L), q.get(qadd(L, -4)))}


def last_key_q(q):
    return max(q, key=lambda p: (int(p[2:]), int(p[0]))) if q else None


def pct(x, d=0):
    if x is None:
        return "—"
    t = f"{x * 100:+.{d}f}%"
    return t.replace("-0%", "0%").replace("+0%", "0%") if t in ("-0%", "+0%") else t


def pp(x):
    return f"{x * 100:+.0f}pp"


# ---------- 我的模型 ----------
def model_yoy(code, key, q):
    fp = ROOT / "data" / "my_models" / f"{code}.json"
    if not fp.exists():
        return None
    M = json.loads(fp.read_text(encoding="utf-8"))
    ix = {p["p"]: j for j, p in enumerate(M["periods"])}
    s = M["series"].get(key)
    if not s or q not in ix or qadd(q, -4) not in ix:
        return None
    a, b = s[ix[q]], s[ix[qadd(q, -4)]]
    if a is None or not b:
        return None
    return {"yoy": a / b - 1, "est": M["periods"][ix[q]]["est"],
            "ver": (M.get("version") or {}).get("file_saved") or M.get("updated")}


# ---------- 抽取 ----------
def extract(wb, spec, code):
    sheets = {}

    def sh(name):
        if name not in sheets:
            if name not in wb.sheetnames:
                return None
            sheets[name] = Sheet(wb[name])
        return sheets[name]

    kpis, missing = [], []
    def add_kpi(k, m, q):
        if k.get("scale"):
            m = {p: v * k["scale"] for p, v in m.items()}
            q = {p: v * k["scale"] for p, v in q.items()}
        freq = k.get("freq") or ("M" if len(m) >= 6 else "Q")
        st = stats_m(m) if freq == "M" else stats_q(q)
        if not st:
            missing.append(f"{k.get('sheet')} / {k.get('label')}（无数据）")
            return
        ser = m if freq == "M" else q
        keys = sorted(ser, key=(lambda p: p) if freq == "M" else (lambda p: (int(p[2:]), int(p[0]))))[-MONTHS_KEEP:]
        item = {"id": k["id"], "name": k["name"], "group": k.get("group", ""), "unit": k.get("unit", ""), "freq": freq,
                "key": bool(k.get("key")), "note": k.get("note", ""), "mix": k.get("mix"), "p": keys, "v": [round(ser[p], 4) for p in keys], "st": st}
        if k.get("model"):
            mm = model_yoy(code, k["model"], st["q"])
            if mm:
                item["model"] = {"key": k["model"], "q": st["q"], **mm}
        same = [j for j, x in enumerate(kpis) if x["group"] == item["group"]]
        if k.get("front") and same:  # 分项合计放到同组第一行
            kpis.insert(same[0], item)
        elif same:
            kpis.insert(same[-1] + 1, item)
        else:
            kpis.append(item)


    for k in spec.get("kpis", []):
        s = sh(k["sheet"])
        i = s.find(k["label"], after=k.get("after"), nth=k.get("nth", 1)) if s else None
        if i is None:
            missing.append(f"{k['sheet']} / {k['label']}")
            continue
        m, q = s.series(i)
        add_kpi(k, m, q)

    mixes = []
    for b in spec.get("mixes", []):
        s = sh(b["sheet"])
        rows = s.block(b["from"], b.get("to"), b.get("after"), tuple(b.get("exclude", []))) if s else None
        if not rows:
            missing.append(f"{b['sheet']} / {b['from']}（分项）")
            continue
        L = max((last_key(m) for _, m, _ in rows if m), default=None)
        items = []
        tot_base = 0
        for name, m, _ in rows:
            st = stats_m(m, L)
            if not st or st["d3"] is None:
                continue
            tot_base += st["base3"] or 0
            items.append({"name": name, "v3": round(ssum(m, [madd(L, -k) for k in (2, 1, 0)]), 3), "d3": st["d3"],
                          "yoy3": st["yoy3"], "yoy3p": st["yoy3p"], "yoy1": st["yoy1"]})
        # 指定 total 合计行时，贡献按合计行去年同期计（合计里常含未单列的小游戏）；否则按分项合计
        ti = s.find(b["total"], after=b.get("after")) if b.get("total") else None
        if ti is not None:
            tst = stats_m(s.series(ti)[0], L)
            if tst and tst.get("base3"):
                tot_base = tst["base3"]
        if not tot_base:
            continue
        for it in items:
            it["contrib"] = it["d3"] / tot_base
        items.sort(key=lambda x: -x["v3"])
        if b.get("kpi"):  # 分项合计当作一个指标（数据库没有合计行时）
            tot = {}
            for _, m, _ in rows:
                for p_, v_ in m.items():
                    tot[p_] = tot.get(p_, 0) + v_
            add_kpi({"front": True, **b["kpi"], "mix": b["id"]}, tot, {})
        mixes.append({"id": b["id"], "name": b["name"], "unit": b.get("unit", ""), "last": L, "items": items[: b.get("limit", 15)],
                      "up": sorted([x for x in items if x["contrib"] > 0], key=lambda x: -x["contrib"])[:3],
                      "down": sorted([x for x in items if x["contrib"] < 0], key=lambda x: x["contrib"])[:3],
                      "total_yoy3": sum(x["d3"] for x in items) / tot_base, "base": "合计行" if ti is not None else "分项合计"})

    pipe = []
    ps = spec.get("pipeline")
    if ps and sh(ps["sheet"]):
        rows = sh(ps["sheet"]).rows
        hdr = [str(x).strip() if x is not None else "" for x in rows[0]]
        idx = {c: hdr.index(c) for c in ps["cols"] if c in hdr}
        for r in rows[1:]:
            rec = {c: (r[j].strftime("%Y-%m-%d") if isinstance(r[j], datetime) else str(r[j]).strip()) for c, j in idx.items() if j < len(r) and r[j] not in (None, "")}
            if not rec.get(ps["cols"][0]):
                continue
            stt = rec.get(ps.get("status_col", ""), "")
            if any(w in stt for w in ps.get("skip", [])):
                continue
            pipe.append(rec)
            if len(pipe) >= ps.get("limit", 20):
                break

    return kpis, mixes, pipe, missing


def signals(kpis, mixes, spec):
    """边际信号：偏离我的模型 > 同比转正 / 转负 > 加速 / 减速；同类按幅度排。"""
    out = []
    th_acc = spec.get("accel_pp", 0.10)
    th_model = spec.get("model_pp", 0.05)
    mixmap = {m["id"]: m for m in mixes}
    latest = max((k["st"]["last"] for k in kpis if k["freq"] == "M"), default=None)
    for k in kpis:
        st = k["st"]
        if k["freq"] == "M" and latest and st["last"] < madd(latest, -2):
            k["stale"] = True  # 数据停更超过 2 个月，不出信号
            continue
        y3, y3p = st.get("yoy3"), st.get("yoy3p")
        w = 1.5 if k["key"] else 1.0
        lab = "近 3 月" if k["freq"] == "M" else st["last"]
        if k.get("model") and st.get("qtd") is not None:
            md = k["model"]
            diff = st["qtd"] - md["yoy"]
            if abs(diff) >= th_model:
                out.append({"kpi": k["id"], "kind": "模型", "score": 3 + abs(diff) * 5, "dir": 1 if diff > 0 else -1,
                            "text": f"{k['name']}：{st['q']} 季度至今（{st['qn']} 个月）跟踪同比 {pct(st['qtd'])}，我的模型 {pct(md['yoy'])}，"
                                    f"{'高' if diff > 0 else '低'} {abs(diff) * 100:.0f}pp"})
        if y3 is None or y3p is None:
            continue
        d = y3 - y3p
        mix = mixmap.get(k.get("mix")) if k.get("mix") else None
        tail = ""
        if mix:
            dn = "、".join(f"{x['name']} {pp(x['contrib'])}" for x in (mix["down"] if d < 0 else mix["up"])[:2])
            if dn:
                tail = f"；{'拖累' if d < 0 else '拉动'}：{dn}"
        if (y3 > 0) != (y3p > 0) and abs(d) >= 0.03:
            out.append({"kpi": k["id"], "kind": "拐点", "score": (2 + abs(d) * 3) * w, "dir": 1 if y3 > 0 else -1,
                        "text": f"{k['name']}：{lab}同比 {pct(y3)}，前 3 月 {pct(y3p)}，同比转{'正' if y3 > 0 else '负'}{tail}"})
        elif abs(d) >= th_acc:
            out.append({"kpi": k["id"], "kind": "加速" if d > 0 else "减速", "score": (1 + abs(d) * 3) * w, "dir": 1 if d > 0 else -1,
                        "text": f"{k['name']}：{lab}同比 {pct(y3)}，前 3 月 {pct(y3p)}，{'加速' if d > 0 else '减速'} {abs(d) * 100:.0f}pp{tail}"})
    for m in mixes:
        for x in m["items"]:
            if x["yoy3p"] is None and x["yoy3"] is None and x["v3"] > 0 and abs(x["contrib"]) >= 0.02:
                out.append({"kpi": m["id"], "kind": "新品", "score": 1 + abs(x["contrib"]) * 10, "dir": 1,
                            "text": f"{m['name']}：{x['name']} 近 3 月新进，贡献 {pp(x['contrib'])}"})
    out.sort(key=lambda s: -s["score"])
    for s in out:
        s["score"] = round(s["score"], 3)
    return out


def rnd(o):
    if isinstance(o, float):
        return round(o, 5)
    if isinstance(o, dict):
        return {k: rnd(v) for k, v in o.items()}
    if isinstance(o, list):
        return [rnd(v) for v in o]
    return o


def main():
    import vault
    from my_model import register, file_info
    args = sys.argv[1:]
    if args and args[0] == "--dump":
        print(json.dumps(vault.decrypt_file(OUT / f"{args[1]}.enc.json", os.environ["ZZ_VAULT_PASS"]), ensure_ascii=False, indent=1))
        return
    opt = {}
    for k in ("--name", "--note", "--date"):
        if k in args:
            i = args.index(k)
            opt[k] = args[i + 1]
            del args[i:i + 2]
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    code, path = args[0], args[1]
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    spec = (cfg.get("industry_db") or {}).get(code)
    if not spec:
        sys.exit(f"config.yaml industry_db 里没有 {code}")
    wb = load_workbook(path, data_only=True, read_only=True)
    saved = wb.properties.modified
    uploaded = opt.get("--date") or date.today().isoformat()
    kpis, mixes, pipe, missing = extract(wb, spec, code)
    sig = signals(kpis, mixes, spec)
    names = {s["code"]: s["name"] for s in cfg.get("stocks", []) if isinstance(s, dict) and "code" in s}
    latest = max((k["st"]["last"] for k in kpis if k["freq"] == "M"), default=None)
    fname = re.sub(r"^\s*[【\[][^】\]]*[】\]]\s*", "", opt.get("--name") or Path(path).name)
    fi = file_info(path, fname)
    ver = {"code": code, "name": names.get(code, code), "kind": "行业数据", "uploaded": uploaded,
           "file_saved": (saved + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") if saved else None,  # Excel 记 UTC "last_actual": latest, "tp": None,
           "note": opt.get("--note", "")}
    ver.update(fi)
    payload = rnd({"code": code, "name": names.get(code, code), "updated": uploaded, "latest": latest,
                   "caveat": spec.get("caveat", ""), "kpis": kpis, "mixes": mixes, "pipeline": pipe,
                   "pipeline_cols": (spec.get("pipeline") or {}).get("cols", []), "signals": sig,
                   "version": {k: ver[k] for k in ("file", "file_saved", "sha", "uploaded", "note")}})
    OUT.mkdir(parents=True, exist_ok=True)
    vault.encrypt_to(payload, OUT / f"{code}.enc.json")
    idx_fp = OUT / "index.json"
    idx = json.loads(idx_fp.read_text(encoding="utf-8")) if idx_fp.exists() else {}
    idx[code] = {"name": payload["name"], "updated": uploaded, "latest": latest}
    idx_fp.write_text(json.dumps(dict(sorted(idx.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    register(ver)
    # 日志只打数量（仓库公开）
    print(f"{code}: {len(kpis)} 个指标，{len(mixes)} 组分项，{len(pipe)} 条 pipeline，{len(sig)} 条信号，最新 {latest}"
          + (f"；没找到：{'; '.join(missing)}" if missing else ""))


if __name__ == "__main__":
    main()
