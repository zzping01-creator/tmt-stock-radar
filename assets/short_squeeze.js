/* 做空页（short.html）的「空头拥挤」标签；页面外壳见 short.html，标签切换见 site.js 的 ZZ.tabs。
   对外：ZZSHORT.squeeze = {data: 读数据的 Promise, show(代码): 画图并选中该股票, lines(): 页首结论用的一句话} */
(function(){
  "use strict";
  var Z=ZZ, el=Z.el, C=Z.C;
  var RC={"高":C.RED,"中":"#c98b8b","低":"#bbb"};
  function kpi(K,l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
  function pctTxt(v,d){ return Z.isNum(v)?Z.f(v,d===undefined?1:d)+"%":"—"; }
  function nm(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.hk_code||r.us||r.code)); return s; }
  function rk(r){ if(!r.risk) return el("span",{cls:"risk l"},"—"); return el("span",{cls:"risk "+(r.risk==="高"?"h":r.risk==="中"?"m":"l")},r.risk); }
  function bold(v,th,txt){ var s=el("span",{cls:"num"},txt); if(Z.isNum(v)&&v>=th){ s.style.color=C.RED; s.style.fontWeight="700"; } return s; }
  function $(k){ return document.getElementById("sq-"+k); }
  var D, SEL=null;
  function draw(){
    var d=D, sm=d.summary||{}, rows=d.stocks||[];
    $("dt").textContent="更新 "+d.generated_at;
    var K=$("kpis"); K.innerHTML="";
    kpi(K,"逼空风险 高 / 中", (sm.n_high||0)+" / "+(sm.n_mid||0), "自选股 "+rows.length+" 只", sm.n_high?C.RED:null);
    kpi(K,"港股淡仓占流通股中位数", pctTxt(sm.med_sfc_pct,2), "自选港股 · 证监会 "+(d.sfc_date||"").slice(5));
    kpi(K,"美股空头占流通中位数", pctTxt(sm.med_si_float,2), "自选美股 · FINRA "+(d.si_date||"—").slice(5));
    kpi(K,"拥挤分 ≥ 70", String(rows.filter(function(r){return r.crowd>=70;}).length)+" 只", "港股、美股取较高一边");
    var hot=rows.filter(function(r){return r.risk==="高"||r.risk==="中";}).sort(function(a,b){return (a.risk===b.risk?0:(a.risk==="高"?-1:1))||(b.crowd||0)-(a.crowd||0);});
    var lead=[];
    var add=rows.filter(function(r){return Z.isNum(r.sfc_chg4)&&r.sfc_chg4>=20&&Z.isNum(r.sfc_pct)&&r.sfc_pct>=2;}).map(function(r){return r.name+"（+"+Z.f(r.sfc_chg4,0)+"%）";});
    if(add.length) lead.push("淡仓 4 周明显增加："+add.slice(0,6).join("、"));
    $("lead").textContent=lead.length?lead.join("。")+"。":"";
    // 逼空地图
    var pts=rows.filter(function(r){return Z.isNum(r.crowd)&&Z.isNum(r.chg_20d);}).map(function(r){
      return {x:r.crowd, y:Math.max(-40,Math.min(40,r.chg_20d)), label:r.name, id:r.code, fill:RC[r.risk]||"#bbb", stroke:r.risk==="高"?"#1a1a1a":null,
        note:"逼空风险 "+(r.risk||"—")+" · 拥挤分来自"+(r.crowd_side||"")+(r.triggers.length?" · "+r.triggers.join("；"):"")}; });
    Z.quadrant($("quad"), pts, {xLabel:"空头拥挤分", yLabel:"20 日涨跌", xName:"拥挤分", yName:"20 日涨跌", xMid:70, yMid:0, xMin:0, xMax:100, xClamp:true,
      yFmt:function(v){return Z.f(v,0)+"%";}, quads:["拥挤且上涨 · 逼空","不拥挤 · 上涨","不拥挤 · 下跌","拥挤且下跌 · 空头占优"], h:400,
      onClick:function(p){ choose(p.id); }});
    var lg=$("qlg"); lg.innerHTML=""; lg.appendChild(Z.legend([["高",RC["高"]],["中",RC["中"]],["低",RC["低"]]]));
    Z.table($("hot"),[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"risk",label:"风险",fmt:rk,sort:function(r){return r.risk==="高"?2:1;}},
      {key:"crowd",label:"拥挤分",cls:"num",sort:function(r){return r.crowd;},fmt:function(r){return Z.f(r.crowd,0)+(r.crowd_side?" "+r.crowd_side.slice(0,1):"");}},
      {key:"triggers",label:"触发条件",left:true,fmt:function(r){return el("span",{cls:"trig"},r.triggers.join("；")||"—");}}
    ], hot, {sortKey:"risk", onClick:function(r){ choose(r.code); }});
    if(!hot.length) $("hot").appendChild(el("div",{cls:"empty"},"暂无"));
    if(!SEL && rows.length) SEL=(hot[0]||rows.slice().sort(function(a,b){return (b.crowd||0)-(a.crowd||0);})[0]).code;
    Z.table($("tbl"),[
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"sub",label:"细分",left:true,fmt:function(r){return r.sub||"";}},
      {key:"crowd",label:"拥挤分",cls:"num",sort:function(r){return r.crowd;},fmt:function(r){return bold(r.crowd,70,Z.isNum(r.crowd)?String(r.crowd):"—");}},
      {key:"risk",label:"逼空风险",sort:function(r){return r.risk==="高"?3:r.risk==="中"?2:r.risk==="低"?1:0;},fmt:rk},
      {key:"chg_20d",label:"20日涨跌",sort:function(r){return r.chg_20d;},fmt:function(r){return Z.span(Z.sgn(r.chg_20d,1,"%"),"num "+Z.cls(r.chg_20d));}},
      {key:"sfc_pct",label:"淡仓/流通股",sort:function(r){return r.sfc_pct;},fmt:function(r){var x=bold(r.sfc_pct,10,pctTxt(r.sfc_pct,2)); x.title="流通股占总股本 "+pctTxt(r.float_ratio,0)+"（"+(r.float_src||"")+"）"+(r.float_note?"；"+r.float_note:""); return x;}},
      {key:"float_ratio",label:"流通比例",sort:function(r){return r.float_ratio;},fmt:function(r){return el("span",{cls:"num"},Z.isNum(r.float_ratio)?Z.f(r.float_ratio,0)+"%":"—");}},
      {key:"sfc_pctile",label:"1年分位",cls:"num",sort:function(r){return r.sfc_pctile;},fmt:function(r){return Z.isNum(r.sfc_pctile)?String(r.sfc_pctile):"—";}},
      {key:"sfc_chg4",label:"淡仓4周",sort:function(r){return r.sfc_chg4;},fmt:function(r){return Z.span(Z.sgn(r.sfc_chg4,1,"%"),"num "+Z.cls(r.sfc_chg4));}},
      {key:"dtc_hk",label:"港回补天数",cls:"num",sort:function(r){return r.dtc_hk;},fmt:function(r){return bold(r.dtc_hk,10,Z.f(r.dtc_hk,1));}},
      {key:"sr_ma20",label:"卖空比例20日",sort:function(r){return r.sr_ma20;},fmt:function(r){return el("span",{cls:"num"},pctTxt(r.sr_ma20));}},
      {key:"si_float",label:"美空头/流通",sort:function(r){return r.si_float;},fmt:function(r){return bold(r.si_float,10,pctTxt(r.si_float,2));}},
      {key:"dtc_us",label:"美回补天数",cls:"num",sort:function(r){return r.dtc_us;},fmt:function(r){return bold(r.dtc_us,5,Z.f(r.dtc_us,1));}},
      {key:"si_chg2",label:"美空头1月",sort:function(r){return r.si_chg2;},fmt:function(r){return Z.span(Z.sgn(r.si_chg2,1,"%"),"num "+Z.cls(r.si_chg2));}},
      {key:"triggers",label:"触发条件",left:true,fmt:function(r){return el("span",{cls:"trig"},(r.triggers||[]).join("；"));}}
    ], rows, {sortKey:"crowd", selected:function(r){return r.code===SEL;}, onClick:function(r){ choose(r.code); }});
    var cur=rows.filter(function(r){return r.code===SEL;})[0];
    if(cur){
      ZZSHORT.links($("lk"),"squeeze",cur.code);
      $("ct").textContent=cur.name+" · 空头头寸走势";
      $("cu").textContent="拥挤分 "+(Z.isNum(cur.crowd)?cur.crowd:"—")+" · 逼空风险 "+(cur.risk||"—")+(cur.triggers&&cur.triggers.length?" · "+cur.triggers.join("；"):"");
      Z.chart($("c1"), cur.sfc_dates||[], [{label:"淡仓/流通股",values:cur.sfc_pct_s||[],color:C.RED}], {unit:"%",h:140,emptyText:cur.hk_code?"淡仓数据不足":"只在美国上市"});
      var s2=cur.si_float_s?[{label:"空头/流通",values:cur.si_float_s,color:C.INK}]:[{label:"空头(百万股)",values:cur.si_s||[],color:C.INK}];
      $("c2t").textContent=cur.si_float_s?"美股空头占流通股，%（FINRA，每月两次）":"美股空头股数，百万股（FINRA，每月两次）";
      Z.chart($("c2"), cur.si_dates||[], s2, {unit:cur.si_float_s?"%":"",h:140,emptyText:cur.us?"FINRA 数据积累中":"没有美股上市"});
      Z.chart($("c3"), cur.px_dates||[], [{label:"收盘",values:cur.px||[],color:"#666"}], {h:110});
    }
  }
  function choose(code){ SEL=code; ZZSHORT.pick(code); draw(); $("ct").scrollIntoView({behavior:"smooth"}); }
  ZZSHORT.squeeze={data:Z.load("data/squeeze.json").then(function(d){ return D=d; }),
    show:function(code,jump){ if(code&&(D.stocks||[]).some(function(r){return r.code===code;})) SEL=code; Z.setMeta({as_of:(D.summary||{}).hk_ratio_date||D.sfc_date, updated:D.generated_at}); draw(); if(jump&&SEL===code) $("ct").scrollIntoView(); },
    line:function(){ var rows=D.stocks||[], h=rows.filter(function(r){return r.risk==="高";}).map(function(r){return r.name+"（"+r.triggers.join("、")+"）";});
      var top=rows.filter(function(r){return Z.isNum(r.crowd);}).sort(function(a,b){return b.crowd-a.crowd;}).slice(0,3).map(function(r){return r.name+"（"+Z.f(r.crowd,0)+"）";});
      return "空头最拥挤："+top.join("、")+"；"+(h.length?"逼空风险高："+h.join("、"):"目前没有逼空风险高的股票")+"。"; }};
})();
