/* 做空页（short.html）的「港股卖空」标签；页面外壳见 short.html，标签切换见 site.js 的 ZZ.tabs。
   对外：ZZSHORT.market = {data: 读数据的 Promise, show(代码): 画图并选中该股票, lines(): 页首结论用的一句话} */
(function(){
  "use strict";
  var Z=ZZ, el=Z.el, C=Z.C;
  function kpi(K,l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
  function ma(arr,w){ return arr.map(function(_,i){ var s=arr.slice(Math.max(0,i-w+1),i+1).filter(Z.isNum); return s.length>=Math.min(w,3)?s.reduce(function(a,b){return a+b;},0)/s.length:null; }); }
  function pctTxt(v){ return Z.isNum(v)?Z.f(v,1)+"%":"—"; }
  function hi(v,base){ var s=el("span",{cls:"num"},pctTxt(v)); if(Z.isNum(v)&&Z.isNum(base)&&v>=base*1.3&&v>=10){ s.style.color=C.RED; s.style.fontWeight="700"; } return s; }
  function nm(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }
  function $(k){ return document.getElementById("hs-"+k); }
  var D, SEL=null;
  function draw(){
    var d=D, m=d.market||{}, sf=(d.sfc||{}).total||{};
    $("dt").textContent="更新 "+d.generated_at;
    var K=$("kpis"); K.innerHTML="";
    kpi(K,"全市场卖空比例", pctTxt(m.ratio), (m.date||"").slice(5)+" · 卖空 "+Z.f(m.ss,0)+" 亿港元", Z.isNum(m.ratio)&&Z.isNum(m.ma60)&&m.ratio>m.ma60*1.1?C.RED:null);
    kpi(K,"5 日 / 20 日均", pctTxt(m.ma5)+" / "+pctTxt(m.ma20), "60 日均 "+pctTxt(m.ma60));
    kpi(K,"历史分位", Z.isNum(m.pct)?String(m.pct):"—", "当日比例在已积累 "+(m.days||0)+" 天中的位置");
    kpi(K,"淡仓总额", Z.isNum(sf.hkd)?Z.f(sf.hkd,0):"—", "亿港元 · "+(sf.date||"").slice(5)+" · 周变化 "+Z.sgn(sf.chg,0), Z.isNum(sf.chg)&&sf.chg>0?C.RED:null);
    kpi(K,"淡仓 4 周变化", Z.sgn(sf.chg4,0), "亿港元");
    var lead=[];
    var up=(d.stocks||[]).filter(function(r){return Z.isNum(r.ma5)&&Z.isNum(r.ma60)&&r.ma5>=r.ma60*1.3&&r.ma5>=10;}).map(function(r){return r.name;});
    if(up.length) lead.push("自选股中近 5 日卖空比例明显高于 60 日均值的有："+up.slice(0,8).join("、"));
    var su=(d.stocks||[]).filter(function(r){return Z.isNum(r.sfc_chg)&&r.sfc_chg>=15&&Z.isNum(r.sfc_hkd)&&r.sfc_hkd>=1;}).map(function(r){return r.name+"（+"+Z.f(r.sfc_chg,0)+"%）";});
    if(su.length) lead.push("淡仓周增幅较大："+su.slice(0,6).join("、"));
    $("lead").textContent=lead.join("。")+(lead.length?"。":"");
    if(m.dates){ Z.chart($("mchart"), m.dates, [{label:"卖空比例",values:m.ratio_s,color:C.RED},{label:"20日均",values:ma(m.ratio_s,20),color:C.INK,dash:"4,3"}], {unit:"%"});
      var lg=$("mlg"); lg.innerHTML=""; lg.appendChild(Z.legend([["当日",C.RED],["20 日均",C.INK,true]])); }
    else $("mchart").appendChild(el("div",{cls:"empty"},"日报数据积累中"));
    Z.chart($("schart"), sf.dates||[], [{label:"淡仓",values:sf.values||[],color:C.RED}], {unit:"yi",emptyText:"淡仓数据积累中"});
    var rows=d.stocks||[];
    if(!SEL && rows.length) SEL=rows.slice().sort(function(a,b){return (b.ss||0)-(a.ss||0);})[0].code;
    Z.table($("tbl"),[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"sub",label:"细分",left:true,fmt:function(r){return r.sub||"";}},
      {key:"ratio",label:"当日",sort:function(r){return r.ratio;},fmt:function(r){return hi(r.ratio,r.ma60);}},
      {key:"ma5",label:"5日均",sort:function(r){return r.ma5;},fmt:function(r){return hi(r.ma5,r.ma60);}},
      {key:"ma20",label:"20日均",sort:function(r){return r.ma20;},fmt:function(r){return pctTxt(r.ma20);}},
      {key:"ma60",label:"60日均",sort:function(r){return r.ma60;},fmt:function(r){return pctTxt(r.ma60);}},
      {key:"pct",label:"分位",cls:"num",sort:function(r){return r.pct;},fmt:function(r){return Z.isNum(r.pct)?String(r.pct):"—";}},
      {key:"ss",label:"卖空额(亿)",cls:"num",sort:function(r){return r.ss;},fmt:function(r){return Z.f(r.ss,2);}},
      {key:"sfc_hkd",label:"淡仓(亿)",cls:"num",sort:function(r){return r.sfc_hkd;},fmt:function(r){return Z.f(r.sfc_hkd,1);}},
      {key:"sfc_chg",label:"淡仓周变",sort:function(r){return r.sfc_chg;},fmt:function(r){return Z.span(Z.sgn(r.sfc_chg,1,"%"),"num "+Z.cls(r.sfc_chg));}},
      {key:"sfc_chg4",label:"淡仓4周",sort:function(r){return r.sfc_chg4;},fmt:function(r){return Z.span(Z.sgn(r.sfc_chg4,1,"%"),"num "+Z.cls(r.sfc_chg4));}},
      {key:"dtc",label:"回补天数",cls:"num",sort:function(r){return r.dtc;},fmt:function(r){return Z.f(r.dtc,1);}}
    ], rows, {sortKey:"ss", selected:function(r){return r.code===SEL;}, onClick:function(r){ SEL=r.code; ZZSHORT.pick(r.code); draw(); $("ct").scrollIntoView({behavior:"smooth"}); }});
    var cur=rows.filter(function(r){return r.code===SEL;})[0];
    if(cur){ ZZSHORT.links($("lk"),"market",cur.code); $("ct").textContent=cur.name+" · 卖空比例与淡仓";
      Z.chart($("chart"), cur.s_dates||[], [{label:"卖空比例",type:"bar",values:cur.s_ratio||[],color:"#c9a3a3"},{label:"20日均",values:ma(cur.s_ratio||[],20),color:C.RED}], {unit:"%",emptyText:"日报数据积累中"});
      Z.chart($("chart2"), cur.w_dates||[], [{label:"淡仓(亿港元)",values:cur.w_hkd||[],color:C.INK}], {unit:"yi",h:110,emptyText:"暂无淡仓数据"}); }
    var ind=(d.industry||[]).slice().sort(function(a,b){return (b.r20||0)-(a.r20||0);});
    var ib=$("ind"); ib.innerHTML="";
    Z.table(ib,[
      {key:"name",label:"行业",left:true,fmt:function(r){return r.name;}},
      {key:"ratio",label:"当日",sort:function(r){return r.ratio;},fmt:function(r){return pctTxt(r.ratio);}},
      {key:"r20",label:"20日",sort:function(r){return r.r20;},fmt:function(r){return hi(r.r20,r.r60);}},
      {key:"r60",label:"60日",sort:function(r){return r.r60;},fmt:function(r){return pctTxt(r.r60);}},
      {key:"tv20",label:"日均成交(亿)",cls:"num",sort:function(r){return r.tv20;},fmt:function(r){return Z.f(r.tv20,0);}}
    ], ind, {sortKey:"r20"});
    var tp=d.top_ratio||{}; if(tp.date) $("topd").textContent=tp.date.slice(5)+" · 当日成交额 ≥ 1 亿港元";
    Z.table($("top"),[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"industry",label:"行业",left:true,fmt:function(r){return r.industry||"";}},
      {key:"ratio",label:"卖空比例",sort:function(r){return r.ratio;},fmt:function(r){return pctTxt(r.ratio);}},
      {key:"ss",label:"卖空额(亿)",cls:"num",sort:function(r){return r.ss;},fmt:function(r){return Z.f(r.ss,2);}},
      {key:"tv",label:"成交额(亿)",cls:"num",sort:function(r){return r.tv;},fmt:function(r){return Z.f(r.tv,1);}}
    ], tp.rows||[], {sortKey:"ratio"});
    var rk=(d.sfc||{}).rank||{};
    if(rk.date) $("upd").textContent=rk.prev.slice(5)+" → "+rk.date.slice(5)+" · 亿港元";
    var scol=[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"industry",label:"行业",left:true,fmt:function(r){return r.industry||"";}},
      {key:"hkd",label:"淡仓(亿)",cls:"num",sort:function(r){return r.hkd;},fmt:function(r){return Z.f(r.hkd,1);}},
      {key:"chg_hkd",label:"周变化(亿)",sort:function(r){return r.chg_hkd;},fmt:function(r){return Z.span(Z.sgn(r.chg_hkd,2),"num "+Z.cls(r.chg_hkd));}},
      {key:"chg_sh",label:"股数变化",sort:function(r){return r.chg_sh;},fmt:function(r){return Z.span(Z.sgn(r.chg_sh,1,"%"),"num "+Z.cls(r.chg_sh));}}];
    Z.table($("sup"), scol, rk.up||[], {sortKey:"chg_hkd"});
    Z.table($("sdn"), scol, rk.down||[], {sortKey:"chg_hkd", sortDir:1});
  }
  ZZSHORT.market={data:Z.load("data/hk_short.json").then(function(d){ return D=d; }),
    show:function(code,jump){ if(code&&(D.stocks||[]).some(function(r){return r.code===code;})) SEL=code; Z.setMeta({as_of:(D.market||{}).date, updated:D.generated_at}); draw(); if(jump&&SEL===code) $("ct").scrollIntoView(); },
    line:function(){ var m=D.market||{}, sf=(D.sfc||{}).total||{}, t=[];
      if(Z.isNum(m.ratio)&&Z.isNum(m.ma20)) t.push("港股全市场卖空比例 "+pctTxt(m.ratio)+"，"+(m.ratio>m.ma20?"高于":"低于")+" 20 日均值 "+pctTxt(m.ma20));
      if(Z.isNum(sf.chg4)) t.push("淡仓总额 4 周"+(sf.chg4>=0?"增加 ":"减少 ")+Z.f(Math.abs(sf.chg4),0)+" 亿港元");
      return t.length?t.join("；")+"。":""; }};
})();
