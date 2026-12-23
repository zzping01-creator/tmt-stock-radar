/* 「宏观与风险」页（risk.html）的「恐慌与风险」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 rk-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("risk","rk-",function(Z,$,P){
  "use strict";
  var el=Z.el, RED=Z.C.RED, GREEN=Z.C.GREEN;
Z.foot("数据来源：FRED、Yahoo Finance、东方财富、期权论坛（akshare）。规则与分位为机械计算，仅供个人跟踪参考，不构成投资建议。");
  var ST={red:"红灯",yellow:"黄灯",green:"绿灯"};
  function pcol(p){ return p>=70?RED:(p<=30?GREEN:"#999"); }
  function pcell(p){ if(!Z.isNum(p)) return Z.span("—","na"); var s=el("span"); s.appendChild(el("span",{cls:"num",style:"color:"+pcol(p)+";font-weight:600"},p+"%")); var b=el("span",{cls:"pbar"}), i=el("i"); i.style.width=p+"%"; i.style.background=pcol(p); b.appendChild(i); s.appendChild(b); return s; }
  function fmtv(x,unit,dg){ return Z.isNum(x)?Number(x).toFixed(dg)+(unit||""):"—"; }
  function dgOf(x){ var s=String(x); return s.indexOf(".")<0?0:Math.min(4,s.split(".")[1].length); }

  Z.load("data/macro.json").then(function(M){
    Z.setMeta({updated:M.generated_at});
    $("dt").textContent="更新 "+M.generated_at;
    P.line(M.summary||"");
    var k=$("kpis");
    ["美国","中国"].forEach(function(r){ var t=(M.temps||{})[r]; var d=el("div",{cls:"kpi"});
      d.appendChild(el("div",{cls:"k"},r+"恐慌温度"));
      var v=el("div",{cls:"v num"}); v.textContent=t?t.v:"—"; if(t) v.style.color=pcol(t.v); if(t){ v.appendChild(el("small",null," "+t.level)); } d.appendChild(v);
      d.appendChild(el("div",{cls:"s"},t?("较 5 日前 "+Z.sgn(t.chg5,0)+" · 较 20 日前 "+Z.sgn(t.chg20,0)+" · "+t.n+" 个指标"):"暂无"));
      k.appendChild(d);
      var pr=(M.pressure||{})[r]; if(pr){ var e=el("div",{cls:"kpi"}); e.appendChild(el("div",{cls:"k"},r+"下跌压力"));
        var pv=el("div",{cls:"v num"}); pv.textContent=pr.v; pv.style.color=pcol(pr.v); pv.appendChild(el("small",null," "+pr.level)); e.appendChild(pv);
        e.appendChild(el("div",{cls:"s"},"较 5 日前 "+Z.sgn(pr.chg5,0)+" · 较 20 日前 "+Z.sgn(pr.chg20,0)+" · 看当下是否在跌")); k.appendChild(e); } });
    var G=M.gates||[]; ["red","yellow","green"].forEach(function(s){ var d=el("div",{cls:"kpi"}); d.appendChild(el("div",{cls:"k"},"风险闸门 · "+ST[s]));
      var n=G.filter(function(g){return g.state===s;}); var v=el("div",{cls:"v num"},String(n.length)); v.style.color=s==="red"?RED:(s==="green"?GREEN:"#9a7209"); d.appendChild(v);
      d.appendChild(el("div",{cls:"s"},n.map(function(g){return g.name;}).join("、")||"—")); k.appendChild(d); });

    // 温度走势
    var T=M.temps||{}, items=[];
    if(T["美国"]) items.push(["美国",T["美国"].hist,RED]); if(T["中国"]) items.push(["中国",T["中国"].hist,"#3e5c76"]);
    $("tlg").appendChild(Z.legend(items.map(function(it){return [it[0],it[2]];})));
    Z.lines($("tchart"), items, {h:220, unit:"score", min:0, max:100, refs:[30,70]});

    // 中国下跌压力
    var PR=(M.pressure||{})["中国"];
    if(PR){ $("pres-sec").style.display="";
      var pit=[["下跌压力",PR.hist,RED]]; if(T["中国"]) pit.push(["恐慌温度",T["中国"].hist,"#3e5c76",1]);
      $("plg").appendChild(Z.legend(pit.map(function(it){return [it[0],it[2],it[3]];})));
      Z.lines($("pchart"), pit, {h:220, unit:"score", min:0, max:100, refs:[45,70]});
      Z.table($("ptbl"), [
        {key:"name",label:"构成",left:true,fmt:function(r){return r.name+(r.stale?"（停更，不计入）":"");}},
        {key:"v",label:"最新",cls:"num",fmt:function(r){return fmtv(r.v,r.unit,dgOf(r.v));}},
        {key:"p3y",label:"分位",fmt:function(r){return pcell(r.p3y);},sort:function(r){return r.p3y;}},
        {key:"years",label:"历史",cls:"num",fmt:function(r){return Z.isNum(r.years)?Math.min(3,r.years)+" 年":"—";}}
      ], PR.items||[], {limit:0});
      var sh=PR.short, pn=$("pshort");
      pn.textContent="各项按过去三年分位（两融数据约两年，按已有历史算）；人民币 20 日涨幅固定占 10%，其余等权。"+
        (sh?" 港股卖空占成交额 "+sh.v+"%（"+sh.date+"，近 "+sh.days+" 个交易日均值 "+sh.avg+"%）：历史不足一年，先只展示，攒满一年后再考虑计入。":"");
    }

    // 闸门
    Z.table($("gates"), [
      {key:"name",label:"维度",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("i",{cls:"gate "+r.state})); s.appendChild(document.createTextNode(r.name)); return s; }},
      {key:"region",label:"地区",left:true,fmt:function(r){return r.region;}},
      {key:"v",label:"最新",cls:"num",fmt:function(r){ return fmtv(r.v,r.unit,dgOf(r.v)); }},
      {key:"c20",label:"20 日变化",cls:"num",fmt:function(r){ return Z.span(Z.sgn(r.c20,dgOf(r.c20)),Z.cls(r.c20)); }},
      {key:"state",label:"状态",fmt:function(r){ return el("span",{cls:"tag"+(r.state==="red"?" fill":(r.state==="yellow"?" red":""))},ST[r.state]); }},
      {key:"why",label:"规则",left:true,cls:"wrap",fmt:function(r){return r.why;}}
    ], G, {limit:0});

    // 明细表
    var F=M.fear||[];
    Z.table($("ftbl"), [
      {key:"name",label:"指标",left:true,fmt:function(r){return r.name;}},
      {key:"region",label:"地区",left:true,fmt:function(r){return r.region;},sort:function(r){return r.region==="美国"?1:0;}},
      {key:"v",label:"最新",cls:"num",fmt:function(r){return fmtv(r.v,r.unit,dgOf(r.v));}},
      {key:"chg5",label:"5 日变化",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.chg5,dgOf(r.chg5)),Z.cls(r.chg5));},sort:function(r){return r.chg5;}},
      {key:"chg20",label:"20 日变化",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.chg20,dgOf(r.chg20)),Z.cls(r.chg20));},sort:function(r){return r.chg20;}},
      {key:"p1y",label:"一年分位",fmt:function(r){return pcell(r.p1y);},sort:function(r){return r.p1y;}},
      {key:"p3y",label:"三年分位",fmt:function(r){return pcell(r.p3y);},sort:function(r){return r.p3y;}},
      {key:"date",label:"日期",cls:"num",fmt:function(r){return r.date;}},
      {key:"note",label:"说明",left:true,cls:"wrap",fmt:function(r){return r.note;}}
    ], F, {limit:0, sortKey:"p3y", sortDir:-1});

    // 小图
    var box=$("minis");
    F.forEach(function(r){
      if(!r.hist) return;
      var w=el("div",{cls:"mini"}), h=el("h4"); h.appendChild(document.createTextNode(r.name+" · "+r.region));
      h.appendChild(el("small",null,fmtv(r.v,r.unit,dgOf(r.v))+"　三年分位 "+(Z.isNum(r.p3y)?r.p3y+"%":"—"))); w.appendChild(h);
      w.appendChild(el("div",{cls:"cap"},r.note));
      var c=el("div",{cls:"chart"}); w.appendChild(c); box.appendChild(w);
      var v=r.hist.v.filter(Z.isNum).slice().sort(function(a,b){return a-b;}), q=function(p){ return v[Math.min(v.length-1,Math.floor(p*v.length))]; };
      Z.chart(c, r.hist.d, [{label:r.name, values:r.hist.v, color:RED}], {h:120, refs:v.length?[q(0.3),q(0.7)]:[]});
    });
  }).catch(function(e){ $("summary").textContent="数据还没生成："+e.message; });
});
