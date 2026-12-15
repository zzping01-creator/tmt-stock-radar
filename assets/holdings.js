// 13F 机构持仓 / 基金持仓 共用组件
(function(){
  "use strict";
  var Z=ZZ, el=Z.el, C=Z.C;
  function kpi(K,l,v,s,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},l)); var vv=el("span",{cls:"v"},v); if(c) vv.style.color=c; x.appendChild(vv); x.appendChild(el("span",{cls:"s"},s)); K.appendChild(x); }
  function yi(v,d){ return Z.span(Z.sgn(v,d===undefined?1:d),"num "+Z.cls(v)); }
  function sec(title, sub, right){ var s=el("section",{cls:"sec"}); var h=el("div",{cls:"sec-h"}); h.appendChild(el("h2",null,title)); if(sub) h.appendChild(el("span",{cls:"sub"},sub)); if(right) h.appendChild(el("span",{cls:"right"},right)); s.appendChild(h); return s; }

  // ---------- 个股检索
  function lookup(box, opt){
    var S=sec("个股持仓检索", opt.lookupHint, null); box.appendChild(S);
    var wrap=el("div",{style:"display:flex;gap:8px;align-items:center;flex-wrap:wrap"});
    var inp=el("input",{type:"search",placeholder:opt.placeholder,style:"font:inherit;font-size:14px;padding:6px 10px;border:1px solid #ccc;min-width:260px"});
    var dl=el("datalist",{id:opt.id+"-dl"}); inp.setAttribute("list",opt.id+"-dl");
    wrap.appendChild(inp); wrap.appendChild(dl);
    var quick=el("span",{cls:"note"}); wrap.appendChild(quick); S.appendChild(wrap);
    var res=el("div",{style:"margin-top:10px"}); S.appendChild(res);
    var DB=null, loading=false;
    function load(cb){ if(DB){cb();return;} if(loading) return; loading=true; Z.load(opt.stocksUrl).then(function(d){ DB=d; dl.innerHTML="";
      Object.keys(d.stocks).forEach(function(k){ dl.appendChild(el("option",{value:d.stocks[k].name+" · "+k})); }); cb(); }); }
    function find(q){
      q=q.trim(); if(!q) return null; var m=q.split(" · "); if(m.length>1 && DB.stocks[m[1]]) return m[1];
      if(DB.stocks[q]) return q; var u=q.toUpperCase();
      var ks=Object.keys(DB.stocks); for(var i=0;i<ks.length;i++){ if(ks[i].toUpperCase()===u) return ks[i]; }
      for(i=0;i<ks.length;i++){ if(String(DB.stocks[ks[i]].name).toUpperCase().indexOf(u)>=0) return ks[i]; }
      return null;
    }
    function show(k){
      res.innerHTML=""; var x=DB.stocks[k]; if(!x){ res.appendChild(el("div",{cls:"note"},"没找到。只收录最新一季持仓市值前 800 的股票"+(opt.extraNote||""))); return; }
      var n=x.v.length, K=el("div",{cls:"kpis"}); res.appendChild(K);
      kpi(K,x.name, Z.f(x.v[n-1],2), opt.unit+" · "+(x.sector||"—"));
      kpi(K,"持有"+opt.holderWord, String(x.n[n-1]||0), "上季 "+(x.n[n-2]||0));
      var sh=(x.s[n-1]&&x.s[n-2])?(x.s[n-1]/x.s[n-2]-1)*100:null;
      kpi(K,"持股数环比", Z.isNum(sh)?Z.sgn(sh,1,"%"):"—", "最新一季合计");
      var pr=(x.p[n-1]&&x.p[n-2])?(x.p[n-1]/x.p[n-2]-1)*100:null;
      kpi(K,"季内股价", Z.isNum(pr)?Z.sgn(pr,1,"%"):"—", "按申报市值 ÷ 股数推算");
      var g=el("div",{cls:"grid2",style:"margin-top:10px"}); var c1=el("div",{cls:"chart"}), c2=el("div",{cls:"chart"});
      var w1=el("div"); w1.appendChild(el("div",{cls:"note"},"合计持仓市值（"+opt.unit+"）与持有"+opt.holderWord+"数")); w1.appendChild(c1);
      var w2=el("div"); w2.appendChild(el("div",{cls:"note"},"季末价格（推算）")); w2.appendChild(c2);
      g.appendChild(w1); g.appendChild(w2); res.appendChild(g);
      setTimeout(function(){ Z.chart(c1, DB.periods, [{label:"持仓市值",type:"bar",values:x.v,color:C.RED}], {h:150});
        Z.chart(c2, DB.periods, [{label:"价格",values:x.p,color:C.INK}], {h:150}); },0);
      var tb=el("div",{style:"margin-top:10px"}); res.appendChild(tb);
      Z.table(tb,[
        {key:"h",label:opt.holderWord,left:true,fmt:function(r){return r.h;}},
        {key:"v",label:"持仓市值("+opt.unit+")",cls:"num",sort:function(r){return r.v;},fmt:function(r){return Z.f(r.v,2);}},
        {key:"chg",label:"持股变化",sort:function(r){return Z.isNum(r.chg)?r.chg:(r.chg==="新进"?1e9:-1e9);},fmt:function(r){ return Z.isNum(r.chg)?Z.span(Z.sgn(r.chg,1,"%"),"num "+Z.cls(r.chg)):el("span",{cls:"tag"+(r.chg==="新进"?" red":" blk")},r.chg); }}
      ], x.holders, {sortKey:"v"});
    }
    inp.addEventListener("focus",function(){ load(function(){}); });
    inp.addEventListener("change",function(){ load(function(){ var k=find(inp.value); show(k); }); });
    inp.addEventListener("keydown",function(e){ if(e.key==="Enter") load(function(){ show(find(inp.value)); }); });
    quick.appendChild(document.createTextNode("快速查看："));
    (opt.quick||[]).forEach(function(q){ var a=el("a",{href:"#",style:"margin-right:8px"},q[1]); a.addEventListener("click",function(e){ e.preventDefault(); load(function(){ inp.value=q[1]+" · "+q[0]; show(q[0]); }); }); quick.appendChild(a); });
  }

  // ---------- 行业：交易效应 vs 价格效应 + 权重走势
  function sectors(box, d, opt){
    var S=sec("总体仓位与行业变化", d.latest+" 对比 "+d.prev+"：市值变化拆成"+opt.holderWord+"买卖（交易效应）和股价涨跌（价格效应）", opt.unit); box.appendChild(S);
    var K=el("div",{cls:"kpis"}); S.appendChild(K);
    var n=d.total.length;
    kpi(K,"合计持仓市值", Z.f(d.total[n-1],0), opt.unit+" · 上季 "+Z.f(d.total[n-2],0));
    kpi(K,"交易效应", Z.sgn(d.trade_total,0), opt.unit+"（净买入为正）", d.trade_total>0?C.RED:null);
    kpi(K,"价格效应", Z.sgn(d.price_total,0), opt.unit);
    kpi(K,"可比"+opt.holderWord, String(d.matched_holders||0), "两季都有披露");
    var g=el("div",{cls:"grid2",style:"margin-top:10px"}); var l=el("div"), rr=el("div"); g.appendChild(l); g.appendChild(rr); S.appendChild(g);
    l.appendChild(el("div",{cls:"note",style:"font-weight:700;color:#111"},"各行业交易效应（净买入）"));
    var bx=el("div"); l.appendChild(bx);
    Z.bars(bx, (d.sector_change||[]).filter(function(x){return x.sector!=="其他";}).map(function(x){return {name:x.sector,value:x.trade};}), function(v){return Z.sgn(v,1);});
    var tb=el("div"); rr.appendChild(tb);
    Z.table(tb,[
      {key:"sector",label:"行业",left:true,fmt:function(r){return el("b",null,r.sector);}},
      {key:"weight",label:"占比",cls:"num",sort:function(r){return r.weight;},fmt:function(r){return Z.f(r.weight,1)+"%";}},
      {key:"dw",label:"占比变化",sort:function(r){return (r.weight||0)-(r.weight_prev||0);},fmt:function(r){return Z.span(Z.sgn((r.weight||0)-(r.weight_prev||0),1),"num "+Z.cls((r.weight||0)-(r.weight_prev||0)));}},
      {key:"trade",label:"交易",sort:function(r){return r.trade;},fmt:function(r){return yi(r.trade);}},
      {key:"price",label:"价格",sort:function(r){return r.price;},fmt:function(r){return yi(r.price);}}
    ], d.sector_change||[], {sortKey:"trade", limit:12});
    var tr=sec("行业仓位热力图", "格内数字 = 该行业占"+opt.holderWord+"持仓的比例（%）；颜色 = 相对该行业 12 个季度平均的高低：红 = 超配、绿 = 低配", null); box.appendChild(tr);
    var hb=el("div"); tr.appendChild(hb);
    var keys=Object.keys(d.sector_trend).sort(function(a,b){ var x=d.sector_trend; return (x[b][n-1]||0)-(x[a][n-1]||0); });
    var dev=keys.map(function(k){ var v=d.sector_trend[k], ok=v.filter(Z.isNum), m=ok.reduce(function(s,x){return s+x;},0)/(ok.length||1), sd=Math.sqrt(ok.reduce(function(s,x){return s+(x-m)*(x-m);},0)/(ok.length||1))||1;
      return v.map(function(x){ return Z.isNum(x)?(x-m)/sd:null; }); });
    Z.heatmap(hb, {rows:keys, cols:d.periods, data:dev, lo:-2, mid:0, hi:2, limit:0, legend:["低配","超配"], corner:"行业",
      tipFmt:function(ri,ci,v){ return "占比 "+Z.f(d.sector_trend[keys[ri]][ci],1)+"%<br>相对 12 季平均 "+(Z.isNum(v)?Z.sgn(v,1)+"σ":"—"); }});
    // 格内显示占比
    Array.prototype.forEach.call(hb.querySelectorAll("tbody tr"),function(trw,ri){ Array.prototype.forEach.call(trw.querySelectorAll("td.c"),function(td,ci){ var v=d.sector_trend[keys[ri]][ci]; td.textContent=Z.isNum(v)?Z.f(v,1):""; }); });
  }

  // ---------- 加仓 / 减仓 TOP 30
  function moves(box, d, opt){
    var g=el("div",{cls:"grid2"}); box.appendChild(g);
    [["adds","加仓最多 TOP 30","按 增持股数 × 季末价格"],["reduces","减仓最多 TOP 30","按 减持股数 × 季末价格"]].forEach(function(t){
      var S=sec(t[1], t[2], opt.unit); g.appendChild(S); var tb=el("div"); S.appendChild(tb); var det=el("div",{style:"margin-top:8px"}); S.appendChild(det);
      var rows=d[t[0]]||[];
      Z.table(tb,[
        {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.key)); return s; }},
        {key:"trade",label:"金额",sort:function(r){return Math.abs(r.trade);},fmt:function(r){return yi(r.trade,2);}},
        {key:"shchg",label:"股数",sort:function(r){return r.shchg;},fmt:function(r){return Z.isNum(r.shchg)?Z.span(Z.sgn(r.shchg,0,"%"),"num "+Z.cls(r.shchg)):"新";}},
        {key:"bs",label:"增/减家数",cls:"num",fmt:function(r){return r.buyers+" / "+r.sellers;}},
        {key:"ret_q",label:"季内涨跌",sort:function(r){return r.ret_q;},fmt:function(r){return Z.span(Z.sgn(r.ret_q,0,"%"),"num "+Z.cls(r.ret_q));}}
      ], rows, {sortKey:"trade", onClick:function(r){
        det.innerHTML=""; det.appendChild(el("div",{cls:"note",style:"font-weight:700;color:#111"},r.name+" · 主要"+(t[0]==="adds"?"买入":"卖出")+"方"));
        var b=el("div"); det.appendChild(b);
        Z.table(b,[{key:"h",label:opt.holderWord,left:true,fmt:function(x){return x.h;}},
          {key:"trade",label:"金额("+opt.unit+")",sort:function(x){return Math.abs(x.trade);},fmt:function(x){return yi(x.trade,2);}},
          {key:"chg",label:"",fmt:function(x){return x.chg?el("span",{cls:"tag"+(x.chg==="新进"?" red":" blk")},x.chg):"";}}], r.funds, {sortKey:"trade"});
      }});
    });
  }

  // ---------- 调仓最准 TOP 20
  function skill(box, d, opt){
    var S=sec("调仓最准"+opt.holderWord+" TOP 20", "持仓收益（下季度价值加权收益）与调仓收益（加减仓下季度表现）各占一半，4 个季度半衰期加权；点击看逐季", null); box.appendChild(S);
    var tb=el("div"); S.appendChild(tb); var det=el("div",{style:"margin-top:8px"}); S.appendChild(det);
    if(!(d.skill||[]).length){ tb.appendChild(el("div",{cls:"note"},"季度数据不足")); return; }
    Z.table(tb,[
      {key:"i",label:"#",cls:"num",fmt:function(r){return String(d.skill.indexOf(r)+1);}},
      {key:"h",label:opt.holderWord,left:true,fmt:function(r){return el("b",null,r.h);}},
      {key:"score",label:"综合分",cls:"num",sort:function(r){return r.score;},fmt:function(r){return Z.f(r.score,1);}},
      {key:"hold_ret",label:"平均持仓收益",sort:function(r){return r.hold_ret;},fmt:function(r){return Z.span(Z.sgn(r.hold_ret,1,"%"),"num "+Z.cls(r.hold_ret));}},
      {key:"trade_ret",label:"平均调仓收益",sort:function(r){return r.trade_ret;},fmt:function(r){return Z.span(Z.sgn(r.trade_ret,1,"%"),"num "+Z.cls(r.trade_ret));}},
      {key:"trade_size",label:"平均调仓额",cls:"num",sort:function(r){return r.trade_size;},fmt:function(r){return Z.f(r.trade_size,1);}},
      {key:"quarters",label:"有效季度",cls:"num",sort:function(r){return r.quarters;},fmt:function(r){return String(r.quarters);}}
    ], d.skill, {sortKey:"score", onClick:function(r){
      det.innerHTML=""; det.appendChild(el("div",{cls:"note",style:"font-weight:700;color:#111"},r.h+" · 逐季（收益为下一季度）"));
      var b=el("div"); det.appendChild(b);
      Z.table(b,[{key:"q",label:"季度",left:true,fmt:function(x){return x.q;}},
        {key:"hold",label:"持仓收益",fmt:function(x){return Z.span(Z.sgn(x.hold,1,"%"),"num "+Z.cls(x.hold));}},
        {key:"trade",label:"调仓收益",fmt:function(x){return Z.isNum(x.trade)?Z.span(Z.sgn(x.trade,1,"%"),"num "+Z.cls(x.trade)):"—";}}], r.detail.slice().reverse(), {limit:0});
    }});
  }
  window.HOLD={kpi:kpi, yi:yi, sec:sec, lookup:lookup, sectors:sectors, moves:moves, skill:skill};
})();
