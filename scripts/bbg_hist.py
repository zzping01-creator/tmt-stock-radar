"""读 Bloomberg 5 年月度历史一致预期 EPS（scripts/bbg_hist_template.py 生成的模板，用户刷新后另存 BBG_HIST_*.xlsx）。

    python3 -I scripts/bbg_hist.py [/mnt/project-files/bbg/hist/BBG_HIST_YYYYMMDD.xlsx] [--force]
    （不给文件就用 hist/ 里最新的 BBG_HIST_*.xlsx；每周跑完 bbg.py 后再跑一次这个，把新快照接到历史后面）

接每周快照（/mnt/project-files/bbg/raw/BBG_YYYYMMDD.xlsx 的「当前」页，读法同 bbg.py）：
  只接历史最后一个月之后的月份；同一个月有几份时用日期最晚（离月末最近）的一份，asof = 快照日期（当月未完也接，作"本月至今"）。
  快照里用 ADR 代码的公司要换成每港股：用快照「1个月前」页对历史最后一个月末，同财年比值的中位数取整成换股比例 k
  （各财年比值都在 k 的 ±8% 内、币种相同才算换得上）；k = 1 就是同一口径。换不上的公司不接，日志列出代码。

输出：
  /mnt/project-files/bbg/hist/eps_hist.csv   明文，只在项目文件夹（不入库）：asof,code,fy,field,eps,ccy
      asof = 月末日期，fy = 绝对财年（财年结束所在年份），和 data/mkt/pe_band_eps.csv 同口径（多 field、ccy 两列）
  data/bbg/eps_hist.enc.json                 密文入库（vault 公钥，不需要口令）：
      {as_of, n, items:{代码:{ccy, eps:{财年:[[YYYY-MM-DD, 值], ...]}, eps_g:{...}}}}
  data/bbg/hist_derived.enc.json             密文入库：浏览器直接用的派生结果（Actions 解不了密，所以在这里算好）
      pairs:   {months, rev:{代码:[3 个月 EPS 修正 %]}}          配对页「3 个月 EPS 修正差」（替换 iFinD）
      breadth: {自选股（BBG）:{…}, 全球股市（BBG）:{…}}           修正广度页月度历史，结构同 rev_breadth.json monthly
  data/bbg/pe_eps.enc.json                   密文入库：全站「下一年 PE」用的 EPS（assets/peband_bbg.js），每个快照只留下一财年那一个值：
      {as_of, dates:[...], items:{代码:{c:货币, k:eps|eps_g, fe:财年结束月, pe:BBG 自己给的 PE, e:[EPS；null = 没快照，0 = 下一财年没数], fy:[财年]}}}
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
OUT_PE = ROOT / "data/bbg/pe_eps.enc.json"
ADS = {"9898.HK": 1, "9698.HK": 8}  # 公司公告的 1 ADS = 几股港股；近月修正大、按比值对不上整数时用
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


def read_tickers(path):
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    if "公司" not in wb.sheetnames:
        return {}
    return {r[1]: str(r[0]).strip() for r in list(wb["公司"].iter_rows(values_only=True))[1:] if r and r[0] and r[1]}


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


def extend(recs, raw_dir=Path("/mnt/project-files/bbg/raw"), hist_tk=None):
    """把每周快照接到历史后面。返回 (新增记录, 接上家数, 换不上的代码)。"""
    import bbg  # 同目录 scripts/bbg.py
    files = sorted(raw_dir.glob("BBG_*.xlsx"))
    if not files or not recs:
        return [], 0, []
    last = max(r[0] for r in recs)[:7]
    snaps = []
    for f in files:
        try:
            sn = bbg.read_file(f, strict=False)
        except SystemExit:
            continue
        snaps.append(sn)
    # 每个月取日期最晚的一份
    by_m = {}
    for sn in snaps:
        m = sn["date"].isoformat()[:7]
        if m > last and (m not in by_m or sn["date"] > by_m[m]["date"]):
            by_m[m] = sn
    if not by_m:
        return [], 0, []
    H = {}  # (code, fld, fy) → 历史最后一个月末的值
    ccy = {}
    for d, code, fy, fld, x, c in recs:
        ccy[code] = c
        if d[:7] == last:
            H[(code, fld, fy)] = x
    # 换股比例：用最早一份接上的快照的「1个月前」页（日期最接近历史最后月末）比
    first = by_m[min(by_m)]
    ref = first.get("h1") or first["cur"]
    k_of, bad = {}, []
    for code, it in ref.items():
        if code not in ccy:
            continue
        rs = []
        for fy, b in (it.get("y") or {}).items():
            for fk in ("eps", "eps_g"):
                h = H.get((code, fk, int(fy)))
                v = b.get(fk)
                if h and v and h > 0 and v > 0:
                    rs.append(v / h)
        same_ccy = not it.get("ccy") or not ccy[code] or it.get("ccy") == ccy[code]
        if same_ccy and hist_tk and str(it.get("bbg") or "").strip() == hist_tk.get(code):
            k_of[code] = 1  # 快照和历史是同一个 BBG 代码：同一口径，不用换算
            continue
        if not rs:
            bad.append(code)
            continue
        rs.sort()
        med = rs[len(rs) // 2]
        k = max(1, round(med))
        if same_ccy and code in ADS:
            k_of[code] = ADS[code]
            continue
        # 「1个月前」与历史月末差约一周，期间有修正，所以只要求中位数贴近整数比例
        if same_ccy and med > 0.9 and abs(med / k - 1) < 0.08 and sum(abs(x / k - 1) < 0.15 for x in rs) * 2 > len(rs):
            k_of[code] = k
        else:
            bad.append(code)
    out = []
    for m, sn in sorted(by_m.items()):
        d = sn["date"].isoformat()
        for code, k in k_of.items():
            it = sn["cur"].get(code) or {}
            for fy, b in (it.get("y") or {}).items():
                for fk in ("eps", "eps_g"):
                    v = b.get(fk)
                    if v is not None and str(fy).isdigit():
                        out.append((d, code, int(fy), fk, v / k, ccy[code]))
    return out, len(k_of), sorted(bad)


def pe_target(d, fe):
    """快照 → 下一财年：月末快照用于下个月，按下个月所在财年算；其余按当天（和 pe_band.py 同规则）。"""
    dd = date.fromisoformat(d)
    n = dd + timedelta(days=1)
    x = n if n.day == 1 else dd
    return (x.year if x.month <= fe else x.year + 1) + 1


def pe_eps(items, meta):
    """每只股票每个快照的下一财年 EPS：全站 PE 的唯一分母。财年结束月优先用 PE band 文件（Yahoo），没有用模板「公司」页。"""
    import bbg
    fe = {c: v.get("fy_end") for c, v in (json.loads((ROOT / "data/pe_band_px.json").read_text()).get("stocks") or {}).items()}
    for f in (ROOT / "data/us/peband").glob("*.json"):
        fe.setdefault(f.stem, json.loads(f.read_text()).get("fy_end"))
    snaps = []
    for f in sorted(Path("/mnt/project-files/bbg/raw").glob("BBG_*.xlsx")):
        snaps.append(bbg.read_file(f, strict=False))
    cur = max(snaps, key=lambda s: s["date"])["cur"] if snaps else {}
    basis = {s["code"]: s.get("basis") for s in json.loads((ROOT / "data/bbg/universe.json").read_text())["stocks"]}
    out, dates = {}, set()
    for code, it in items.items():
        k = "eps_g" if basis.get(code) == "GAAP" and it.get("eps_g") else "eps"
        by = {}
        for fy, pts in (it.get(k) or {}).items():
            for d, v in pts:
                by.setdefault(d, {})[int(fy)] = v
        end = fe.get(code) or (meta.get(code) or (None, None))[0] or 12
        ser = {d: (v.get(pe_target(d, end)) or 0, pe_target(d, end)) for d, v in by.items()}
        dates |= set(ser)
        out[code] = {"c": it["ccy"], "k": k, "fe": end, "pe": ((cur.get(code) or {}).get("s") or {}).get("pe"), "ser": ser}
    dates = sorted(dates)
    for v in out.values():
        ser = v.pop("ser")
        v["e"] = [ser[d][0] if d in ser else None for d in dates]
        v["fy"] = [ser[d][1] if d in ser else None for d in dates]
    return {"as_of": dates[-1] if dates else None, "dates": dates, "items": out}


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        hs = sorted(OUT_CSV.parent.glob("BBG_HIST_*.xlsx"))
        if not hs:
            sys.exit(__doc__)
        args = [str(hs[-1])]
    recs, bad, ok, empty = read(args[0])
    total = len(recs) + bad
    print(f"BBG 历史：{len(recs)} 个点，{ok} 行有数、{empty} 行空，没刷完 / 出错 {bad} 格")
    if total and bad / total > 0.01 and "--force" not in sys.argv:
        sys.exit("没刷完的格子超过 1%，请在终端刷完再存；确实要读加 --force")
    ext, nk, nok = extend(recs, hist_tk=read_tickers(args[0]))
    recs += ext
    print(f"接每周快照：{nk} 家接上 {len(ext)} 个点（{', '.join(sorted({r[0] for r in ext})) or '没有新月份'}）；换不上 {len(nok)} 家：{' '.join(nok)}")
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
    meta = read_meta(args[0])
    pe = pe_eps(items, meta)
    vault.encrypt_to(pe, OUT_PE)
    print(f"下一年 PE 用的 EPS：{len(pe['items'])} 家、{len(pe['dates'])} 个快照日 → {OUT_PE.relative_to(ROOT)}（密文）")
    der = derive(recs, meta)
    vault.encrypt_to(der, OUT_DER)
    nb = {k: sum(1 for x in v["rows"][0]["n"] if x >= MIN_N) for k, v in der["breadth"].items()}
    print(f"派生：配对修正 {len(der['pairs']['rev'])} 家、{len(der['pairs']['months'])} 个月；广度有数月份 {nb} → {OUT_DER.relative_to(ROOT)}（密文）")


if __name__ == "__main__":
    main()
