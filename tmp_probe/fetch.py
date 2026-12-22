import yaml, yfinance as yf, pandas as pd, os
c = yaml.safe_load(open("config.yaml"))
own = sorted({s["code"] for s in c["stocks"]} | {s["benchmark"] for s in c["stocks"]})
us = [s["code"] for s in c["us"]["stocks"]] + ["SOXX", "IGV", "QQQ"]
def get(codes):
    out = []
    for i in range(0, len(codes), 40):
        out.append(yf.download(codes[i:i+40], period="7y", interval="1d", auto_adjust=False, progress=False, group_by="ticker"))
    return pd.concat(out, axis=1)
os.makedirs("tmp_probe/out", exist_ok=True)
a = get(own); rows = []
for k in own:
    d = a[k].dropna(subset=["Close"]).copy(); d.insert(0, "code", k); rows.append(d)
o = pd.concat(rows); o.index.name = "date"; o.round(4).to_csv("tmp_probe/out/own.csv.gz")
b = get(us); pd.DataFrame({k: b[k]["Adj Close"] for k in us if k in b.columns.get_level_values(0)}).round(4).to_csv("tmp_probe/out/us_adj.csv.gz")
print(len(own), len(us), o.shape)
