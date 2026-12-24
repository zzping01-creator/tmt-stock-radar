"""业绩前瞻底稿：每家一页（我的预测 vs 一致预期、差在哪个业务、上季管理层说法、这次看什么），加密写入 data/previews.enc.json。

    python3 -I scripts/previews.py [--dry] [--json 明文.json]

文字和数字分开：
- 文字（含要读模型哪几行）在项目文件夹 /mnt/project-files/previews/previews.yaml，明文、不入库；文字里用 {键.字段} 引用数字。
- 数字每次重算：我的模型 Excel（分部、模型内一致预期）+ data/my_models/<代码>.json（合计）+ 最新一份 BBG 原始文件
  （收入、毛利率、净利润、EPS 的一致预期和 1 / 3 个月变化）+ data/catalysts.json（业绩日、历史意外和股价反应）。
所以业绩前更新 = 跑完 bbg.py / my_model.py 后再跑一次本脚本；换了新模型文件就改 YAML 里的 file。
业绩日滚到下一季度后数字自动换季，文字仍是旧季度的，页面会标出来，要重写文字（_common.period）。

分部一致预期是模型文件里带的（日期 = 模型保存日），和 BBG 不是同一天，页面分开标。仓库公开：结果只以密文入库，日志只打数量。
"""
import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from bbg import cal_to_fiscal, read_file  # noqa: E402
from my_model import MASK, norm, num, period  # noqa: E402
from vault import encrypt_to  # noqa: E402

PF = Path("/mnt/project-files")
SRC = PF / "previews/previews.yaml"
OUT = ROOT / "data/previews.enc.json"


def pct(a, b):
    """同比 / 差：分母 ≤0 或分子 ≤0 时没有意义，不给。"""
    return round((a / b - 1) * 100, 1) if num(a) and num(b) and b > 0 and a > 0 else None


def yi(v):
    """百万 → 亿"""
    if not num(v):
        return "—"
    x = v / 100
    return f"{x:,.0f} 亿" if abs(x) >= 1000 else (f"{x:.1f} 亿" if abs(x) >= 10 else f"{x:.2f} 亿")


def sgn(v, d=1, suf="%"):
    return "—" if not num(v) else f"{'+' if v >= 0 else '−'}{abs(v):.{d}f}{suf}"


def prev_periods(p):
    """3Q27 → (去年同期 3Q26, 上季 2Q27)"""
    q, y = int(p[0]), int(p[2:])
    return f"{q}Q{y - 1:02d}", (f"{q - 1}Q{y:02d}" if q > 1 else f"4Q{y - 1:02d}")


class Model:
    """用户的 Excel 模型：按「工作表 + 行名称 + 参考行号」取数。"""

    def __init__(self, path, headers):
        with open(path, "rb") as f:
            wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
            self.saved = (wb.properties.modified + timedelta(hours=8)).date().isoformat() if wb.properties.modified else None
            self.rows = {s: list(wb[s].iter_rows(values_only=True)) for s in headers}
        self.cols = {}
        for s, h in headers.items():
            c = self.cols[s] = {}
            for j, x in enumerate(self.rows[s][h - 1]):
                p = period(x, 2023)
                if p and p[0] not in c:
                    c[p[0]] = j

    @staticmethod
    def label(row):
        return next((x for x in row[:4] if isinstance(x, str) and x.strip()), "")

    def find(self, sheet, label, hint):
        """离参考行最近、名称相符的一行（Excel 行号）；名称末尾 * = 前缀匹配"""
        want, pre = norm(label.rstrip("*")), label.endswith("*")
        hit = [i + 1 for i, r in enumerate(self.rows[sheet])
               if norm(self.label(r)) == want or (pre and norm(self.label(r)).startswith(want))]
        if not hit:
            raise KeyError(f"{sheet} 没有「{label}」")
        return min(hit, key=lambda i: abs(i - hint))

    def cell(self, sheet, row, p):
        j = self.cols[sheet].get(p)
        r = self.rows[sheet][row - 1]
        return float(r[j]) if j is not None and j < len(r) and num(r[j]) else None

    def line(self, spec, p, py, pq, pqy):
        name, lvl, sheet, label, hint, chint = spec[:6]
        row = self.find(sheet, label, hint)
        c = None
        if chint:
            crow = row + chint - hint  # 一致预期行和本行的相对位置不变
            lab = norm(self.label(self.rows[sheet][crow - 1]))
            if lab and "sensus" not in lab:
                raise KeyError(f"{sheet} 第 {crow} 行不是一致预期（{label}）")
            c = self.cell(sheet, crow, p)
        m, b, q = (self.cell(sheet, row, x) for x in (p, py, pq))
        return {"name": name, "lvl": lvl, "m": m, "c": c, "p": q, "y": pct(m, b), "cy": pct(c, b),
                "py": pct(q, self.cell(sheet, row, pqy)), "d": pct(m, c)}


def words(d, unit="%"):
    """我的比一致：高 2.1% / 低 3.0% / 基本一致"""
    if not num(d):
        return "差额不可比"
    lim = 1.0 if unit == "%" else 0.3
    if abs(d) < lim:
        return "基本一致"
    return f"{'高' if d > 0 else '低'} {abs(d):.1f}{unit}"


def fill(text, L):
    def rep(m):
        k, f = m.group(1), m.group(2)
        x = L[k]  # 键写错直接报错，不要悄悄留空
        if f in ("d", "s"):
            w = words(x.get("d"), "pp" if x.get("kind") == "pct" else "%")
            return w if f == "d" else ("和市场" if w == "基本一致" else "比市场") + w
        v = x.get({"m": "m", "c": "c", "p": "p", "y": "y", "cy": "cy", "py": "py"}[f])
        if f in ("y", "cy", "py"):
            return sgn(v)
        if x.get("kind") == "pct":
            return "—" if v is None else f"{v:.1f}%"
        if x.get("kind") == "eps":
            return "—" if v is None else f"{v:.2f}"
        return yi(v)
    t = re.sub(r"\{(\w+)\.(\w+)\}", rep, text)
    t = re.sub(r"亿 (?=[\u4e00-\u9fff])", "亿", t)
    return re.sub(r"(?<![\w])-(?=\d)", "−", t)  # 负号统一


def build_one(code, T, common, cat, snap):
    r = next(x for x in cat["rows"] if x["code"] == code)
    nx = r.get("next") or {}
    cal = nx.get("period") or common["period"]
    bb = snap["cur"].get(code) or {}
    fye = bb.get("fye") or 12
    fq = cal_to_fiscal(cal, fye)              # 4Q26 → 2027Q3（阿里）
    p = f"{fq[-1]}Q{fq[2:4]}"                 # 模型列 3Q27
    py, pq = prev_periods(p)
    pqy = prev_periods(pq)[0]
    fy1 = str(int(fq[:4]) + 1)                # 下一财年
    hits = list((PF / "uploads/hearth").glob(T["file"] + "*"))
    if len(hits) != 1:
        raise SystemExit(f"{code}：找不到模型文件 {T['file']}")
    M = Model(hits[0], T["sheets"])
    J = json.loads((ROOT / "data/my_models" / f"{code}.json").read_text(encoding="utf-8"))
    P = [x["p"] for x in J["periods"]]

    def js(k, q):
        a = J["series"].get(k) or []
        return a[P.index(q)] if q in P and P.index(q) < len(a) else None

    B = {k: ((snap.get(h) or {}).get(code) or {}) for k, h in (("0", "cur"), ("1", "h1"), ("3", "h3"))}

    def bv(w, blk, per, k):
        return ((B[w].get(blk) or {}).get(per) or {}).get(k)

    def total(name, key, bk, kind="amt", per=None, blk="q"):
        a, b, q = (p, py, pq) if blk == "q" else (fy1, str(int(fy1) - 1), None)
        bp = fq if blk == "q" else fy1
        m, c = js(key, a), bv("0", blk, bp, bk)
        out = {"name": name, "kind": kind, "m": m, "c": c, "p": js(key, q) if q else None, "y": pct(m, js(key, b)),
               "cy": pct(c, js(key, b)) if blk == "q" else None, "py": pct(js(key, q), js(key, pqy)) if q else None, "d": pct(m, c)}
        out["r1"], out["r3"] = pct(c, bv("1", blk, bp, bk)), pct(c, bv("3", blk, bp, bk))
        return out

    def gm(q):
        a, b = js("gp", q), js("rev", q)
        return round(a / b * 100, 1) if num(a) and num(b) and b else None

    L = {"rev": total("收入", "rev", "sales")}
    g = {"name": "毛利率", "kind": "pct", "m": gm(p), "c": bv("0", "q", fq, "gm"), "p": gm(pq), "src": "BBG"}
    g["d"] = round(g["m"] - g["c"], 1) if num(g["m"]) and num(g["c"]) else None
    for w in ("1", "3"):
        o = bv(w, "q", fq, "gm")
        g["r" + w] = round(g["c"] - o, 1) if num(g["c"]) and num(o) else None
    L["gm"] = g
    if T.get("op"):
        s, lab, h, ch = T["op"]
        L["op"] = dict(M.line([T.get("op_name", "经调整营业利润"), 0, s, lab, h, ch], p, py, pq, pqy), src="模型")
    L["np"] = total("经调整净利润", "ng_np", "ni")
    L["eps"] = total("经调整 EPS（元）", "ng_eps", "eps", "eps")
    L["fyrev"] = total(f"FY{fy1} 收入", "rev", "sales", blk="y")
    L["fynp"] = total(f"FY{fy1} 经调整净利润", "ng_np", "ni", blk="y")
    totals = [k for k in ("rev", "gm", "op", "np", "eps") if k in L]
    segs = []
    for k, spec in T["rows"].items():
        L[k] = M.line(spec, p, py, pq, pqy)
        hide = {"p": ("p", "py"), "y": ("y", "cy")}.get(spec[6], ()) if len(spec) > 6 else ()
        segs.append({**L[k], "k": k, **{h: None for h in hide}})
    q8 = [q for q in r.get("quarters", []) if q.get("r2_rel") is not None][:8]
    F = lambda x: fill(x, L)  # noqa: E731
    out = {
        "code": code, "name": r["name"], "period": cal, "fperiod": p if p != cal else None, "written_for": common["period"],
        "next": {k: nx.get(k) for k in ("date", "status")}, "last": (r.get("last") or {}).get("date"),
        "ver": M.saved, "n": bv("0", "q", fq, "n"), "fy1": fy1,
        "totals": [dict(L[k], k=k) for k in totals], "fy": [L["fyrev"], L["fynp"]], "segs": segs,
        "hist": {"beats": r.get("beats"), "n": r.get("n_surp"), "avg": r.get("avg_move"), "nq": r.get("n_q"),
                 "ups": sum(q["r2_rel"] > 0 for q in q8), "nr": len(q8),
                 "q": [[q["period"], q.get("surp"), q.get("r2_rel")] for q in q8[:4]]},
        "verdict": F(T["verdict"]), "why": [F(x) for x in T["why"]], "mgmt": [F(x) for x in T["mgmt"]],
        "watch": [[F(y) for y in x] for x in T["watch"]], "doubts": [F(x) for x in T.get("doubts", [])], "src": T["src"],
    }
    if MASK.search(json.dumps(out, ensure_ascii=False)):
        raise SystemExit(f"{code}：文字里有要屏蔽的机构名")
    return out


def build(raw=None):
    Y = yaml.safe_load(SRC.read_text(encoding="utf-8"))
    common = Y.pop("_common")
    files = sorted((raw or PF / "bbg/raw").glob("BBG_*.xlsx"))
    snap = read_file(files[-1])
    cat = json.loads((ROOT / "data/catalysts.json").read_text(encoding="utf-8"))
    return {"written": str(common["written"]), "built": date.today().isoformat(), "bbg": snap["date"].isoformat(),
            "items": [build_one(c, T, common, cat, snap) for c, T in Y.items()]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="只算不写")
    ap.add_argument("--json", help="另存明文（只给本地检查 / 出 PDF 用，不要放进仓库）")
    a = ap.parse_args()
    D = build()
    if a.json:
        Path(a.json).write_text(json.dumps(D, ensure_ascii=False), encoding="utf-8")
    if not a.dry:
        encrypt_to(D, OUT)
    stale = [x["name"] for x in D["items"] if x["period"] != x["written_for"]]
    print(f"业绩前瞻：{len(D['items'])} 家，BBG {D['bbg']}" + (f"；文字还是上一季的：{'、'.join(stale)}" if stale else ""))


if __name__ == "__main__":
    main()
