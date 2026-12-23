/* 「机构持仓」页（13f.html）的「基金持仓」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 fd-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("funds","fd-",function(Z,$,P){
  "use strict";
  var el=Z.el, C=Z.C, H=HOLD, kpi=H.kpi, yi=H.yi;


  Z.foot("数据来源：天天基金网基金季报 / 半年报 / 年报前十大重仓股；基金规模来自新浪财经；行业：A股按申万一级、港股按东方财富港股行业，统一归到 GICS 一级。");
  Z.load("data/funds.json").then(function(d){
    Z.setMeta({updated:d.generated_at}); $("dt").textContent="最新季度 "+d.latest;
    var K=$("kpis"), n=d.total.length, hr=d.hk_ratio;
    kpi(K,"覆盖基金", String(d.funds.length), "只 · 规模前列 "+d.n_top+" + 港股重仓 "+d.n_hk);
    kpi(K,"前十大合计市值", Z.f(d.total[n-1],0), "亿元 · "+d.latest);
    kpi(K,"净买入（交易效应）", Z.sgn(d.trade_total,0), "亿元 · 对比 "+d.prev, d.trade_total>0?C.RED:null);
    kpi(K,"港股配置比例", Z.f(hr[n-1],1)+"%", "前十大中港股市值占比 · 上季 "+Z.f(hr[n-2],1)+"%", hr[n-1]>hr[n-2]?C.RED:null);
    var top=(d.sector_change||[]).filter(function(x){return x.sector!=="其他";});
    var lead=[];
    if(top.length) lead.push(d.latest+" 基金净买入最多的行业是"+top[0].sector+"（"+Z.sgn(top[0].trade,0)+" 亿元），净卖出最多的是"+top[top.length-1].sector+"（"+Z.sgn(top[top.length-1].trade,0)+" 亿元）");
    if(d.adds&&d.adds.length) lead.push("个股加仓第一 "+d.adds[0].name+"，减仓第一 "+(d.reduces[0]||{}).name);
    var my=(d.mine||[]).filter(function(x){return x.value>0;});
    if(my.length) lead.push("自选股里基金持仓最多的是"+my[0].name+"（"+Z.f(my[0].value,0)+" 亿元，"+my[0].funds+" 只基金）");
    P.line(lead.join("；")+"。");
    var B=$("body");
    H.lookup(B,{id:"fd",stocksUrl:"data/funds_stocks.json",unit:"亿元",holderWord:"基金",placeholder:"输入股票代码或名称，如 00700、腾讯控股、宁德时代",lookupHint:"最新一季各基金的重仓持股与变化，以及 12 个季度的合计持仓",
      quick:my.slice(0,6).map(function(x){return [x.key,x.name];}), extraNote:"（以及全部自选股）"});
    // 自选股的基金持仓
    var S=H.sec("自选股的基金持仓","港股自选股在公募基金前十大重仓中的持仓（经港股通持有）","亿元"); B.appendChild(S);
    var tb=el("div"); S.appendChild(tb);
    Z.table(tb,[
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.key)); return s; }},
      {key:"value",label:"基金持仓市值",cls:"num",sort:function(r){return r.value;},fmt:function(r){return Z.f(r.value,1);}},
      {key:"funds",label:"重仓基金数",cls:"num",sort:function(r){return r.funds;},fmt:function(r){return r.funds?(r.funds+(Z.isNum(r.funds_prev)?"（上季 "+r.funds_prev+"）":"")):"—";}},
      {key:"shchg",label:"持股数环比",sort:function(r){return r.shchg;},fmt:function(r){return Z.span(Z.sgn(r.shchg,1,"%"),"num "+Z.cls(r.shchg));}}
    ], d.mine||[], {sortKey:"value"});
    // 港股配置比例
    var R=H.sec("港股配置比例","基金前十大重仓中港股市值占比","%"); B.appendChild(R); var c=el("div",{cls:"chart"}); R.appendChild(c);
    setTimeout(function(){ Z.chart(c, d.periods, [{label:"港股占比",values:hr,color:C.RED,width:1.8}], {unit:"%",h:150}); },0);
    H.sectors(B,d,{unit:"亿元",holderWord:"基金"});
    H.moves(B,d,{unit:"亿元",holderWord:"基金"});
    H.skill(B,d,{holderWord:"基金"});
    var M=H.sec("基金列表","规模（亿元）为各份额合计", null); B.appendChild(M); var mt=el("div"); M.appendChild(mt);
    Z.table(mt,[
      {key:"name",label:"基金",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }},
      {key:"mgr",label:"基金经理",left:true,fmt:function(r){return r.mgr||"—";}},
      {key:"group",label:"分组",fmt:function(r){return el("span",{cls:"tag"+(r.group==="港股重仓"?" red":"")},r.group);}},
      {key:"scale",label:"规模",cls:"num",sort:function(r){return r.scale;},fmt:function(r){return Z.f(r.scale,0);}},
      {key:"hk_pct",label:"港股占净值",cls:"num",sort:function(r){return r.hk_pct;},fmt:function(r){return Z.f(r.hk_pct,1)+"%";}},
      {key:"top",label:"前五大重仓",left:true,cls:"wrap",fmt:function(r){return (r.top||[]).join("、");}}
    ], d.funds, {sortKey:"scale"});
  }).catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });

});
