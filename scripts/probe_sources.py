"""一次性探测（第四轮）：统计局发布日程、权益披露代码表、BEA、美联储。"""
import os
import requests
os.makedirs("probe_out", exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36"}
R = []


def save(k, r):
    if r.encoding and r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    open(f"probe_out/{k}.txt", "w", encoding="utf-8").write(r.text)
    R.append(f"{k}\t{r.status_code}\t{len(r.content)}")


for k, u in (("di_code_cs", "https://di.hkex.com.hk/di/NSStdCode.aspx?ft=CS&lang=ZH&hideBanner=1"),
             ("di_code_da", "https://di.hkex.com.hk/di/NSStdCode.aspx?ft=DA&lang=ZH&hideBanner=1"),
             ("bea", "https://www.bea.gov/news/schedule"),
             ("fed", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm")):
    try:
        save(k, requests.get(u, headers=UA, timeout=40))
    except Exception as e:  # noqa: BLE001
        R.append(f"{k}\tERR\t{e}")
# 统计局官网：requests 握手失败，改用 curl_cffi（akshare 取统计局数据用的同一个库）
from curl_cffi import requests as cr
for k, u in (("nbs_bnxxfb", "https://www.stats.gov.cn/sj/fbrc/bnxxfb/"), ("nbs_fbrcb", "https://www.stats.gov.cn/xxgk/sjfb/fbrcb/")):
    try:
        save(k, cr.get(u, timeout=40))
    except Exception as e:  # noqa: BLE001
        R.append(f"{k}\tERR\t{e}")
open("probe_out/REPORT.tsv", "w").write("\n".join(R))
print("\n".join(R))
