"""生成 Bloomberg 一致预期 Excel 模板（用户在公用终端刷新，再存一份纯数值版发回来）。

    python3 -I scripts/bbg_template.py 输出.xlsx

名单在 data/bbg/universe.json（BBG 代码 → 工作台代码、名称、组、惯用利润口径）。
数值版读回见 scripts/bbg.py。这个脚本只写公式，不含任何数据。

结构：公司页（一行一家）+ 当前 / 1个月前 / 3个月前 三页矩阵：行 = 公司，列 = 期间块；
每列第 1 行 BBG 字段、第 2 行期间（块内后面的列引用第一列）、第 3 行中文名，所有单元格同一个公式。
加季度 = 复制最后一个季度块到最右边、改第一列期间。
"""
import json
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as CL
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parent.parent
VERSION = "v0.4"

STOCK = [("BEST_TARGET_PRICE", "目标价"), ("BEST_ANALYST_RATING", "评级1-5"), ("TOT_BUY_REC", "买入家数"),
         ("TOT_HOLD_REC", "持有家数"), ("TOT_SELL_REC", "卖出家数"), ("BEST_PE_RATIO", "下一年PE")]
ANN = [("BEST_SALES", "收入"), ("BEST_GROSS_MARGIN", "毛利率%"), ("BEST_EBITDA", "EBITDA"), ("BEST_EBIT", "EBIT"),
       ("BEST_PTP", "税前利润"), ("BEST_NET_INCOME", "净利润(调整)"), ("BEST_EPS", "EPS(调整)"), ("BEST_EPS_GAAP", "EPS(GAAP)"),
       ("BEST_DPS", "DPS"), ("BEST_CAPEX", "资本开支"), ("BEST_ESTIMATE_FCF", "FCF"), ("BEST_EPS_NUMEST", "EPS家数"),
       ("BEST_SALES_NUMEST", "收入家数"), ("BEST_EPS_HI", "EPS最高"), ("BEST_EPS_LO", "EPS最低"),
       ("BEST_EPS_MEDIAN", "EPS中位"), ("BEST_EPS_STDDEV", "EPS标准差")]
QTR = [("BEST_SALES", "收入"), ("BEST_GROSS_MARGIN", "毛利率%"), ("BEST_EBIT", "EBIT"), ("BEST_NET_INCOME", "净利润(调整)"),
       ("BEST_EPS", "EPS(调整)"), ("BEST_EPS_GAAP", "EPS(GAAP)"), ("BEST_EPS_NUMEST", "EPS家数")]
HIST_KEYS = {"BEST_SALES", "BEST_GROSS_MARGIN", "BEST_EBIT", "BEST_NET_INCOME", "BEST_EPS", "BEST_EPS_GAAP", "BEST_EPS_NUMEST"}
ANN_H = [f for f in ANN if f[0] in HIST_KEYS]
STOCK_H = STOCK[:2]
FYS = ["2026Y", "2027Y", "2028Y"]
QS = ["2026Q4", "2027Q1", "2027Q2", "2027Q3", "2027Q4"]

RED = "800000"
H = Font(bold=True, color="FFFFFF")
HF = PatternFill("solid", fgColor=RED)
YF = PatternFill("solid", fgColor="D9D9D9")
QF = PatternFill("solid", fgColor="FBEAEA")
B = Font(bold=True)
FIX = 5  # 固定列：BBG 代码、工作台代码、币种、名称、财年结束

HELP = [
    (f"Bloomberg 一致预期模板 {VERSION}", B), ("", None),
    ("一、每次刷新（公用终端，每周一次；业绩季前可加刷）", B),
    ("1. 登录终端，打开本文件（Bloomberg Excel 加载项要启用）。", None),
    ("2. 依次点「当前」「1个月前」「3个月前」三页，等不再显示 #N/A Requesting Data...。一次全刷约 10–20 分钟；赶时间可以先在「公司」页把不需要的设成 N。", None),
    ("3. 刷新完直接「另存为」BBG_YYYYMMDD.xlsx（不用转数值，Excel 会把刷出来的数一起存进文件），发到对话里。下次还用这个模板文件刷新。", None),
    ("   注意：发出之前不要在没有 Bloomberg 的电脑上打开后再保存，那样会把数清掉。没刷完就保存的话，读取时会报出来，不会当成缺数。", None),
    ("4. 显示 #NAME? 时：Ctrl+H，查找「=」替换为「=」，全部替换，强制重算。", None), ("", None),
    ("二、结构", B),
    ("公司：一行一家。财报货币、财年结束月用 BDP 自动取；「启用」= N 的整行不拉数；惯用利润口径（non-GAAP / GAAP）决定工作台取哪套 EPS。", None),
    ("当前 / 1个月前 / 3个月前：前 5 列是公司信息（引用公司页），之后按期间分块。每列顶上：第 1 行 BBG 字段、第 2 行期间、第 3 行中文名。所有单元格同一个公式，只读这三行。", None),
    ("  当前：个股块 + 年度块 FY26/27/28（灰底，每块 17 项）+ 季度块 4Q26、1Q27–4Q27（浅红底，每块 7 项）。", None),
    ("  1个月前 / 3个月前：只放算修正用的 7 项（收入、毛利率、EBIT、净利润、EPS 两种口径、家数）+ 目标价、评级。", None), ("", None),
    ("三、以后怎么加", B),
    ("加一个季度（如 2028Q1）：三页各自选中最后一个季度块（浅红底 7 列）→ 复制 → 粘贴到最右边空列 → 只改这一块第一列第 2 行的期间。", None),
    ("加一个财年：复制最后一个年度块（灰底），改第一列期间，如 2029Y。", None),
    ("加一家公司：公司页最后一行下面填 BBG 代码、工作台代码、名称；三张数据页把最后一行公式往下拖一行。（或告诉我，我改名单后重新生成。）", None),
    ("加一个字段：在块里插一列，第 1 行写字段名、第 3 行写中文名，公式从旁边一列复制过来。", None), ("", None),
    ("四、口径", B),
    ("· 期间是公司自己的财年：阿里 2027Y = 截至 2027 年 3 月；2027Q1 = 2026 年 4–6 月。工作台读取时按财年结束月对齐。", None),
    ("· 币种统一覆盖成财报货币（EQY_FUND_CRNCY），金额单位百万。ADR 的 EPS 是每 ADS。", None),
    ("· BEst 经调整 EPS 接近公司 non-GAAP；GAAP 净利润用 GAAP EPS × (经调整净利润 ÷ 经调整 EPS) 推算（BBG 没有可用字段）。", None),
    ("· v0.4 相对 v0.3：删掉取不到数的 BEST_GAAP_NET_INCOME、与 EBIT 完全相同的 BEST_OPP、测试页；数据页加名称和财年结束两列，数值版能自己说明。", None),
]


def hdr(ws, row, vals):
    for j, v in enumerate(vals, 1):
        c = ws.cell(row, j, v)
        c.font, c.fill = H, HF


def build(out):
    uni = json.loads((ROOT / "data/bbg/universe.json").read_text())["stocks"]
    N = len(uni)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "说明"
    for i, (t, f) in enumerate(HELP, 1):
        c = ws.cell(i, 1, t)
        c.alignment = Alignment(wrap_text=True)
        if f:
            c.font = f
    ws.column_dimensions["A"].width = 130

    p = wb.create_sheet("参数")
    hdr(p, 1, ["参数", "值", "说明"])
    for i, r in enumerate([("今天", "=TODAY()", ""), ("1个月前", "=WORKDAY(TODAY(),-21)", "约 21 个交易日前，BDH 遇假日取前一个值"),
                           ("3个月前", "=WORKDAY(TODAY(),-63)", "约 63 个交易日前")], 2):
        for j, v in enumerate(r, 1):
            p.cell(i, j, v)
        p.cell(i, 2).number_format = "yyyy-mm-dd"
    for c, w in zip("ABC", [10, 12, 50]):
        p.column_dimensions[c].width = w

    cs = wb.create_sheet("公司")
    hdr(cs, 1, ["BBG 代码", "工作台代码", "名称", "组", "财报货币", "财年结束", "启用 (Y/N)", "自选股", "惯用利润口径"])
    for i, s in enumerate(uni, 2):
        cs.cell(i, 1, s["bbg"]); cs.cell(i, 2, s["code"]); cs.cell(i, 3, s["name"]); cs.cell(i, 4, s["grp"])
        cs.cell(i, 5, f'=IF(A{i}="","",BDP(A{i},"EQY_FUND_CRNCY"))')
        cs.cell(i, 6, f'=IF(A{i}="","",BDP(A{i},"EQY_FISCAL_YR_END"))')
        cs.cell(i, 7, "Y"); cs.cell(i, 8, "Y" if s.get("watch") else ""); cs.cell(i, 9, s.get("basis", "non-GAAP"))
    for rng, opts in ((f"G2:G{N + 300}", '"Y,N"'), (f"I2:I{N + 300}", '"non-GAAP,GAAP"')):
        dv = DataValidation(type="list", formula1=opts)
        cs.add_data_validation(dv)
        dv.add(rng)
    cs.freeze_panes = "B2"
    for c, w in zip("ABCDEFGHI", [17, 11, 22, 24, 9, 9, 9, 7, 12]):
        cs.column_dimensions[c].width = w

    def sheet(name, blocks, hist=None):
        s = wb.create_sheet(name)
        for j, v in enumerate(["BBG 代码", "工作台代码", "币种", "名称", "财年结束"], 1):
            for rr in (1, 2, 3):
                s.cell(rr, j).fill = HF
            s.cell(3, j, v).font = H
        s.cell(1, 1, "字段 →").font = H
        s.cell(2, 1, "期间 →").font = H
        col = FIX + 1
        for kind, period, fields in blocks:
            first = col
            fill = QF if kind == "q" else (YF if kind == "y" else None)
            for fld, cn in fields:
                s.cell(1, col, fld); s.cell(3, col, cn)
                s.cell(2, col, period if col == first else f"={CL(col - 1)}2")
                for rr in (1, 2, 3):
                    c = s.cell(rr, col)
                    c.font = B
                    c.alignment = Alignment(horizontal="center", wrap_text=True)
                    if fill:
                        c.fill = fill
                col += 1
        last = col - 1
        for i in range(N):
            r, cr = i + 4, i + 2
            s.cell(r, 1, f'=IF(公司!$A{cr}="","",公司!$A{cr})')
            s.cell(r, 2, f'=IF(公司!$A{cr}="","",公司!$B{cr})')
            s.cell(r, 3, f'=IF(公司!$G{cr}="Y",公司!$E{cr},"")')
            s.cell(r, 4, f'=IF(公司!$A{cr}="","",公司!$C{cr})')
            s.cell(r, 5, f'=IF(公司!$A{cr}="","",公司!$F{cr})')
            for cc in range(FIX + 1, last + 1):
                L = CL(cc)
                ov = f'"BEST_FPERIOD_OVERRIDE",{L}$2,"EQY_FUND_CRNCY",$C{r}'
                if hist is None:
                    fm = f'=IF($C{r}="","",IF({L}$2="—",BDP($A{r},{L}$1),BDP($A{r},{L}$1,{ov})))'
                else:
                    d = f"参数!{hist}"
                    opt = '"Days","A","Fill","P","Dts","H"'
                    fm = (f'=IF($C{r}="","",IF({L}$2="—",BDH($A{r},{L}$1,{d},{d},{opt}),'
                          f'BDH($A{r},{L}$1,{d},{d},{ov},{opt})))')
                s.cell(r, cc, fm)
        s.freeze_panes = f"{CL(FIX + 1)}4"
        for c, w in zip("ABCDE", [16, 10, 6, 14, 8]):
            s.column_dimensions[c].width = w
        for cc in range(FIX + 1, last + 1):
            s.column_dimensions[CL(cc)].width = 10
        s.row_dimensions[1].height = 30
        return last - FIX

    cur = [("s", "—", STOCK)] + [("y", fy, ANN) for fy in FYS] + [("q", q, QTR) for q in QS]
    his = [("s", "—", STOCK_H)] + [("y", fy, ANN_H) for fy in FYS] + [("q", q, QTR) for q in QS]
    n = sheet("当前", cur) + sheet("1个月前", his, "$B$3") + sheet("3个月前", his, "$B$4")
    wb.save(out)
    print(f"{N} 家，{n} 列，约 {N * n} 个公式单元格 → {out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    build(sys.argv[1])
