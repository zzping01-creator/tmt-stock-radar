"""一次性探测（第二轮）：国家统计局新站目录（经 akshare）、东方财富备用。只打印公开目录名、数量和日期。"""
import akshare as ak
from akshare.macro import macro_china_nbs as nb
print("akshare", ak.__version__)

def kids(pid, code=1, route="monthData"):
    return nb._get_nbs_tree(pid, code, route)

try:
    for kind, cfg in nb._KIND_CONFIG.items():
        print("类别", kind, cfg)
    code = int(nb._KIND_CONFIG["月度数据"]["code"]); route = nb._KIND_CONFIG["月度数据"]["route"]
    root = nb._get_nbs_root_id(code, route)
    top = kids(root, code, route)
    print("顶层键", list(top[0].keys()) if top else None)
    for n in top:
        print(" ", n.get("name") or n.get("text"))
        for m in kids(n["_id"], code, route):
            print("    ", m.get("name") or m.get("text"))
except Exception as e:
    print("NBS 目录失败", type(e).__name__, str(e)[:100])

for kind, path in [("月度数据", "国内贸易 > 社会消费品零售总额"), ("月度数据", "固定资产投资(不含农户) > 房地产开发投资")]:
    try:
        df = ak.macro_china_nbs_nation(kind=kind, path=path, period="LAST13")
        print("NBS", path, df.shape, list(df.index)[:6], list(df.columns)[:2])
    except Exception as e:
        print("NBS", path, "失败", type(e).__name__, str(e)[:80])

for fn in ["macro_china_consumer_goods_retail", "macro_china_industrial_value_added", "macro_china_fixed_asset_investment", "macro_china_customs_trade"]:
    try:
        df = getattr(ak, fn)()
        print(f"{fn}: {len(df)} 行，列 {list(df.columns)}，首行 {list(df.iloc[0])[:1]}")
    except Exception as e:
        print(f"{fn}: 失败 {type(e).__name__}")
