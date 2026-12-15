import json, runpy, sys
sys.argv = ["x"]
runpy.run_path("tools/shortmargin.py", run_name="__main__")
for f in ["data/hk_short.json", "data/margin.json"]:
    try:
        d = json.load(open(f))
    except Exception as e:
        print(f, "ERR", e); continue
    def summ(o, depth=0):
        if isinstance(o, dict):
            return {k: summ(v, depth + 1) for k, v in o.items()} if depth < 3 else "{..}"
        if isinstance(o, list):
            return [f"list[{len(o)}]", summ(o[0], depth + 1) if o else None, summ(o[-1], depth+1) if o and not isinstance(o[-1], (dict, list)) else None]
        return o
    print("\n#####", f); print(json.dumps(summ(d), ensure_ascii=False)[:6000])
