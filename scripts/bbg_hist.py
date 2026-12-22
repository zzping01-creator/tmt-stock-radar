"""读 Bloomberg 5 年月度历史一致预期 EPS（scripts/bbg_hist_template.py 生成的模板，用户刷新后另存 BBG_HIST_*.xlsx）。

    python3 -I scripts/bbg_hist.py /mnt/project-files/bbg/hist/BBG_HIST_YYYYMMDD.xlsx [--force]

输出：
  /mnt/project-files/bbg/hist/eps_hist.csv   明文，只在项目文件夹（不入库）：asof,code,fy,field,eps,ccy
      asof = 月末日期，fy = 绝对财年（财年结束所在年份），和 data/mkt/pe_band_eps.csv 同口径（多 field、ccy 两列）
  data/bbg/eps_hist.enc.json                 密文入库（vault 公钥，不需要口令）：
      {as_of, n, items:{代码:{ccy, eps:{财年:[[YYYY-MM-DD, 值], ...]}, eps_g:{...}}}}
日志只打印数量。没刷完（#N/A Requesting…）的格子超过 1% 时停下，--force 照读。
"""
import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import vault  # noqa: E402

OUT_CSV = Path("/mnt/project-files/bbg/hist/eps_hist.csv")
OUT_ENC = ROOT / "data/bbg/eps_hist.enc.json"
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


if __name__ == "__main__":
    main()
