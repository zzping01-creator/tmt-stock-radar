/* 「日历与事件」页（calendar.html）的「催化剂与解禁」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 cl-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("calendar","cl-",function(Z,$,P){
  "use strict";
  var el=Z.el, DATA=null, TYPE="全部", MONTH=0; var LIST_OPEN=false;
  var WD=["日","一","二","三","四","五","六"];

  Z.foot("数据来源：Alpha派 公告（业绩日），Yahoo Finance（除息日、上市日），美联储、BLS、BEA、国家统计局（宏观日程），规则推算（解禁、指数季检、LPR），手动维护（config.yaml）。日期仅供跟踪参考，请以公司和交易所公告为准。");

  function tagFor(t){ var c=t==="lockup"?"blk":(t==="index"||t==="connect"?"red":(t==="earnings"?"fill":(t==="macro"?"mac":""))); return el("span",{cls:"tag "+c},DATA.types[t]||"其他"); }
  function barCls(t){ return t==="lockup"?"k":(t==="earnings"||t==="index"||t==="connect"?"":(t==="macro"?"m":"g")); }
  function parse(s){ var p=s.split("-"); return new Date(+p[0],+p[1]-1,+p[2]); }
  function weekStart(dt){ var x=new Date(dt); var w=(x.getDay()+6)%7; x.setDate(x.getDate()-w); return x; }
  function ymd(x){ return x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0"); }

  function draw(){
    var d=DATA, today=parse(d.today);
    // KPI
    var K=$("kpis"); K.innerHTML="";
    function kpi(label,val,sub,color){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(color) v.style.color=color; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    kpi("未来 7 天", String(d.next7.length), "项事件", d.next7.length?"#800000":null);
    ["earnings","lockup","index","connect","dividend","macro"].forEach(function(t){
      var n30=d.events.filter(function(e){return e.type===t && e.days>=0 && e.days<=30;}).length;
      kpi(d.types[t]+" · 30 天内", String(n30), "7 天内 "+(d.counts7[t]||0)+" 项");
    });
    var fut=d.events.filter(function(e){return e.days>=0;}), nl=fut.filter(function(e){return e.type==="lockup";})[0];
    P.line("未来 7 天 "+d.next7.length+" 项事件"+(d.next7.length?"："+d.next7.slice(0,3).map(function(e){return e.date.slice(5)+" "+e.title;}).join("、")+(d.next7.length>3?" 等":""):"")+(nl?"；下一个解禁是 "+nl.date.slice(5)+" "+nl.stock+(nl.confidence==="推算"?"（推算）":""):"")+"。");
    // 7 天提醒
    var A=$("alert"); A.innerHTML="";
    if(!d.earnings_source){ var w=el("div",{cls:"warn"},"业绩日期尚未接入：需要在仓库 Secrets 里配置 ALPHAPAI_API_KEY。"); A.appendChild(w); }
    var urgent=d.next7.filter(function(e){return e.type==="lockup"||e.type==="index"||e.type==="connect";});
    if(urgent.length){ var a=el("div",{cls:"alert"}); a.appendChild(el("b",null,"7 天内提醒")); urgent.forEach(function(e){ a.appendChild(el("span",null,e.date+"（"+(e.days===0?"今天":e.days+" 天后")+"）· "+e.title)); }); A.appendChild(a); }

    // 筛选
    var ch=$("chips"); ch.innerHTML=""; ch.appendChild(document.createTextNode("类型："));
    ["全部"].concat(Object.keys(d.types)).forEach(function(t){
      var n=t==="全部"?d.events.length:d.events.filter(function(e){return e.type===t;}).length; if(t!=="全部" && !n) return;
      var b=el("button",{cls:t===TYPE?"on":""},(t==="全部"?"全部":d.types[t])+" "+n); b.addEventListener("click",function(){ TYPE=t; draw(); }); ch.appendChild(b);
    });
    var evs=d.events.filter(function(e){ return TYPE==="全部"||e.type===TYPE; });

    // 列表（按周分组）
    var L=$("list"); L.innerHTML="";
    if(!evs.length) L.appendChild(el("div",{cls:"placeholder"},"暂无事件"));
    var lastWk=null, thisWk=ymd(weekStart(today));
    var total=evs.length, shown=(LIST_OPEN||total<=12)?evs:evs.slice(0,10);
    shown.forEach(function(e){
      var dt=parse(e.date), wk=ymd(weekStart(dt));
      if(wk!==lastWk){
        var nextWk=new Date(weekStart(today)); nextWk.setDate(nextWk.getDate()+7);
        var label=wk===thisWk?"本周":(wk===ymd(nextWk)?"下周":(wk.slice(5)+" 当周"));
        L.appendChild(el("div",{cls:"wk"},label)); lastWk=wk;
      }
      var row=el("div",{cls:"ev"+(e.days<0?" past":(e.days<=7?" soon":""))});
      row.appendChild(el("span",{cls:"d"},e.date.slice(5)+" 周"+WD[dt.getDay()]));
      var tg=el("span"); tg.appendChild(tagFor(e.type)); row.appendChild(tg);
      var t=el("span",{cls:"t"},e.title); if(e.note && e.type!=="earnings") t.appendChild(el("small",null,e.note)); row.appendChild(t);
      row.appendChild(el("span",{cls:"cf"},e.confidence+" · "+(e.days<0?(-e.days)+" 天前":(e.days===0?"今天":e.days+" 天后"))));
      L.appendChild(row);
    });
    if(total>12) L.appendChild(Z.moreBtn(LIST_OPEN, total, function(){ LIST_OPEN=!LIST_OPEN; draw(); }));

    // 月历
    var base=new Date(today.getFullYear(), today.getMonth()+MONTH, 1);
    $("mname").textContent=base.getFullYear()+" 年 "+(base.getMonth()+1)+" 月";
    var mn=$("mnav"); mn.innerHTML="";
    [["‹ 上月",-1],["本月",0],["下月 ›",1]].forEach(function(x){ var b=el("button",{cls:(x[1]===0&&MONTH===0)?"on":""},x[0]); b.addEventListener("click",function(){ MONTH=x[1]===0?0:MONTH+x[1]; draw(); }); mn.appendChild(b); });
    var G=el("div",{cls:"mgrid"});
    ["一","二","三","四","五","六","日"].forEach(function(w){ G.appendChild(el("div",{cls:"h"},w)); });
    var start=weekStart(base);
    for(var i=0;i<42;i++){
      var day=new Date(start); day.setDate(start.getDate()+i);
      if(i>=35 && day.getMonth()!==base.getMonth()) break;
      var cell=el("div",{cls:(day.getMonth()!==base.getMonth()?"o":"")+(ymd(day)===d.today?" td":"")});
      cell.appendChild(el("span",{cls:"num"},String(day.getDate())));
      var key=ymd(day);
      evs.filter(function(e){return e.date===key;}).forEach(function(e){ var b=el("i",{cls:barCls(e.type),title:e.title}); cell.appendChild(b); });
      G.appendChild(cell);
    }
    var M=$("month"); M.innerHTML=""; M.appendChild(G);
  }

  Z.load("data/calendar.json").then(function(d){
    DATA=d; Z.setMeta({updated:d.generated_at});
    // 宏观事件（scripts/industry.py → data/macro_events.json）并入同一个日历
    return Z.load("data/macro_events.json").then(function(m){
      var t0=parse(d.today), hi=new Date(t0); hi.setDate(hi.getDate()+120);
      (m.events||[]).forEach(function(e){ var dt=parse(e.date); if(dt<t0||dt>hi) return;
        d.events.push({date:e.date, type:"macro", title:e.title, stock:"", code:"", confidence:e.confidence,
          note:[e.time, e.src].filter(Boolean).join(" · "), days:Math.round((dt-t0)/864e5)}); });
      d.types.macro="宏观";
      d.events.sort(function(a,b){ return a.date<b.date?-1:(a.date>b.date?1:0); });
      d.next7=d.events.filter(function(e){return e.days>=0&&e.days<=7;});
      d.counts7={}; d.next7.forEach(function(e){ d.counts7[e.type]=(d.counts7[e.type]||0)+1; });
    }).catch(function(){}).then(draw);
  })
   .catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });
});
