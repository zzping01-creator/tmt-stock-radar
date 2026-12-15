"""一次性探测（第三轮）：统计局各路径的指标名与期数（公开数据）。"""
import akshare as ak
paths = ["国内贸易 > 社会消费品零售总额", "国内贸易 > 网上商品和服务零售额", "工业 > 规上工业增加值增长速度",
         "固定资产投资 (不含农户) > 固定资产投资概况", "固定资产投资 (不含农户) > 固定资产投资增速",
         "房地产 > 房地产开发投资情况", "房地产 > 新建商品房销售面积", "房地产 > 新建商品房销售额",
         "对外经济 > 货物进出口总额", "服务业生产指数 > 服务业生产指数", "城镇调查失业率 > 城镇调查失业率",
         "金融 > 货币供应量", "价格指数 > 工业生产者出厂价格分类指数"]
for p in paths:
    try:
        df = ak.macro_china_nbs_nation(kind="月度数据", path=p, period="2016-")
        print(f"{p}: {df.shape} 期 {list(df.columns)[0]}…{list(df.columns)[-1]}")
        for i in df.index:
            print("    ", i, df.loc[i].notna().sum())
    except Exception as e:
        print(p, "失败", type(e).__name__, str(e)[:80])
