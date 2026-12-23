/* 「两融与 ETF」页（margin.html）的「融资融券」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 mg-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("margin","mg-",function(Z,$,P){
  "use strict";
  var el=Z.el, C=Z.C;
  function kpi(K,l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
  function fail(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); }
  function yi(v,d){ return Z.span(Z.sgn(v,d===undefined?1:d),"num "+Z.cls(v)); }
  function nm(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }
  // 把沪深300缩放到两融余额的区间，只看方向
  function rescale(a,b){ var A=a.filter(Z.isNum), B=b.filter(Z.isNum); if(!A.length||!B.length) return b.map(function(){return null;});
    var amn=Math.min.apply(null,A), amx=Math.max.apply(null,A), bmn=Math.min.apply(null,B), bmx=Math.max.apply(null,B);
    return b.map(function(v){ return Z.isNum(v)? amn+(v-bmn)/(bmx-bmn||1)*(amx-amn) : null; }); }

  Z.foot("数据来源：东方财富数据中心（沪深北交易所两融数据）。仅供个人跟踪参考，不构成投资建议。");
  var D, SEL=null;
  function draw(){
    var d=D, m=d.market||{};
    $("dt").textContent="更新 "+d.generated_at;
    var K=$("kpis"); K.innerHTML="";
    kpi(K,"两融余额", Z.f(m.total,0), "亿元 · "+(m.date||"").slice(5)+" · 3 年分位 "+(Z.isNum(m.pct)?m.pct:"—"));
    kpi(K,"融资余额", Z.f(m.fin,0), "亿元 · 融券 "+Z.f(m.sec,0)+" 亿元");
    kpi(K,"融资余额 / 流通市值", Z.isNum(m.fin_ratio)?Z.f(m.fin_ratio,2)+"%":"—", "3 年分位 "+(Z.isNum(m.ratio_pct)?m.ratio_pct:"—"), Z.isNum(m.ratio_pct)&&m.ratio_pct>=80?C.RED:null);
    kpi(K,"最新一日净买入", Z.sgn(m.net1,1), "亿元 · 融资买入 "+Z.f(m.buy,0)+" 亿元", Z.isNum(m.net1)&&m.net1>0?C.RED:(Z.isNum(m.net1)?C.GREEN:null));
    kpi(K,"近 5 日 / 20 日净买入", Z.sgn(m.net5,0)+" / "+Z.sgn(m.net20,0), "亿元");
    var ind=(d.industry||[]).filter(function(r){return Z.isNum(r.net5);});
    var lead=[];
    if(Z.isNum(m.net5)) lead.push("近 5 日融资"+(m.net5>=0?"净买入 ":"净卖出 ")+Z.f(Math.abs(m.net5),0)+" 亿元，20 日"+(m.net20>=0?"净买入 ":"净卖出 ")+Z.f(Math.abs(m.net20||0),0)+" 亿元");
    if(ind.length){ var s=ind.slice().sort(function(a,b){return b.net5-a.net5;});
      lead.push("行业上，加仓最多的是"+s.slice(0,3).map(function(r){return r.name+"（"+Z.sgn(r.net5,1)+"）";}).join("、")+"，减仓最多的是"+s.slice(-3).reverse().map(function(r){return r.name+"（"+Z.sgn(r.net5,1)+"）";}).join("、")); }
    P.line(lead.length?lead.join("；")+"。":"");
    if(m.dates){
      Z.chart($("c1"), m.dates, [{label:"两融余额",values:m.total_s,color:C.RED},{label:"沪深300(缩放)",values:rescale(m.total_s,m.idx_s),color:C.G2,dash:"4,3"}], {unit:"yi"});
      var l1=$("lg1"); l1.innerHTML=""; l1.appendChild(Z.legend([["两融余额",C.RED],["沪深300（缩放）",C.G2,true]]));
      var n=120; Z.chart($("c2"), m.dates.slice(-n), [{label:"净买入",type:"bar",values:m.net_s.slice(-n),color:C.RED}], {unit:"yi"});
      Z.chart($("c3"), m.dates, [{label:"融资余额/流通市值",values:m.ratio_s,color:C.INK}], {unit:"%",h:100});
    }
    Z.table($("mk"),[
      {key:"name",label:"市场",left:true,fmt:function(r){return r.name;}},
      {key:"fin",label:"融资余额(亿)",cls:"num",fmt:function(r){return Z.f(r.fin,0);}},
      {key:"sec",label:"融券余额(亿)",cls:"num",fmt:function(r){return Z.f(r.sec,1);}},
      {key:"ratio",label:"占流通市值",cls:"num",fmt:function(r){return Z.isNum(r.ratio)?Z.f(r.ratio,2)+"%":"—";}},
      {key:"buy",label:"融资买入(亿)",cls:"num",fmt:function(r){return Z.f(r.buy,0);}},
      {key:"chg5",label:"融资5日变化(亿)",fmt:function(r){return yi(r.chg5,0);}}
    ], d.by_market||[], {limit:0});
    var s5=ind.slice().sort(function(a,b){return b.net5-a.net5;}), its=s5.slice(0,10).map(function(r){return {name:r.name,value:r.net5};});
    if(s5.length>20){ its.push({sep:true}); s5.slice(-10).forEach(function(r){ its.push({name:r.name,value:r.net5}); }); }
    Z.bars($("indbars"), its, function(v){return Z.sgn(v,1);});
    Z.table($("indtbl"),[
      {key:"name",label:"行业",left:true,fmt:function(r){return r.name;}},
      {key:"fin",label:"融资余额(亿)",cls:"num",sort:function(r){return r.fin;},fmt:function(r){return Z.f(r.fin,0);}},
      {key:"ratio",label:"占流通市值",cls:"num",sort:function(r){return r.ratio;},fmt:function(r){return Z.isNum(r.ratio)?Z.f(r.ratio,2)+"%":"—";}},
      {key:"net1",label:"1日",sort:function(r){return r.net1;},fmt:function(r){return yi(r.net1,1);}},
      {key:"net5",label:"5日",sort:function(r){return r.net5;},fmt:function(r){return yi(r.net5,1);}},
      {key:"net20",label:"20日",sort:function(r){return r.net20;},fmt:function(r){return yi(r.net20,1);}},
      {key:"chg20",label:"20日变化",sort:function(r){return r.chg20;},fmt:function(r){return Z.span(Z.sgn(r.chg20,1,"%"),"num "+Z.cls(r.chg20));}}
    ], d.industry||[], {sortKey:"net5"});
    var cc=(d.concept||[]).filter(function(r){return Z.isNum(r.net5)&&(r.fin||0)>=50;}).sort(function(a,b){return b.net5-a.net5;});
    var ccol=[
      {key:"name",label:"概念",left:true,fmt:function(r){return r.name;}},
      {key:"fin",label:"融资余额(亿)",cls:"num",fmt:function(r){return Z.f(r.fin,0);}},
      {key:"net5",label:"5日",fmt:function(r){return yi(r.net5,1);}},
      {key:"net20",label:"20日",fmt:function(r){return yi(r.net20,1);}},
      {key:"chg20",label:"20日变化",fmt:function(r){return Z.span(Z.sgn(r.chg20,1,"%"),"num "+Z.cls(r.chg20));}}];
    Z.table($("cup"), ccol, cc.slice(0,15), {limit:15});
    Z.table($("cdn"), ccol, cc.slice(-15).reverse(), {limit:15});
    var tech=d.tech||[]; if(!SEL && tech.length) SEL=tech[0].code;
    Z.table($("tech"),[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"sub",label:"细分",left:true,fmt:function(r){return r.sub||"";}},
      {key:"fin",label:"融资余额(亿)",cls:"num",sort:function(r){return r.fin;},fmt:function(r){return Z.f(r.fin,1);}},
      {key:"ratio",label:"占流通市值",cls:"num",sort:function(r){return r.ratio;},fmt:function(r){return Z.isNum(r.ratio)?Z.f(r.ratio,2)+"%":"—";}},
      {key:"net1",label:"1日(亿)",sort:function(r){return r.net1;},fmt:function(r){return yi(r.net1,2);}},
      {key:"net5",label:"5日(亿)",sort:function(r){return r.net5;},fmt:function(r){return yi(r.net5,2);}},
      {key:"net10",label:"10日(亿)",sort:function(r){return r.net10;},fmt:function(r){return yi(r.net10,2);}},
      {key:"chg20",label:"余额20日",sort:function(r){return r.chg20;},fmt:function(r){return Z.span(Z.sgn(r.chg20,1,"%"),"num "+Z.cls(r.chg20));}},
      {key:"pct",label:"分位",cls:"num",sort:function(r){return r.pct;},fmt:function(r){ var s=el("span",null,Z.isNum(r.pct)?String(r.pct):"—"); if(r.pct>=90){s.style.color=C.RED;s.style.fontWeight="700";} return s; }},
      {key:"ret5",label:"5日涨跌",sort:function(r){return r.ret5;},fmt:function(r){return Z.span(Z.sgn(r.ret5,1,"%"),"num "+Z.cls(r.ret5));}}
    ], tech, {sortKey:"net5", limit:0, selected:function(r){return r.code===SEL;}, onClick:function(r){ SEL=r.code; draw(); }});
    var cur=tech.filter(function(r){return r.code===SEL;})[0];
    if(cur){ $("tt").textContent=cur.name+" · 融资余额"; Z.chart($("c4"), cur.dates, [{label:"融资余额",values:cur.fin_s,color:C.RED}], {unit:"yi"}); }
    var rk=d.rank||{}; if(rk.date) $("rkd").textContent=rk.date.slice(5)+" · 亿元";
    var rcol=[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"fin",label:"融资余额",cls:"num",fmt:function(r){return Z.f(r.fin,1);}},
      {key:"ratio",label:"占流通市值",cls:"num",fmt:function(r){return Z.isNum(r.ratio)?Z.f(r.ratio,2)+"%":"—";}},
      {key:"net5",label:"5日净买入",fmt:function(r){return yi(r.net5,2);}},
      {key:"ret5",label:"5日涨跌",fmt:function(r){return Z.span(Z.sgn(r.ret5,1,"%"),"num "+Z.cls(r.ret5));}}];
    Z.table($("rb"), rcol, rk.buy||[]);
    Z.table($("rs"), rcol, rk.sell||[]);
  }
  Z.load("data/margin.json").then(function(d){ D=d; Z.setMeta({as_of:(d.market||{}).date, updated:d.generated_at}); draw(); }).catch(fail);
});
