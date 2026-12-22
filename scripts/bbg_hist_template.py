"""一次性：生成 Bloomberg 5 年月度历史一致预期 EPS 模板（给 PE band 去掉前视、换成 BBG）。

    python3 -I scripts/bbg_hist_template.py 输出.xlsx

用户在公用终端刷新后另存 BBG_HIST_YYYYMMDD.xlsx 发回，放 /mnt/project-files/bbg/hist/，
用 scripts/bbg_hist.py 读（不要放进 bbg/raw/，那里是每周快照）。

名单 = data/bbg/universe.json 去掉 A 股（A 股用同花顺）。港股一律用港股代码（700 HK），
EPS 按每港股给，避开 ADS 换股比例；只在美国 / 台韩日上市的用原代码。

每行 = 一家公司 × 一个绝对财年 × 一个字段，BDH 月度、横向展开两行（第 1 行日期、第 2 行数值）。
财年 FY2022–FY2028；每个财年只拉它会被用到的窗口：前 3 年 12 月末 → 该年 12 月末（不早于 5 年前、不晚于今天），
每行最多 37 个点，控制下载量。字段：BEST_EPS（经调整）；惯用口径是 GAAP 的公司另加 BEST_EPS_GAAP。
"""
import json
import sys
from datetime import date
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as CL

ROOT = Path(__file__).resolve().parent.parent
VERSION = "hist v1"
FYS = list(range(2022, 2029))
START = date(2021, 11, 30)  # 约 5 年前
BATCH = 55  # 每页公司数，一页一页刷，避免一次触发下载上限
RED = "800000"
H = Font(bold=True, color="FFFFFF")
HF = PatternFill("solid", fgColor=RED)
B = Font(bold=True)
OPT = '"Per","M","Days","A","Fill","P","Dir","H","Dts","S"'


def hist_ticker(s):
    c = s["code"]
    if c.endswith(".HK"):
        return f"{int(c[:-3])} HK Equity"
    return s["bbg"]


def window(fy, today):
    a = max(date(fy - 3, 12, 31), START)
    b = min(date(fy, 12, 31), today)
    return a, b


def months(a, b):
    return max(0, (b.year - a.year) * 12 + b.month - a.month + 1)


HELP = [
    (f"Bloomberg 历史一致预期 EPS 模板（{VERSION}，一次性）", B), ("", None),
    ("用途：PE band 的历史改用 BBG（每个月末当时的一致预期，没有事后修订），替换 iFinD / Yahoo。只拉一次。", None), ("", None),
    ("一、先试", B),
    ("1. 登录终端，打开本文件，先点「测试」页，等数刷出来。", None),
    ("2. 正常应是：每个公式往右展开两行，第 1 行是月末日期、第 2 行是 EPS；B 列财年结束、C 列货币有值。", None),
    ("3. 出现 #NAME? → Ctrl+H 把「=」替换成「=」强制重算；出现 #N/A Invalid Override 或全空 → 截图发回来，先别刷下面几页。", None), ("", None),
    ("二、正式拉", B),
    ("4. 「公司」页先刷（财报货币、财年结束）。", None),
    ("5. 「历史1」到「历史N」一页一页点开刷，等一页不再显示 #N/A Requesting Data 再开下一页。每页约 55 家、1–1.5 万个数据点，全部合计约 5 万个点，在常见的每日下载上限之内。", None),
    ("6. 如果出现 #N/A Limit / Daily Capacity Reached 之类，说明当天额度用完：先保存，第二天接着刷剩下的页（已刷好的页别再点）。", None),
    ("7. 全部刷完后「另存为」BBG_HIST_YYYYMMDD.xlsx 发到对话里。别在没有 Bloomberg 的电脑上打开后再保存（会清掉数）。", None), ("", None),
    ("三、结构", B),
    ("历史页每两行一组：第 1 行公式（日期行），第 2 行是数值行。A 列 BBG 代码、B 工作台代码、C 字段、D 财年（公司财年的绝对写法，2027Y = 截止于 2027 年的财年）、E/F 起止日期、G 货币（取公司页财报货币）。", None),
    ("港股一律用港股代码（如 9988 HK），EPS 是每港股；只在美国上市的用美股代码。A 股不在里面（A 股用同花顺）。", None),
]


def build(out):
    today = date.today()
    uni = [s for s in json.loads((ROOT / "data/bbg/universe.json").read_text())["stocks"]
           if not s["code"].endswith((".SH", ".SZ"))]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "说明"
    for i, (t, f) in enumerate(HELP, 1):
        c = ws.cell(i, 1, t)
        c.alignment = Alignment(wrap_text=True)
        if f:
            c.font = f
    ws.column_dimensions["A"].width = 130

    def hdr(s, vals):
        for j, v in enumerate(vals, 1):
            c = s.cell(1, j, v)
            c.font, c.fill = H, HF

    cs = wb.create_sheet("公司")
    hdr(cs, ["BBG 代码", "工作台代码", "名称", "惯用利润口径", "财报货币", "财年结束"])
    for i, s in enumerate(uni, 2):
        cs.cell(i, 1, hist_ticker(s)); cs.cell(i, 2, s["code"]); cs.cell(i, 3, s["name"]); cs.cell(i, 4, s.get("basis", "non-GAAP"))
        cs.cell(i, 5, f'=IF(A{i}="","",BDP(A{i},"EQY_FUND_CRNCY"))')
        cs.cell(i, 6, f'=IF(A{i}="","",BDP(A{i},"EQY_FISCAL_YR_END"))')
    for c, w in zip("ABCDEF", [16, 11, 22, 12, 9, 9]):
        cs.column_dimensions[c].width = w
    cs.freeze_panes = "B2"
    NC = len(uni) + 1

    cols = ["BBG 代码", "工作台代码", "字段", "财年", "开始", "结束", "货币", "行"]

    def put(s, r, tk, code, fld, fy, a, b, ccy_formula):
        for rr, kind in ((r, "日期"), (r + 1, "数值")):
            s.cell(rr, 1, tk); s.cell(rr, 2, code); s.cell(rr, 3, fld); s.cell(rr, 4, f"{fy}Y")
            s.cell(rr, 5, a).number_format = "yyyy-mm-dd"; s.cell(rr, 6, b).number_format = "yyyy-mm-dd"
            s.cell(rr, 7, ccy_formula); s.cell(rr, 8, kind)
        s.cell(r, 9, f'=IF(OR($A{r}="",$G{r}=""),"",BDH($A{r},$C{r},$E{r},$F{r},'
                     f'"BEST_FPERIOD_OVERRIDE",$D{r},"EQY_FUND_CRNCY",$G{r},{OPT}))')

    def fmt(s):
        for c, w in zip("ABCDEFGH", [15, 10, 14, 7, 10, 10, 6, 5]):
            s.column_dimensions[c].width = w
        s.freeze_panes = "I2"

    # 测试页：两家、FY2027、近 12 个月；货币直接用 BDP
    t = wb.create_sheet("测试")
    hdr(t, cols[:2] + ["财年结束", "货币"] + cols[2:6] + ["说明"])
    tests = [("700 HK Equity", "0700.HK", "BEST_EPS"), ("NVDA US Equity", "NVDA", "BEST_EPS"), ("9988 HK Equity", "9988.HK", "BEST_EPS")]
    r = 2
    for tk, code, fld in tests:
        a, b = date(today.year - 1, today.month, 1), today
        for rr in (r, r + 1):
            t.cell(rr, 1, tk); t.cell(rr, 2, code)
            t.cell(rr, 5, fld); t.cell(rr, 6, "2027Y")
            t.cell(rr, 7, a).number_format = "yyyy-mm-dd"; t.cell(rr, 8, b).number_format = "yyyy-mm-dd"
        t.cell(r, 3, f'=BDP(A{r},"EQY_FISCAL_YR_END")'); t.cell(r, 4, f'=BDP(A{r},"EQY_FUND_CRNCY")')
        t.cell(r, 9, "下面这一组应是：第 1 行 12 个月末日期，第 2 行 EPS →")
        t.cell(r, 10, f'=BDH($A{r},$E{r},$G{r},$H{r},"BEST_FPERIOD_OVERRIDE",$F{r},"EQY_FUND_CRNCY",$D{r},{OPT})')
        r += 3
    for c, w in zip("ABCDEFGHI", [15, 10, 8, 6, 10, 7, 10, 10, 40]):
        t.column_dimensions[c].width = w

    pts = 0
    rows = []
    for s in uni:
        flds = ["BEST_EPS"] + (["BEST_EPS_GAAP"] if s.get("basis") == "GAAP" else [])
        for fld in flds:
            for fy in FYS:
                a, b = window(fy, today)
                if months(a, b) > 0:
                    rows.append((s, fld, fy, a, b))
                    pts += months(a, b)
    codes = [s["code"] for s in uni]
    sheets = 0
    for k in range(0, len(uni), BATCH):
        chunk = set(codes[k:k + BATCH])
        sheets += 1
        h = wb.create_sheet(f"历史{sheets}")
        hdr(h, cols + ["数据 →"])
        r = 2
        for s, fld, fy, a, b in rows:
            if s["code"] not in chunk:
                continue
            ccy = f'=IFERROR(INDEX(公司!$E$2:$E${NC},MATCH($B{r},公司!$B$2:$B${NC},0)),"")'
            put(h, r, hist_ticker(s), s["code"], fld, fy, a, b, ccy.replace(f"$B{r}", f"$B{r}"))
            # 数值行的货币公式引用自己那一行
            h.cell(r + 1, 7, ccy.replace(f"$B{r}", f"$B{r + 1}"))
            r += 2
        fmt(h)
    wb.save(out)
    print(f"{len(uni)} 家（不含 A 股），{len(rows)} 个 BDH（公司 × 财年 × 字段），{sheets} 页，约 {pts} 个数据点 → {out}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    build(sys.argv[1])
