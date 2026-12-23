/* 「业绩分析」页（catalyst.html）的「业绩事件研究」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 pd-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("pead","pd-",function(Z,$,P){
  "use strict";
  var el=Z.el, D=null, UNI="全部", MODE="sb", SEC="全部", SEL=null;

  Z.foot("数据来源：Yahoo Finance（EPS 实际与预期、日线、期权），Alpha派（业绩日）。仅供个人跟踪参考，不构成投资建议。");
  var COL={"超预期":"#800000","符合预期":"#999999","不及预期":"#2f7d55","反应上涨":"#800000","反应平淡":"#999999","反应下跌":"#2f7d55",
    "超预期·反应上涨":"#800000","超预期·反应下跌":"#d08770","不及预期·反应上涨":"#7fb08f","不及预期·反应下跌":"#2f7d55"};
  var MODES={sb:["按 EPS 意外",["超预期","符合预期","不及预期"]], rb:["按第 1 天反应",["反应上涨","反应平淡","反应下跌"]],
    x:["意外 × 反应",["超预期·反应上涨","超预期·反应下跌","不及预期·反应上涨","不及预期·反应下跌"]]};
  function cspan(v,d,suf){ return Z.span(Z.isNum(v)?Z.sgn(v,d===undefined?1:d,suf===undefined?"%":suf):"—","num "+Z.cls(v)); }
  function two(a,b){ var w=el("span"); if(a instanceof Node) w.appendChild(a); else w.appendChild(document.createTextNode(a)); if(b) w.appendChild(el("span",{cls:"s2"},b)); return w; }
  function tag(st){ return el("span",{cls:"tag "+(st==="确定"?"fill":(st==="预约"?"red":"pred"))},st); }
  function chips(id,label,opts,cur,set){ var ch=$(id); ch.innerHTML=""; ch.appendChild(document.createTextNode(label));
    opts.forEach(function(o){ var b=el("button",{cls:o[0]===cur?"on":"",type:"button"},o[1]); b.addEventListener("click",function(){ set(o[0]); }); ch.appendChild(b); }); }

  function kpis(){
    var K=$("kpis"); K.innerHTML="";
    function k(label,val,sub,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(c) v.style.color=c; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    var g=D.groups["全部"];
    k("样本", D.n_events+" 次", D.rows.filter(function(r){return r.n;}).length+" 只股票，"+(D.first||"").slice(0,7)+" 起；有 EPS 意外 "+D.n_surp+" 次");
    var b=g["sb:超预期"], m=g["sb:不及预期"];
    k("超预期占比", Z.f(b.n/Math.max(1,D.n_surp)*100,0)+"%", "超 "+b.n+" / 符合 "+g["sb:符合预期"].n+" / 不及 "+m.n);
    k("超预期后漂移 1→20", (b.d20&&Z.isNum(b.d20.mean))?Z.sgn(b.d20.mean,1,"%"):"—", "相对基准；t = "+(b.d20&&Z.isNum(b.d20.t)?b.d20.t:"—"), b.d20&&b.d20.mean>0?"#800000":"#2f7d55");
    k("不及预期后漂移 1→20", (m.d20&&Z.isNum(m.d20.mean))?Z.sgn(m.d20.mean,1,"%"):"—", "相对基准；t = "+(m.d20&&Z.isNum(m.d20.t)?m.d20.t:"—"), m.d20&&m.d20.mean>0?"#800000":"#2f7d55");
    var op=D.rows.filter(function(r){return r.opt;});
    function dr(x){ return x.d20&&Z.isNum(x.d20.mean)?Z.sgn(x.d20.mean,1,"%")+"（"+(Math.abs(x.d20.t)>=2?"有统计意义":"不显著")+"）":"数据不足"; }
    P.line("历次业绩公布后第 1 到第 20 天相对基准：超预期的 "+dr(b)+"，不及预期的 "+dr(m)+"。");
    var hi=op.filter(function(r){return r.opt.view==="偏贵";}).length, lo=op.filter(function(r){return r.opt.view==="偏便宜";}).length;
    k("期权隐含有数", op.length+" 只", op.length?("偏贵 "+hi+"、偏便宜 "+lo):"下次业绩的期权还没有可用的到期日");
  }

  function drawStudy(){
    chips("c1","市场：",[["全部","全部"],["港股","港股主上市"],["美股","美股上市"]],UNI,function(v){UNI=v;drawStudy();});
    chips("c2","分组：",Object.keys(MODES).map(function(k){return [k,MODES[k][0]];}),MODE,function(v){MODE=v;drawStudy();});
    var G=D.groups[UNI], labs=MODES[MODE][1], N=D.pre+D.post+1, days=[];
    for(var i=-D.pre;i<=D.post;i++) days.push((i>0?"+":"")+i+" 天");
    var ser=[], lg=[];
    labs.forEach(function(l){ var g=G[MODE+":"+l]; if(!g||g.n<3) return; ser.push({label:l+"（"+g.n+"）",values:g.path,color:COL[l],width:l.indexOf("符合")>=0||l.indexOf("平淡")>=0?1.2:1.8}); lg.push([l+"（"+g.n+" 次）",COL[l]]); });
    Z.chart($("chart"), days, ser, {h:230, refs:[0], unit:"%"});
    var L=$("lg"); L.innerHTML=""; L.appendChild(Z.legend(lg));
    var rows=labs.map(function(l){ var g=G[MODE+":"+l]||{n:0}; return {l:l,g:g}; }).concat([{l:"全部",g:G.all}]);
    function st(g,k){ return g&&g[k]&&g[k].n?g[k]:{}; }
    Z.table($("gtab"),[
      {key:"l",label:"分组",left:true,fmt:function(r){ var w=el("span"); var b=el("b",null,r.l); if(COL[r.l]) b.style.color=COL[r.l]; w.appendChild(b); w.appendChild(el("span",{cls:"s2"},r.g.n+" 次")); return w; }},
      {key:"x1",label:"第 1 天",cls:"num",title:"公布反应（相对基准，均值）",fmt:function(r){ var s=st(r.g,"x1"); return two(cspan(s.mean), Z.isNum(s.med)?"中位 "+Z.sgn(s.med,1):""); }},
      {key:"x5",label:"第 5 天",cls:"num",fmt:function(r){ return cspan(st(r.g,"x5").mean); }},
      {key:"x20",label:"第 20 天",cls:"num",fmt:function(r){ return cspan(st(r.g,"x20").mean); }},
      {key:"d20",label:"漂移 1→20",cls:"num",title:"第 20 天减第 1 天：公布反应之后的后续超额。下方：t 值 · 为正的比例",fmt:function(r){ var s=st(r.g,"d20"); return two(cspan(s.mean), Z.isNum(s.t)?"t "+s.t+" · 正 "+s.hit+"%":""); }}
    ], rows, {limit:0});
    // 一句话结论（只描述，按 t 值判断）
    var C=$("concl"), msg=[];
    labs.forEach(function(l){ var g=G[MODE+":"+l]; if(!g||!g.d20||g.d20.n<8) return; var t=g.d20.t, m=g.d20.mean;
      var x1=g.x1&&g.x1.mean; var dir=Z.isNum(x1)&&Z.isNum(m)?((x1>0)===(m>0)?"同向延续":"反向回吐"):"";
      msg.push(l+"："+(Math.abs(t)>=2?"有统计意义的":"不显著的")+"后续"+(m>0?"跑赢 ":"跑输 ")+Z.f(Math.abs(m),1)+"%"+(dir?"（与第 1 天"+dir+"）":"")+"，t = "+t); });
    C.textContent=msg.length?("1→20 天漂移 · "+msg.join("；")+"。样本小、各次业绩并非完全独立，只作参考。"):"";
  }

  function drawOpt(){
    var rs=D.rows.filter(function(r){ return (r.us_code||r.opt)&&r.next&&Z.isNum(r.next.days)&&r.next.days>=0; });
    rs.sort(function(a,b){ return (a.opt?0:1)-(b.opt?0:1) || a.next.days-b.next.days; });
    var box=$("otab");
    if(!rs.length){ box.innerHTML=""; box.appendChild(el("div",{cls:"placeholder"},"暂无下次业绩日")); return; }
    Z.table(box,[
      {key:"name",label:"公司",left:true,fmt:function(r){ return two(r.name, "期权 "+(r.opt?r.opt.src:r.us_code)); }},
      {key:"date",label:"下次业绩",left:true,fmt:function(r){ var w=el("span"); w.appendChild(document.createTextNode(r.next.date+" ")); w.appendChild(tag(r.next.status)); w.appendChild(el("span",{cls:"s2"},(r.next.period||"")+" · "+r.next.days+" 天后")); return w; },sort:function(r){return r.next.days;}},
      {key:"imp",label:"期权隐含",cls:"num",title:"业绩事件的预期波动幅度（平均绝对涨跌）",fmt:function(r){ var o=r.opt; if(!o) return "—"; return two("±"+Z.f(o.move,1)+"%", o.method==="期限结构"?(o.exp1.slice(5)+" → "+o.exp2.slice(5)+"，IV "+o.iv1+"→"+o.iv2+"%"):("跨式 "+(o.exp2||"").slice(5)+(Z.isNum(o.iv2)?"，IV "+o.iv2+"%":""))); },sort:function(r){return r.opt?r.opt.move:null;}},
      {key:"mv",label:"历史平均",cls:"num",title:"历次业绩第 1 天（两日窗口）绝对涨跌幅的平均；下方中位",fmt:function(r){ return two(Z.isNum(r.mv_mean)?"±"+Z.f(r.mv_mean,1)+"%":"—", Z.isNum(r.mv_med)?"中位 ±"+Z.f(r.mv_med,1)+"% · "+r.n+" 次":""); },sort:function(r){return r.mv_mean;}},
      {key:"l4",label:"近 4 次 / 最大",cls:"num",fmt:function(r){ return two(Z.isNum(r.mv_last4)?"±"+Z.f(r.mv_last4,1)+"%":"—", Z.isNum(r.mv_max)?"最大 ±"+Z.f(r.mv_max,1)+"%":""); },sort:function(r){return r.mv_last4;}},
      {key:"sp",label:"历次",left:true,title:"历次第 1 天绝对涨跌（左旧右新）",fmt:function(r){ return (r.moves||[]).length?Z.spark(r.moves.slice().reverse(),{w:90,h:20}):"—"; }},
      {key:"ratio",label:"隐含 ÷ 历史",cls:"num",fmt:function(r){ var o=r.opt; if(!o||!Z.isNum(o.ratio)) return "—"; return two(Z.f(o.ratio,2)+" 倍", Z.isNum(o.pct_above)?"历史超过隐含 "+o.pct_above+"%":""); },sort:function(r){return r.opt?r.opt.ratio:null;}},
      {key:"view",label:"判断",left:true,fmt:function(r){ var o=r.opt; if(!o) return el("span",{cls:"s2",title:"业绩前后没有合适的到期日，或期权报价不全"},"暂无可用到期"); if(!o.view) return "历史不足"; return el("span",{cls:"vw "+(o.view==="偏贵"?"hi":(o.view==="偏便宜"?"lo":""))},o.view); }}
    ], rs, {limit:12});
  }

  function drawStocks(){
    var secs=[]; D.rows.forEach(function(r){ if(r.sector&&secs.indexOf(r.sector)<0) secs.push(r.sector); });
    chips("c3","板块：",[["全部","全部"]].concat(secs.map(function(s){return [s,s];})),SEC,function(v){SEC=v;drawStocks();});
    var rs=D.rows.filter(function(r){ return r.n&&(SEC==="全部"||r.sector===SEC); });
    Z.table($("stab"),[
      {key:"name",label:"公司",left:true,fmt:function(r){ return two(r.name, r.sub||""); }},
      {key:"n",label:"次数",cls:"num",fmt:function(r){ return two(String(r.n), r.n_surp?"有意外 "+r.n_surp:""); },sort:function(r){return r.n;}},
      {key:"beat",label:"超 / 不及",cls:"num",fmt:function(r){ return r.n_surp?r.beats+" / "+r.misses:"—"; },sort:function(r){return r.n_surp?r.beats/r.n_surp:null;}},
      {key:"x1",label:"第 1 天平均",cls:"num",title:"相对基准",fmt:function(r){ return cspan(r.x1); },sort:function(r){return r.x1;}},
      {key:"x1b",label:"超预期时第 1 天",cls:"num",fmt:function(r){ return cspan(r.x1_beat); },sort:function(r){return r.x1_beat;}},
      {key:"d20",label:"漂移 1→20",cls:"num",title:"全部业绩",fmt:function(r){ return cspan(r.d20); },sort:function(r){return r.d20;}},
      {key:"d20b",label:"超预期后漂移",cls:"num",fmt:function(r){ return cspan(r.d20_beat); },sort:function(r){return r.d20_beat;}},
      {key:"d20m",label:"不及后漂移",cls:"num",fmt:function(r){ return cspan(r.d20_miss); },sort:function(r){return r.d20_miss;}},
      {key:"mv",label:"平均波动",cls:"num",fmt:function(r){ return Z.isNum(r.mv_mean)?"±"+Z.f(r.mv_mean,1)+"%":"—"; },sort:function(r){return r.mv_mean;}}
    ], rs, {sortKey:"mv", limit:15, onClick:function(r){ SEL=r.code; P.pick(SEL); drawStocks(); drawDetail(); $("det").scrollIntoView({behavior:"smooth",block:"start"}); }, selected:function(r){return r.code===SEL;}});
  }

  function drawDetail(){
    var r=D.rows.filter(function(x){return x.code===SEL;})[0], B=$("detbody"); B.innerHTML="";
    if(!r){ B.appendChild(el("div",{cls:"placeholder"},"点上表中的一行查看")); $("detsub").textContent=""; return; }
    $("detsub").textContent=r.name+"（"+r.code+"）· 基准 "+r.bench;
    Z.table(B,[
      {key:"date",label:"业绩日",left:true,fmt:function(e){return e.date;}},
      {key:"surp",label:"EPS 意外",cls:"num",fmt:function(e){ return two(cspan(e.surp), e.sb||"无意外数据"); }},
      {key:"r1",label:"第 1 天 绝对",cls:"num",fmt:function(e){return cspan(e.r1);}},
      {key:"x1",label:"第 1 天 相对",cls:"num",fmt:function(e){return cspan(e.x1);}},
      {key:"x5",label:"第 5 天",cls:"num",fmt:function(e){return cspan(e.x5);}},
      {key:"x20",label:"第 20 天",cls:"num",fmt:function(e){return cspan(e.x20);}},
      {key:"d20",label:"漂移 1→20",cls:"num",fmt:function(e){return cspan(e.d20);}}
    ], r.events, {limit:0});
  }

  Z.load("data/event_study.json").then(function(d){
    D=d; Z.setMeta({updated:d.generated_at});
    kpis(); drawStudy(); drawOpt(); drawStocks();
    var h=P.arg||""; if(h&&D.rows.some(function(r){return r.code===h;})){ SEL=h; drawStocks(); }
    drawDetail();
    P.onArg=function(c,jump){ if(!D.rows.some(function(r){return r.code===c;})) return; SEL=c; drawStocks(); drawDetail(); if(jump) $("det").scrollIntoView(); };
  }).catch(function(){ P.root.insertBefore(el("div",{cls:"placeholder"},"数据还没生成：下次全量运行后出现"), P.root.children[1]); });
});
