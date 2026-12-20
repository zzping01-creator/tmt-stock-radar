"""临时：探 Alpha派 有没有日历 / 业绩会日程类接口。只记 HTTP 状态、返回 code、数据条数和字段名，不记内容。"""
import json, os, re, time, requests
B = os.environ.get("ALPHAPAI_BASE_URL", "https://open-api.rabyte.cn").rstrip("/")
K = os.environ.get("ALPHAPAI_API_KEY", "").strip()
H = {"app-agent": K, "Content-Type": "application/json; charset=utf-8"}
out = {"docs": {}, "post": {}, "ann": {}}
def keys(j):
    d = j.get("data") if isinstance(j, dict) else None
    if isinstance(d, dict):
        lst = d.get("data") if isinstance(d.get("data"), list) else d.get("list")
        return {"data_keys": sorted(d)[:20], "n": len(lst) if isinstance(lst, list) else None,
                "item_keys": sorted(lst[0])[:40] if isinstance(lst, list) and lst and isinstance(lst[0], dict) else None}
    if isinstance(d, list):
        return {"n": len(d), "item_keys": sorted(d[0])[:40] if d and isinstance(d[0], dict) else None}
    return {}
for p in ["/v3/api-docs", "/v2/api-docs", "/doc.html", "/swagger-resources", "/alpha/open-api/v3/api-docs",
          "/alpha/open-api/v2/api-docs", "/alpha/open-api/doc.html", "/alpha/v3/api-docs", "/alpha/open-api/v1/api-docs"]:
    try:
        r = requests.get(B + p, headers={"app-agent": K}, timeout=20); time.sleep(0.5)
        rec = {"status": r.status_code, "len": len(r.text)}
        try:
            j = r.json()
            if isinstance(j, dict) and "paths" in j:
                rec["paths"] = sorted(j["paths"])
            elif isinstance(j, dict):
                rec["code"] = j.get("code")
        except ValueError:
            rec["html_paths"] = sorted(set(re.findall(r"/alpha/open-api/v1/[A-Za-z0-9/_-]+", r.text)))[:200]
        out["docs"][p] = rec
    except Exception as e:
        out["docs"][p] = {"err": type(e).__name__}
body = {"pageNum": 1, "pageSize": 5, "page": 1, "startDate": "2026-12-01", "endDate": "2027-03-31",
        "beginTime": "2026-12-20 00:00:00", "endTime": "2027-03-31 23:59:59"}
cands = ["calendar/list", "calendar/event/list", "calendar/performance/list", "event/list", "events/list", "schedule/list",
         "roadshow/list", "road-show/list", "meeting/list", "meeting/schedule/list", "meeting/calendar/list", "conference/list",
         "earnings/list", "earnings/calendar", "earnings-calendar/list", "performance/list", "performance/calendar/list",
         "finance/calendar/list", "financial-calendar/list", "investor/calendar/list", "stock/calendar/list", "stock/event/list",
         "activity/list", "live/list", "meeting/preview/list", "summary/schedule/list", "notice/list", "big-event/list",
         "calendar", "summary/list"]
for c in cands:
    p = "/alpha/open-api/v1/" + c
    try:
        r = requests.post(B + p, headers=H, data=json.dumps(dict(body, meetingMarketType="US")), timeout=30); time.sleep(1.2)
        try:
            j = r.json(); rec = {"status": r.status_code, "code": j.get("code") if isinstance(j, dict) else None, **keys(j)}
            if isinstance(j, dict) and j.get("code") != 200000:
                rec["msg"] = str(j.get("message") or j.get("msg") or "")[:80]
        except ValueError:
            rec = {"status": r.status_code}
        out["post"][c] = rec
    except Exception as e:
        out["post"][c] = {"err": type(e).__name__}
# 公告列表：美股代码写法
for codes in (["NVDA"], ["NVDA.O"], ["NVDA.US"], ["NVDA.OQ"], ["AAPL.O"], ["MSFT.O"], ["ORCL.N"], ["CRM.N"]):
    try:
        r = requests.post(B + "/alpha/open-api/v1/announcement/list", headers=H, data=json.dumps(
            {"stockCode": codes, "publishFrom": "2026-10-01", "pageNum": 1, "pageSize": 30, "sortBy": "actual_publish_time", "sortOrder": "desc"}), timeout=30)
        time.sleep(1.2); j = r.json(); d = (j.get("data") or {}) if isinstance(j, dict) else {}
        items = d.get("data") or [] if isinstance(d, dict) else []
        out["ann"]["/".join(codes)] = {"code": j.get("code"), "n": len(items),
            "n_earn_kw": sum(1 for a in items if re.search(r"result|earning|業績|业绩|conference call|财报", a.get("title") or "", re.I)),
            "item_keys": sorted(items[0])[:40] if items else None}
    except Exception as e:
        out["ann"]["/".join(codes)] = {"err": type(e).__name__}
os.makedirs("probe", exist_ok=True)
json.dump(out, open("probe/ap_probe.json", "w"), ensure_ascii=False, indent=1)
print("done", {k: len(v) for k, v in out.items()})
