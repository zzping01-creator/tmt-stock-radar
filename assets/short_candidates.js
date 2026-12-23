/* 做空页（short.html）的「空头候选」标签；页面外壳见 short.html，标签切换见 site.js 的 ZZ.tabs。
   对外：ZZSHORT.candidates = {data: 读数据的 Promise, show(代码): 画图并选中该股票, lines(): 页首结论用的一句话} */
(function(){
  "use strict";
  var Z=ZZ, el=Z.el, C=Z.C;
  function $(k){ return document.getElementById("sc-"+k); }
  var D, BY={}, SEL=null, TBL=null;
  function esc(t){ return String(t==null?"":t).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];}); }
  function col(v){ var c=Z.heatColor(v,0,50,100); return c?"rgb("+c.join(",")+")":null; }
  function inkOf(v){ return Z.isNum(v)&&v>=78?"#fff":"#222"; }
  function cell(v,tip,flat){
    var s=el("span",{cls:"dc"+(Z.isNum(v)?"":" na")},Z.isNum(v)?Z.f(v,0):"—");
    if(Z.isNum(v)&&!(flat&&v===0)){ s.style.background=col(v); s.style.color=inkOf(v); }
    s.title=tip?tip.replace(/<[^>]+>/g," "):"";
    return s;
  }
  function nm(r){ var s=el("span"); s.appendChild(el("b",null,r.name)); s.appendChild(el("span",{cls:"code"},r.code)); return s; }
  function tagsOf(r){ var s=el("span",{cls:"tags"}); (r.tags||[]).forEach(function(t){ var c=t==="逼空风险"?"tag red":(t==="流动性不足"?"tag blk":"tag"); s.appendChild(el("span",{cls:c},t)); }); return s; }
  function rk(r){ var c=r.risk||"低", s=el("span",{cls:"risk "+(c==="高"?"h":c==="中"?"m":"l"),title:r.squeeze_txt||""},r.risk||"—"); return s; }
  function dimName(k){ return (D.dims.filter(function(d){return d.key===k;})[0]||{}).name||k; }

  function draw(){
    var d=D, rows=d.rows||[];
    $("dt").textContent="更新 "+d.generated_at+" · 行情 "+(d.as_of||"");
    var ok=rows.filter(function(r){ return r.tags.indexOf("流动性不足")<0; });
    var w=d.weights;
    $("lead").innerHTML="得分高只说明这些维度在变差；看空之前还要看<b>逼空风险</b>（空头已经很拥挤的，容易被挤）和<b>走势</b>（仍在上升趋势的，单凭基本面做空容易早）。";

    // 象限：x = 空头候选分，y = 逼空风险（yInvert，越往上越不拥挤）
    var inQ=ok.filter(function(r){ return Z.isNum(r.score)&&Z.isNum(r.squeeze); });
    var outQ=rows.filter(function(r){ return inQ.indexOf(r)<0; });
    function med(a){ a=a.slice().sort(function(x,y){return x-y;}); var n=a.length; return n?(n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2):50; }
    var xm=med(inQ.map(function(r){return r.score;}));
    var pts=inQ.map(function(r){
      return {x:r.score, y:r.squeeze, label:r.name, id:r.code, stroke:r.risk==="高"?"#111":null,
        note:D.dims.map(function(x){ return x.name+" "+(Z.isNum(r.dims[x.key])?Z.f(r.dims[x.key],0):"—"); }).join(" · ")+(r.squeeze_txt?"\n"+r.squeeze_txt:"")};
    });
    Z.quadrant($("quad"), pts, {xLabel:"空头候选分", yLabel:"空头不拥挤", xName:"空头候选分", yName:"空头拥挤分", yInvert:true,
      xMid:xm, yMid:70, xMin:0, xMax:100, yMin:0, yMax:100, xClamp:true, yClamp:true, h:440,
      quads:["值得研究 · 空头不拥挤","弱候选 · 不拥挤","弱候选 · 空头拥挤","候选但拥挤 · 小心逼空"], onClick:function(p){ pick(p.id,true); }});
    var qx=$("quadx"); qx.innerHTML="";
    if(outQ.length){
      qx.appendChild(document.createTextNode("未纳入象限（日均成交额不足 "+Z.f(d.adv_min,0)+" 百万港元，难借券；或缺逼空数据）："));
      qx.appendChild(document.createTextNode(outQ.map(function(r){ return r.name; }).join("、")));
      qx.appendChild(document.createTextNode("。黑圈 = 逼空风险高。"));
    }

    // 各维度最突出
    var T=$("tops"); T.innerHTML="";
    D.dims.forEach(function(x){
      var lst=ok.filter(function(r){ return Z.isNum(r.dims[x.key])&&r.dims[x.key]>=60; }).sort(function(a,b){ return b.dims[x.key]-a.dims[x.key]; }).slice(0,3);
      var p=el("div",{style:"margin-bottom:9px;font-size:13px;line-height:1.55"});
      p.appendChild(el("b",null,x.name+"　"));
      if(!lst.length) p.appendChild(el("span",{cls:"note"},"暂无突出"));
      lst.forEach(function(r,i){
        var a=el("a",{href:"#candidates/"+r.code},r.name); a.addEventListener("click",function(e){ e.preventDefault(); pick(r.code,true); });
        p.appendChild(a); p.appendChild(el("span",{cls:"note"}," "+r.why[x.key]+(i<lst.length-1?"；":""))); p.appendChild(el("br"));
      });
      T.appendChild(p);
    });

    // 排名表
    var cols=[
      {key:"rank",label:"#",fmt:function(r){return String(r.rank);},sort:function(r){return -r.rank;}},
      {key:"name",label:"股票",left:true,fmt:nm},
      {key:"score",label:"空头分",fmt:function(r){ var s=cell(r.score); s.style.fontWeight="700"; return s; },sort:function(r){return r.score;}}
    ];
    D.dims.forEach(function(x){
      cols.push({key:x.key,label:x.name,title:"权重 "+D.weights[x.key]+"%",fmt:function(r){ return cell(r.dims[x.key], "<b>"+esc(r.name)+" · "+esc(x.name)+"</b><br>"+esc(r.why[x.key]), x.key==="insider"||x.key==="supply"); },sort:function(r){return r.dims[x.key];}});
    });
    cols=cols.concat([
      {key:"squeeze",label:"逼空风险",title:"和「空头拥挤」标签同一套：拥挤分 ≥70 加触发条件；悬停看拥挤分和触发条件",fmt:rk,sort:function(r){ return (r.risk==="高"?2000:r.risk==="中"?1000:0)+(r.squeeze||0); }},
      {key:"long",label:"多头分",fmt:function(r){ return Z.f(r.long_score,0); },sort:function(r){return r.long_score;}},
      {key:"chg",label:"20日",fmt:function(r){ return el("span",{cls:"num "+Z.cls(r.chg_20d)},Z.sgn(r.chg_20d,1,"%")); },sort:function(r){return r.chg_20d;}},
      {key:"tags",label:"提示",left:true,fmt:tagsOf}
    ]);
    TBL=Z.table($("tbl"), cols, rows, {sortKey:"score", sortDir:-1, limit:15,
      onClick:function(r){ pick(r.code,true); }, selected:function(r){ return SEL===r.code; }});

    $("method").innerHTML=[
      "<b>空头分</b>：综合 = 预期下修 "+w.rev+"% + 估值偏高 "+w.val+"% + 空头加仓 "+w.short+"% + 内部人减持 "+w.insider+"% + 股本供给 "+w.supply+"%。",
      "<b>预期下修</b>：Yahoo 一致预期的 EPS 30 天修正（40%）、上调 − 下调家数占比（30%）、EPS 90 天修正（30%），越往下修分越高；股票池内排名百分位。覆盖券商少于 "+d.min_analysts+" 家不计（按 50 分）。",
      "<b>估值偏高</b>：下一年 PE（和个股页同一套数，Bloomberg 一致预期；个别没有的用 iFinD / Yahoo）在自身近 5 年历史里的 z 值（没有时用 PE 相对 5 年均值）50% + PE 相对同板块中位数 50%。亏损股不计（按 50 分）。",
      "<b>空头加仓</b>：港股 = 证监会淡仓 4 周变化（60%）+ 每日卖空比例 5 日均值较 60 日均值（40%）；美股 = 空头股数较上月变化。百分位。",
      "<b>内部人减持</b>：港交所权益披露里董事 / 高管和大股东（不含投行、资管等机构申报）近 90 天的买卖。按“只卖不买的日子 − 只买不卖的日子”每天 15 分（最多 60），持股比例 90 天内下降 ≥0.2pp 加 30、≥0.5pp 加 60。同一天同股数一买一卖视为关联主体间转移，不计。美股（只在美国上市的）暂无数据，这一项不计，权重分给其他项。",
      "<b>股本供给</b>：30 天内解禁 100 分、90 天内 70 分（日历里的解禁多为按上市规则推算）；披露易近 180 天的配售、可转债、供股、权证发行（同一只股票 14 天内的公告算一次）1 次 60 分、2 次及以上 100 分，取较高者。公告缓存从 "+esc(d.ann_from)+" 起。",
      "<b>逼空风险</b>：和<a href=\"#squeeze\">空头拥挤</a>标签同一套：拥挤分 = 淡仓 / 空头占流通股、回补天数等在自选池内的百分位；高 = 拥挤分 ≥70 且有 2 个以上触发条件，中 = 拥挤分 ≥70 且有 1 个，或拥挤分 ≥85。只作提示，不进空头分。",
      "<b>提示</b>：流动性不足 = 近 20 日日均成交额（港股 + ADR）低于 "+Z.f(d.adv_min,0)+" 百万港元；走势仍强 = 自选股市场确认层 ≥70；业绩 = 14 天内有业绩（推算的会标注）。",
      "这一页只是把工作台已有的数据换成空头视角排列，权重是经验设定，<b>没有做过回测</b>，不影响自选股综合分。"
    ].join("<br><br>");
  }

  function pick(code, user){
    SEL=code; var r=BY[code]; if(!r) return;
    if(TBL) TBL.redraw();
    if(user) ZZSHORT.pick(code);
    $("dh").textContent=r.name+" · 空头分 "+Z.f(r.score,0)+"（第 "+r.rank+" 名）";
    ZZSHORT.links($("dl"),"candidates",code);
    var B=$("dbody"); B.innerHTML=""; B.className="";
    var g=el("div",{cls:"dt-grid"});
    // 维度
    var c1=el("div"); c1.appendChild(el("h3",null,"各维度"));
    var dm=el("div",{cls:"dims"});
    D.dims.forEach(function(x){
      dm.appendChild(el("span",null,x.name)); dm.appendChild(cell(r.dims[x.key],null,x.key==="insider"||x.key==="supply"));
      var t=el("span",null,r.why[x.key]); t.appendChild(el("span",{cls:"w"},"　权重 "+D.weights[x.key]+"%")); dm.appendChild(t);
    });
    dm.appendChild(el("span",null,"逼空风险")); dm.appendChild(rk(r)); dm.appendChild(el("span",null,r.squeeze_txt||"无数据"));
    c1.appendChild(dm);
    var ex=[];
    if(Z.isNum(r.long_score)) ex.push("多头综合分 "+Z.f(r.long_score,0)+"（"+(r.signal||"")+"）");
    if(Z.isNum(r.rs_60d)) ex.push("60 日相对强弱 "+Z.sgn(r.rs_60d,1,"%"));
    if(Z.isNum(r.dist_high)) ex.push("距 52 周高点 "+Z.sgn(r.dist_high,1,"%"));
    if(Z.isNum(r.ifd_30d)) ex.push("iFinD EPS 30 天 "+Z.sgn(r.ifd_30d,1,"%"));
    if(Z.isNum(r.n_analysts)) ex.push("覆盖 "+r.n_analysts+" 家"+(Z.isNum(r.up30)?"，30 天上调 "+r.up30+" / 下调 "+r.down30:""));
    if(ex.length) c1.appendChild(el("div",{cls:"note",style:"margin-top:8px"},ex.join("；")));
    if((r.tags||[]).length){ var tg=el("div",{style:"margin-top:6px"}); tg.appendChild(tagsOf(r)); c1.appendChild(tg); }
    g.appendChild(c1);
    // 内部人
    var c2=el("div"); c2.appendChild(el("h3",null,"董事 / 大股东买卖（90 天）"));
    if(!(r.insider||[]).length) c2.appendChild(el("div",{cls:"note"},r.hk?"无（不含机构申报和关联主体间转移）":"美股暂无数据"));
    else { var t=el("table",{cls:"mini"}); r.insider.forEach(function(x){ var tr=el("tr");
      tr.appendChild(el("td",null,(x.date||"").slice(5))); tr.appendChild(el("td",null,x.who+"（"+x.kind+"）"));
      var dd=el("td",{cls:"n"},x.dir); dd.style.color=x.dir==="卖出"?C.GREEN:C.RED; tr.appendChild(dd);
      tr.appendChild(el("td",{cls:"n"},Z.isNum(x.shares)?(x.shares>=1e4?Z.f(x.shares/1e4,1)+" 万股":Z.f(x.shares,0)+" 股"):""));
      tr.appendChild(el("td",{cls:"n"},Z.isNum(x.pct_after)?"持 "+Z.f(x.pct_after,2)+"%":"")); t.appendChild(tr); });
      c2.appendChild(t); c2.appendChild(el("div",{cls:"note",style:"margin-top:4px"},"最多列 8 条，完整记录见公司事件页")); }
    g.appendChild(c2);
    // 供给
    var c3=el("div"); c3.appendChild(el("h3",null,"解禁与融资"));
    var any=false, t3=el("table",{cls:"mini"});
    (r.lockups||[]).forEach(function(x){ any=true; var tr=el("tr"); tr.appendChild(el("td",null,x.date)); tr.appendChild(el("td",null,x.title+(x.confidence==="推算"?"（推算）":""))); tr.appendChild(el("td",{cls:"n"},x.days+" 天后")); t3.appendChild(tr); });
    (r.deals||[]).forEach(function(x){ any=true; var tr=el("tr"); tr.appendChild(el("td",null,x.date)); var td=el("td"); if(x.link){ td.appendChild(el("a",{href:x.link,target:"_blank",rel:"noopener"},x.title)); } else td.textContent=x.title; tr.appendChild(td); tr.appendChild(el("td",{cls:"n"},"融资")); t3.appendChild(tr); });
    c3.appendChild(any?t3:el("div",{cls:"note"},r.hk?"90 天内无解禁，"+(D.ann_from||"").slice(0,7)+" 以来无配售 / 可转债":"90 天内无解禁（美股融资公告暂无数据）"));
    g.appendChild(c3);
    B.appendChild(g);
    if(user) $("detail").scrollIntoView({behavior:"smooth",block:"start"});
  }

  var ready=Promise.all([Z.load("data/short_candidates.json"), ZZSHORT.squeezeData]).then(function(a){
    var d=D=ZZSV.squeeze(a[0],a[1]); (d.rows||[]).forEach(function(r){ BY[r.code]=r; });
    // 估值这一项换成全站统一的下一年 PE 后再画；读取失败就用文件里的退回值
    return ZZPB.watch().then(function(M){ ZZSV.apply(D,M); }, function(){}).then(function(){ return D; });
  });
  // 输入口令解锁后，BBG 口径的 PE 会重算一次，这时重画
  var n=0; ZZPB.onReady(ZZPB.watch,function(M){ if(!n++) return; ready.then(function(){ ZZSV.apply(D,M); ZZSHORT.refresh("candidates"); }); });
  ZZSHORT.candidates={data:ready,
    show:function(code,jump){ Z.setMeta({as_of:D.as_of, updated:D.generated_at}); draw(); pick(code&&BY[code]?code:(BY[SEL]?SEL:((D.rows||[])[0]||{}).code),false); if(jump&&BY[code]) $("detail").scrollIntoView(); },
    line:function(){ return "候选分最高："+(D.rows||[]).filter(function(r){ return r.tags.indexOf("流动性不足")<0; }).slice(0,5).map(function(r){ return r.name+"（"+Z.f(r.score,0)+"）"; }).join("、")+"。"; }};
})();
