import json, yaml, concurrent.futures as cf
import yfinance as yf
cfg=yaml.safe_load(open("config.yaml"))
codes=[]
for s in cfg["stocks"]:
    codes.append(s["code"])
    if s.get("consensus_code"): codes.append(s["consensus_code"])
codes+=["AAPL","META","GOOGL","NVDA","TSM","2454.TW","005930.KS","8035.T","ASML","SAP","CRM","AVGO","BABA"]
codes+=[c for c in ["ADBE","INTC","QCOM","ORCL"]]
K=["Cash Dividends Paid","Common Stock Dividend Paid","Repurchase Of Capital Stock","Common Stock Payments","Issuance Of Capital Stock","Net Common Stock Issuance","Stock Based Compensation","Net Income From Continuing Operations"]
def one(c):
    o={}
    t=yf.Ticker(c)
    try:
        i=t.info or {}
        o["info"]={k:i.get(k) for k in ("currency","financialCurrency","marketCap","sharesOutstanding","impliedSharesOutstanding","currentPrice","dividendRate","dividendYield","trailingAnnualDividendRate","trailingAnnualDividendYield","payoutRatio","exDividendDate","lastFiscalYearEnd","mostRecentQuarter","netIncomeToCommon","returnOnEquity")}
    except Exception as e: o["info_err"]=str(e)[:80]
    for n,f in (("a",lambda:t.cashflow),("q",lambda:t.quarterly_cashflow),("ttm",lambda:t.ttm_cashflow)):
        try:
            d=f(); o[n]={k:{str(x)[:10]:(None if v!=v else float(v)) for x,v in d.loc[k].items()} for k in K if k in d.index}
            o[n+"_cols"]=[str(x)[:10] for x in d.columns]
        except Exception as e: o[n+"_err"]=str(e)[:80]
    for n,f in (("ia",lambda:t.income_stmt),("iq",lambda:t.quarterly_income_stmt)):
        try:
            d=f(); o[n]={str(x)[:10]:(None if v!=v else float(v)) for x,v in d.loc["Net Income Common Stockholders"].items()}
        except Exception as e: o[n+"_err"]=str(e)[:80]
    try:
        d=t.dividends; o["div"]={str(x)[:10]:float(v) for x,v in d.items() if str(x)[:4]>="2022"}
    except Exception as e: o["div_err"]=str(e)[:80]
    return c,o
with cf.ThreadPoolExecutor(4) as ex: r=dict(ex.map(one,list(dict.fromkeys(codes))))
json.dump(r,open("probe_sr.json","w"),indent=0)
print(len(r))
