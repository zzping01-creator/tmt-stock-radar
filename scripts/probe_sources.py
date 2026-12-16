"""一次性探测：新数据源在 GitHub Actions 上能否连通（只用公开数据）。结果写入 probe_out/，探测完删除。"""
import datetime as dt
import json
import os
import re
import traceback

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Safari/537.36",
      "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
OUT = "probe_out"
os.makedirs(OUT, exist_ok=True)
REPORT = []
today = dt.date.today()


def save(name, text):
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        f.write(text)


def probe(key, url, n=3000, binary=False, **kw):
    try:
        r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=40, **kw)
        body = r.content
        txt = "" if binary else r.text
        REPORT.append(f"{key}\t{r.status_code}\t{len(body)}\t{r.headers.get('content-type', '')}\t{url}")
        if binary:
            with open(os.path.join(OUT, key + ".bin"), "wb") as f:
                f.write(body[:3_000_000])
        else:
            save(key + ".txt", txt[:n] + ("\n...\n" + txt[-n:] if len(txt) > 2 * n else ""))
        return r
    except Exception as e:  # noqa: BLE001
        REPORT.append(f"{key}\tERR\t{type(e).__name__} {str(e)[:120]}\t\t{url}")
        return None


d0 = (today - dt.timedelta(days=6)).strftime("%Y%m%d")
d1 = today.strftime("%Y%m%d")
# ---------- 1 港交所 ----------
probe("hkex_title_all", "https://www1.hkexnews.hk/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK"
      f"&stockId=-1&documentType=-1&fromDate={d0}&toDate={d1}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=3000&lang=zh", n=6000)
probe("hkex_title_en", "https://www1.hkexnews.hk/search/titleSearchServlet.do?sortDir=0&sortByOptions=DateTime&category=0&market=SEHK"
      f"&stockId=-1&documentType=-1&fromDate={d0}&toDate={d1}&title=&searchType=0&t1code=-2&t2Gcode=-2&t2code=-2&rowRange=50&lang=en", n=4000)
probe("hkex_stocklist", "https://www1.hkexnews.hk/ncms/script/eds/activestock_sehk_c.json", n=1500)
probe("hkex_t1codes", "https://www1.hkexnews.hk/ncms/script/eds/tierone_c.json", n=6000)
probe("hkex_t2codes", "https://www1.hkexnews.hk/ncms/script/eds/tiertwo_c.json", n=8000)
for k in range(1, 6):
    day = (today - dt.timedelta(days=k)).strftime("%Y%m%d")
    probe(f"hkex_srrpt_{day}", f"https://www.hkexnews.hk/reports/sharerepur/documents/SRRPT{day}.xls", binary=True)
probe("hkex_sharerepur_page", "https://www.hkexnews.hk/reports/sharerepur/sbn.asp", n=4000)
probe("hkex_sharerepur_page2", "https://www2.hkexnews.hk/Listed-Company-Publications/Share-Repurchase-Reports?sc_lang=zh-HK", n=6000)
sd = (today - dt.timedelta(days=30)).strftime("%d/%m/%Y")
ed = today.strftime("%d/%m/%Y")
probe("hkex_di_corp", f"https://di.hkex.com.hk/di/NSSrchCorpList.aspx?sa1=cl&scsd={sd}&sced={ed}&sc=700&src=MAIN&lang=ZH", n=6000)
probe("hkex_di_corp_en", f"https://di.hkex.com.hk/di/NSSrchCorpList.aspx?sa1=cl&scsd={sd}&sced={ed}&sc=3690&src=MAIN&lang=EN", n=6000)

# ---------- 2 台湾月营收 ----------
probe("tw_twse_openapi", "https://openapi.twse.com.tw/v1/opendata/t187ap05_L", n=3000)
probe("tw_tpex_openapi", "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O", n=3000)
ym = today.replace(day=1) - dt.timedelta(days=1)
probe("tw_mops_hist", f"https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{ym.year - 1911}_{ym.month}_0.html", n=3000)
probe("tw_mops_hist2", f"https://mops.twse.com.tw/nas/t21/sii/t21sc03_{ym.year - 1911}_{ym.month}_0.html", n=3000)
probe("tw_mops_hist_old", f"https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{ym.year - 1912}_{ym.month}_0.html", n=1500)

# ---------- 3 互联网 ----------
probe("nppa_domestic", "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/gcwlyxspxx/", n=8000)
probe("nppa_import", "https://www.nppa.gov.cn/bsfw/jggs/yxspjg/jkwlyxspxx/", n=6000)
probe("ios_grossing_cn", "https://itunes.apple.com/cn/rss/topgrossingapplications/limit=200/genre=6014/json", n=4000)
probe("ios_grossing_cn_all", "https://itunes.apple.com/cn/rss/topgrossingapplications/limit=100/json", n=2000)
probe("ios_free_cn_v2", "https://rss.marketingtools.apple.com/api/v2/cn/apps/top-free/50/apps.json", n=2000)
probe("spb_stats", "https://www.spb.gov.cn/gjyzj/c100276/common_list.shtml", n=4000)

# ---------- 4 日历 ----------
probe("fed_fomc", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", n=6000)
probe("bls_ics", "https://www.bls.gov/schedule/news_release/bls.ics", n=4000)
probe("bls_2027", "https://www.bls.gov/schedule/2027/home.htm", n=3000)
probe("nbs_fbjh", "https://www.stats.gov.cn/sj/fbjh/", n=6000)
probe("nbs_xxgk_fbrc", "https://www.stats.gov.cn/xxgk/fbrc/", n=4000)
probe("bea_sched", "https://www.bea.gov/news/schedule", n=3000)

# ---------- 5 AI 热度 ----------
probe("openrouter_rank", "https://openrouter.ai/rankings", n=6000)
probe("openrouter_models", "https://openrouter.ai/api/v1/models", n=1500)
probe("hf_deepseek", "https://huggingface.co/api/models?author=deepseek-ai&sort=downloads&direction=-1&limit=10", n=3000)
probe("hf_qwen", "https://huggingface.co/api/models?author=Qwen&sort=downloads&direction=-1&limit=5&expand[]=downloads&expand[]=downloadsAllTime&expand[]=likes", n=3000)
probe("hf_trending", "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=20", n=3000)

# ---------- 统计局目录（集成电路、手机、网上零售、快递） ----------
try:
    from akshare.macro import macro_china_nbs as M
    root = M._get_nbs_root_id(1, "monthData")
    lines = []

    def walk(pid, depth, prefix):
        for n in M._get_nbs_tree(pid, 1, "monthData"):
            name = n.get("name") or n.get("_name")
            lines.append("  " * depth + f"{name}  [{','.join(k for k in n.keys())}]" if depth == 0 else "  " * depth + str(name))
            if depth < 2 and any(w in prefix + name for w in ("工业", "国内贸易", "运输", "邮电", "邮政", "能源")):
                if n.get("isParent", True) and not n.get("isLeaf", False):
                    walk(n["_id"], depth + 1, prefix + name + ">")

    walk(root, 0, "")
    save("nbs_tree.txt", "\n".join(lines))
    REPORT.append(f"nbs_tree\tOK\t{len(lines)}")
except Exception as e:  # noqa: BLE001
    REPORT.append(f"nbs_tree\tERR\t{type(e).__name__} {str(e)[:200]}")
    save("nbs_tree_err.txt", traceback.format_exc())

save("REPORT.tsv", "\n".join(REPORT))
print("\n".join(r.split("\t")[0] + " " + r.split("\t")[1] for r in REPORT))
