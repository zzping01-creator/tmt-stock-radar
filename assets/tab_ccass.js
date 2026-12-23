/* 「港股资金」页（southbound.html）的「CCASS 大户」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 cc-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("ccass","cc-",function(Z,$,P){
  "use strict";
  var el=Z.el, D=null, CAT="外资托管行", SEL=null;

  Z.foot("数据来源：港交所披露易 CCASS 持股查询。每只股票保留前 40 大托管方明细，其余按类型合并。");
  function pp(v){ return Z.span(Z.sgn(v,2),"num "+Z.cls(v)); }

  function draw(){
    var d=D;
    $("dt").textContent="持股日期 "+d.date;
    var K=$("kpis"); K.innerHTML="";
    function kpi(l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
    var an=d.anomalies.slice().sort(function(a,b){return b.size-a.size;}), as=[]; an.forEach(function(x){ if(as.indexOf(x.stock)<0) as.push(x.stock); });
    P.line("CCASS 5 日异动 "+an.length+" 条"+(an.length?"，变动最大的是"+as.slice(0,3).join("、")+"；最大一笔："+an[0].stock+" "+an[0].text:"")+"。");
    kpi("覆盖股票", String(d.stocks.length), "只港股（有 CCASS 数据）");
    kpi("异动", String(d.anomalies.length), "条（大额变动 + 疑似转仓）", d.anomalies.length?"#800000":null);
    ["港股通","外资托管行","外资投行","散户券商"].forEach(function(c){
      var up=d.stocks.filter(function(s){return (s.cats[c]||{}).chg5>0.05;}).length, dn=d.stocks.filter(function(s){return (s.cats[c]||{}).chg5<-0.05;}).length;
      kpi(c+" · 5 日", up+" / "+dn, "增持 / 减持只数");
    });
    var days=Math.max.apply(null,d.stocks.map(function(s){return s.days;}).concat([0]));
    if(days<6){ var b=$("banners"); b.innerHTML=""; b.appendChild(el("div",{cls:"warn"},"CCASS 历史从开始运行起积累（当前 "+days+" 个日期），首次运行会补抓 1/5/20 日前的数据；完整的逐日转仓识别需要连续数天数据。")); }

    var A=$("anom"); A.innerHTML="";
    if(!d.anomalies.length) A.appendChild(el("div",{cls:"note"},"暂无达到阈值的异动"));
    else Z.table(A,[
      {key:"stock",label:"股票",left:true,fmt:function(r){return el("b",null,r.stock);}},
      {key:"kind",label:"类型",left:true,fmt:function(r){return el("span",{cls:"tag "+(r.kind==="疑似转仓"?"red":"blk")},r.kind);}},
      {key:"text",label:"内容",left:true,fmt:function(r){return r.text;}},
      {key:"size",label:"规模（% 股本）",sort:function(r){return r.size;},fmt:function(r){return Z.f(r.size,2);}}
    ], d.anomalies.slice(0,40), {sortKey:"size"});

    var ch=$("catchips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("按类型排序："));
    d.cats.forEach(function(c){ var b=el("button",{cls:c===CAT?"on":""},c); b.addEventListener("click",function(){ CAT=c; draw(); }); ch.appendChild(b); });
    Z.table($("tbl"),[
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }},
      {key:"top10",label:"前十大集中度",cls:"num",sort:function(r){return r.top10;},fmt:function(r){return Z.f(r.top10,1)+"%";}},
      {key:"cp",label:CAT+" 占比",cls:"num",sort:function(r){return (r.cats[CAT]||{}).pct;},fmt:function(r){return Z.f((r.cats[CAT]||{}).pct,2)+"%";}},
      {key:"c1",label:"1日",sort:function(r){return (r.cats[CAT]||{}).chg1;},fmt:function(r){return pp((r.cats[CAT]||{}).chg1);}},
      {key:"c5",label:"5日",sort:function(r){return (r.cats[CAT]||{}).chg5;},fmt:function(r){return pp((r.cats[CAT]||{}).chg5);}},
      {key:"c20",label:"20日",sort:function(r){return (r.cats[CAT]||{}).chg20;},fmt:function(r){return pp((r.cats[CAT]||{}).chg20);}},
      {key:"sb",label:"港股通 5日",sort:function(r){return (r.cats["港股通"]||{}).chg5;},fmt:function(r){return pp((r.cats["港股通"]||{}).chg5);}},
      {key:"rt",label:"散户券商 5日",sort:function(r){return (r.cats["散户券商"]||{}).chg5;},fmt:function(r){return pp((r.cats["散户券商"]||{}).chg5);}}
    ], d.stocks, {sortKey:"c5", sortDir:-1, selected:function(r){return r.code===SEL;}, onClick:function(r){ SEL=r.code; P.pick(SEL); draw(); $("detailsec").scrollIntoView({behavior:"smooth"}); }});
    if(!SEL && d.stocks.length) SEL=d.stocks[0].code;
    var cur=d.stocks.filter(function(s){return s.code===SEL;})[0];
    var box=$("detail"); box.innerHTML="";
    if(cur){
      $("dtitle").textContent=cur.name+" · 前十大托管方";
      $("dsub").textContent="持股日期 "+cur.date+" · 已积累 "+cur.days+" 个日期";
      Z.table(box,[
        {key:"name",label:"托管方",left:true,fmt:function(r){return r.name;}},
        {key:"cat",label:"类型",left:true,fmt:function(r){return el("span",{cls:"tag"},r.cat);}},
        {key:"pct",label:"占已发行股份",cls:"num",sort:function(r){return r.pct;},fmt:function(r){return Z.f(r.pct,2)+"%";}},
        {key:"chg1",label:"1日变化",sort:function(r){return r.chg1;},fmt:function(r){return pp(r.chg1);}},
        {key:"chg5",label:"5日变化",sort:function(r){return r.chg5;},fmt:function(r){return pp(r.chg5);}}
      ], cur.top, {sortKey:"pct"});
    }
  }
  Z.load("data/ccass.json").then(function(d){ D=d; Z.setMeta({as_of:d.date, updated:d.generated_at}); if(has(P.arg)) SEL=P.arg; draw();
    function has(c){ return d.stocks.some(function(s){return s.code===c;}); }
    P.onArg=function(c,jump){ if(!has(c)) return; SEL=c; draw(); if(jump) $("detailsec").scrollIntoView(); }; })
   .catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });
});
