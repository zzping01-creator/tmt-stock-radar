/* 「业绩分析」页（catalyst.html）的「业绩前瞻底稿」标签：每家一页，我的预测 vs 一致预期、差在哪、上季管理层说法、这次看什么。
   数据 data/previews.enc.json（scripts/previews.py 生成，密文，进站口令解密）。Z / $ / P 见 site.js 的 ZZ.merge。
   ZZ.previewCard(公司, 全局) 单独暴露，本地出 PDF 时用同一套渲染。 */
(function(){
  "use strict";
  var Z=window.ZZ, el=Z.el;
  function amt(v,k){ if(!Z.isNum(v)) return "—"; if(k==="pct") return Z.f(v,1)+"%"; if(k==="eps") return Z.f(v,2); var x=v/100; return Z.f(x,Math.abs(x)>=1000?0:(Math.abs(x)>=10?1:2)); }
  function sp(v,suf){ return Z.span(Z.isNum(v)?(Math.abs(v)>=300?"—":Z.sgn(v,1,suf||"%")):"—","num "+(Math.abs(v)>=300?"":Z.cls(v))); }
  function ul(xs,cls){ var u=el("ul",{cls:cls||""}); xs.forEach(function(x){ u.appendChild(el("li",null,x)); }); return u; }
  function head(t,sub){ var h=el("h4",null,t); if(sub) h.appendChild(el("small",null,sub)); return h; }
  function wrap(t){ var w=el("div",{cls:"pvscroll"}); w.appendChild(t); return w; }
  function table(hd,cls){ var t=el("table",{cls:cls||""}), h=el("tr"); hd.forEach(function(x,i){ h.appendChild(el("th",{cls:i?"":"l"},x)); }); t.appendChild(el("thead")).appendChild(h); var b=el("tbody"); t.appendChild(b); return {t:t,b:b}; }
  function row(b,name,lvl,cells){ var r=el("tr"); r.appendChild(el("td",{cls:"l"+(lvl?" in":"")},name)); cells.forEach(function(c){ var d=el("td"); if(c instanceof Node) d.appendChild(c); else d.textContent=c; r.appendChild(d); }); b.appendChild(r); }
  function gap(x){ var v=x.d, s=sp(v,x.kind==="pct"?"pp":"%"); if(Z.isNum(v)&&Math.abs(v)>=3) s.style.fontWeight="700"; return s; }

  function card(x,D){
    var B=el("article",{cls:"pvc"});
    var h=el("div",{cls:"pvh"}); B.appendChild(h);
    h.appendChild(el("h3",null,x.name+" "+x.code));
    h.appendChild(el("span",{cls:"m"},x.period+(x.fperiod?"（FY"+x.fperiod.slice(2)+" Q"+x.fperiod.charAt(0)+"）":"")+" 业绩 · "+(x.next.date||"—")+(x.next.status==="预测"?"（推算，误差 ±2–3 周）":"（"+x.next.status+"）")));
    if(x.period!==x.written_for) B.appendChild(el("div",{cls:"stale"},"数字已换到 "+x.period+"，下面的文字还是 "+x.written_for+" 业绩前写的，需要重写。"));
    B.appendChild(el("p",{cls:"vd"},x.verdict));

    var g=el("div",{cls:"g"}), L=el("div"), R=el("div"); g.appendChild(L); g.appendChild(R); B.appendChild(g);
    L.appendChild(head("我的预测 vs 市场预期","亿元人民币；一致预期 BBG "+D.bbg.slice(5)+(Z.isNum(x.n)?"，EPS "+x.n+" 家":"")));
    var a=table(["","上季实际","我的","同比","市场","差","市场 1 月变化"]);
    x.totals.concat(x.fy).forEach(function(t){ var pp=t.kind==="pct";
      row(a.b, t.name+(t.src==="模型"&&Z.isNum(t.c)?"*":""), 0, [amt(t.p,t.kind), amt(t.m,t.kind), pp?"":sp(t.y), amt(t.c,t.kind), gap(t), sp(t.r1,pp?"pp":"%")]); });
    L.appendChild(wrap(a.t));
    L.appendChild(head("分部：差在哪","市场 = 我的模型文件里带的一致预期（"+(x.ver||"").slice(5)+" 保存）"));
    var s=table(["","上季实际","上季同比","我的","同比","市场","差"]);
    x.segs.forEach(function(t){ row(s.b,t.name,t.lvl,[amt(t.p),sp(t.py),amt(t.m),sp(t.y),amt(t.c),gap(t)]); });
    L.appendChild(wrap(s.t));

    R.appendChild(head("为什么不一样")); R.appendChild(ul(x.why));
    R.appendChild(head("上季管理层说了什么")); R.appendChild(ul(x.mgmt));
    var q=el("div",{cls:"src"},"来源："); x.src.forEach(function(u,i){ if(i) q.appendChild(document.createTextNode("、")); q.appendChild(el("a",{href:u[1],target:"_blank",rel:"noopener"},u[0])); }); R.appendChild(q);

    B.appendChild(head("这次重点看什么","判断线是建议值，按你的看法改"));
    var w=el("table",{cls:"w"}), wh=el("tr"); ["看点","现在的假设","偏好的信号","偏差的信号"].forEach(function(t){ wh.appendChild(el("th",{cls:"l"},t)); }); w.appendChild(el("thead")).appendChild(wh); var wb=el("tbody"); w.appendChild(wb);
    x.watch.forEach(function(r){ var tr=el("tr"); r.forEach(function(c,i){ tr.appendChild(el("td",{cls:"l"+(i===0?" k":(i===2?" up":(i===3?" dn":"")))},c)); }); wb.appendChild(tr); });
    B.appendChild(wrap(w));
    var f=el("div",{cls:"g ft"}), F1=el("div"), F2=el("div"); f.appendChild(F1); f.appendChild(F2); B.appendChild(f);
    if(x.doubts.length){ F1.appendChild(head("我的模型里先核对")); F1.appendChild(ul(x.doubts)); }
    var H=x.hist; F2.appendChild(head("历史反应"));
    var li=[]; if(H.n) li.push("近 "+H.n+" 次 EPS 有 "+H.beats+" 次超预期"); else li.push("Yahoo 没有这家的历次预期数据");
    if(H.nr) li.push("业绩后 2 日跑赢基准 "+H.ups+" / "+H.nr+" 次，平均波动 ±"+Z.f(H.avg,1)+"%");
    if((H.q||[]).length) li.push("最近："+H.q.map(function(z){ return z[0]+(Z.isNum(z[1])?" 意外 "+Z.sgn(z[1],0,"%"):"")+"、相对 "+Z.sgn(z[2],1,"%"); }).join("；"));
    F2.appendChild(ul(li));
    return B;
  }
  Z.previewCard=card;

  Z.page("preview","pv-",function(Z,$,P){
    var D=null, SEL=null;
    Z.foot("一致预期来自 Bloomberg 和我的模型文件，管理层说法来自公开业绩会记录（部分为机器转写或媒体整理）。仅供个人研究，不构成投资建议。");
    function chips(){ var c=$("chips"); c.innerHTML=""; D.items.forEach(function(x){ var b=el("button",{type:"button",cls:x.code===SEL?"on":""},x.name); b.addEventListener("click",function(){ SEL=x.code; P.pick(SEL); draw(); }); c.appendChild(b); }); }
    function overview(){
      var cols=[{key:"name",label:"公司",left:true,fmt:function(r){return r.name;}},
        {key:"date",label:"业绩日",fmt:function(r){return (r.next.date||"—").slice(5)+(r.next.status==="预测"?"（推算）":"");},sort:function(r){return r.next.date;}},
        {key:"rev",label:"收入差",cls:"num",fmt:function(r){return gap(r.totals[0]);},sort:function(r){return r.totals[0].d;}},
        {key:"np",label:"净利润差",cls:"num",fmt:function(r){return gap(np(r));},sort:function(r){return np(r).d;}},
        {key:"fy",label:"下一财年净利润差",cls:"num",fmt:function(r){return gap(r.fy[1]);},sort:function(r){return r.fy[1].d;}},
        {key:"r1",label:"市场净利润 1 月变化",cls:"num",fmt:function(r){return sp(np(r).r1);},sort:function(r){return np(r).r1;}},
        {key:"seg",label:"差最大的分部",left:true,fmt:function(r){ var s=top(r); return s?(Math.abs(s.d)>=1?s.name+" "+Z.sgn(s.d,1,"%"):"各分部都接近"):"模型里没有分部预期"; }}];
      Z.table($("ov"),cols,D.items,{sortKey:"np",sortDir:1,limit:12,onClick:function(r){ SEL=r.code; P.pick(SEL); draw(); $("body").scrollIntoView({behavior:"smooth",block:"start"}); },selected:function(r){return r.code===SEL;}});
    }
    function np(r){ return r.totals.filter(function(t){return t.k==="np";})[0]; }
    function top(r){ return r.segs.filter(function(s){return Z.isNum(s.d);}).sort(function(a,b){return Math.abs(b.d)-Math.abs(a.d);})[0]; }
    function draw(){ chips(); overview(); var B=$("body"); B.innerHTML=""; B.appendChild(card(D.items.filter(function(x){return x.code===SEL;})[0],D)); }
    function load(){
      if(!window.ZZV) return;
      ZZV.getPath("data/previews.enc.json").then(function(d){
        D=d; SEL=(P.arg&&d.items.some(function(x){return x.code===P.arg;}))?P.arg:d.items[0].code;
        $("meta").textContent="数字更新 "+d.built+"（BBG "+d.bbg+"），文字写于 "+d.written;
        var lo=d.items.filter(function(r){return np(r).d<=-10;}).map(function(r){return r.name;}), hi=d.items.filter(function(r){return np(r).d>=3;}).map(function(r){return r.name;});
        P.line("我的净利润明显低于市场（≥10%）的有"+(lo.join("、")||"无")+"；高于市场 3% 以上的有"+(hi.join("、")||"无")+"。");
        draw();
        P.onArg=function(c,jump){ if(!D.items.some(function(x){return x.code===c;})) return; SEL=c; draw(); if(jump) $("body").scrollIntoView(); };
      }).catch(function(e){
        if(e&&e.message==="need"){ $("meta").textContent="输入进站口令后显示。"; window.addEventListener("zzunlock",function once(){ window.removeEventListener("zzunlock",once); load(); }); }
        else $("meta").textContent="没有读到前瞻底稿："+e.message;
      });
    }
    load();
  });
})();
