/* 「两融与 ETF」页（margin.html）的「ETF 资金」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 et-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("etf","et-",function(Z,$,P){
  "use strict";
  var el=Z.el, C=Z.C;
  function kpi(K,l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
  function fail(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); }


  Z.foot("数据来源：Yahoo Finance（ETF 份额、规模、行情）。");
  var D, SEL=null;
  function fl(v){ return Z.span(Z.sgn(v,2),"num "+Z.cls(v)); }
  function draw(){
    var d=D; $("dt").textContent="更新 "+d.generated_at;
    var K=$("kpis"); K.innerHTML="";
    function sum(m,k){ var a=d.rows.filter(function(r){return r.market===m && Z.isNum(r[k]);}); return a.length?a.reduce(function(s,r){return s+r[k];},0):null; }
    var h5=sum("港股","flow5"), u5=sum("美股","flow5"), h20=sum("港股","flow20"), u20=sum("美股","flow20");
    kpi(K,"港股 ETF · 5 日", Z.sgn(h5,1), "亿港元 · 20 日 "+Z.sgn(h20,1), Z.isNum(h5)&&h5>0?C.RED:null);
    kpi(K,"美股中概 ETF · 5 日", Z.sgn(u5,2), "亿美元 · 20 日 "+Z.sgn(u20,2), Z.isNum(u5)&&u5>0?C.RED:null);
    var th=d.rows.filter(function(r){return r.index==="恒生科技指数" && r.market==="港股";});
    kpi(K,"恒生科技 ETF · 5 日", Z.sgn(th.reduce(function(s,r){return s+(r.flow5||0);},0),2), "亿港元（"+th.length+" 只合计）");
    kpi(K,"份额历史", String(Math.max.apply(null,d.rows.map(function(r){return r.shares_days;}).concat([0]))), "天（快照 "+d.snap_days+" 天）");
    var noflow=d.rows.every(function(r){return !Z.isNum(r.flow1);});
    var B=$("hkusban"); B.innerHTML="";
    if(noflow) B.appendChild(el("div",{cls:"warn"},"份额历史还在积累，满 2 天后开始显示申赎；行情和成交分位已可用。"));
    if(!SEL){ var f=d.rows.filter(function(r){return r.flow_series;})[0]; SEL=(f||d.rows[0]||{}).code; }
    var cols=[
      {key:"name",label:"ETF",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }},
      {key:"index",label:"跟踪",left:true,fmt:function(r){return r.index;}},
      {key:"aum",label:"规模(亿)",cls:"num",sort:function(r){return r.aum;},fmt:function(r){return Z.f(r.aum,0);}},
      {key:"flow1",label:"1日",sort:function(r){return r.flow1;},fmt:function(r){return fl(r.flow1);}},
      {key:"flow5",label:"5日",sort:function(r){return r.flow5;},fmt:function(r){return fl(r.flow5);}},
      {key:"flow20",label:"20日",sort:function(r){return r.flow20;},fmt:function(r){return fl(r.flow20);}},
      {key:"ret5",label:"5日涨跌",sort:function(r){return r.ret5;},fmt:function(r){return Z.span(Z.sgn(r.ret5,1,"%"),"num "+Z.cls(r.ret5));}},
      {key:"ret20",label:"20日涨跌",sort:function(r){return r.ret20;},fmt:function(r){return Z.span(Z.sgn(r.ret20,1,"%"),"num "+Z.cls(r.ret20));}},
      {key:"turn_pctile",label:"成交分位",cls:"num",sort:function(r){return r.turn_pctile;},fmt:function(r){return Z.isNum(r.turn_pctile)?String(r.turn_pctile):"—";}}
    ];
    var box=$("tbl"); box.innerHTML="";
    ["港股","美股"].forEach(function(m){
      var rows=d.rows.filter(function(r){return r.market===m;}); if(!rows.length) return;
      box.appendChild(el("div",{cls:"note",style:"margin:6px 0 2px;font-weight:700;color:#111"},m+" ETF（"+(m==="港股"?"亿港元":"亿美元")+"）"));
      var b=el("div"); box.appendChild(b);
      Z.table(b, cols, rows, {sortKey:"aum", selected:function(r){return r.code===SEL;}, onClick:function(r){ SEL=r.code; draw(); }});
    });
    var cur=d.rows.filter(function(r){return r.code===SEL;})[0];
    if(cur){ $("ct").textContent=cur.name+" · 每日资金流"; $("cu").textContent=cur.ccy==="港元"?"亿港元":"亿美元";
      var s=cur.flow_series; Z.chart($("chart"), s?s.dates:[], [{label:"资金流",type:"bar",values:s?s.values:[],color:C.RED}], {unit:"yi",emptyText:"份额历史不足，暂无资金流走势"}); }
  }
  Z.load("data/etf.json").then(function(d){ D=d; Z.setMeta({updated:d.generated_at}); draw(); }).catch(fail);
  // ===================== A股 ETF / 国家队
  function yi(v){ return Z.span(Z.sgn(v,1),"num "+Z.cls(v)); }
  function ma(arr,w){ return arr.map(function(_,i){ var s=arr.slice(Math.max(0,i-w+1),i+1).filter(Z.isNum); return s.length>=Math.min(w,5)?s.reduce(function(a,b){return a+b;},0)/s.length:null; }); }
  function cnTable(box, rows){
    Z.table(box,[
      {key:"name",label:"ETF",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }},
      {key:"index",label:"指数",left:true,fmt:function(r){return r.index;}},
      {key:"aum",label:"规模(亿)",cls:"num",sort:function(r){return r.aum;},fmt:function(r){return Z.f(r.aum,0);}},
      {key:"flow1",label:"1日",sort:function(r){return r.flow1;},fmt:function(r){return yi(r.flow1);}},
      {key:"flow5",label:"5日",sort:function(r){return r.flow5;},fmt:function(r){return yi(r.flow5);}},
      {key:"flow20",label:"20日",sort:function(r){return r.flow20;},fmt:function(r){return yi(r.flow20);}},
      {key:"shchg20",label:"份额20日",sort:function(r){return r.shchg20;},fmt:function(r){return Z.span(Z.sgn(r.shchg20,1,"%"),"num "+Z.cls(r.shchg20));}},
      {key:"turn_x",label:"成交/均值",cls:"num",sort:function(r){return r.turn_x;},fmt:function(r){ var s=el("span",null,Z.isNum(r.turn_x)?Z.f(r.turn_x,1)+"x":"—"); if(r.turn_x>=2){s.style.color=C.RED;s.style.fontWeight="700";} return s; }},
      {key:"days",label:"份额天数",cls:"num",sort:function(r){return r.days;},fmt:function(r){return r.days?String(r.days):"积累中";}}
    ], rows, {sortKey:"aum"});
  }
  Z.load("data/etf_cn.json").then(function(d){
    $("dtcn").textContent="A股 ETF 更新 "+d.generated_at;
    var nt=d.rows.filter(function(r){return r.group==="national";}), hk=d.rows.filter(function(r){return r.group==="hkcn";});
    var sg=d.signal||{}, K=$("ntk");
    kpi(K,"最新一日合计", Z.sgn(sg.today,1), "亿元 · "+(sg.date||"").slice(5), Z.isNum(sg.today)&&sg.today>0?C.RED:null);
    kpi(K,"近 5 日", Z.sgn(sg.sum5,1), "亿元");
    kpi(K,"近 20 日", Z.sgn(sg.sum20,1), "亿元");
    kpi(K,"相对 20 日均值", Z.isNum(sg.z)?Z.sgn(sg.z,1)+"σ":"—", "20 日均 "+Z.sgn(sg.avg20,1)+" 亿元", Math.abs(sg.z||0)>=2?C.RED:null);
    var tot=nt.reduce(function(a,r){return a+(r.aum||0);},0);
    kpi(K,"覆盖规模", Z.f(tot,0), "亿元 · "+nt.length+" 只 ETF");
    var lead=[];
    if(Z.isNum(sg.today)){ lead.push("最新一日国家队宽基 ETF 合计"+(sg.today>=0?"净申购 ":"净赎回 ")+Z.f(Math.abs(sg.today),1)+" 亿元"+(Z.isNum(sg.z)&&Math.abs(sg.z)>=2?"，明显偏离 20 日均值（"+Z.sgn(sg.z,1)+"σ）":"")); }
    var byI=d.national&&d.national.by_index||{}, last5={};
    Object.keys(byI).forEach(function(k){ last5[k]=byI[k].slice(-5).filter(Z.isNum).reduce(function(a,b){return a+b;},0); });
    var ks=Object.keys(last5).sort(function(a,b){return Math.abs(last5[b])-Math.abs(last5[a]);});
    if(ks.length) lead.push("近 5 日变动最大的是"+ks[0]+"（"+Z.sgn(last5[ks[0]],1)+" 亿元）");
    if(nt.some(function(r){return !r.days;})) lead.push("深市 ETF 份额从开始运行起积累，暂未计入");
    P.line(lead.join("；")+"。");
    if(d.national){
      var n=d.national;
      Z.chart($("ntchart"), n.dates, [{label:"净申购",type:"bar",values:n.total,color:C.RED},{label:"20日均",values:ma(n.total,20),color:C.INK,dash:"4,3",width:1.2}], {refs:[0]});
      $("ntlg").appendChild(Z.legend([["净申购（红为流入，黑为流出）",C.RED],["20 日均值",C.INK]]));
      var items=Object.keys(byI).map(function(k){ var a=byI[k].slice(-20).filter(Z.isNum).reduce(function(x,y){return x+y;},0); return {name:k,value:Math.round(a*10)/10}; }).sort(function(a,b){return b.value-a.value;});
      Z.bars($("ntidx"), items, function(v){return Z.sgn(v,1);});
    }
    if(d.national){
      var nn=d.national, N=nn.dates.length, st=Math.max(0,N-40), ks=Object.keys(nn.by_index);
      ks.sort(function(a,b){ var s=function(k){ return nn.by_index[k].slice(st).reduce(function(x,v){return x+Math.abs(v||0);},0); }; return s(b)-s(a); });
      var dat=ks.map(function(k){ return nn.by_index[k].slice(st); }), mx=0; dat.forEach(function(r){ r.forEach(function(v){ if(Z.isNum(v)) mx=Math.max(mx,Math.abs(v)); }); });
      var bk=Z.bucket(nn.dates.slice(st), dat, 5), bm=0; bk.data.forEach(function(r){ r.forEach(function(v){ if(Z.isNum(v)) bm=Math.max(bm,Math.abs(v)); }); });
      var tt=dat.map(function(r){ return r.reduce(function(x,v){return x+(v||0);},0); });
      var hb=$("nthm");
      Z.heatmap(hb, {rows:ks, cols:bk.cols.concat(["40日合计"]), data:bk.data.map(function(r,i){ return r.concat([tt[i]]); }),
        lo:-bm*0.8, mid:0, hi:bm*0.8, showVal:true, wrapHead:true, cellW:66, limit:0, fmt:function(v){return Z.sgn(v,0);}, legend:["赎回","申购"], corner:"指数"});
      hb.querySelectorAll("tr").forEach(function(tr){ var c=tr.lastElementChild; if(c){ c.style.fontWeight="700"; c.style.borderLeft="6px solid #fff"; } });
    }
    var B=$("ntbig");
    if(sg.big_days&&sg.big_days.length) Z.table(B,[
      {key:"date",label:"日期",left:true,fmt:function(r){return r.date;}},
      {key:"flow",label:"合计净申购(亿)",sort:function(r){return r.flow;},fmt:function(r){return yi(r.flow);}},
      {key:"hs",label:"沪深300 当日",sort:function(r){return r.hs300_chg;},fmt:function(r){return Z.span(Z.sgn(r.hs300_chg,2,"%"),"num "+Z.cls(r.hs300_chg));}},
      {key:"k",label:"解读",left:true,fmt:function(r){ var up=r.flow>0, mkt=r.hs300_chg; if(up&&Z.isNum(mkt)&&mkt<0) return el("span",{cls:"tag fill"},"下跌日大额申购 · 疑似护盘"); if(!up&&Z.isNum(mkt)&&mkt>0) return el("span",{cls:"tag blk"},"上涨日大额赎回 · 疑似减持调节"); return el("span",{cls:"tag"},up?"大额申购":"大额赎回"); }}
    ], sg.big_days.slice().reverse(), {});
    else B.appendChild(el("div",{cls:"note"},"近期没有偏离超过 2σ 的交易日"));
    cnTable($("nttbl"), nt);
    var H=$("hkk"), hs=d.hkcn;
    var f1=hk.reduce(function(a,r){return a+(r.flow1||0);},0), f5=hk.reduce(function(a,r){return a+(r.flow5||0);},0), f20=hk.reduce(function(a,r){return a+(r.flow20||0);},0);
    kpi(H,"最新一日", Z.sgn(f1,1), "亿元", f1>0?C.RED:null); kpi(H,"近 5 日", Z.sgn(f5,1), "亿元"); kpi(H,"近 20 日", Z.sgn(f20,1), "亿元");
    kpi(H,"覆盖规模", Z.f(hk.reduce(function(a,r){return a+(r.aum||0);},0),0), "亿元 · "+hk.length+" 只");
    if(hs) Z.chart($("hkchart"), hs.dates, [{label:"净申购",type:"bar",values:hs.total,color:C.RED}], {refs:[0]});
    cnTable($("hktbl"), hk);
  }).catch(function(e){ $("ntk").appendChild(el("div",{cls:"placeholder"},"国家队 ETF 数据生成中（下一次运行后出现）")); });

});
