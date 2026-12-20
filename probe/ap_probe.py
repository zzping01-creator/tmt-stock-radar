"""临时第 2 轮：swagger-resources 列出的文档里有哪些接口路径；美股公告（.US）里有多少条像业绩日期公告。只记路径名、数量、类型代码。"""
import json, os, re, sys, time, requests
sys.path.insert(0, "scripts")
B = "https://open-api.rabyte.cn"; K = os.environ.get("ALPHAPAI_API_KEY", "").strip()
H = {"app-agent": K, "Content-Type": "application/json; charset=utf-8"}
out = {"res": None, "docs": {}, "ann": {}}
r = requests.get(B + "/swagger-resources", headers={"app-agent": K}, timeout=20)
try:
    res = r.json()
except ValueError:
    res = []
out["res"] = [{k: x.get(k) for k in ("name", "url", "location", "swaggerVersion")} for x in res] if isinstance(res, list) else str(type(res))
for x in res if isinstance(res, list) else []:
    u = x.get("url") or x.get("location")
    if not u:
        continue
    try:
        j = requests.get(B + u, headers={"app-agent": K}, timeout=30).json(); time.sleep(0.5)
        paths = j.get("paths") or {}
        out["docs"][u] = {p: {m: (v.get("summary") or "")[:40] for m, v in ops.items() if isinstance(v, dict)} for p, ops in paths.items()}
    except Exception as e:
        out["docs"][u] = {"err": type(e).__name__}
PAT = re.compile(r"(to (report|announce|release)|will (report|announce|release)).{0,80}(results|earnings)|(results|earnings).{0,30}(release|announcement) date|conference call|earnings call", re.I)
for c in ["APH", "SAP", "PYPL", "CSCO", "AVGO", "ASML", "GLW", "NVDA", "MSFT", "AAPL", "META", "NFLX", "TSM", "INTC"]:
    try:
        r = requests.post(B + "/alpha/open-api/v1/announcement/list", headers=H, data=json.dumps(
            {"stockCode": [c + ".US"], "publishFrom": "2026-09-01", "pageNum": 1, "pageSize": 50, "sortBy": "actual_publish_time", "sortOrder": "desc"}), timeout=30)
        time.sleep(1.2); j = r.json(); d = j.get("data") or {}; items = d.get("data") or []
        types = {}
        for a in items:
            t = str(a.get("announcementTypeCode") or a.get("announcementType") or "")[:30]; types[t] = types.get(t, 0) + 1
        out["ann"][c] = {"code": j.get("code"), "n": len(items), "n_pat": sum(1 for a in items if PAT.search(a.get("title") or "")),
                         "types": types, "last": max((a.get("actualPublishTime") or "")[:10] for a in items) if items else None}
    except Exception as e:
        out["ann"][c] = {"err": type(e).__name__}
json.dump(out, open("probe/ap_probe.json", "w"), ensure_ascii=False, indent=1)
print("done")
