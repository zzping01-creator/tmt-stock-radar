/* 「预期修正」页（revisions.html）的「修正广度」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 bd-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("breadth","bd-",function(Z,$,P){
  "use strict";
  var el=Z.el, D=null, U1="自选股", U2="自选股（BBG）", U3=null, SELG=null;

  Z.foot("数据来源：Yahoo Finance（EPS Trend、EPS Revisions），同花顺 iFinD 一致预期（月末快照）。仅供个人跟踪参考，不构成投资建议。");
  function cspan(v,d,suf){ return Z.span(Z.isNum(v)?Z.sgn(v,d===undefined?1:d,suf===undefined?"%":suf):"—","num "+Z.cls(v)); }
  function two(a,b){ var w=el("span"); if(a instanceof Node) w.appendChild(a); else w.appendChild(document.createTextNode(a)); if(b) w.appendChild(el("span",{cls:"s2"},b)); return w; }
  function chips(id,label,opts,cur,set){ var ch=$(id); ch.innerHTML=""; ch.appendChild(document.createTextNode(label));
    opts.forEach(function(o){ var b=el("button",{cls:o[0]===cur?"on":"",type:"button"},o[1]); b.addEventListener("click",function(){ set(o[0]); }); ch.appendChild(b); }); }
  function turnTag(t){ if(!t) return el("span",null,""); return el("span",{cls:"tn "+(t==="转向上修"||t==="改善"?"up":"dn")},t); }
  function netBar(v){ var w=el("span",{cls:"nb"}); var z=el("span",{cls:"z"}); if(Z.isNum(v)){ var i=el("i",{cls:v<0?"k":""}); i.style.position="absolute"; i.style.width=(Math.min(100,Math.abs(v))/100*30)+"px"; i.style.left=v<0?(30-Math.min(100,Math.abs(v))/100*30)+"px":"30px"; i.style.top="0"; z.appendChild(i); } w.appendChild(z); w.appendChild(cspan(v,0,"")); return w; }

  function kpis(){
    var K=$("kpis"); K.innerHTML="";
    function k(label,val,sub,c){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(c) v.style.color=c; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    function col(v){ return Z.isNum(v)?(v>0?"#800000":(v<0?"#2f7d55":null)):null; }
    ["自选股","全球股市"].forEach(function(u){ var g=(D.yahoo[u]||{groups:[]}).groups[0]; if(!g) return;
      k(u+" 净广度（30 天）", Z.sgn(g.net,0), "上调 "+g.up+" / 下调 "+g.dn+" 家；之前两个月 "+Z.sgn(g.p_net,0), col(g.net)); });
    var m=D.monthly["自选股（BBG）"]||D.monthly["港股自选（iFinD）"], mk=D.monthly["自选股（BBG）"]?"自选股 月度净广度（BBG）":"港股自选 月度净广度";
    if(m){ var r=m.rows[0], i=r.net.length-2; while(i>0&&!Z.isNum(r.net[i])) i--;
      var last=m.months[m.months.length-1]==="本月至今";
      if(!last) i=r.net.length-1;
      while(i>0&&!Z.isNum(r.net[i])) i--;
      k(mk, Z.sgn(r.net[i],0), m.months[i]+"；3 个月均值 "+Z.sgn(r.ma3[i],0)+(last&&Z.isNum(r.net[r.net.length-1])?"；本月至今 "+Z.sgn(r.net[r.net.length-1],0):""), col(r.net[i])); }
    var turns=[];
    Object.keys(D.yahoo).forEach(function(u){ D.yahoo[u].groups.forEach(function(g){ if(g.turn&&(g.turn.indexOf("转向")===0)&&g.n>=3) turns.push(g.name+" "+g.turn.replace("转向","转")); }); });
    P.line(["自选股","全球股市"].map(function(u){ var g=(D.yahoo[u]||{groups:[]}).groups[0]; return g?u+"净广度 "+Z.sgn(g.net,0)+"（之前两个月 "+Z.sgn(g.p_net,0)+"）":""; }).filter(Boolean).join("，")+"；"+(turns.length?"拐点："+turns.slice(0,4).join("、")+(turns.length>4?" 等":""):"没有板块出现拐点")+"。");
    k("拐点（近 30 天）", String(turns.length), turns.slice(0,4).join("、")+(turns.length>4?" 等":"")||"没有组由负转正 / 由正转负");
  }

  function drawYahoo(){
    chips("c1","股票池：",Object.keys(D.yahoo).map(function(u){ return [u,u+"（"+D.yahoo[u].n_cov+" 只有数）"]; }),U1,function(v){U1=v;SELG=null;drawYahoo();});
    var G=D.yahoo[U1].groups, rows=[];
    // 顺序：全部 → 每个大组后面跟它的细分
    G.filter(function(g){return g.level==="all";}).forEach(function(g){rows.push(g);});
    G.filter(function(g){return g.level==="group";}).forEach(function(g){ rows.push(g); G.filter(function(s){return s.level==="sub"&&s.parent===g.name&&s.name!==g.name;}).forEach(function(s){rows.push(s);}); });
    var box=$("ytab");
    Z.table(box,[
      {key:"name",label:"板块",left:true,fmt:function(g){ return two(g.name, g.level==="sub"?"":(g.level==="all"?"":"大组")); }},
      {key:"n",label:"家数",cls:"num",fmt:function(g){return String(g.n);}},
      {key:"ud",label:"上调 / 下调",cls:"num",fmt:function(g){ var w=el("span"); w.appendChild(el("span",{cls:"num up"},String(g.up))); w.appendChild(document.createTextNode(" / ")); w.appendChild(el("span",{cls:"num dn"},String(g.dn))); return w; }},
      {key:"net",label:"净广度 30 天",cls:"num",fmt:function(g){ return netBar(g.net); }},
      {key:"p",label:"之前两个月",cls:"num",title:"30 → 90 天前的修正折成月率后的净广度",fmt:function(g){ return two(cspan(g.p_net,0,""), "↑"+g.p_up+" ↓"+g.p_dn); }},
      {key:"chg",label:"变化",cls:"num",fmt:function(g){ return cspan(Z.isNum(g.net)&&Z.isNum(g.p_net)?g.net-g.p_net:null,0,""); }},
      {key:"a",label:"券商人次 ↑/↓",cls:"num",title:"近 30 天上调 / 下调预期的分析师人次；下方 = 净值",fmt:function(g){ return two(g.a_up+" / "+g.a_dn, Z.isNum(g.a_net)?"净 "+Z.sgn(g.a_net,0):""); }},
      {key:"med",label:"中位修正",cls:"num",fmt:function(g){return cspan(g.med30,1);}},
      {key:"turn",label:"拐点",left:true,fmt:function(g){return turnTag(g.turn);}}
    ], rows, {limit:0, onClick:function(g){ SELG=g.name; drawYahoo(); }, selected:function(g){return g.name===SELG;}});
    // 缩进细分行、加粗大组
    var trs=box.querySelectorAll("tbody tr"); rows.forEach(function(g,i){ if(!trs[i]) return; trs[i].classList.add("lv-"+g.level); if(g.level==="sub") trs[i].firstChild.classList.add("ind1"); });
    var M=$("mem"); M.innerHTML="";
    var g=G.filter(function(x){return x.name===SELG;})[0];
    if(!g){ M.appendChild(el("div",{cls:"note"},"点一行看成分股的修正")); return; }
    M.appendChild(el("h3",{style:"font-size:14px;margin:6px 0"},g.name+" 成分股"));
    var mb=el("div"); M.appendChild(mb);
    Z.table(mb,[
      {key:"name",label:"公司",left:true,fmt:function(r){ return two(r.name, r.code+(r.sub&&r.sub!==g.name?" · "+r.sub:"")); }},
      {key:"r30",label:"30 天修正",cls:"num",fmt:function(r){return cspan(r.r30,1);},sort:function(r){return r.r30;}},
      {key:"prior",label:"之前（月率）",cls:"num",fmt:function(r){return cspan(r.prior,1);},sort:function(r){return r.prior;}},
      {key:"a",label:"券商 ↑/↓",cls:"num",fmt:function(r){return r.up30+" / "+r.dn30;},sort:function(r){return r.up30-r.dn30;}},
      {key:"n",label:"覆盖",cls:"num",fmt:function(r){return String(r.n);},sort:function(r){return r.n;}}
    ], g.members, {sortKey:"r30", limit:15});
  }

  function drawMonthly(){
    var keys=Object.keys(D.monthly);
    if(!keys.length){ $("mchart").appendChild(el("div",{cls:"placeholder"},"月度历史还没生成")); return; }
    if(keys.indexOf(U2)<0) U2=keys[0];
    chips("c2","股票池：",keys.map(function(k){return [k,k];}),U2,function(v){U2=v;drawMonthly();});
    var M=D.monthly[U2], r=M.rows[0];
    var have=r.net.some(function(v){return Z.isNum(v);});
    var C=$("mchart");
    if(!have){ C.innerHTML=""; C.appendChild(el("div",{cls:"placeholder"},"这一组的历史一致预期还在回补（每次运行补一部分，约两次运行补完）")); $("mheat").innerHTML=""; $("sheat").innerHTML=""; $("mlg").innerHTML=""; return; }
    Z.chart(C, M.months, [{label:"当月净广度",values:r.net,color:"#800000",color2:"#2f7d55",type:"bar"},{label:"3 个月均值",values:r.ma3,color:"#111",width:1.8}], {h:200, refs:[0], unit:"score"});
    var L=$("mlg"); L.innerHTML=""; L.appendChild(Z.legend([["当月净广度（红正绿负）","#800000"],["3 个月均值","#111"]]));
    var n=M.months.length, from=Math.max(1,n-24);
    var rows=M.rows.filter(function(x){return x.level!=="sub"||x.count>=3;});
    var small=M.rows.filter(function(x){return x.level==="sub"&&x.count<3;}).map(function(x){return x.name;});
    Z.heatmap($("mheat"),{rows:rows.map(function(x){return (x.level==="sub"?"　":"")+x.name;}), rowNote:rows.map(function(x){return " "+x.count+" 家"+(x.turn?" · "+x.turn:"");}),
      cols:M.months.slice(from).map(function(m){return m==="本月至今"?"本月":m.slice(2);}), data:rows.map(function(x){return x.net.slice(from);}),
      lo:-100, mid:0, hi:100, showVal:true, fmt:function(v){return Z.f(v,0);}, cellW:30, wrapHead:true, limit:0, legend:["−100 全部下调","+100 全部上调"],
      tipFmt:function(ri,ci,v){ var x=rows[ri], j=from+ci; return Z.isNum(v)?("净广度 "+Z.sgn(v,0)+"（上调 "+x.up[j]+"、下调 "+x.dn[j]+"、有数 "+x.n[j]+" 家）"):"有数不足 3 家"; }});
    if(small.length) $("mheat").appendChild(el("div",{cls:"note"},"少于 3 家的细分不单列："+small.join("、")+"（见下方个股）"));
    var S=M.stocks, ms=M.months.slice(-13);
    Z.heatmap($("sheat"),{rows:S.map(function(s){return s.name;}), rowNote:S.map(function(s){return " "+s.sub;}),
      cols:ms.map(function(m){return m==="本月至今"?"本月":m.slice(2);}), data:S.map(function(s){return s.rev;}),
      lo:-10, mid:0, hi:10, showVal:true, fmt:function(v){return Z.f(v,1);}, cellW:34, wrapHead:true, limit:15, legend:["−10% 下调","+10% 上调"],
      tipFmt:function(ri,ci,v){ return Z.isNum(v)?"一致预期 EPS 较上月末 "+Z.sgn(v,2,"%"):"无数据"; }});
  }

  function drawDaily(){
    var us=Object.keys(D.daily||{}), S=$("dsec");
    var maxn=0; us.forEach(function(u){ Object.keys(D.daily[u]).forEach(function(g){ maxn=Math.max(maxn,D.daily[u][g].d.length); }); });
    if(maxn<5){ $("dchart").appendChild(el("div",{cls:"placeholder"},"已积累 "+maxn+" 天，满 5 天后显示")); return; }
    if(!U3||us.indexOf(U3)<0) U3=us[0];
    chips("c3","股票池：",us.map(function(u){return [u,u];}),U3,function(v){U3=v;$("dchart").innerHTML="";drawDaily();});
    var grp=D.yahoo[U3].groups.filter(function(g){return g.level!=="sub";}).map(function(g){return g.name;});
    var items=grp.map(function(g,i){ var x=D.daily[U3][g]; return [g, x?{d:x.d,v:x.v}:null, i===0?"#800000":Z.PAL[(i)%Z.PAL.length], false]; });
    Z.lines($("dchart"), items, {h:180, refs:[0], unit:"score"});
    var L=$("dlg"); L.innerHTML=""; L.appendChild(Z.legend(items.filter(function(it){return it[1];}).map(function(it){return [it[0],it[2]];})));
  }

  Z.load("data/rev_breadth.json").then(function(d){
    D=d; Z.setMeta({as_of:d.today, updated:d.generated_at});
    var ifd=D.monthly; D.monthly={};
    Object.keys(ifd).forEach(function(k){ D.monthly[k==="港股自选"?"港股自选（iFinD）":k]=ifd[k]; });
    kpis(); drawYahoo(); drawMonthly(); drawDaily();
    if(window.ZZBBG) ZZBBG.hist().then(function(H){
      var b=H.breadth||{}, m={}; Object.keys(b).forEach(function(k){ m[k]=b[k]; }); Object.keys(D.monthly).forEach(function(k){ m[k]=D.monthly[k]; });
      D.monthly=m; if(m["自选股（BBG）"]) U2="自选股（BBG）"; kpis(); drawMonthly();
    }).catch(function(){});
  }).catch(function(){ P.root.insertBefore(el("div",{cls:"placeholder"},"数据还没生成：下次全量运行后出现"), P.root.children[1]); });
});
