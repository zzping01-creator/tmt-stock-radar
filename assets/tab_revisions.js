/* 「预期修正」页（revisions.html）的「预期修正」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 rv-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("revisions","rv-",function(Z,$,P){
  "use strict";
  var el=Z.el, DATA=null, SECTOR="全部", BB=null, BROWS={}, SRC="Yahoo", BGRP="自选股", LPX=null;

  Z.foot("数据来源：Bloomberg BEst 一致预期（预测趋势默认用它，用户每周在公用终端刷新，加密存放）；Yahoo Finance 一致预期（EPS Trend、EPS Revisions、Analyst Price Targets，经调整口径）；同花顺 iFinD 一致预期（港股、A 股；EPS 口径与 Yahoo 不一定相同，iFinD 列与 A 股科技）。打分目前用 Yahoo，iFinD 修正先存档，积累后比较两者的预测力。");

  function pc(v){ return Z.span(Z.sgn(v,1)+(Z.isNum(v)?"%":""), "num "+Z.cls(v)); }
  function pp(v){ return Z.span(Z.isNum(v)?Z.sgn(v,1)+"pp":"—", "num "+Z.cls(v)); }
  /* 预测趋势：BBG 1 个月修正为主，没有 BBG 的用 Yahoo 30 天 */
  /* 与 Yahoo 列同一规则：下一年 PE 超过 50 倍（EPS 接近 0）时百分比没有意义 */
  function bOK(b){ return b&&Z.isNum(b.e1m)&&!(Z.isNum(b.pe)&&b.pe>50); }
  function x30(r){ if(SRC==="BBG"){ var b=BROWS[r.code]; if(bOK(b)) return b.e1m; } return r.fy1_30d; }
  function xsrc(r){ return SRC==="BBG"&&bOK(BROWS[r.code])?"BBG":"Yahoo"; }
  function drawSrc(){
    var ch=$("srcchips"); ch.innerHTML=""; if(!BB) return;
    ch.appendChild(document.createTextNode("预测趋势来源："));
    [["BBG","Bloomberg（1 个月）"],["Yahoo","Yahoo（30 天）"]].forEach(function(o){ var b=el("button",{cls:o[0]===SRC?"on":"",type:"button"},o[1]); b.addEventListener("click",function(){ SRC=o[0]; draw(); drawQuad(); }); ch.appendChild(b); });
    ch.appendChild(el("span",{style:"margin-left:10px;color:#888"},"BBG 数据至 "+BB.as_of+"；没有 BBG 数的股票用 Yahoo"));
  }
  function draw(){
    var d=DATA, s=d.summary; drawSrc();
    if(SRC==="BBG"){ s={up:0,down:0,flat:0}; d.rows.forEach(function(r){ var v=x30(r); if(Z.isNum(v)&&v>0.5) s.up++; else if(Z.isNum(v)&&v<-0.5) s.down++; else s.flat++; }); }
    var K=$("kpis"); K.innerHTML="";
    function kpi(label,val,sub,color){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(color) v.style.color=color; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    var lab=SRC==="BBG"?"1 个月":"30 天";
    kpi(lab+"上修", String(s.up), "只（修正 > +0.5%）", "#800000");
    kpi(lab+"下修", String(s.down), "只（修正 < −0.5%）", "#111");
    kpi("基本持平", String(s.flat), "只（含无数据）");
    var up=0, dn=0; d.rows.forEach(function(r){ up+=r.up30||0; dn+=r.down30||0; });
    kpi("分析师调整人次", up+" / "+dn, "近 30 天 上调 / 下调");
    kpi("修正广度", Z.sgn((up+dn)?(up-dn)/(up+dn)*100:null,0)+"%", "(上调 − 下调) ÷ 总调整");

    var valid=d.rows.filter(function(r){return Z.isNum(x30(r));});
    var su=valid.slice().sort(function(a,b){return x30(b)-x30(a);}).filter(function(r){return x30(r)>0;}).slice(0,8);
    var sd=valid.slice().sort(function(a,b){return x30(a)-x30(b);}).filter(function(r){return x30(r)<0;}).slice(0,8);
    function nm(r){ return r.name+(SRC==="BBG"&&xsrc(r)==="Yahoo"?"（Y）":""); }
    Z.bars($("topup"), su.map(function(r){return {name:nm(r),value:x30(r)};}), function(v){return Z.sgn(v,1)+"%";});
    Z.bars($("topdn"), sd.map(function(r){return {name:nm(r),value:x30(r)};}), function(v){return Z.sgn(v,1)+"%";});
    function tl(a){ return a.slice(0,3).map(function(r){ return nm(r)+"（"+Z.sgn(x30(r),1)+"%）"; }).join("、")||"无"; }
    P.line("自选股近 "+lab+"上修 "+s.up+" 只、下修 "+s.down+" 只；上修最多："+tl(su)+"，下修最多："+tl(sd)+"。");
    P.root.querySelectorAll(".xlab").forEach(function(x){ x.textContent=SRC==="BBG"?"EPS 1 个月修正（BBG，（Y）= 无 BBG 用 Yahoo）":"EPS 30 天修正"; });
    if(!su.length) $("topup").appendChild(el("div",{cls:"note"},"暂无上修"));
    if(!sd.length) $("topdn").appendChild(el("div",{cls:"note"},"暂无下修"));

    var secs=["全部"]; d.rows.forEach(function(r){ if(secs.indexOf(r.sector)<0) secs.push(r.sector); });
    var ch=$("secchips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("分组："));
    secs.forEach(function(x){ var b=el("button",{cls:x===SECTOR?"on":""},x); b.addEventListener("click",function(){ SECTOR=x; draw(); }); ch.appendChild(b); });
    var rows=d.rows.filter(function(r){ return SECTOR==="全部"||r.sector===SECTOR; });
    Z.table($("tbl"), [
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.cons_code)); if(r.loss) s.appendChild(el("span",{cls:"tag",style:"margin-left:4px"},"预期亏损")); return s; }},
      {key:"n",label:"覆盖",cls:"num",sort:function(r){return r.n;},fmt:function(r){return Z.isNum(r.n)?String(r.n):"—";}},
      {key:"b1m",label:"BBG 1M",title:"Bloomberg 下一财年 EPS 1 个月修正（惯用口径；PE 超过 50 倍不给）",sort:function(r){var b=BROWS[r.code];return bOK(b)?b.e1m:null;},fmt:function(r){var b=BROWS[r.code];return pc(bOK(b)?b.e1m:null);}},
      {key:"b3m",label:"BBG 3M",title:"Bloomberg 下一财年 EPS 3 个月修正",sort:function(r){var b=BROWS[r.code];return bOK(b)?b.e3m:null;},fmt:function(r){var b=BROWS[r.code];return pc(bOK(b)?b.e3m:null);}},
      {key:"bs1m",label:"BBG收入1M",title:"Bloomberg 下一财年收入 1 个月修正",sort:function(r){var b=BROWS[r.code];return b?b.s1m:null;},fmt:function(r){var b=BROWS[r.code];return pc(b?b.s1m:null);}},
      {key:"fy1_7d",label:"7天",sort:function(r){return r.fy1_7d;},fmt:function(r){return pc(r.fy1_7d);}},
      {key:"fy1_30d",label:"30天",sort:function(r){return r.fy1_30d;},fmt:function(r){return pc(r.fy1_30d);}},
      {key:"fy1_90d",label:"90天",sort:function(r){return r.fy1_90d;},fmt:function(r){return pc(r.fy1_90d);}},
      {key:"ifd_30d",label:"iFinD 30天",title:"同花顺 iFinD 一致预期下一财年 EPS 30 天修正，只覆盖一手港股",sort:function(r){return r.ifd_30d;},fmt:function(r){return pc(r.ifd_30d);}},
      {key:"ifd_n",label:"iFinD覆盖",cls:"num",title:"iFinD 下一财年 EPS 预测机构家数",sort:function(r){return r.ifd_n;},fmt:function(r){return Z.isNum(r.ifd_n)?String(r.ifd_n):"—";}},
      {key:"fy0_30d",label:"本财年30天",title:"本财年 EPS 30 天修正",sort:function(r){return r.fy0_30d;},fmt:function(r){return pc(r.fy0_30d);}},
      {key:"updn",label:"上调/下调",cls:"num",sort:function(r){return (r.up30||0)-(r.down30||0);},fmt:function(r){ return Z.isNum(r.up30)? (r.up30+" / "+r.down30):"—"; }},
      {key:"breadth",label:"广度",sort:function(r){return r.breadth;},fmt:function(r){return pc(r.breadth);}},
      {key:"tp",label:"目标价",cls:"num",fmt:function(r){ return Z.isNum(r.tp)? Z.f(r.tp,2)+" "+(r.tp_ccy||""):"—"; }},
      {key:"tp_upside",label:"空间",sort:function(r){return r.tp_upside;},fmt:function(r){return pc(r.tp_upside);}},
      {key:"tp_30d",label:"目标价30天",sort:function(r){return r.tp_30d;},fmt:function(r){return pc(r.tp_30d);}},
      {key:"rev_growth",label:"收入增速",title:"下一财年收入一致预期增速",sort:function(r){return r.rev_growth;},fmt:function(r){return pc(r.rev_growth);}},
      {key:"rec",label:"评级均值",cls:"num",sort:function(r){return Z.isNum(r.rec)?-r.rec:null;},fmt:function(r){return Z.f(r.rec,2);}},
      {key:"signal",label:"打分",sort:function(r){return r.score;},fmt:function(r){ if(!r.signal) return "—"; var s=el("span"); s.appendChild(el("span",{cls:"num",style:"margin-right:6px"},Z.f(r.score))); s.appendChild(el("span",{cls:"sig "+Z.sigCls(r.signal)},r.signal)); return s; }}
    ].filter(function(c){ return BB||!/^b/.test(c.key)||c.key==="breadth"; }), rows, {sortKey:SRC==="BBG"?"b1m":"fy1_30d", sortDir:-1});

    drawBBG();
    $("hd").textContent=d.history_days;
    var ar=d.a_rows||[];
    $("asec").style.display=ar.length?"":"none";
    $("afy").textContent=d.ifind_fy?("FY"+d.ifind_fy):"—";
    if(ar.length) Z.table($("atbl"), [
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); if(r.ifd_loss) s.appendChild(el("span",{cls:"tag",style:"margin-left:4px"},"预期亏损")); return s; }},
      {key:"sub",label:"细分",left:true,fmt:function(r){return r.sub||"—";}},
      {key:"ifd_n",label:"覆盖",cls:"num",sort:function(r){return r.ifd_n;},fmt:function(r){return Z.isNum(r.ifd_n)?String(r.ifd_n):"—";}},
      {key:"ifd_7d",label:"7天",sort:function(r){return r.ifd_7d;},fmt:function(r){return pc(r.ifd_7d);}},
      {key:"ifd_30d",label:"30天",sort:function(r){return r.ifd_30d;},fmt:function(r){return pc(r.ifd_30d);}},
      {key:"ifd_90d",label:"90天",sort:function(r){return r.ifd_90d;},fmt:function(r){return pc(r.ifd_90d);}},
      {key:"ifd_fy0_30d",label:"本财年30天",sort:function(r){return r.ifd_fy0_30d;},fmt:function(r){return pc(r.ifd_fy0_30d);}},
      {key:"ifd_eps_growth",label:"EPS增速",title:"下一财年 EPS 一致预期 ÷ 本财年 − 1",sort:function(r){return r.ifd_eps_growth;},fmt:function(r){return pc(r.ifd_eps_growth);}},
      {key:"ifd_rev_growth",label:"收入增速",sort:function(r){return r.ifd_rev_growth;},fmt:function(r){return pc(r.ifd_rev_growth);}}
    ], ar, {sortKey:"ifd_30d", sortDir:-1});
    Z.table($("sectors"), [
      {key:"sector",label:"分组",left:true,fmt:function(r){return r.sector;}},
      {key:"n",label:"有效股票数",cls:"num",fmt:function(r){return String(r.n);}},
      {key:"median30",label:"30天修正中位数",sort:function(r){return r.median30;},fmt:function(r){return pc(r.median30);}},
      {key:"ud",label:"上调 / 下调人次",cls:"num",fmt:function(r){return r.up+" / "+r.down;}}
    ], d.sectors, {sortKey:"median30"});
  }

  function drawQuad(){
    if(!LPX||!DATA) return; var d=DATA, px=LPX, B=SRC==="BBG";
    var pts=d.rows.filter(function(r){return Z.isNum(x30(r))&&Z.isNum(px[r.code]);}).map(function(r){
      var x=Math.max(-30,Math.min(30,x30(r))); return {x:x, y:px[r.code], label:r.name, id:r.code, note:(B?"来源 "+xsrc(r)+" · ":"")+"Yahoo 上调 "+(r.up30||0)+" / 下调 "+(r.down30||0)+" 家"+(Z.isNum(r.tp_upside)?" · 目标价空间 "+Z.sgn(r.tp_upside,0,"%"):"")}; });
    Z.quadrant($("rquad"), pts, {xLabel:B?"FY1 EPS 1 个月修正 %（BBG）":"FY1 EPS 30 日修正 %", yLabel:"20 日涨跌 %", xMid:0, yMid:0,
      xFmt:function(v){return Z.sgn(v,0,"%");}, yFmt:function(v){return Z.sgn(v,0,"%");},
      quads:["上修且上涨 · 趋势确认","下修但仍在涨 · 警惕","下修且下跌","上修但未涨 · 潜在机会"], h:440,
      onClick:function(p){ location.href="score.html#"+encodeURIComponent(p.id); }});
  }
  function loadBBG(){
    if(!window.ZZBBG) return;
    ZZBBG.load().then(function(D){ BB=D; BROWS={}; Object.keys(D.items).forEach(function(c){ BROWS[c]=ZZBBG.row(c,D.items[c]); }); SRC="BBG"; draw(); drawQuad(); }).catch(function(){});
  }
  function drawBBG(){
    var sec=$("bsec"); if(!BB){ sec.style.display="none"; return; } sec.style.display="";
    $("basof").textContent=BB.as_of;
    var all=Object.keys(BROWS).map(function(c){ var r=BROWS[c]; r.tr=ZZBBG.trend(BB,c,BB.items[c]); return r; });
    var groups=["自选股"]; all.forEach(function(r){ var g=(r.grp||"").replace(/^全球 · /,"全球 · "); if(groups.indexOf(g)<0) groups.push(g); }); groups.push("全部");
    var ch=$("bchips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("分组："));
    groups.forEach(function(g){ var n=all.filter(function(r){ return g==="全部"||(g==="自选股"?r.watch:r.grp===g); }).length; if(!n) return;
      var b=el("button",{cls:g===BGRP?"on":"",type:"button"},g.replace(/^A\+H · /,"")+" "+n); b.addEventListener("click",function(){ BGRP=g; drawBBG(); }); ch.appendChild(b); });
    var rows=all.filter(function(r){ return BGRP==="全部"||(BGRP==="自选股"?r.watch:r.grp===BGRP); });
    function link(r){ return (/^全球/.test(r.grp)?"us.html#":"score.html#")+encodeURIComponent(r.code); }
    Z.table($("btbl"), [
      {key:"name",label:"股票",left:true,fmt:function(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); if(r.basis==="GAAP") s.appendChild(el("span",{cls:"tag",style:"margin-left:4px"},"GAAP")); if(r.loss) s.appendChild(el("span",{cls:"tag",style:"margin-left:4px"},"预期亏损")); return s; }},
      {key:"fy",label:"财年",cls:"num",title:"下一财年（公司财年，按结束年份）",fmt:function(r){ return "FY"+String(r.fy1).slice(2)+(r.fye&&r.fye!==12?"（"+r.fye+"月）":""); }},
      {key:"eps",label:"EPS",cls:"num",fmt:function(r){ return Z.isNum(r.eps)?Z.f(r.eps,2)+" "+(r.ccy||""):"—"; }},
      {key:"e1m",label:"1M",sort:function(r){return r.e1m;},fmt:function(r){return pc(r.e1m);}},
      {key:"e3m",label:"3M",sort:function(r){return r.e3m;},fmt:function(r){return pc(r.e3m);}},
      {key:"tr",label:"走势",title:"FY1 EPS 各时点之间的变化",fmt:function(r){ if(!r.tr||!r.tr.chg.length) return "—"; var w=el("span"); w.appendChild(Z.spark(r.tr.chg,{w:Math.max(24,r.tr.chg.length*12),h:18})); w.title=r.tr.dates.map(function(d,i){ return d+" "+(Z.isNum(r.tr.vals[i])?Z.f(r.tr.vals[i],2):"—"); }).join("\n"); return w; }},
      {key:"e0",label:"本财年1M",title:"本财年（还没公布）EPS 1 个月修正",sort:function(r){return r.e0_1m;},fmt:function(r){return pc(r.e0_1m);}},
      {key:"e2",label:"后年1M",title:"下一财年之后一年 EPS 1 个月修正",sort:function(r){return r.e2_1m;},fmt:function(r){return pc(r.e2_1m);}},
      {key:"s1m",label:"收入1M",sort:function(r){return r.s1m;},fmt:function(r){return pc(r.s1m);}},
      {key:"s3m",label:"收入3M",sort:function(r){return r.s3m;},fmt:function(r){return pc(r.s3m);}},
      {key:"b1m",label:"EBIT 1M",sort:function(r){return r.b1m;},fmt:function(r){return pc(r.b1m);}},
      {key:"gm",label:"毛利率3M",title:"下一财年毛利率一致预期 3 个月变化（百分点）",sort:function(r){return r.gm3m;},fmt:function(r){return pp(r.gm3m);}},
      {key:"n",label:"家数",cls:"num",sort:function(r){return r.n;},fmt:function(r){return Z.isNum(r.n)?String(r.n):"—";}},
      {key:"disp",label:"分歧",title:"EPS 标准差 ÷ |均值|",sort:function(r){return r.disp;},fmt:function(r){return Z.isNum(r.disp)?Z.f(r.disp,0)+"%":"—";}},
      {key:"tp1m",label:"目标价1M",sort:function(r){return r.tp1m;},fmt:function(r){return pc(r.tp1m);}}
    ], rows, {sortKey:"e1m", sortDir:-1, limit:15, onClick:function(r){ location.href=link(r); }});
  }

  Z.load("data/revisions.json").then(function(d){ DATA=d; Z.setMeta({updated:d.generated_at}); draw();
    Z.load("data/latest.json").then(function(L){ LPX={}; L.stocks.forEach(function(x){ LPX[x.code]=x.chg_20d; }); drawQuad(); }).catch(function(){});
    loadBBG();
  })
   .catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });
});
