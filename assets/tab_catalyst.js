/* 「业绩分析」页（catalyst.html）的「催化剂与预期差」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 ct-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("catalyst","ct-",function(Z,$,P){
  "use strict";
  var el=Z.el, D=null, SEL=null, WIN="全部", SEC="全部", PWIN="90", IND={}, BBG=null;

  Z.foot("数据来源：Bloomberg BEst 一致预期（预期动量与本季预期明细，用户每周刷新、加密存放），Yahoo Finance（季度一致预期、EPS 实际与预期、期权），Alpha派（业绩日），港交所披露易（回购、权益披露、配售），规则推算（标\"预测\"）。仅供个人跟踪参考，不构成投资建议。");

  function pct(v,d){ return Z.isNum(v)?Z.sgn(v,d===undefined?1:d,"%"):"—"; }
  function cspan(v,d,suf){ return Z.span(Z.isNum(v)?Z.sgn(v,d===undefined?1:d,suf===undefined?"%":suf):"—", "num "+Z.cls(v)); }
  function tag(st){ return el("span",{cls:"tag "+(st==="确定"?"fill":(st==="预约"?"red":"pred"))},st); }
  function two(a,b){ var w=el("span"); if(a instanceof Node) w.appendChild(a); else w.appendChild(document.createTextNode(a)); if(b){ w.appendChild(el("span",{cls:"s2"},b)); } return w; }
  function flags(r){ var w=el("span"); (r.flags||[]).forEach(function(f){ w.appendChild(el("span",{cls:"flag "+f[1]},f[0])); }); if(!(r.flags||[]).length) w.textContent="—"; return w; }

  function kpis(){
    var K=$("kpis"); K.innerHTML=""; var R=D.rows;
    function k(label,val,sub,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(c) v.style.color=c; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    var n30=R.filter(function(r){return r.next&&Z.isNum(r.next.days)&&r.next.days>=0&&r.next.days<=30;});
    k("未来 30 天业绩", String(n30.length), n30.length?n30.map(function(r){return r.name;}).slice(0,4).join("、")+(n30.length>4?" 等":""):"多数在 2–3 月", n30.length?"#800000":null);
    var up=R.filter(function(r){return Z.isNum(r.eps_q_rv30)&&r.eps_q_rv30>=2;}).length, dn=R.filter(function(r){return Z.isNum(r.eps_q_rv30)&&r.eps_q_rv30<=-2;}).length, nq=R.filter(function(r){return Z.isNum(r.eps_q_rv30);}).length;
    k("本季 EPS 预期 30 天", up+" 上修 / "+dn+" 下修", "有季度预期 "+nq+" 只");
    var ls=R.filter(function(r){return r.last&&Z.isNum(r.last.surp);}), b=ls.filter(function(r){return r.last.surp>0;}).length;
    k("上次业绩超预期", b+" / "+ls.length, "有 EPS 意外数据的股票");
    var mis=ls.filter(function(r){return r.last.surp>0&&Z.isNum(r.last.r2_rel)&&r.last.r2_rel<0;}).length;
    k("超预期但跑输", String(mis), "上次超预期、2 日相对基准下跌");
    var nx=R.filter(function(r){return r.next&&Z.isNum(r.next.days)&&r.next.days>=0;}).sort(function(a,b){return a.next.days-b.next.days;});
    P.line((n30.length?"未来 30 天 "+n30.length+" 只自选股公布业绩，最近的是":"未来 30 天没有自选股公布业绩，最近的是")+nx.slice(0,3).map(function(r){return r.name+"（"+r.next.date.slice(5)+(r.next.status==="预测"?" 预测":"")+"）";}).join("、")+"；本季 EPS 预期 30 天 "+up+" 只上修、"+dn+" 只下修。");
    var op=R.filter(function(r){return r.opt;});
    k("期权隐含波动", String(op.length), op.length?"只（75 天内有业绩的美股代码）":"75 天内没有美股代码的业绩");
    var M=$("mkt"); M.innerHTML="";
    if((D.market_events||[]).length){ M.appendChild(document.createTextNode("全市场事件：")); D.market_events.forEach(function(e){ var s=el("span"); s.appendChild(el("b",null,e.date)); s.appendChild(document.createTextNode(e.title+(e.conf==="推算"?"（推算）":""))); M.appendChild(s); }); }
  }

  var COLS=[
    {key:"name",label:"公司",left:true,fmt:function(r){ return two(r.name, r.sub||""); }},
    {key:"date",label:"下次业绩",left:true,fmt:function(r){ if(!r.next||!r.next.date) return "—"; var w=el("span"); w.appendChild(document.createTextNode(r.next.date+" ")); w.appendChild(tag(r.next.status)); w.appendChild(el("span",{cls:"s2"},(r.next.period||"")+" · "+(r.next.days===0?"今天":r.next.days+" 天后"))); return w; },
      sort:function(r){ return r.next&&Z.isNum(r.next.days)?r.next.days:null; }},
    {key:"eps_q_g",label:"本季 EPS 预期同比",cls:"num",title:"Yahoo 当季一致预期 EPS 同比",fmt:function(r){ return two(cspan(r.eps_q_g), Z.isNum(r.eps_q_n)?r.eps_q_n+" 家":""); },sort:function(r){return r.eps_q_g;}},
    {key:"rev_q_g",label:"本季收入同比",cls:"num",fmt:function(r){return cspan(r.rev_q_g);},sort:function(r){return r.rev_q_g;}},
    {key:"eps_q_rv30",label:"本季 EPS 30天修正",cls:"num",fmt:function(r){ return two(cspan(r.eps_q_rv30), (Z.isNum(r.q_up30)||Z.isNum(r.q_dn30))?"↑"+(r.q_up30||0)+" ↓"+(r.q_dn30||0):""); },sort:function(r){return r.eps_q_rv30;}},
    {key:"r20_rel",label:"近 20 日相对",cls:"num",title:"近 20 个交易日涨跌减基准",fmt:function(r){return two(cspan(r.r20_rel), Z.isNum(r.r20)?"绝对 "+Z.sgn(r.r20,1,"%"):"");},sort:function(r){return r.r20_rel;}},
    {key:"surp",label:"上次 EPS 意外",cls:"num",fmt:function(r){ var l=r.last||{}; return two(cspan(l.surp), l.period?l.period+" · "+l.date.slice(5):""); },sort:function(r){return r.last?r.last.surp:null;}},
    {key:"r2",label:"上次 2 日反应",cls:"num",title:"相对基准；下方是绝对涨跌",fmt:function(r){ var l=r.last||{}; return two(cspan(l.r2_rel), Z.isNum(l.r2)?"绝对 "+Z.sgn(l.r2,1,"%"):""); },sort:function(r){return r.last?r.last.r2_rel:null;}},
    {key:"beats",label:"近 8 次超预期",cls:"num",fmt:function(r){ return r.n_surp?two(r.beats+" / "+r.n_surp, Z.isNum(r.avg_surp)?"平均 "+Z.sgn(r.avg_surp,1,"%"):""):"—"; },sort:function(r){return r.n_surp?r.beats/r.n_surp:null;}},
    {key:"avg_move",label:"历史波动 / 期权",cls:"num",title:"上：近 8 次业绩 2 日涨跌幅绝对值的平均；下：期权隐含（只有美国上市代码、业绩在 75 天内）",fmt:function(r){ return two(Z.isNum(r.avg_move)?"±"+Z.f(r.avg_move,1)+"%":"—", r.opt?"期权 ±"+Z.f(r.opt.move,1)+"%":(r.n_q?r.ups+"/"+r.n_q+" 次跑赢":"")); },sort:function(r){return r.avg_move;}},
    {key:"flags",label:"提示 / 其他事件",left:true,cls:"wrap",fmt:function(r){ var w=flags(r); var a=(r.events||[]).map(function(e){return e.date.slice(5)+" "+e.type;}).concat((r.recent||[]).map(function(e){return e.type;})); if(a.length) w.appendChild(el("span",{cls:"s2"},a.join(" · "))); return w; }}
  ];

  function filtered(){
    return D.rows.filter(function(r){
      if(SEC!=="全部"&&r.sector!==SEC) return false;
      if(WIN==="全部") return true;
      var d=r.next&&Z.isNum(r.next.days)?r.next.days:9999;
      return d>=0&&d<=+WIN; });
  }
  function drawTable(){
    function chips(id,label,opts,cur,set){ var ch=$(id); ch.innerHTML=""; ch.appendChild(document.createTextNode(label));
      opts.forEach(function(o){ var b=el("button",{cls:o[0]===cur?"on":"",type:"button"},o[1]); b.addEventListener("click",function(){ set(o[0]); drawTable(); }); ch.appendChild(b); }); }
    function cnt(n){ return D.rows.filter(function(r){ var d=r.next&&Z.isNum(r.next.days)?r.next.days:9999; return (SEC==="全部"||r.sector===SEC)&&d>=0&&d<=n; }).length; }
    chips("chips","下次业绩：",[["全部","全部"],["30","30 天内 "+cnt(30)],["60","60 天内 "+cnt(60)],["90","90 天内 "+cnt(90)]],WIN,function(v){WIN=v;});
    var secs=[]; D.rows.forEach(function(r){ if(r.sector&&secs.indexOf(r.sector)<0) secs.push(r.sector); });
    chips("chips2","板块：",[["全部","全部"]].concat(secs.map(function(s){return [s,s];})),SEC,function(v){SEC=v;});
    var rs=filtered(), box=$("tbl");
    if(!rs.length){ box.innerHTML=""; box.appendChild(el("div",{cls:"placeholder"},"这个时间段内没有业绩")); return; }
    Z.table(box, COLS, rs, {sortKey:"date", sortDir:1, limit:15, onClick:function(r){ SEL=r.code; P.pick(SEL); drawTable(); drawDetail(); $("det").scrollIntoView({behavior:"smooth",block:"start"}); }, selected:function(r){return r.code===SEL;}});
  }

  function drawDetail(){
    var r=D.rows.filter(function(x){return x.code===SEL;})[0]; var B=$("detbody"); B.innerHTML="";
    if(!r){ B.appendChild(el("div",{cls:"placeholder"},"点上表中的一行查看")); return; }
    preview(B,r);
    $("detsub").textContent=r.name+"（"+r.code+(r.yahoo!==r.code?"，预期取 "+r.yahoo:"")+"）· 基准 "+r.bench+(r.stale?" · Yahoo 本次未取到，沿用上次":"");
    var g=el("div",{cls:"grid"});
    function cell(k,v,s){ var c=el("div"); c.appendChild(document.createTextNode(k)); var b=el("b"); if(v instanceof Node) b.appendChild(v); else b.textContent=v; c.appendChild(b); if(s) c.appendChild(el("span",{style:"font-size:11px;color:#888"},s)); g.appendChild(c); }
    var n=r.next||{};
    cell("下次业绩", n.date||"—", n.date?(n.period||"")+" · "+n.status+(n.note?" · "+n.note:""):"");
    cell("本季 EPS 预期", Z.isNum(r.eps_q)?Z.f(r.eps_q,2):"—", (Z.isNum(r.eps_q_ya)?"去年同季 "+Z.f(r.eps_q_ya,2)+" · ":"")+(Z.isNum(r.eps_q_lo)?"区间 "+Z.f(r.eps_q_lo,2)+"–"+Z.f(r.eps_q_hi,2):""));
    cell("本季收入同比", pct(r.rev_q_g), Z.isNum(r.rev_q)?"预期 "+Z.f(r.rev_q/1e9,1)+" 十亿":"");
    cell("本季 EPS 修正 7 / 30 / 90 天", pct(r.eps_q_rv7)+" / "+pct(r.eps_q_rv30)+" / "+pct(r.eps_q_rv90));
    cell("下一财年 EPS 30 天修正", pct(r.fy1_rv30), Z.isNum(r.n_analysts)?r.n_analysts+" 家覆盖":"");
    cell("近 20 日 相对 / 绝对", pct(r.r20_rel)+" / "+pct(r.r20));
    cell("期权隐含", r.opt?"±"+Z.f(r.opt.move,1)+"%":"—", r.opt?"到期 "+r.opt.exp+"，行权价 "+r.opt.strike+(Z.isNum(r.opt.iv)?"，IV "+r.opt.iv+"%":"")+(Z.isNum(r.opt_ratio)?"，是历史平均的 "+Z.f(r.opt_ratio,1)+" 倍":""):"");
    B.appendChild(g);
    if((r.flags||[]).length){ var fl=flags(r); fl.style.display="block"; fl.style.marginBottom="10px"; B.appendChild(fl); }
    var row=el("div",{cls:"row"}); B.appendChild(row);
    var L=el("div",{style:"flex:999 1 560px;min-width:0"}); row.appendChild(L);
    L.appendChild(el("div",{cls:"sec-h"},"")).appendChild(el("h3",null,"历次业绩"));
    var qb=el("div"); L.appendChild(qb);
    if((r.quarters||[]).length){
      Z.table(qb,[
        {key:"date",label:"发布日",left:true,fmt:function(q){return q.date;}},
        {key:"period",label:"报告期",left:true,fmt:function(q){return q.period;}},
        {key:"est",label:"EPS 预期",cls:"num",fmt:function(q){return Z.isNum(q.est)?Z.f(q.est,2):"—";}},
        {key:"act",label:"实际",cls:"num",fmt:function(q){return Z.isNum(q.act)?Z.f(q.act,2):"—";}},
        {key:"surp",label:"意外",cls:"num",fmt:function(q){return cspan(q.surp);}},
        {key:"pre",label:"前 20 日相对",cls:"num",fmt:function(q){return cspan(q.pre20_rel);}},
        {key:"r2",label:"2 日",cls:"num",fmt:function(q){return cspan(q.r2);}},
        {key:"r2r",label:"2 日相对",cls:"num",fmt:function(q){return cspan(q.r2_rel);}},
        {key:"post",label:"后 20 日相对",cls:"num",fmt:function(q){return cspan(q.post20_rel);}}
      ], r.quarters, {limit:0});
    } else qb.appendChild(el("div",{cls:"placeholder"},"近 2 年没有可用的业绩日"));
    var R2=el("div",{style:"flex:1 1 320px;min-width:0"}); row.appendChild(R2);
    R2.appendChild(el("h3",null,"2 日相对反应"));
    var bb=el("div"); R2.appendChild(bb);
    var qs=(r.quarters||[]).filter(function(q){return Z.isNum(q.r2_rel);}).slice().reverse();
    if(qs.length) Z.bars(bb, qs.map(function(q){ return {name:q.period+(Z.isNum(q.surp)?(q.surp>0?" 超":" 不及"):""), value:q.r2_rel}; }), function(v){return Z.sgn(v,1,"%");});
    else bb.appendChild(el("div",{cls:"placeholder"},"—"));
    R2.appendChild(el("h3",{style:"margin-top:14px"},"其他事件"));
    var ev=el("div",{cls:"evl"}); R2.appendChild(ev);
    (r.events||[]).forEach(function(e){ var x=el("div",{cls:"r"}); x.appendChild(el("span",{cls:"d"},e.date)); x.appendChild(el("span",null,e.type)); var t=el("span",null,e.title); if(e.conf&&e.conf!=="确定") t.appendChild(el("small",null,"（"+e.conf+"）")); x.appendChild(t); ev.appendChild(x); });
    (r.recent||[]).forEach(function(e){ var x=el("div",{cls:"r"}); x.appendChild(el("span",{cls:"d"},"近期")); x.appendChild(el("span",null,e.type)); var t=el("span"); if(e.link){ var a=el("a",{href:e.link,target:"_blank",rel:"noopener"},e.text); t.appendChild(a);} else t.textContent=e.text; x.appendChild(t); ev.appendChild(x); });
    if(!(r.events||[]).length&&!(r.recent||[]).length) ev.appendChild(el("div",{cls:"placeholder"},"未来 120 天没有已知事件"));
  }


  // ===== 业绩前检查表 =====
  var CATS=["预期差","行业跟踪","预期动量","历史","定价与持仓"];
  function indFlags(code){
    var sg=IND[code]; if(!sg) return [];
    // 偏离我的模型全部列出，其余取最重要的两条
    var a=sg.filter(function(x){return x.kind==="模型";}), b=sg.filter(function(x){return x.kind!=="模型";}).slice(0,2);
    return a.concat(b).map(function(x){ var name=(x.text.split("：")[0]||"").trim(); var lab=x.kind==="模型"?(x.dir>0?"高于模型":"低于模型"):x.kind;
      return [name+" "+lab, x.dir>0?"up":"dn", "行业跟踪", x.text]; });
  }
  /* 预期动量：有 BBG 的公司用 BBG（1 个月修正、毛利率 3 个月变化），替换 Yahoo 的 30 天修正提示 */
  function bbgIt(code){ return BBG&&BBG.items[code]; }
  function bbgFlags(r){
    var it=bbgIt(r.code); if(!it) return [];
    var out=[], Q=ZZBBG.quarter(it), R=ZZBBG.row(r.code,it);
    function amt(v){ return Math.abs(v)>50?"超过 50%":Math.round(Math.abs(v))+"%"; }
    function add(v,th,lab,full){ if(!Z.isNum(v)||Math.abs(v)<th) return; out.push([lab+(v>0?"上修 ":"下修 ")+amt(v), v>0?"up":"dn", "预期动量", full+(v>0?"上修 ":"下修 ")+Z.f(Math.abs(v),1)+"%（BBG）"]); }
    if(Q){ add(Q.e1m,2,"本季 EPS 1 个月","本季（"+ZZBBG.qlabel(Q.q)+"）EPS 一致预期 1 个月");
      add(Q.s1m,1,"本季收入 1 个月","本季收入一致预期 1 个月");
      if(Z.isNum(Q.gm3m)&&Math.abs(Q.gm3m)>=1) out.push(["本季毛利率 3 个月"+(Q.gm3m>0?"上调 ":"下调 ")+Z.f(Math.abs(Q.gm3m),1)+"pp", Q.gm3m>0?"up":"dn","预期动量","本季毛利率一致预期 3 个月"+(Q.gm3m>0?"上调 ":"下调 ")+Z.f(Math.abs(Q.gm3m),1)+" 个百分点（BBG）"]); }
    if(Z.isNum(R.n)&&R.n>=5) add(R.e1m,2,"下一财年 EPS 1 个月","下一财年（FY"+String(R.fy1).slice(2)+"）EPS 一致预期 1 个月");
    return out;
  }
  /* 预期差：有 BBG 本季数且和我的模型是同一季时，改和 BBG 比（BBG 覆盖家数多于 Yahoo） */
  function bbgGap(r){
    var it=bbgIt(r.code), m=r.mine, Q=it&&ZZBBG.quarter(it);
    if(!Q||!m||!r.next||m.period!==r.next.period) return null;
    var out=[], mdiv=/mn/.test(m.unit||"")?1:1e-6, v=Q.v, ek=/GAAP/i.test(m.eps_basis||"")?"eps_g":"eps";
    function g(a,b){ return Z.isNum(a)&&Z.isNum(b)&&a>0&&b>0?(a/b-1)*100:null; }
    var ge=g(m.eps,v[ek]), gr=g(Z.isNum(m.rev)?m.rev*mdiv:null,v.sales);
    if(Z.isNum(ge)&&Math.abs(ge)>=3) out.push(["我的 EPS "+(ge>0?"高于":"低于")+" BBG "+Math.round(Math.abs(ge))+"%", ge>0?"up":"dn","预期差","我的 "+m.period+" EPS（"+(m.eps_basis||"")+"）"+Z.f(m.eps,2)+" vs BBG 一致预期 "+Z.f(v[ek],2)+"，差 "+Z.sgn(ge,1,"%")]);
    if(Z.isNum(gr)&&Math.abs(gr)>=2) out.push(["我的收入"+(gr>0?"高于":"低于")+" BBG "+Math.round(Math.abs(gr))+"%", gr>0?"up":"dn","预期差","我的 "+m.period+" 收入 vs BBG 一致预期，差 "+Z.sgn(gr,1,"%")]);
    return out;
  }
  function allPre(r){ var base=(r.pre||[]), bg=bbgGap(r);
    if(bbgIt(r.code)) base=base.filter(function(f){ return f[2]!=="预期动量"; });
    if(bg) base=base.filter(function(f){ return f[2]!=="预期差"; }).concat(bg);
    return base.concat(bbgFlags(r)).concat(indFlags(r.code)); }
  function catCell(r,cat){ var w=el("span"), fs=allPre(r).filter(function(f){return f[2]===cat;});
    if(!fs.length){ w.textContent="—"; w.style.color="#bbb"; return w; }
    fs.forEach(function(f){ var x=el("span",{cls:"flag "+f[1]},f[0]); if(f[3]) x.title=f[3]; w.appendChild(x); }); return w; }
  function tally(r){ var fs=allPre(r), u=fs.filter(function(f){return f[1]==="up";}).length, d=fs.filter(function(f){return f[1]==="dn";}).length, w=el("span",{cls:"tally"});
    w.appendChild(el("span",{cls:"u"},"↑"+u)); w.appendChild(document.createTextNode(" ")); w.appendChild(el("span",{cls:"d"},"↓"+d)); return w; }
  function drawPre(){
    var ch=$("pchips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("下次业绩："));
    function inWin(r,w){ var d=r.next&&Z.isNum(r.next.days)?r.next.days:9999; return w==="全部"||(d>=0&&d<=+w); }
    [["30","30 天内"],["60","60 天内"],["90","90 天内"],["全部","全部"]].forEach(function(o){ var n=D.rows.filter(function(r){return inWin(r,o[0]);}).length;
      var b=el("button",{cls:o[0]===PWIN?"on":"",type:"button"},o[1]+" "+n); b.addEventListener("click",function(){ PWIN=o[0]; drawPre(); }); ch.appendChild(b); });
    var nm=D.rows.filter(function(r){return r.mine;}).length, ni=Object.keys(IND).length;
    ch.appendChild(el("span",{style:"margin-left:10px;color:#888"},"我的模型 "+nm+" 家 · 行业跟踪 "+ni+" 家"+(BBG?" · 预期动量用 BBG（至 "+BBG.as_of+"）":"")));
    var rs=D.rows.filter(function(r){return inWin(r,PWIN);}), box=$("ptbl");
    if(!rs.length){ box.innerHTML=""; box.appendChild(el("div",{cls:"placeholder"},"这个时间段内没有业绩。多数公司 4Q 业绩在 3 月，选「90 天内」或「全部」")); return; }
    var cols=[
      {key:"name",label:"公司",left:true,fmt:function(r){ return two(r.name, r.sub||""); }},
      {key:"date",label:"下次业绩",left:true,fmt:function(r){ if(!r.next||!r.next.date) return "—"; var w=el("span"); w.appendChild(document.createTextNode(r.next.date.slice(5)+" ")); w.appendChild(tag(r.next.status)); w.appendChild(el("span",{cls:"s2"},(r.next.period||"")+" · "+r.next.days+" 天后")); return w; },
        sort:function(r){ return r.next&&Z.isNum(r.next.days)?r.next.days:null; }},
      {key:"tally",label:"证据",title:"红 = 偏多证据条数，绿 = 偏空",fmt:tally,sort:function(r){ var fs=allPre(r); return fs.filter(function(f){return f[1]==="up";}).length-fs.filter(function(f){return f[1]==="dn";}).length; }}
    ].concat(CATS.map(function(c){ return {key:"c_"+c,label:c,left:true,cls:"wrap",fmt:function(r){return catCell(r,c);},sort:function(r){ return allPre(r).filter(function(f){return f[2]===c;}).length; }}; }));
    Z.table(box, cols, rs, {sortKey:"date", sortDir:1, limit:12, onClick:function(r){ SEL=r.code; P.pick(SEL); drawTable(); drawDetail(); $("det").scrollIntoView({behavior:"smooth",block:"start"}); }, selected:function(r){return r.code===SEL;}});
  }
  function preview(B,r){
    var fs=allPre(r), m=r.mine, bit=bbgIt(r.code), BQ=bit&&ZZBBG.quarter(bit);
    if(!fs.length&&!m&&!BQ) return;
    var w=el("div",{cls:"pv"}); B.appendChild(w);
    w.appendChild(el("h3",null,"业绩前检查"+(r.next&&r.next.period?" · "+r.next.period:"")));
    var g=el("div",{cls:"g2"}); w.appendChild(g); var L=el("div"), R=el("div"); g.appendChild(L); g.appendChild(R);
    if(m){
      L.appendChild(el("div",{cls:"cat"},"我的模型 vs 一致预期（"+m.period+(m.est?"E":"")+"，模型 "+(m.ver||"—")+(m.ver_note?" · "+m.ver_note:"")+"）"));
      var t=el("table"), h=el("tr"); ["","我的预测","同比","一致预期","同比","差"].forEach(function(x,i){ h.appendChild(el("th",{cls:i?"":"l"},x)); }); t.appendChild(el("thead")).appendChild(h); var tb=el("tbody"); t.appendChild(tb);
      function tr(lab,mv,my,cv,cy,gap,gpp){ var x=el("tr"); x.appendChild(el("td",{cls:"l"},lab)); [mv,my,cv,cy].forEach(function(v){ var c=el("td"); if(v instanceof Node) c.appendChild(v); else c.textContent=v; x.appendChild(c); });
        var c=el("td"); var gv=Z.isNum(gap)?gap:gpp, su=Z.isNum(gap)?"%":"pp"; var sp=cspan(gv,1,su); if(Z.isNum(gv)&&Math.abs(gv)>=3) sp.style.fontWeight="700"; c.appendChild(sp); x.appendChild(c); tb.appendChild(x); }
      var div=/mn/.test(m.unit||"")?1e3:1e9, uu=/mn/.test(m.unit||"")?" 十亿":"";
      tr("收入", Z.isNum(m.rev)?Z.f(m.rev/div,1):"—", cspan(m.rev_yoy), Z.isNum(r.rev_q)?Z.f(r.rev_q/1e9,1):"—", cspan(r.rev_q_g), m.rev_gap, m.rev_gap_pp);
      tr("EPS（"+m.eps_basis+"）", Z.isNum(m.eps)?Z.f(m.eps,2):"—", cspan(m.eps_yoy), Z.isNum(r.eps_q)?Z.f(r.eps_q,2):"—", cspan(r.eps_q_g), m.eps_gap, m.eps_gap_pp);
      var x=el("tr"); x.appendChild(el("td",{cls:"l"},"经营利润")); var c1=el("td"); c1.textContent=""; x.appendChild(c1); var c2=el("td"); c2.appendChild(cspan(m.op_yoy)); x.appendChild(c2); ["—","—","—"].forEach(function(v){ x.appendChild(el("td",{style:"color:#bbb"},v)); }); tb.appendChild(x);
      L.appendChild(t);
      var sg=(m.segs||[]).filter(function(s){return Z.isNum(s.yoy);});
      if(sg.length){ var p=el("div",{cls:"nt"}); p.appendChild(document.createTextNode("分部同比（我的模型）：")); sg.forEach(function(s,i){ if(i) p.appendChild(document.createTextNode("、")); p.appendChild(document.createTextNode((s.lvl?"其中":"")+s.name+" ")); p.appendChild(cspan(s.yoy)); }); L.appendChild(p); }
      L.appendChild(el("div",{cls:"nt"},"收入单位"+uu+"（一致预期为 Yahoo 当季、报表货币）。差 = 我的 ÷ 一致 − 1；口径不同时改比同比增速（pp）。更多见个股页「我的模型」。"));
      var a=el("a",{href:"score.html#"+r.code},"打开个股页 →"); a.style.fontSize="12px"; L.appendChild(a);
    } else L.appendChild(el("div",{cls:"nt"},"这家公司还没有接入我的模型。把模型发来即可（格式同腾讯），这里会显示我的预测和一致预期的差。"));
    if(BQ) bbgBlock(L,r,bit,BQ,m);
    CATS.forEach(function(c){ var xs=fs.filter(function(f){return f[2]===c;}); if(!xs.length) return; R.appendChild(el("div",{cls:"cat"},c)); var ul=el("ul"); xs.forEach(function(f){ var li=el("li"); li.appendChild(el("span",{cls:"flag "+f[1]},f[2]==="行业跟踪"?(f[1]==="up"?"↑":"↓"):(f[1]==="up"?"↑":(f[1]==="dn"?"↓":"·")))); li.appendChild(document.createTextNode(f[3]||f[0])); ul.appendChild(li); }); R.appendChild(ul); });
    if(!fs.length) R.appendChild(el("div",{cls:"nt"},"没有触发任何提示。"));
  }
  /* BBG 本季一致预期：收入、毛利率、EBIT、净利润、EPS 及 1 / 3 个月变化；有我的模型时比我的预测 */
  function bbgBlock(L,r,it,Q,m){
    L.appendChild(el("div",{cls:"cat",style:"margin-top:10px"},"Bloomberg 本季一致预期（"+ZZBBG.qlabel(Q.q)+(r.next&&r.next.period?" = "+r.next.period:"")+"，"+(it.ccy||"")+"，数据至 "+BBG.as_of+"）"));
    var mine=m&&r.next&&m.period===r.next.period, t=el("table"), h=el("tr");
    var hd=["","一致预期","1 个月","3 个月","Yahoo"]; if(mine) hd=hd.concat(["我的","差"]);
    hd.forEach(function(x,i){ h.appendChild(el("th",{cls:i?"":"l"},x)); }); t.appendChild(el("thead")).appendChild(h); var tb=el("tbody"); t.appendChild(tb);
    var v=Q.v, mdiv=m&&/mn/.test(m.unit||"")?1e3:1e9;
    function line(lab,val,c1,c3,ya,my,isPP){ var x=el("tr"); x.appendChild(el("td",{cls:"l"},lab)); x.appendChild(el("td",null,val));
      [c1,c3].forEach(function(c){ var td=el("td"); td.appendChild(isPP?Z.span(Z.isNum(c)?Z.sgn(c,1)+"pp":"—",Z.cls(c)):cspan(c)); x.appendChild(td); });
      x.appendChild(el("td",null,ya||"—"));
      if(mine){ x.appendChild(el("td",null,my&&Z.isNum(my[0])?my[1]:"—")); var td=el("td"), g=my&&Z.isNum(my[0])&&Z.isNum(my[2])&&my[2]>0&&my[0]>0?(my[0]/my[2]-1)*100:null; var sp=cspan(g); if(Z.isNum(g)&&Math.abs(g)>=3) sp.style.fontWeight="700"; td.appendChild(sp); x.appendChild(td); }
      tb.appendChild(x); }
    function bn(x){ return Z.isNum(x)?Z.f(x/1e3,1):"—"; }
    line("收入（十亿）", bn(v.sales), Q.s1m, ZZBBG.rev(it,Q.q,"sales","h3"), Z.isNum(r.rev_q)?Z.f(r.rev_q/1e9,1):"", m?[m.rev/mdiv*1e3, Z.isNum(m.rev)?Z.f(m.rev/mdiv,1):"—", v.sales]:null);
    line("毛利率", Z.isNum(v.gm)?Z.f(v.gm,1)+"%":"—", Q.gm1m, Q.gm3m, "", null, true);
    line("EBIT（十亿）", bn(v.ebit), Q.b1m, ZZBBG.rev(it,Q.q,"ebit","h3"), "", null);
    line("净利润 经调整（十亿）", bn(v.ni), Q.n1m, ZZBBG.rev(it,Q.q,"ni","h3"), "", null);
    var ek=Q.ekey, elab=ek==="eps_g"?"EPS（GAAP）":"EPS（经调整）";
    line(elab, Z.isNum(v[ek])?Z.f(v[ek],2):"—", Q.e1m, Q.e3m, Z.isNum(r.eps_q)?Z.f(r.eps_q,2):"", m?[m.eps, Z.isNum(m.eps)?Z.f(m.eps,2):"—", v[ek]]:null);
    if(ek!=="eps_g") line("EPS（GAAP）", Z.isNum(v.eps_g)?Z.f(v.eps_g,2):"—", ZZBBG.rev(it,Q.q,"eps_g","h1"), ZZBBG.rev(it,Q.q,"eps_g","h3"), "", null);
    L.appendChild(t);
    L.appendChild(el("div",{cls:"nt"},"BBG 是公司财季、报表货币；ADR 的 EPS 是每 ADS，和 Yahoo 的单位可能不同（看变化即可）。"+(Z.isNum(v.n)?"本季 EPS 覆盖 "+v.n+" 家。":"")+(mine?" 差 = 我的 ÷ BBG − 1，EPS 口径以我的模型为准。":"")));
  }
  function loadBBG(){
    if(!window.ZZBBG) return;
    ZZBBG.load().then(function(x){ BBG=x; if(D){ kpis(); drawPre(); drawDetail(); } }).catch(function(){});
  }
  function loadInd(){
    if(!window.ZZV) return;
    ZZV.index().then(function(I){
      var codes=Object.keys(I||{}); if(!codes.length) return;
      Promise.all(codes.map(function(c){ return ZZV.get(c).then(function(d){ IND[c]=d.signals||[]; }); })).then(function(){ if(D){ drawPre(); drawDetail(); } })
        .catch(function(e){ if(e&&e.message==="need") window.addEventListener("zzunlock",function once(){ window.removeEventListener("zzunlock",once); loadInd(); }); });
    });
  }

  function drawCharts(){
    var pts=D.rows.filter(function(r){return r.last&&Z.isNum(r.last.surp)&&Z.isNum(r.last.r2_rel);}).map(function(r){
      var x=Math.max(-40,Math.min(40,r.last.surp));
      return {x:x, y:r.last.r2_rel, label:r.name, id:r.code, note:r.last.period+" · 意外 "+Z.sgn(r.last.surp,1,"%")+" · 2 日相对 "+Z.sgn(r.last.r2_rel,1,"%")}; });
    Z.quadrant($("quad"), pts, {xLabel:"EPS 意外 %", yLabel:"2 日相对反应 %", xName:"EPS 意外", yName:"2 日相对反应", xMid:0, yMid:0, h:400,
      xFmt:function(v){return Z.f(v,0)+"%";}, yFmt:function(v){return Z.f(v,0)+"%";},
      quads:["超预期且上涨","不及预期但上涨","不及预期且下跌","超预期但下跌"], onClick:function(p){ SEL=p.id; P.pick(SEL); drawTable(); drawDetail(); $("det").scrollIntoView({behavior:"smooth",block:"start"}); }});
    var mv=D.rows.filter(function(r){return Z.isNum(r.avg_move);}).sort(function(a,b){return b.avg_move-a.avg_move;}).slice(0,15);
    Z.bars($("movers"), mv.map(function(r){return {name:r.name, value:r.avg_move};}), function(v){return "±"+Z.f(v,1)+"%";});
  }

  Z.load("data/catalysts.json").then(function(d){
    D=d; Z.setMeta({as_of:d.today, updated:d.generated_at});
    var h=P.arg||""; if(h&&d.rows.some(function(r){return r.code===h;})) SEL=h;
    kpis(); drawPre(); drawTable(); drawDetail(); drawCharts(); loadInd(); loadBBG();
    P.onArg=function(c,jump){ if(!d.rows.some(function(r){return r.code===c;})) return; SEL=c; drawTable(); drawDetail(); if(jump) $("det").scrollIntoView(); };
  }).catch(function(e){ $("kpis").textContent="数据还没生成："+e.message; });
});
