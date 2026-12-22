"""读 Bloomberg 5 年月度历史一致预期 EPS（scripts/bbg_hist_template.py 生成的模板，用户刷新后另存 BBG_HIST_*.xlsx）。

    python3 -I scripts/bbg_hist.py /mnt/project-files/bbg/hist/BBG_HIST_YYYYMMDD.xlsx [--force]

输出：
  /mnt/project-files/bbg/hist/eps_hist.csv   明文，只在项目文件夹（不入库）：asof,code,fy,field,eps,ccy
      asof = 月末日期，fy = 绝对财年（财年结束所在年份），和 data/mkt/pe_band_eps.csv 同口径（多 field、ccy 两列）
  data/bbg/eps_hist.enc.json                 密文入库（vault 公钥，不需要口令）：
      {as_of, n, items:{代码:{ccy, eps:{财年:[[YYYY-MM-DD, 值], ...]}, eps_g:{...}}}}
  data/bbg/hist_derived.enc.json             密文入库：浏览器直接用的派生结果（Actions 解不了密，所以在这里算好）
      pairs:   {months, rev:{代码:[3 个月 EPS 修正 %]}}          配对页「3 个月 EPS 修正差」（替换 iFinD）
      breadth: {自选股（BBG）:{…}, 全球股市（BBG）:{…}}           修正广度页月度历史，结构同 rev_breadth.json monthly
  财年 = 各月末的 FY1（fy0 = 第一个「期末 + 75 天」还没过的财年，FY1 = fy0 + 1；财年结束月取模板「公司」页），
  EPS 按惯用利润口径（GAAP 的用 eps_g，没有再用 eps）；前值或现值 ≤ 0 不算修正。
日志只打印数量。没刷完（#N/A Requesting…）的格子超过 1% 时停下，--force 照读。
"""
import csv
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import vault  # noqa: E402

OUT_CSV = Path("/mnt/project-files/bbg/hist/eps_hist.csv")
OUT_ENC = ROOT / "data/bbg/eps_hist.enc.json"
OUT_DER = ROOT / "data/bbg/hist_derived.enc.json"
TH = 0.5      # 广度门槛 ±0.5%，同 rev_breadth.py
MIN_N = 3
BAD = re.compile(r"^#(N/A Requesting|N/A Connection|NAME\?|N/A Login|N/A Limit|N/A Daily)", re.I)
FIELD = {"BEST_EPS": "eps", "BEST_EPS_GAAP": "eps_g"}


def as_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)) and 20000 < v < 80000:  # Excel 序列号
        return date(1899, 12, 30).fromordinal(date(1899, 12, 30).toordinal() + int(v))
    return None


def num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def read(path):
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    recs, bad, rows_ok, rows_empty = [], 0, 0, 0
    for name in wb.sheetnames:
        if not name.startswith("历史"):
            continue
        rows = list(wb[name].iter_rows(values_only=True))
        for i in range(1, len(rows) - 1):
            r, v = rows[i], rows[i + 1]
            if not r or len(r) < 9 or r[7] != "日期" or (v[7] if len(v) > 7 else None) != "数值":
                continue
            code, fld, fy, ccy = r[1], r[2], str(r[3] or "")[:4], r[6]
            got = 0
            for c in range(8, len(r)):
                d, x = as_date(r[c]), (v[c] if c < len(v) else None)
                for cell in (r[c], x):
                    if isinstance(cell, str) and BAD.match(cell):
                        bad += 1
                x = num(x)
                if d and x is not None and fld in FIELD and fy.isdigit():
                    recs.append((d.isoformat(), code, int(fy), FIELD[fld], x, ccy or ""))
                    got += 1
            rows_ok += got > 0
            rows_empty += got == 0
    return recs, bad, rows_ok, rows_empty


def read_meta(path):
    """模板「公司」页：代码 → (财年结束月, 惯用口径)。"""
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    out = {}
    if "公司" not in wb.sheetnames:
        return out
    for r in list(wb["公司"].iter_rows(values_only=True))[1:]:
        if not r or not r[1]:
            continue
        fye = None
        m = re.match(r"^(\d{1,2})/", str(r[5] or ""))
        if m:
            fye = int(m.group(1))
        elif isinstance(r[5], (datetime, date)):
            fye = r[5].month
        out[r[1]] = (fye or 12, str(r[3] or "non-GAAP"))
    return out


def month_end(y, m):
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


def fy1_at(d, fye):
    fy0 = next(Y for Y in range(d.year - 1, d.year + 3) if month_end(Y, fye) + timedelta(days=75) > d)
    return fy0 + 1


def chg(a, b):
    if a is None or b is None or a <= 0 or b <= 0:
        return None
    return (a / b - 1) * 100


def derive(recs, meta):
    import yaml
    E = {}  # (code, field, fy, YYYY-MM) → eps
    for d, code, fy, fld, x, _ in recs:
        E[(code, fld, fy, d[:7])] = x
    months = sorted({d[:7] for d, *_ in recs if d[:7] >= "2021-12"})
    mdate = {m: month_end(int(m[:4]), int(m[5:])) for m in months}

    def val(code, fy, m):
        fye, basis = meta.get(code, (12, "non-GAAP"))
        if basis.upper() == "GAAP":
            v = E.get((code, "eps_g", fy, m))
            if v is not None:
                return v
        return E.get((code, "eps", fy, m))

    def rev(code, m, back):
        i = months.index(m)
        if i < back:
            return None
        fy = fy1_at(mdate[m], meta.get(code, (12,))[0])
        return chg(val(code, fy, m), val(code, fy, months[i - back]))

    codes = sorted({r[1] for r in recs})
    # 接近 0 的 EPS 一变就是几百 %，配对图里看不清其他月份：超过 ±100% 的月份不画
    pairs = {c: [None if (x := rev(c, m, 3)) is None or abs(x) > 100 else round(x, 2) for m in months] for c in codes}
    pairs = {c: v for c, v in pairs.items() if any(x is not None for x in v)}

    def side(x):
        return None if x is None else (1 if x >= TH else (-1 if x <= -TH else 0))

    def net(u, d_, n):
        return round((u - d_) / n * 100) if n else None

    def block(members):
        labels = months[1:]
        S, R = {}, {}
        for mm in members:
            rs = [rev(mm["code"], m, 1) for m in labels]
            S[mm["code"]] = [side(x) for x in rs]
            R[mm["code"]] = [None if x is None else round(x, 2) for x in rs]

        def series(cs):
            L = len(labels)
            up = [sum(1 for c in cs if S[c][i] == 1) for i in range(L)]
            dn = [sum(1 for c in cs if S[c][i] == -1) for i in range(L)]
            n = [sum(1 for c in cs if S[c][i] is not None) for i in range(L)]
            nt = [net(u, d_, k) if k >= MIN_N else None for u, d_, k in zip(up, dn, n)]
            ma = []
            for i in range(L):
                w = [x for x in nt[max(0, i - 2):i + 1] if x is not None]
                ma.append(round(sum(w) / 3) if len(w) == 3 else None)
            return {"up": up, "dn": dn, "n": n, "net": nt, "ma3": ma}

        def turn(sr):
            m = [x for x in sr["ma3"] if x is not None]
            if len(m) < 2:
                return None
            if m[-2] < 0 <= m[-1]:
                return "转向上修"
            if m[-2] > 0 >= m[-1]:
                return "转向下修"
            if len(m) >= 4 and m[-1] - m[-4] >= 30:
                return "改善"
            if len(m) >= 4 and m[-1] - m[-4] <= -30:
                return "恶化"
            return None

        allc = [mm["code"] for mm in members]
        sr = series(allc)
        rows = [dict(name="全部", level="all", count=len(allc), turn=turn(sr), **sr)]
        multi = len({mm["group"] for mm in members}) > 1
        for key, level in (("group", "group"), ("sub", "sub")):
            if level == "group" and not multi:
                continue
            for g in dict.fromkeys(mm[key] for mm in members):
                cs = [mm["code"] for mm in members if mm[key] == g]
                sr = series(cs)
                row = dict(name=g, level=level, count=len(cs), turn=turn(sr), **sr)
                if level == "sub":
                    row["parent"] = next(mm["group"] for mm in members if mm["code"] in cs)
                rows.append(row)
        stk = [{"code": mm["code"], "name": mm["name"], "sub": mm["sub"], "rev": R[mm["code"]][-13:]} for mm in members]
        return {"months": labels, "rows": rows, "stocks": stk}

    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    have = set(codes)
    w = [{"code": s["code"], "name": s["name"], "sub": s.get("sub") or "其他", "group": s.get("sector") or "其他"}
         for s in cfg.get("stocks", []) if s["code"] in have and not s["code"].endswith((".SH", ".SZ"))]
    us = cfg.get("us", {}) or {}
    g_of = {sub: g for g, subs in (us.get("groups") or {}).items() for sub in subs}
    u = [{"code": s["code"], "name": s.get("cn") or s["name"], "sub": s.get("sector") or "其他",
          "group": g_of.get(s.get("sector"), s.get("layer") or "其他")}
         for s in us.get("stocks", []) if s["code"] in have]
    br = {}
    if w:
        br["自选股（BBG）"] = block(w)
    if u:
        br["全球股市（BBG）"] = block(u)
    return {"as_of": months[-1] if months else None, "pairs": {"months": months, "rev": pairs}, "breadth": br}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    recs, bad, ok, empty = read(args[0])
    total = len(recs) + bad
    print(f"BBG 历史：{len(recs)} 个点，{ok} 行有数、{empty} 行空，没刷完 / 出错 {bad} 格")
    if total and bad / total > 0.01 and "--force" not in sys.argv:
        sys.exit("没刷完的格子超过 1%，请在终端刷完再存；确实要读加 --force")
    recs.sort()
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["asof", "code", "fy", "field", "eps", "ccy"])
        w.writerows(recs)
    items = {}
    for d, code, fy, fld, x, ccy in recs:
        it = items.setdefault(code, {"ccy": ccy})
        it.setdefault(fld, {}).setdefault(str(fy), []).append([d, round(x, 6)])
    vault.encrypt_to({"as_of": max((r[0] for r in recs), default=None), "n": len(items), "items": items}, OUT_ENC)
    print(f"{len(items)} 家 → {OUT_ENC.relative_to(ROOT)}（密文）；明文在项目文件夹 {OUT_CSV}")
    der = derive(recs, read_meta(args[0]))
    vault.encrypt_to(der, OUT_DER)
    nb = {k: sum(1 for x in v["rows"][0]["n"] if x >= MIN_N) for k, v in der["breadth"].items()}
    print(f"派生：配对修正 {len(der['pairs']['rev'])} 家、{len(der['pairs']['months'])} 个月；广度有数月份 {nb} → {OUT_DER.relative_to(ROOT)}（密文）")


if __name__ == "__main__":
    main()
