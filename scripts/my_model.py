"""我的模型：从用户自己的 Excel 财务模型里只抽数字，写成 data/my_models/<代码>.json，个股拆解页展示。

用法（在本地或对话里跑，不在 Actions 里跑）：
    python scripts/my_model.py 0700.HK /path/to/0700.xlsx [--name 原文件名] [--note 版本说明] [--date 上传日期]

版本记录（用户 2026-12-18 要求：模型会定期更新，要知道网站用的是哪一版）：每次抽取在
data/my_models/versions.json 追加一条：文件名、Excel 最后保存时间、文件指纹（SHA-256 前 10 位）、
上传日期、最新实际期、目标价、说明。不记录 Excel 里的作者等个人信息；文件名过机构名称屏蔽。

- 读哪个工作表、哪些行，写在 config.yaml 的 my_models.<代码>（按行名称找，模型加删行不影响）。
- 只抽损益表的指定行和 SOTP 估值表；不读、不保存模型里的第三方一致预期（VA 等）和工作表名称以外的文字。
- Excel 原文件不入库。JSON 里已有的 view（投资逻辑、催化剂等手写内容）重新抽取时保留。
- 一致预期对比在页面端用 data/consensus_detail.json（Yahoo / iFinD）现算，不用模型里的一致预期。
"""
import hashlib
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "my_models"


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def period(h, from_year):
    """表头 → (键, 是否预测(True/False/None=未标), 是否年度)。

    支持：1Q26 / 3Q26E / 2026E / 2025 / '1Q 2004' / 2022A / FY2026A / FY1Q27 / FY3Q27E / 1QFY-2026 / FY-2027 /
    日期（年末，如 2026-12-31；个别模型把 2028 写成 2028-01-01）。非 12 月年结的公司按财年结束年份记（阿里 FY2027 = 2027）。
    CY 开头的日历季度不认（阿里表头同时有 CY / FY 两行，取 FY）。"""
    if hasattr(h, "year") and hasattr(h, "month"):
        y = h.year
        return (str(y), None, True) if 2000 <= y < 2100 and y >= from_year else None
    if isinstance(h, (int, float)) and not isinstance(h, bool) and 1990 < h < 2100 and float(h).is_integer():
        y = int(h)
        return (str(y), None, True) if y >= from_year else None
    if not isinstance(h, str):
        return None
    s = h.strip().upper().replace(" ", "").replace("-", "")
    if s.startswith("CY"):
        return None
    if s.startswith("FY"):
        s = s[2:]
    est = lambda x: True if x in ("E", "F") else (False if x == "A" else None)  # noqa: E731
    m = re.fullmatch(r"(\d{4})([AEF])?", s)
    if m:
        y = int(m.group(1))
        return (str(y), est(m.group(2)), True) if y >= from_year else None
    m = re.fullmatch(r"([1-4])Q(?:FY)?(\d{2}|\d{4})([AEF])?", s)
    if m:
        y = int(m.group(2)) % 100 + 2000
        return (f"{m.group(1)}Q{y % 100:02d}", est(m.group(3)), False) if y >= from_year else None
    return None


def norm(x):
    return re.sub(r"\s+", " ", str(x)).strip().lower()


def read_block(wb, spec, rows_map):
    """读一个工作表：表头一行 + 行名称一列。返回 {期间: (是否预测, 是否年度)}、{键: {期间: 值}}、没找到的键。"""
    ws = wb[spec["sheet"]]
    rows = list(ws.iter_rows(values_only=True))
    hdr = rows[int(spec.get("header_row", 1)) - 1]
    lc = column_index_from_string(spec.get("label_col", "A")) - 1
    cols, seen = [], set()
    for j, h in enumerate(hdr):
        p = period(h, int(spec.get("from_year", 2023)))
        if p and p[0] not in seen:  # 同一期间出现两次（如拼多多表格右侧的旧版）只取第一次
            seen.add(p[0])
            cols.append((j, *p))
    # 行名称匹配：忽略大小写和多余空格；结尾 * = 前缀匹配；@n = 第 n 次出现
    want = {}
    for k, v in rows_map.items():
        v = str(v)
        nth = 1
        if "@" in v and v.rsplit("@", 1)[1].isdigit():
            v, nth = v.rsplit("@", 1)[0], int(v.rsplit("@", 1)[1])
        want[k] = (norm(v.rstrip("*")), v.endswith("*"), nth)
    hits = {k: 0 for k in want}
    found = {}
    for r in rows:
        lab = r[lc] if lc < len(r) else None
        if not isinstance(lab, str) or not lab.strip():
            continue
        lab = norm(lab)
        for k, (v, pre, nth) in want.items():
            if k in found:
                continue
            if lab == v or (pre and lab.startswith(v)):
                hits[k] += 1
                if hits[k] == nth:
                    found[k] = r
    scale = float(spec.get("scale", 1))
    data, missing = {}, []
    for k in want:
        r = found.get(k)
        if r is None:
            missing.append(k)
            continue
        f = 1.0 if re.match(r"(ng_)?eps|shares|fx", k) else scale  # 每股数、股数、汇率不换单位
        data[k] = {p: round(float(r[j]) * f, 4) for j, p, *_ in cols if j < len(r) and num(r[j])}
    return {p: (e, fy) for _, p, e, fy in cols}, data, missing


def pkey(p):
    m = re.fullmatch(r"([1-4])Q(\d\d)", p)
    return (2000 + int(m.group(2)), int(m.group(1))) if m else (int(p), 5)


def extract_pl(wb, spec):
    pmap, data, missing = read_block(wb, spec, spec["rows"])
    for ex in spec.get("extra", []) or []:  # 分部收入在别的工作表时（如阿里）
        sub = dict(spec, **ex)
        _, d2, m2 = read_block(wb, sub, ex["rows"])
        data.update(d2)
        missing += m2
    # 预测期：表头标 E 的；没标的季度算实际；没标的年度：该年有预测季度、或该年没有季度且晚于最后一个实际季度，算预测
    q_act = [pkey(p)[0] for p, (e, fy) in pmap.items() if not fy and not e]
    last_act_year = max(q_act) if q_act else 0
    periods = []
    for p in sorted(pmap, key=pkey):
        e, fy = pmap[p]
        if e is None:
            if not fy:
                e = False
            else:
                qs = [pmap[q][0] for q in pmap if not pmap[q][1] and pkey(q)[0] == int(p)]
                e = any(qs) if qs else int(p) > last_act_year
        periods.append({"p": p, "est": bool(e), "fy": fy})
    keys = [x["p"] for x in periods]
    series = {k: [d.get(p) for p in keys] for k, d in data.items()}
    return periods, series, missing


def extract_sotp(wb, spec):
    """SOTP：一行里「名称 + 年份」开始一个分部块，下面是「指标 + 数值」，空行结束；块外的「指标 + 数值」是汇总项。"""
    name = spec.get("sotp_sheet")
    if not name or name not in wb.sheetnames:
        return None
    rows = list(wb[name].iter_rows(values_only=True))
    names = spec.get("sotp_names", {})
    blocks, open_blocks, totals = [], {}, []
    for r in rows:
        r = list(r)
        pairs = []
        for j in range(len(r) - 1):
            if isinstance(r[j], str) and r[j].strip() and (j == 0 or not isinstance(r[j - 1], str)):
                vals = []
                for x in r[j + 1:]:
                    if num(x):
                        vals.append(x)
                    elif isinstance(x, str) and x.strip():
                        break
                    elif vals:
                        break
                pairs.append((j, r[j].strip(), vals))
        if not pairs:
            open_blocks = {}
            continue
        for j, lab, vals in pairs:
            if len(vals) >= 1 and isinstance(vals[0], int) and 2000 < vals[0] < 2100 and lab not in ("USDRMB", "HKDRMB"):
                b = {"name": names.get(lab, lab), "year": vals[0], "items": []}
                blocks.append(b)
                open_blocks[j] = b
            elif j in open_blocks:
                if vals:
                    open_blocks[j]["items"].append({"k": lab, "v": round(float(vals[0]), 4)})
            elif vals:
                totals.append({"k": lab, "v": [round(float(v), 4) for v in vals]})
    return {"blocks": blocks, "totals": totals}


MASK = re.compile(r"ICBC|INDUSTRIAL AND COMMERCIAL BANK|工銀|工银|工商銀行|工商银行", re.I)  # 与 modules_ext 同一规则


def register(entry):
    """追加一条版本记录（财务模型、行业数据共用）。同一代码、同一指纹不重复记。"""
    fp = OUT / "versions.json"
    v = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {"items": []}
    items = [x for x in v["items"] if not (x.get("code") == entry.get("code") and x.get("kind") == entry.get("kind") and x.get("sha") == entry.get("sha"))]
    items.append(entry)
    items.sort(key=lambda x: (x.get("code", ""), x.get("kind", ""), x.get("uploaded", ""), x.get("file_saved") or ""))
    v["items"] = items
    fp.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")


def file_info(path, name=None):
    b = Path(path).read_bytes()
    nm = MASK.sub("某机构", name or Path(path).name)
    return {"file": nm, "sha": hashlib.sha256(b).hexdigest()[:10], "size_kb": round(len(b) / 1024)}


def main():
    args = sys.argv[1:]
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
    spec = (cfg.get("my_models") or {}).get(code)
    if not spec:
        sys.exit(f"config.yaml my_models 里没有 {code}")
    wb = load_workbook(path, data_only=True, read_only=True)
    saved = wb.properties.modified
    uploaded = opt.get("--date") or date.today().isoformat()
    periods, series, missing = extract_pl(wb, spec)
    sotp = extract_sotp(wb, spec)
    OUT.mkdir(parents=True, exist_ok=True)
    fp = OUT / f"{code}.json"
    old = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}
    names = {s["code"]: s["name"] for s in cfg.get("stocks", []) if isinstance(s, dict) and "code" in s}
    out = {
        "code": code,
        "name": names.get(code, code),
        "updated": uploaded,
        "unit": spec.get("unit", "RMB mn"),
        "periods": periods,
        "series": series,
        "segments": spec.get("segments", []),
        "ratios": spec.get("ratios"),
        "fiscal": spec.get("fiscal", ""),
        "eps_unit": spec.get("eps_unit", ""),
        "sotp": sotp,
        "view": old.get("view") or {"rating": "", "thesis": [], "catalysts": [], "risks": [], "change_mind": [], "bull_tp": None, "bear_tp": None},
    }
    fp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    idx_fp = OUT / "index.json"
    idx = json.loads(idx_fp.read_text(encoding="utf-8")) if idx_fp.exists() else {}
    idx[code] = out["updated"]
    act = [p["p"] for p in periods if not p["est"] and not p["fy"]]
    tp = None
    for t in (sotp or {}).get("totals", []):
        if t["k"].startswith("TP"):
            tp = t["v"][0]
    ver = {"code": code, "name": out["name"], "kind": "财务模型", "uploaded": uploaded,
           "file_saved": (saved + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M") if saved else None,  # Excel 记的是 UTC，换成香港时间
           "last_actual": (spec.get("fiscal", "") + act[-1]) if act else None,  # 非 12 月年结写 FY1Q27 这样 "tp": round(tp, 1) if tp else None,
           "note": opt.get("--note", "")}
    ver.update(file_info(path, opt.get("--name")))
    register(ver)
    out["version"] = {k: ver[k] for k in ("file", "file_saved", "sha", "uploaded", "note")}
    fp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    idx_fp.write_text(json.dumps(dict(sorted(idx.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    fy = [p["p"] + ("E" if p["est"] else "A") for p in periods if p["fy"]]
    print(f"{code}: {len(periods)} 个期间（年度 {' '.join(fy)}；最新实际季度 {act[-1] if act else '-'}），{len(series)} 行" + (f"；没找到：{', '.join(missing)}" if missing else "")
          + (f"；SOTP {len(sotp['blocks'])} 块" if sotp else ""))


if __name__ == "__main__":
    main()
