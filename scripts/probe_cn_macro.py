"""临时探测：人民银行官网 社融统计表（只打印链接和日期）。用完删除。"""
import re, requests
from urllib.parse import urljoin
H = {"User-Agent": "Mozilla/5.0"}
def links(u):
    r = requests.get(u, timeout=30, headers=H); r.encoding = r.apparent_encoding
    out = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', r.text, flags=re.S)
    return r, [(urljoin(u, h), re.sub(r"<[^>]+>|\s+", "", t)) for h, t in out]
for u in ("http://www.pbc.gov.cn/diaochatongjisi/116219/116319/index.html",
          "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/index.html"):
    r, ls = links(u)
    print("\n=====", u, r.status_code, re.search(r"<title>(.*?)</title>", r.text, re.S).group(1).strip() if "<title>" in r.text else "")
    for h, t in ls:
        if t and ("116219" in h or "2026" in t or "社会融资" in t):
            print(t[:40], h)
