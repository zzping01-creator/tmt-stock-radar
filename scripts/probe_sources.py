"""一次性探测（第三轮）。结果写入 probe_out/，探测完删除。"""
import datetime as dt
import io
import json
import os
import re
import traceback

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36"}
OUT = "probe_out"
os.makedirs(OUT, exist_ok=True)
REPORT = []
today = dt.date.today()


def save(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(text)


def step(name, fn):
    try:
        fn()
    except Exception:  # noqa: BLE001
        REPORT.append(f"{name}\tEXC")
        save(name + "_err.txt", traceback.format_exc())


def nbs():
    import akshare as ak
    paths = ["工业 > 工业主要产品产量 > 集成电路", "工业 > 工业主要产品产量 > 智能手机", "工业 > 工业主要产品产量 > 移动通信手持机（手机）",
             "工业 > 工业主要产品产量 > 微型计算机设备", "工业 > 工业主要产品产量 > 工业机器人", "工业 > 工业主要产品产量 > 服务机器人",
             "工业 > 工业主要产品产量 > 光电子器件", "工业 > 工业主要产品产量 > 移动通信基站设备", "工业 > 工业主要产品产量 > 新能源汽车",
             "工业 > 工业分大类行业出口交货值 (2018-至今)  > 计算机、通信和其他电子设备制造业",
             "工业 > 工业分大类行业增加值增长速度 (2018-至今) ",
             "国内贸易 > 网上零售额", "国内贸易 > 网上商品和服务零售额", "国内贸易 > 限上单位商品零售类值 > 通讯器材类",
             "国内贸易 > 服务零售额", "邮电通信 > 邮政业务量", "邮电通信 > 电信业务量", "邮电通信 > 软件业务收入", "邮电通信 > 邮电业务收入"]
    out = []
    for p in paths:
        try:
            df = ak.macro_china_nbs_nation(kind="月度数据", path=p, period="LAST4")
            out.append(f"## {p}  shape={df.shape} cols={list(df.columns)}")
            for i in df.index:
                out.append(f"   {i} :: {list(df.loc[i].values)}")
        except Exception as e:  # noqa: BLE001
            out.append(f"## {p}  ERR {type(e).__name__} {str(e)[:120]}")
    save("nbs_ind.txt", "\n".join(out))
    REPORT.append(f"nbs\t{len(out)}")


def nddr():
    L = requests.get("https://www1.hkexnews.hk/ncms/script/eds/activestock_sehk_c.json", headers=UA, timeout=40).json()
    sid = {x["c"]: x["i"] for x in L}
    from pypdf import PdfReader
    for c in ("00700", "01024"):
        d0 = (today - dt.timedelta(days=60)).strftime("%Y%m%d")
        u = ("https://www1.hkexnews.hk/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK"
             f"&stockId={sid[c]}&documentType=-1&fromDate={d0}&toDate={today:%Y%m%d}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=500&lang=zh")
        rows = json.loads(requests.get(u, headers=UA, timeout=40).json()["result"])
        nd = [x for x in rows if "股份購回" in x.get("LONG_TEXT", "")]
        for k, f in enumerate(nd[:2]):
            r = requests.get("https://www1.hkexnews.hk" + f["FILE_LINK"], headers=UA, timeout=60)
            txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
            save(f"nddr_{c}_{k}.txt", f["DATE_TIME"] + " " + f["LONG_TEXT"] + "\n" + txt)
            REPORT.append(f"nddr_{c}_{k}\t{len(r.content)}")


def di_codes():
    for ft in ("CS", "DA", "IS"):
        r = requests.get(f"https://di.hkex.com.hk/di/NSStdCode_C.htm?ft={ft}", headers=UA, timeout=40)
        r.encoding = r.apparent_encoding
        save(f"di_code_{ft}.txt", r.text)
        REPORT.append(f"di_code_{ft}\t{r.status_code}\t{len(r.content)}")


def cffi():
    from curl_cffi import requests as cr
    for k, u in (("bls_sched", "https://www.bls.gov/schedule/2027/home.htm"), ("bls_cpi", "https://www.bls.gov/schedule/news_release/cpi.htm"),
                 ("bls_empsit", "https://www.bls.gov/schedule/news_release/empsit.htm"), ("nbs_home", "https://www.stats.gov.cn/"),
                 ("nbs_sj", "https://www.stats.gov.cn/sj/"), ("nbs_xxgk", "https://www.stats.gov.cn/xxgk/")):
        try:
            r = cr.get(u, impersonate="chrome", timeout=40)
            save(k + ".txt", r.text)
            REPORT.append(f"{k}\t{r.status_code}\t{len(r.content)}")
        except Exception as e:  # noqa: BLE001
            REPORT.append(f"{k}\tERR\t{type(e).__name__} {str(e)[:120]}")


for nm, fn in (("nbs", nbs), ("nddr", nddr), ("di_codes", di_codes), ("cffi", cffi)):
    step(nm, fn)
save("REPORT.tsv", "\n".join(REPORT))
print("\n".join(REPORT))
