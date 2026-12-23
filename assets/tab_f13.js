/* 「机构持仓」页（13f.html）的「13F 机构持仓」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 tf-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("f13","tf-",function(Z,$,P){
  "use strict";
  var el=Z.el, C=Z.C, H=HOLD, kpi=H.kpi, yi=H.yi;


  Z.foot("数据来源：美国 SEC EDGAR 13F-HR 申报（信息表）；行业按 GICS 一级（标普 500 成分名称匹配）。13F 只含美国上市证券的多头仓位，不含期权、空头和非美市场持仓。");
  Z.load("data/13f.json").then(function(d){
    Z.setMeta({updated:d.generated_at}); $("dt").textContent="最新季度 "+d.latest;
    var K=$("kpis"), n=d.total.length, cn=d.china_total;
    kpi(K,"追踪机构", String(d.managers.length), "家 · 最新季度 "+d.holders[n-1]+" 家已申报");
    kpi(K,"合计持仓市值", Z.f(d.total[n-1],0), "亿美元 · "+d.latest);
    kpi(K,"净买入（交易效应）", Z.sgn(d.trade_total,0), "亿美元 · 对比 "+d.prev, d.trade_total>0?C.RED:null);
    kpi(K,"中概股持仓", Z.f(cn[n-1],1), "亿美元 · 上季 "+Z.f(cn[n-2],1), cn[n-1]>cn[n-2]?C.RED:null);
    var top=(d.sector_change||[]).filter(function(x){return x.sector!=="其他"&&x.sector!=="ETF";});
    var lead=[];
    if(top.length){ lead.push(d.latest+" 机构净买入最多的行业是"+top[0].sector+"（"+Z.sgn(top[0].trade,1)+" 亿美元），净卖出最多的是"+top[top.length-1].sector+"（"+Z.sgn(top[top.length-1].trade,1)+" 亿美元）"); }
    if(d.adds&&d.adds.length) lead.push("个股加仓第一 "+d.adds[0].name+"，减仓第一 "+(d.reduces[0]||{}).name);
    var ch=(d.china||[]).filter(function(x){return x.sector!=="ETF";}).sort(function(a,b){return (b.trade||0)-(a.trade||0);});
    if(ch.length) lead.push("中概股加仓最多 "+ch[0].name+"（"+Z.sgn(ch[0].trade,2)+" 亿美元），减仓最多 "+ch[ch.length-1].name+"（"+Z.sgn(ch[ch.length-1].trade,2)+" 亿美元）");
    P.line(lead.join("；")+"。");
    var B=$("body");
    H.lookup(B,{id:"f13",stocksUrl:"data/13f_stocks.json",unit:"亿美元",holderWord:"机构",placeholder:"输入股票名称或 CUSIP，如 NVIDIA、Alibaba",lookupHint:"最新一季各机构的持仓与变化，以及 12 个季度的合计持仓",
      quick:(d.china||[]).filter(function(x){return x.sector!=="ETF";}).slice(0,6).map(function(x){return [x.key,x.name];})});
    // 中概股追踪
    var S=H.sec("中概股追踪","13F 机构持有的中概 ADR 与中概 ETF；同一公司多个 CUSIP 合并","亿美元"); B.appendChild(S);
    var g=el("div",{cls:"grid2"}); S.appendChild(g); var c1=el("div",{cls:"chart"}); var w=el("div"); w.appendChild(el("div",{cls:"note"},"中概股（不含 ETF）合计持仓市值")); w.appendChild(c1); g.appendChild(w);
    var bx=el("div"); var w2=el("div"); w2.appendChild(el("div",{cls:"note"},"最新一季净买入（亿美元）")); w2.appendChild(bx); g.appendChild(w2);
    setTimeout(function(){ Z.chart(c1, d.periods, [{label:"中概股持仓",type:"bar",values:cn,color:C.RED}], {h:150}); },0);
    var pos=ch.filter(function(x){return (x.trade||0)>0;}).slice(0,5), neg=ch.filter(function(x){return (x.trade||0)<0;}).slice(-5);
    Z.bars(bx, pos.concat(neg).map(function(x){return {name:x.name,value:x.trade};}), function(v){return Z.sgn(v,2);});
    var tb=el("div",{style:"margin-top:10px"}); S.appendChild(tb);
    Z.table(tb,[
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.ticker)); return s; }},
      {key:"value",label:"持仓市值",cls:"num",sort:function(r){return r.value;},fmt:function(r){return Z.f(r.value,2);}},
      {key:"holders",label:"持有机构",cls:"num",sort:function(r){return r.holders;},fmt:function(r){return r.holders+"（上季 "+r.holders_prev+"）";}},
      {key:"shchg",label:"持股数环比",sort:function(r){return r.shchg;},fmt:function(r){return Z.span(Z.sgn(r.shchg,1,"%"),"num "+Z.cls(r.shchg));}},
      {key:"trade",label:"净买入",sort:function(r){return r.trade;},fmt:function(r){return yi(r.trade,2);}}
    ], d.china||[], {sortKey:"value"});
    H.sectors(B,d,{unit:"亿美元",holderWord:"机构"});
    H.moves(B,d,{unit:"亿美元",holderWord:"机构"});
    H.skill(B,d,{holderWord:"机构"});
    var M=H.sec("机构列表","最新一季 13F 持仓概况", null); B.appendChild(M); var mt=el("div"); M.appendChild(mt);
    Z.table(mt,[
      {key:"name",label:"机构",left:true,fmt:function(r){return el("b",null,r.name);}},
      {key:"period",label:"最新季度",fmt:function(r){return r.period||"—";}},
      {key:"value",label:"持仓市值(亿美元)",cls:"num",sort:function(r){return r.value;},fmt:function(r){return Z.f(r.value,0);}},
      {key:"n",label:"持仓数",cls:"num",sort:function(r){return r.n;},fmt:function(r){return String(r.n);}},
      {key:"china_pct",label:"中概股占比",cls:"num",sort:function(r){return r.china_pct;},fmt:function(r){return Z.f(r.china_pct,1)+"%";}},
      {key:"top",label:"前五大持仓",left:true,cls:"wrap",fmt:function(r){return r.top.join("、");}}
    ], d.managers, {sortKey:"value"});
  }).catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });

});
