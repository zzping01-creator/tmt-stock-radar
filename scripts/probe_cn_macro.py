"""临时测试：人民银行社融解析 + 海关进出口（公开数据，只打印数字和日期）。用完删除。"""
import sys
sys.path.insert(0, "scripts")
import macro
P = macro.pbc_social_financing()
for k, v in P.items():
    print(k, v.tail(14).to_dict())
mof = macro.ak_monthly(["macro_china_social_financing"], {"社融增量": ("社会融资规模增量",)})["社融增量"]
print("商务部 tail", mof.tail(8).to_dict())
m = macro.merge_src(mof, P["社融增量_pbc"], "社融增量", tol=300)
print("合并 tail", m.tail(10).to_dict(), macro.MERGE_LOG)
E = macro.ak_monthly("macro_china_customs_trade", {"出口同比": ("当月出口额", "同比"), "出口额": ("当月出口额", "金额"), "进口额": ("当月进口额", "金额")})
print("出口同比", E["出口同比"].tail(4).to_dict())
print("顺差", ((E["出口额"] - E["进口额"]) / 1e5).tail(4).round(0).to_dict())
