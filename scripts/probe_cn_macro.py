"""临时探测：人民银行金融统计数据报告里的社融、贷款句子（公开数据）。用完删除。"""
import re, requests
H = {"User-Agent": "Mozilla/5.0"}
for u in ("http://www.pbc.gov.cn/diaochatongjisi/116219/116225/2026121417022052141/index.html",
          "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/2026101417073743604/index.html",
          "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/2026011515015720511/index.html",
          "http://www.pbc.gov.cn/diaochatongjisi/116219/116225/2026021317031040775/index.html"):
    r = requests.get(u, timeout=30, headers=H); r.encoding = r.apparent_encoding
    t = re.sub(r"<[^>]+>", "", r.text); t = re.sub(r"&nbsp;|\s+", "", t)
    print("\n=====", u)
    for m in re.finditer(r"社会融资规模", t):
        print("  ", t[max(0, m.start() - 30): m.start() + 90])
