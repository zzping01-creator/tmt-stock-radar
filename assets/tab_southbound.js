/* 「港股资金」页（southbound.html）的「港股通」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 sb-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("southbound","sb-",function(Z,$,P){
  "use strict";
  var el=Z.el, DATA=null, SECTOR="全部", SEL=null;

  Z.foot("数据来源：东方财富数据中心（南向资金、港股通持股），港交所披露易（备用）。估算净买入为按持股数变化推算，非交易所公布的个股成交净额。");

  function draw(){
    var d=DATA, m=d.market;
    // KPI + 图
    var K=$("kpis"); K.innerHTML="";
    function kpi(label, val, sub, color){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(color) v.style.color=color; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    if(m){
      $("unit").textContent="单位："+m.unit;
      var uf=(d.universe||[]).filter(function(r){return Z.isNum(r.flow5);}).sort(function(a,b){return b.flow5-a.flow5;});
      P.line("南向 "+m.latest.date.slice(5)+(m.latest.net>=0?" 净买入 ":" 净卖出 ")+Z.f(Math.abs(m.latest.net),0)+" 亿港元，近 5 日"+(m.sum5>=0?"净买入 ":"净卖出 ")+Z.f(Math.abs(m.sum5),0)+" 亿"+(uf.length?"；自选股 5 日买入最多"+uf[0].name+"（"+Z.sgn(uf[0].flow5,1)+" 亿），卖出最多"+uf[uf.length-1].name+"（"+Z.sgn(uf[uf.length-1].flow5,1)+" 亿）":"")+"。");
      kpi("今日净买入", Z.sgn(m.latest.net,1), m.latest.date, m.latest.net>=0?"#800000":"#111");
      kpi("近 5 日", Z.sgn(m.sum5,1), "合计", m.sum5>=0?"#800000":"#111");
      kpi("近 20 日", Z.sgn(m.sum20,1), "合计", m.sum20>=0?"#800000":"#111");
      kpi("近 60 日", Z.sgn(m.sum60,1), "合计", m.sum60>=0?"#800000":"#111");
      kpi("连续", Math.abs(m.streak)+" 日", m.streak>0?"净流入":"净流出", m.streak>0?"#800000":"#111");
      var fc=$("flowchart");
      Z.chart(fc, m.series.map(function(x){return x.date;}), [{type:"bar", values:m.series.map(function(x){return x.net;}), color:"#800000", color2:"#111", label:"净买入"}], {h:170, unit:"yi", min:0, max:0, refs:[0]});
    } else {
      kpi("今日净买入","—","数据暂未获取");
      $("flowchart").appendChild(el("div",{cls:"empty"},"南向资金数据暂未获取"));
    }

    // 分组筛选
    var secs=["全部"]; (d.universe||[]).forEach(function(r){ if(secs.indexOf(r.sector)<0) secs.push(r.sector); });
    var ch=$("secchips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("分组："));
    secs.forEach(function(s){ var b=el("button",{cls:s===SECTOR?"on":""},s); b.addEventListener("click",function(){ SECTOR=s; draw(); }); ch.appendChild(b); });
    var rows=(d.universe||[]).filter(function(r){ return SECTOR==="全部"||r.sector===SECTOR; });
    if(rows.length) $("sbdate").textContent="持股日期 "+rows[0].date;
    function pp(v){ return Z.span(Z.sgn(v,2), "num "+Z.cls(v)); }
    var tblBox=$("tbl");
    if(!rows.length){ tblBox.innerHTML=""; tblBox.appendChild(el("div",{cls:"placeholder"},"还没有自选股的港股通持股数据（纯美股和不在港股通名单内的股票不显示）")); }
    else Z.table(tblBox, [
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }},
      {key:"sector",label:"分组",left:true,fmt:function(r){return r.sector;}},
      {key:"pct",label:"持股占比",cls:"num",sort:function(r){return r.pct;},fmt:function(r){return Z.f(r.pct,2)+"%";}},
      {key:"chg1",label:"1日",sort:function(r){return r.chg1;},fmt:function(r){return pp(r.chg1);}},
      {key:"chg5",label:"5日",sort:function(r){return r.chg5;},fmt:function(r){return pp(r.chg5);}},
      {key:"chg20",label:"20日",sort:function(r){return r.chg20;},fmt:function(r){return pp(r.chg20);}},
      {key:"chg60",label:"60日",sort:function(r){return r.chg60;},fmt:function(r){return pp(r.chg60);}},
      {key:"pctile",label:"一年分位",cls:"num",sort:function(r){return r.pctile;},fmt:function(r){ if(!Z.isNum(r.pctile)) return "—"; var s=el("span"); s.appendChild(document.createTextNode(r.pctile)); var b=el("span",{cls:"bar",style:"width:46px"}); var i=el("i"); i.style.width=r.pctile+"%"; b.appendChild(i); s.appendChild(b); return s; }},
      {key:"flow5",label:"5日净买入",title:"亿港元",sort:function(r){return r.flow5;},fmt:function(r){return Z.span(Z.sgn(r.flow5,2),"num "+Z.cls(r.flow5));}},
      {key:"flow20",label:"20日净买入",title:"亿港元",sort:function(r){return r.flow20;},fmt:function(r){return Z.span(Z.sgn(r.flow20,2),"num "+Z.cls(r.flow20));}},
      {key:"streak",label:"连续",sort:function(r){return r.streak;},fmt:function(r){ return Z.span(r.streak? (r.streak>0?"增 ":"减 ")+Math.abs(r.streak)+" 日":"—", "num "+Z.cls(r.streak)); }}
    ], rows, {sortKey:"flow5", sortDir:-1, selected:function(r){return r.code===SEL;}, onClick:function(r){ SEL=r.code; P.pick(SEL); showDetail(r); draw(); }});
    if(!SEL && rows.length){ SEL=rows[0].code; }
    var cur=(d.universe||[]).filter(function(r){return r.code===SEL;})[0]; if(cur) showDetail(cur);

    // 分组汇总
    var sb=$("sectors"); sb.innerHTML="";
    if((d.sectors||[]).length){
      Z.table(sb, [
        {key:"sector",label:"分组",left:true,fmt:function(r){return r.sector;}},
        {key:"n",label:"股票数",cls:"num",fmt:function(r){return String(r.n);}},
        {key:"up",label:"5日增持只数",cls:"num",fmt:function(r){return r.up+" / "+r.n;}},
        {key:"flow5",label:"5日净买入",sort:function(r){return r.flow5;},fmt:function(r){return Z.span(Z.sgn(r.flow5,1),"num "+Z.cls(r.flow5));}},
        {key:"flow20",label:"20日净买入",sort:function(r){return r.flow20;},fmt:function(r){return Z.span(Z.sgn(r.flow20,1),"num "+Z.cls(r.flow20));}}
      ], d.sectors, {sortKey:"flow5"});
    } else sb.appendChild(el("div",{cls:"placeholder"},"暂无数据"));

    // 全市场排行
    var mt=d.market_top, mb=$("mtbuy"), ms=$("mtsell");
    if(mt){
      $("mtrange").textContent=mt.from+" → "+mt.to+" · "+mt.unit+" · 共 "+mt.n+" 只";
      Z.bars(mb, mt.buy.map(function(x){return {name:x.name,value:x.net,bold:x.in_watchlist};}), function(v){return Z.sgn(v,1);});
      Z.bars(ms, mt.sell.map(function(x){return {name:x.name,value:x.net,bold:x.in_watchlist};}), function(v){return Z.sgn(v,1);});
    } else { mb.innerHTML=""; mb.appendChild(el("div",{cls:"placeholder"},"全市场持股数据暂未获取")); ms.innerHTML=""; }
  }

  function showDetail(r){
    var box=$("detail"); box.innerHTML="";
    box.appendChild(el("h4",null,r.name+" · 港股通持股占比（近 120 个交易日）"));
    var c=el("div"); box.appendChild(c);
    Z.chart(c, r.series.dates, [{values:r.series.values, color:"#800000", width:1.6, label:"持股占比"}], {h:160, unit:"%"});
  }

  function drawSbHm(d, sub){
    var sd=d.sub_daily, box=$("sbhm"), sw=$("sbhsw"); sw.innerHTML="";
    if(!sd){ box.appendChild(el("div",{cls:"placeholder"},"下次运行后出现")); return; }
    var cols=sd.dates.map(function(x){return x.slice(5);}), rows, data;
    if(sub){
      var b=el("button",{cls:""},"‹ 返回全部子行业"); b.addEventListener("click",function(){ drawSbHm(d,null); }); sw.appendChild(b); sw.appendChild(document.createTextNode(" "+sub+" · 个股"));
      var st=sd.stocks.filter(function(x){return x.sub===sub;}); rows=st.map(function(x){return x.name;}); data=st.map(function(x){return x.values;});
    } else {
      var rs=sd.rows.slice().sort(function(a,b){ return b.values.reduce(function(s,v){return s+(v||0);},0)-a.values.reduce(function(s,v){return s+(v||0);},0); });
      rows=rs.map(function(x){return x.sub;}); data=rs.map(function(x){return x.values;});
    }
    var tot=data.map(function(r){ return r.reduce(function(s,v){return s+(v||0);},0); });
    var bk=Z.bucket(sd.dates, data, 5); cols=bk.cols; data=bk.data.map(function(r,i){ return r.concat([tot[i]]); }); cols=cols.concat(["20日合计"]);
    var mx=0; bk.data.forEach(function(r){ r.forEach(function(v){ if(Z.isNum(v)) mx=Math.max(mx,Math.abs(v)); }); }); mx=mx*0.8||1;
    Z.heatmap(box, {rows:rows, cols:cols, data:data, lo:-mx, mid:0, hi:mx, showVal:true, wrapHead:true, cellW:78, limit:15,
      fmt:function(v){return Z.sgn(v,1);}, legend:["净卖出","净买入"], corner:sub?"个股":"子行业",
      onClick:sub?null:function(ri){ drawSbHm(d, rows[ri]); }});
    // 合计列加粗分隔
    box.querySelectorAll('tr').forEach(function(tr){ var c=tr.lastElementChild; if(c){ c.style.fontWeight='700'; c.style.borderLeft='6px solid #fff'; } });
  }
  Z.load("data/southbound_module.json").then(function(d){
    drawSbHm(d, null);
    DATA=d; Z.setMeta({updated:d.generated_at}); if(has(P.arg)) SEL=P.arg;
    function has(c){ return (d.universe||[]).some(function(r){return r.code===c;}); }
    P.onArg=function(c,jump){ if(!has(c)) return; SEL=c; draw(); if(jump) $("detail").scrollIntoView(); };
    var b=$("banners"); (d.warnings||[]).forEach(function(w){ b.appendChild(el("div",{cls:"warn"},w)); });
    draw();
    var rt; window.addEventListener("resize",function(){ clearTimeout(rt); rt=setTimeout(draw,150); });
  }).catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });
});
