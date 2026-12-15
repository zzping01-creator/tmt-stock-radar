"""一次性探测：iFinD EDB、国家统计局官方接口、akshare 备用。只打印数量和日期。"""
import json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import requests

print("== iFinD EDB")
try:
    import ifind
    if ifind.enabled():
        for ids in ("M001620253,M002826938", "M001620253;M002826938"):
            try:
                j = ifind.post("edb_service", {"indicators": ids, "startdate": "2024-01-01", "enddate": "2026-12-31"}, tries=1)
                tb = j.get("tables") or []
                print(f"  分隔符 {ids[10]!r}: 返回 {len(tb)} 个表，各 {[len(t.get('time') or []) for t in tb]} 个点")
            except Exception as e:
                print(f"  分隔符 {ids[10]!r}: 失败 {type(e).__name__} {str(e)[:60]}")
    else:
        print("  未配置")
except Exception as e:
    print("  iFinD 失败", type(e).__name__)

print("== 国家统计局 data.stats.gov.cn")
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0"
def nbs_tree(i):
    r = S.post("https://data.stats.gov.cn/easyquery.htm", data={"id": i, "dbcode": "hgyd", "wdcode": "zb", "m": "getTree"}, timeout=20, verify=False)
    return r.json()
try:
    import urllib3; urllib3.disable_warnings()
    top = nbs_tree("zb")
    print("  顶层", len(top))
    for n in top:
        print("  ", n["id"], n["name"])
        if n["id"] in ("A01","A02","A04","A05","A06","A07","A08","A0B","A0C","A0D","A0E"):
            try:
                for m in nbs_tree(n["id"]):
                    print("     ", m["id"], m["name"])
            except Exception as e:
                print("      子树失败", type(e).__name__)
            time.sleep(0.5)
    r = S.get("https://data.stats.gov.cn/easyquery.htm", params={"m": "QueryData", "dbcode": "hgyd", "rowcode": "zb", "colcode": "sj", "wds": "[]",
              "dfwds": json.dumps([{"wdcode": "zb", "valuecode": "A0701"}]), "k1": int(time.time()*1000)}, timeout=20, verify=False)
    j = r.json(); nodes = j["returndata"]["datanodes"]
    print("  QueryData A0701 点数", len(nodes), [ (w["nodes"][0]["code"],w["nodes"][0]["cname"]) for w in j["returndata"]["wdnodes"][:1] for _ in [0]][:1])
    for w in j["returndata"]["wdnodes"][0]["nodes"]:
        print("     ", w["code"], w["cname"])
except Exception as e:
    print("  NBS 失败", type(e).__name__, str(e)[:80])

print("== akshare")
import akshare as ak
for fn in ["macro_china_consumer_goods_retail","macro_china_gyzjz","macro_china_gdzctz","macro_china_hgjck","macro_china_exports_yoy","macro_china_imports_yoy",
           "macro_china_real_estate","macro_china_new_house_price","macro_china_urban_unemployment","macro_china_gdp","macro_china_fx_reserves_yearly","macro_china_trade_balance"]:
    try:
        df = getattr(ak, fn)()
        print(f"  {fn}: {len(df)} 行，列 {list(df.columns)[:8]}，首行 {list(df.iloc[0])[:2]}，末行 {list(df.iloc[-1])[:2]}")
    except Exception as e:
        print(f"  {fn}: 失败 {type(e).__name__}")
