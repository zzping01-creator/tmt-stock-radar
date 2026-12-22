"""读 Bloomberg 一致预期数值版（用户在公用终端刷新 scripts/bbg_template.py 生成的模板后另存的纯数值 xlsx），
加密写入 data/bbg/consensus.enc.json（浏览器用进站口令解密，见 assets/bbg.js）。

    python3 -I scripts/bbg.py 原始文件夹 [--force]
        文件可以是转成数值的副本，也可以是在终端刷新完直接另存的带公式模板（读 Excel 保存的缓存值）；
        最新一份里没刷完的单元格（#N/A Requesting Data / #NAME? / 空）超过 40% 或出现 Requesting 时停下报告，--force 照读。
        原始文件夹 = 项目文件夹 /mnt/project-files/bbg/raw/，放历次 BBG_YYYYMMDD.xlsx（不入库）。
        每次全部重读：最新一份 = 当前值；每份的 当前 / 1个月前 / 3个月前 三个时点合起来 = 走势（周度累积）。

仓库公开：原始数字只以密文入库；日志只打印数量和日期。data/bbg/index.json 公开，只有日期和家数。
财年对齐（fy0 = 还没公布的本财年，与 Yahoo 0y 相同；FY1 = fy0 + 1）：
  已公布的期间 BEst EPS 不再变，所以 fy0 = 第一个「当前 EPS ≠ 1 个月前」或期末还没到的财年；没有 1 个月前数据时按 Yahoo EPS 最接近的对齐，
  再不行按财年结束 + 75 天推算。财年结束月取模板「财年结束」列（v0.4 起）或 data/mkt/pe_band_meta.json。
下季（qn）= 催化剂页下次业绩的季度（自然季度按财年结束月换算成公司财季）> 第一个还在变的季度 > 季末 + 45 天。
"""
import json
import math
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from vault import encrypt_to  # noqa: E402

OUT = ROOT / "data/bbg"
KEYS = {"BEST_SALES": "sales", "BEST_GROSS_MARGIN": "gm", "BEST_EBITDA": "ebitda", "BEST_EBIT": "ebit", "BEST_PTP": "ptp",
        "BEST_NET_INCOME": "ni", "BEST_EPS": "eps", "BEST_EPS_GAAP": "eps_g", "BEST_DPS": "dps", "BEST_CAPEX": "capex",
        "BEST_ESTIMATE_FCF": "fcf", "BEST_EPS_NUMEST": "n", "BEST_SALES_NUMEST": "n_s", "BEST_EPS_HI": "hi",
        "BEST_EPS_LO": "lo", "BEST_EPS_MEDIAN": "med", "BEST_EPS_STDDEV": "sd"}
SKEYS = {"BEST_TARGET_PRICE": "tp", "BEST_ANALYST_RATING": "rating", "TOT_BUY_REC": "buy", "TOT_HOLD_REC": "hold",
         "TOT_SELL_REC": "sell", "BEST_PE_RATIO": "pe"}
HIST_KEYS = ("eps", "eps_g", "sales", "ebit")


def num(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
        return float(f"{v:.6g}")
    return None


def bday_back(d, n):
    while n > 0:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def fye_month(v):
    """EQY_FISCAL_YR_END 可能是 '12/2025'、'12/31'、日期或数字"""
    if v is None:
        return None
    if hasattr(v, "month"):
        return v.month
    m = re.match(r"\s*(\d{1,2})\s*/", str(v))
    if m:
        return int(m.group(1))
    if isinstance(v, (int, float)) and 1 <= v <= 12:
        return int(v)
    return None


BAD = re.compile(r"^#(N/A Requesting|N/A Connection|N/A Invalid Security|NAME\?|N/A Sec|N/A Login)", re.I)


def read_sheet(ws, check=None):
    """check：统计没刷完 / 出错的单元格，{"requesting":n, "name":n, "empty":n, "cells":n}"""
    rows = list(ws.iter_rows(values_only=True))
    f, p, lab = rows[0], rows[1], rows[2]
    first = next(i for i, x in enumerate(f) if isinstance(x, str) and (x.startswith("BEST_") or x.startswith("TOT_")))
    col = {str(x).strip(): i for i, x in enumerate(lab[:first]) if x}
    out = {}
    for r in rows[3:]:
        if not r or not r[0]:
            continue
        code = str(r[col.get("工作台代码", 1)] or "").strip()
        if not code:
            continue
        it = {"bbg": r[0], "ccy": r[col["币种"]] if "币种" in col else None,
              "fye": fye_month(r[col["财年结束"]]) if "财年结束" in col else None, "s": {}, "y": {}, "q": {}}
        for c in range(first, len(f)):
            if check is not None and f[c]:
                raw = r[c] if c < len(r) else None
                check["cells"] += 1
                if raw is None:
                    check["empty"] += 1
                elif isinstance(raw, str) and BAD.match(raw):
                    check["name" if "NAME" in raw.upper() else "requesting"] += 1
            fld, per, v = f[c], str(p[c] or "").strip(), num(r[c] if c < len(r) else None)
            if v is None:
                continue
            if fld in SKEYS and per in ("—", "-", ""):
                it["s"][SKEYS[fld]] = v
            elif fld in KEYS:
                m = re.fullmatch(r"(\d{4})Y", per)
                q = re.fullmatch(r"(\d{4})Q([1-4])", per)
                if m:
                    it["y"].setdefault(m.group(1), {})[KEYS[fld]] = v
                elif q:
                    it["q"].setdefault(per, {})[KEYS[fld]] = v
        for blk in list(it["y"].values()) + list(it["q"].values()):
            # GAAP 净利润：BBG 没有可用字段，按 GAAP EPS × 经调整净利润 / 经调整 EPS 推
            if "ni_g" not in blk and blk.get("eps_g") is not None and blk.get("ni") and blk.get("eps"):
                blk["ni_g"] = blk["eps_g"] * blk["ni"] / blk["eps"]
        out[code] = it
    return out


def read_file(path, strict=True):
    """数值版或直接另存的带公式模板都行：data_only 读的是 Excel 保存时的缓存值。
    没刷完（#N/A Requesting Data、#NAME?、缓存为空）的单元格太多时报错，不当成缺数静默跳过。"""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    m = re.search(r"(20\d{6})", path.name)
    d = date(int(m.group(1)[:4]), int(m.group(1)[4:6]), int(m.group(1)[6:]))
    probs = []

    def rd(nm):
        ck = {"requesting": 0, "name": 0, "empty": 0, "cells": 0}
        out = read_sheet(wb[nm], ck)
        if ck["cells"]:
            if ck["requesting"] or ck["name"] or ck["empty"] / ck["cells"] > 0.4:
                probs.append(f"{path.name}「{nm}」：{ck['cells']} 格里没刷完 {ck['requesting']}、#NAME? {ck['name']}、空 {ck['empty']}")
        return out

    snap = {"date": d, "cur": rd("当前")}
    for nm, k, n in (("1个月前", "h1", 21), ("3个月前", "h3", 63)):
        if nm in wb.sheetnames:
            snap[k] = rd(nm)
            snap[k + "_date"] = bday_back(d, n)
    if probs:
        msg = "\n".join(probs) + "\n→ 请在终端上等全部刷新完再保存（或加 --force 照样读，缺的当没有数）"
        if strict:
            sys.exit(msg)
        print(msg)
    return snap


def q_end(fy, q, fye):
    """财年 fy（按结束年份）第 q 季的季末（年, 月）"""
    m = fye - 3 * (4 - q)
    y = fy
    while m <= 0:
        m += 12
        y -= 1
    return y, m


def month_end(y, m):
    return date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)


def cal_to_fiscal(label, fye):
    """催化剂页的自然季度 '4Q26' → 公司财季 '2027Q3'（阿里 3 月年结）"""
    m = re.fullmatch(r"([1-4])Q(\d{2})", label or "")
    if not m:
        return None
    cq, cy = int(m.group(1)), 2000 + int(m.group(2))
    cm = cq * 3
    k = (fye - cm) % 12  # 到财年结束还差几个月
    fy = cy + (1 if cm + k > 12 else 0)
    return f"{fy}Q{4 - k // 3}"


def main(folder, force=False):
    folder = Path(folder)
    files = sorted(folder.glob("BBG_*.xlsx"))
    if not files:
        sys.exit("没有 BBG_YYYYMMDD.xlsx")
    snaps = [read_file(f, strict=not force and f == files[-1]) for f in files]
    snaps.sort(key=lambda s: s["date"])
    last = snaps[-1]
    today = last["date"]

    uni = {s["code"]: s for s in json.loads((OUT / "universe.json").read_text())["stocks"]}
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    ycode = {s["code"]: s.get("consensus_code") or s["code"] for s in cfg["stocks"]}
    yw = json.loads((ROOT / "data/consensus_cache.json").read_text()).get("items", {})
    yu = json.loads((ROOT / "data/us/consensus_cache.json").read_text()).get("items", {}) if (ROOT / "data/us/consensus_cache.json").exists() else {}
    meta = json.loads((ROOT / "data/mkt/pe_band_meta.json").read_text()) if (ROOT / "data/mkt/pe_band_meta.json").exists() else {}
    cat = {}
    if (ROOT / "data/catalysts.json").exists():
        for r in json.loads((ROOT / "data/catalysts.json").read_text()).get("rows", []):
            cat[r["code"]] = (r.get("next") or {}).get("period")

    # 财年结束月的备用来源：PE band（Yahoo lastFiscalYearEnd）
    fyes = {}
    if (ROOT / "data/pe_band.json").exists():
        for c, v in (json.loads((ROOT / "data/pe_band.json").read_text()).get("stocks") or {}).items():
            if isinstance(v, dict) and v.get("fy_end"):
                fyes[c] = v["fy_end"]
    for f in (ROOT / "data/us/peband").glob("*.json"):
        try:
            v = json.loads(f.read_text())
            if v.get("fy_end"):
                fyes.setdefault(f.stem, v["fy_end"])
        except Exception:
            pass
    items, how = {}, {"frozen": 0, "yahoo": 0, "rule": 0}
    for code, it in last["cur"].items():
        u = uni.get(code, {})
        fye = it.get("fye") or (meta.get(code) or {}).get("fy_end") or fyes.get(code) \
            or (12 if code.endswith((".SH", ".SZ")) else None)
        h1 = last.get("h1", {}).get(code)

        def frozen(blk, hblk, end=None):
            # 已公布的期间 BEst EPS 不再变（收入有时还会微调）：当前与 1 个月前 EPS 完全相同；期末还没到的不算
            if not blk or not hblk or blk.get("eps") is None:
                return False
            if end and end >= today:
                return False
            if not end and (blk.get("n") or 0) < 5:
                return False  # 覆盖少的公司一个月没人改也很常见，不能据此判断已公布
            return hblk.get("eps") == blk["eps"]

        # 财年对齐：①财年结束月已知 → 第一个「期末未到或 EPS 1 个月内还在变」的财年；
        # ②不知道财年结束月 → 先按 Yahoo 本财年 / 下一财年 EPS 对齐（两年都差 <25%），
        # ③再不行用「EPS 1 个月没变 = 已公布」（覆盖 ≥5 家才判断；12-22 首份文件没有财年结束列，
        #   只用③会把 SHOP、TTWO 等还没公布的财年误判为已公布）
        fy0 = None

        def by_frozen():
            for Y in sorted(it["y"]):
                if not frozen(it["y"][Y], h1["y"].get(Y), month_end(int(Y), fye) if fye else None):
                    return int(Y)
            return None

        if h1 and fye:
            fy0 = by_frozen()
            if fy0 is not None:
                how["frozen"] += 1
        y = yw.get(ycode.get(code, code)) or yu.get(code)
        if fy0 is None and y and y.get("eps_fy0") and y.get("eps_fy1"):
            best = None
            for c0 in (today.year - 1, today.year, today.year + 1):
                b0, b1 = (it["y"].get(str(c0)) or {}).get("eps"), (it["y"].get(str(c0 + 1)) or {}).get("eps")
                if b0 and b1 and b0 * y["eps_fy0"] > 0 and b1 * y["eps_fy1"] > 0:
                    sc = max(abs(math.log(b0 / y["eps_fy0"])), abs(math.log(b1 / y["eps_fy1"])))
                    if best is None or sc < best[0]:
                        best = (sc, c0)
            if best and best[0] < math.log(1.25):
                fy0 = best[1]
                how["yahoo"] += 1
        if fy0 is None and h1:
            fy0 = by_frozen()
            if fy0 is not None and fy0 > today.year + 1:
                fy0 = None  # 不知道财年结束月时，本财年不会晚于明年
            if fy0 is not None:
                how["frozen"] += 1
        if fy0 is None:
            f = fye or 12
            fy0 = next(Y for Y in range(today.year - 1, today.year + 3) if month_end(Y, f) + timedelta(days=75) > today)
            how["rule"] += 1
        # 覆盖家数：部分 ADR（TSM、ASML、SAP、NICE）BEST_EPS_NUMEST 返回空，用收入家数代替
        for blk in list(it["y"].values()) + list(it["q"].values()):
            if blk.get("n") is None and blk.get("n_s") is not None:
                blk["n"] = blk["n_s"]
        # 下季：催化剂页的季度（财年结束月已知时换算）> 第一个还在变的季度 > 季末 + 45 天
        qn = None
        lab = cat.get(code)
        if lab and fye:
            qn = cal_to_fiscal(lab, fye)
        if not qn and h1:
            qn = next((k for k in sorted(it["q"]) if not frozen(it["q"][k], h1["q"].get(k),
                                                                 month_end(*q_end(int(k[:4]), int(k[-1]), fye)) if fye else None)), None)
        if not qn:
            for k in sorted(it["q"]):
                yy, mm = q_end(int(k[:4]), int(k[-1]), fye or 12)
                if month_end(yy, mm) + timedelta(days=45) > today:
                    qn = k
                    break
        rec = {"n": u.get("name") or code, "g": u.get("grp", ""), "w": bool(u.get("watch")), "b": u.get("basis", "non-GAAP"),
               "bbg": it["bbg"], "ccy": it["ccy"], "fye": fye, "fy0": fy0, "qn": qn, "s": it["s"], "y": it["y"], "q": it["q"]}
        for k in ("h1", "h3"):
            h = last.get(k, {}).get(code)
            if h:
                rec[k] = {"s": h["s"], "y": h["y"], "q": h["q"]}
        items[code] = rec

    # 走势：每份文件的三个时点（同一天以较新的文件为准）
    pts = {}
    for s in snaps:
        for k, dk in (("h3", "h3_date"), ("h1", "h1_date"), ("cur", "date")):
            if k not in s:
                continue
            d = s[dk].isoformat()
            for code, it in s[k].items():
                pts.setdefault(code, {})[d] = it
    hist = {}
    for code, byd in pts.items():
        ds = sorted(byd)
        h = {"d": ds, "tp": [byd[d]["s"].get("tp") for d in ds]}
        for key in HIST_KEYS:
            yrs = sorted({y for d in ds for y in byd[d]["y"]})
            h[key] = {y: [(byd[d]["y"].get(y) or {}).get(key) for d in ds] for y in yrs}
        hist[code] = h

    payload = {"as_of": today.isoformat(), "files": [f.name for f in files], "items": items, "hist": hist,
               "h1_date": last.get("h1_date").isoformat() if last.get("h1_date") else None,
               "h3_date": last.get("h3_date").isoformat() if last.get("h3_date") else None}
    OUT.mkdir(parents=True, exist_ok=True)
    encrypt_to(payload, OUT / "consensus.enc.json")
    npt = max(len(h["d"]) for h in hist.values()) if hist else 0
    (OUT / "index.json").write_text(json.dumps({"as_of": today.isoformat(), "n": len(items), "snapshots": len(files),
                                                 "points": npt}, ensure_ascii=False) + "\n")
    print(f"BBG：{len(files)} 份文件，最新 {today}，{len(items)} 家；走势 {npt} 个时点；财年对齐 {how}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    main(args[0], force="--force" in sys.argv)
