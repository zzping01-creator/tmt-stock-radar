/* 「日历与事件」页（calendar.html）的「公司事件」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 ev-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("events","ev-",function(Z,$,P){
  "use strict";
  var el=Z.el, RED=Z.C.RED;

  Z.foot("数据来源：港交所披露易（公告、翌日披露报表）、港交所权益披露。仅供个人跟踪参考，不构成投资建议。");
  function f2(v){ return Z.isNum(v)&&v!==0?Z.f(v,2):"—"; }
  function pct(v,d){ return Z.isNum(v)?Z.f(v,d===undefined?2:d)+"%":"—"; }
  function link(href,txt){ var a=el("a",{href:href,target:"_blank",rel:"noopener"},txt); return a; }

  Z.load("data/hk_events.json").then(function(D){
    Z.setMeta({updated:D.generated_at}); $("dt").textContent="更新 "+D.generated_at;
    var S=D.stocks||[], bb=S.filter(function(s){return s.bb_90d>0;});
    var b30=S.filter(function(s){return s.bb_30d>0;}), tot30=b30.reduce(function(a,s){return a+s.bb_30d;},0), tot7=S.reduce(function(a,s){return a+(s.bb_7d||0);},0);
    var DI=D.di||[], ins=DI.filter(function(x){return x.kind==="董事/高管" && x.date>=dAgo(90);});
    var insB=ins.filter(function(x){return (x.dir==="买入"||x.dir==="增持")&&x.ls==="L";}).length, insS=ins.filter(function(x){return x.dir==="卖出"&&x.ls==="L";}).length;
    var A=D.ann||[], a30=A.filter(function(a){return a.dt.slice(0,10)>=dAgo(30);}), place=a30.filter(function(a){return a.type==="配售与发行";});
    function dAgo(n){ var t=new Date(D.today); t.setDate(t.getDate()-n); return t.toISOString().slice(0,10); }

    var txt="近 30 天有 "+b30.length+" 家公司回购，合计约 "+Z.f(tot30,1)+" 亿港元";
    if(b30.length){ var top=b30.slice().sort(function(a,b){return b.bb_30d-a.bb_30d;}).slice(0,3); txt+="，最多的是"+top.map(function(s){return s.name+"（"+Z.f(s.bb_30d,1)+" 亿）";}).join("、"); }
    P.line(txt+"。"); txt="近 90 天董事 / 高管申报 "+ins.length+" 笔（买入或增持 "+insB+"，卖出 "+insS+"）。";
    if(place.length) txt+="近 30 天有配售或发行股份公告："+place.map(function(a){return a.name;}).filter(function(v,i,arr){return arr.indexOf(v)===i;}).join("、")+"。";
    $("summary").textContent=txt;

    var K=$("kpis");
    function kpi(k,v,s){ var d=el("div",{cls:"kpi"}); d.appendChild(el("div",{cls:"k"},k)); d.appendChild(el("div",{cls:"v num"},v)); d.appendChild(el("div",{cls:"s"},s)); K.appendChild(d); }
    kpi("近 7 天回购", Z.f(tot7,1)+" 亿", S.filter(function(s){return s.bb_7d>0;}).length+" 家公司");
    kpi("近 30 天回购", Z.f(tot30,1)+" 亿", b30.length+" 家公司");
    kpi("董事 / 高管申报 · 90 天", String(ins.length), "买入 / 增持 "+insB+"，卖出 "+insS);
    kpi("重要公告 · 30 天", String(a30.length), "配售与发行 "+place.length);
    if(D.pending_pdf) $("warn").appendChild(el("div",{cls:"warn"},"还有 "+D.pending_pdf+" 份回购报表待解析，之后几次运行会补齐。"));
    (D.warnings||[]).slice(0,3).forEach(function(w){ $("warn").appendChild(el("div",{cls:"warn"},w)); });

    // 每只股票的日度回购（亿）
    var dates=(D.bb_daily||{}).dates||[], rows=(D.bb_daily||{}).rows||{};
    function sparkOf(name){ var last=dates.slice(-60); return Z.spark(last.map(function(d){ return (rows[d]||{})[name]||0; }),{w:110,h:20}); }

    Z.table($("bbt"), [
      {key:"name",label:"公司",left:true,fmt:function(r){ var s=el("span"); s.appendChild(document.createTextNode(r.name)); s.appendChild(el("span",{cls:"code"},r.hk)); return s; }},
      {key:"bb_7d",label:"近 7 天",cls:"num",fmt:function(r){return f2(r.bb_7d);},sort:function(r){return r.bb_7d;}},
      {key:"bb_30d",label:"近 30 天",cls:"num",fmt:function(r){return f2(r.bb_30d);},sort:function(r){return r.bb_30d;}},
      {key:"bb_90d",label:"近 90 天",cls:"num",fmt:function(r){return f2(r.bb_90d);},sort:function(r){return r.bb_90d;}},
      {key:"bb_days_30d",label:"30 天内回购天数",cls:"num",fmt:function(r){return r.bb_days_30d||"—";},sort:function(r){return r.bb_days_30d;}},
      {key:"bb_pct_30d",label:"30 天占总股本",cls:"num",fmt:function(r){return pct(r.bb_pct_30d);},sort:function(r){return r.bb_pct_30d;}},
      {key:"bb_mcap_30d",label:"30 天占市值",cls:"num",fmt:function(r){return pct(r.bb_mcap_30d);},sort:function(r){return r.bb_mcap_30d;}},
      {key:"bb_avg_px",label:"30 天回购均价 / 现价",title:"回购均价按报表币种；现价为港股收盘价（港元）",cls:"num",fmt:function(r){ if(!Z.isNum(r.bb_avg_px)) return "—"; var t=Z.f(r.bb_avg_px,2)+(r.ccy&&r.ccy!=="HKD"?" "+r.ccy:"")+" / "+(Z.isNum(r.px)?Z.f(r.px,2):"—"); return t; }},
      {key:"mandate_pct",label:"已用授权",cls:"num",title:"本轮回购授权已回购股数 ÷ 决议通过时已发行股份（上限通常 10%）",fmt:function(r){return pct(r.mandate_pct,2);},sort:function(r){return r.mandate_pct;}},
      {key:"bb_last",label:"最近回购",cls:"num",fmt:function(r){return r.bb_last||"—";},sort:function(r){return r.bb_last?Number(r.bb_last.replace(/-/g,"")):null;}},
      {key:"spark",label:"近 60 天",fmt:function(r){return r.bb_90d>0?sparkOf(r.name):"";}}
    ], bb.length?bb:S, {sortKey:"bb_30d", sortDir:-1, limit:12});
    if(!bb.length) $("bbt").insertBefore(el("div",{cls:"placeholder"},"近 90 天自选股没有回购记录（或还在解析中）"), $("bbt").firstChild);

    // 按周合计
    if(dates.length){
      var wk={}; dates.forEach(function(d){ var t=new Date(d); var w=(t.getDay()+6)%7; t.setDate(t.getDate()-w); var k=t.toISOString().slice(0,10); var s=0; for(var n in rows[d]) s+=rows[d][n]; wk[k]=(wk[k]||0)+s; });
      var ks=[], t0=new Date(Object.keys(wk).sort()[0]), tn=new Date(D.today); for(var t=new Date(t0); t<=tn; t.setDate(t.getDate()+7)){ var k=t.toISOString().slice(0,10); ks.push(k); if(!wk[k]) wk[k]=0; }
      Z.lines($("bbc"), [["每周回购",{d:ks,v:ks.map(function(k){return Math.round(wk[k]*100)/100;})},RED,false,"bar"]], {h:220});
    } else $("bbc").appendChild(el("div",{cls:"empty"},"暂无数据"));
    Z.bars($("bbb"), b30.slice().sort(function(a,b){return b.bb_30d-a.bb_30d;}).slice(0,12).map(function(s){return {name:s.name,value:s.bb_30d};}), function(v){return Z.f(v,2);});

    // 权益披露
    var KIND="董事/高管", sw=$("disw");
    var dicols=[
      {key:"date",label:"日期",left:true,fmt:function(r){return r.date;},sort:function(r){return Number(r.date.replace(/-/g,""));}},
      {key:"name",label:"公司",left:true,fmt:function(r){return r.name;}},
      {key:"who",label:"申报人",left:true,cls:"wrap",fmt:function(r){return r.who;}},
      {key:"kind",label:"类别",left:true,fmt:function(r){return r.kind;}},
      {key:"dir",label:"方向",fmt:function(r){ var c=(r.dir==="买入"||r.dir==="增持")?"tag red":(r.dir==="卖出"?"tag blk":"tag"); return el("span",{cls:c},r.dir+(r.ls!=="L"?" · "+r.ls:"")); }},
      {key:"reason",label:"原因",left:true,cls:"wrap",fmt:function(r){return r.code+(r.reason?" "+r.reason:"");}},
      {key:"shares",label:"涉及股数",cls:"num",fmt:function(r){return Z.isNum(r.shares)?Number(r.shares).toLocaleString():"—";},sort:function(r){return r.shares;}},
      {key:"avg",label:"均价",cls:"num",fmt:function(r){return Z.isNum(r.avg)&&r.avg>0?Z.f(r.avg,2):"—";}},
      {key:"pct_after",label:"申报后持股",cls:"num",fmt:function(r){return pct(r.pct_after,2);},sort:function(r){return r.pct_after;}}
    ];
    function drawDI(){ var rs=DI.filter(function(x){return KIND==="全部"||x.kind===KIND;}); var box=$("dit");
      if(!rs.length){ box.innerHTML=""; box.appendChild(el("div",{cls:"placeholder"},"近 180 天没有这一类申报")); return; }
      Z.table(box, dicols, rs, {sortKey:"date", sortDir:-1}); }
    ["董事/高管","大股东","机构","全部"].forEach(function(k){ var n=k==="全部"?DI.length:DI.filter(function(x){return x.kind===k;}).length;
      var b=el("button",{type:"button",cls:k===KIND?"on":""},k+" "+n); b.addEventListener("click",function(){ KIND=k; Array.prototype.forEach.call(sw.children,function(x){x.className="";}); b.className="on"; drawDI(); }); sw.appendChild(b); });
    drawDI();

    // 公告
    var TYPE="全部", CO="全部", OPEN=false, asw=$("asw"), acsw=$("acsw");
    function chips(box, label, list, cur, set){ box.innerHTML=""; box.appendChild(document.createTextNode(label));
      list.forEach(function(t){ var b=el("button",{type:"button",cls:t[0]===cur?"on":""},t[0]+(t[1]!==undefined?" "+t[1]:"")); b.addEventListener("click",function(){ set(t[0]); }); box.appendChild(b); }); }
    function drawFeed(){
      chips(asw,"类型：",[["全部",A.length]].concat((D.ann_types||[]).map(function(t){return [t,A.filter(function(a){return a.type===t;}).length];}).filter(function(x){return x[1];})),TYPE,function(t){TYPE=t;OPEN=false;drawFeed();});
      var cos=[]; A.forEach(function(a){ if(cos.indexOf(a.name)<0) cos.push(a.name); });
      chips(acsw,"公司：",[["全部"]].concat(cos.map(function(c){return [c];})),CO,function(c){CO=c;OPEN=false;drawFeed();});
      var rs=A.filter(function(a){return (TYPE==="全部"||a.type===TYPE)&&(CO==="全部"||a.name===CO);});
      var box=$("feed"); box.innerHTML="";
      if(!rs.length){ box.appendChild(el("div",{cls:"placeholder"},"没有符合条件的公告")); return; }
      (OPEN?rs:rs.slice(0,15)).forEach(function(a){ var r=el("div",{cls:"r"});
        r.appendChild(el("span",{cls:"d"},a.dt.slice(0,16)));
        r.appendChild(el("span",{cls:"n"},a.name));
        var g=el("span",{cls:"g"}); g.appendChild(el("span",{cls:"tag"+(a.type==="配售与发行"?" fill":(a.type==="业绩"||a.type==="交易与重组"?" red":""))},a.type)); r.appendChild(g);
        var t=el("span",{cls:"t"}); t.appendChild(link(a.link,a.title)); t.appendChild(el("small",null,a.cat)); r.appendChild(t);
        box.appendChild(r); });
      if(rs.length>17) box.appendChild(Z.moreBtn(OPEN, rs.length, function(){ OPEN=!OPEN; drawFeed(); }));
    }
    drawFeed();
  }).catch(function(e){ $("summary").textContent="数据还没生成："+e.message; });
});
