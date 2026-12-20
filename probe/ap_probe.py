"""临时第 3 轮：Alpha派 MCP（/alpha/mcp）有哪些工具（只记工具名和说明前 80 字），以及 meeting 命名空间的权限。"""
import json, os, time, requests
B = "https://open-api.rabyte.cn"; K = os.environ.get("ALPHAPAI_API_KEY", "").strip()
out = {"mcp": [], "steps": []}
for path in ("/alpha/mcp", "/alpha/mcp/", "/alpha/mcp/sse"):
    hdr = {"app-agent": K, "Authorization": "Bearer " + K, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    try:
        r = requests.post(B + path, headers=hdr, timeout=30, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "probe", "version": "0"}}}))
        sid = r.headers.get("mcp-session-id") or r.headers.get("Mcp-Session-Id")
        out["steps"].append({"path": path, "init_status": r.status_code, "ctype": r.headers.get("content-type"), "sid": bool(sid), "head": r.text[:160]})
        if r.status_code != 200:
            continue
        if sid:
            hdr["Mcp-Session-Id"] = sid
        requests.post(B + path, headers=hdr, timeout=30, data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        r2 = requests.post(B + path, headers=hdr, timeout=30, data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
        t = r2.text
        if "data:" in t[:20] or "event:" in t[:20]:
            t = "\n".join(l[5:] for l in t.splitlines() if l.startswith("data:"))
        j = json.loads(t)
        for tool in (j.get("result") or {}).get("tools") or []:
            out["mcp"].append({"name": tool.get("name"), "desc": (tool.get("description") or "")[:80],
                               "args": sorted(((tool.get("inputSchema") or {}).get("properties") or {}).keys())})
        out["steps"].append({"path": path, "list_status": r2.status_code, "n": len(out["mcp"])})
        if out["mcp"]:
            break
    except Exception as e:
        out["steps"].append({"path": path, "err": type(e).__name__})
json.dump(out, open("probe/ap_probe.json", "w"), ensure_ascii=False, indent=1)
print("done", len(out["mcp"]))
