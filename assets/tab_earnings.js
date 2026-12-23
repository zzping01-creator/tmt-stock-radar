/* 「日历与事件」页（calendar.html）的「业绩日历」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 er-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("earnings","er-",function(Z,$,P){
  "use strict";
  var el=Z.el, DATA=null, GROUP="全部", STATUS="全部", MONTH=null, LIST_OPEN=false;
  var WD=["日","一","二","三","四","五","六"];

  Z.foot("数据来源：Alpha派（公告、业绩会日程），同花顺 iFinD（A 股实际与预约披露日期），规则推算（标\"预测\"）。日期仅供跟踪参考，请以公司和交易所公告为准。");

  function parse(s){ var p=s.split("-"); return new Date(+p[0],+p[1]-1,+p[2]); }
  function weekStart(dt){ var x=new Date(dt); var w=(x.getDay()+6)%7; x.setDate(x.getDate()-w); return x; }
  function ymd(x){ return x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0"); }
  function tag(st){ return el("span",{cls:"tag "+(st==="确定"?"fill":(st==="预约"?"red":"pred"))},st); }
  function dayTxt(n){ return n===0?"今天":(n<0?(-n)+" 天前":n+" 天后"); }

  function draw(){
    var d=DATA, today=parse(d.today);
    var dated=d.rows.filter(function(r){ return r.date; });
    // KPI
    var K=$("kpis"); K.innerHTML="";
    function kpi(label,val,sub,color){ var x=el("div",{cls:"kpi"}); x.appendChild(el("span",{cls:"k"},label)); var v=el("span",{cls:"v"},val); if(color) v.style.color=color; x.appendChild(v); x.appendChild(el("span",{cls:"s"},sub)); K.appendChild(x); }
    [[7,"未来 7 天"],[30,"未来 30 天"],[90,"未来 90 天"]].forEach(function(x){
      var a=dated.filter(function(r){return r.days>=0&&r.days<=x[0];});
      var c=a.filter(function(r){return r.status!=="预测";}).length;
      kpi(x[1], String(a.length), "家；其中确定 / 预约 "+c+" 家", x[0]===7&&a.length?"#800000":null);
    });
    var fu=dated.filter(function(r){return r.days>=0;}), f30=fu.filter(function(r){return r.days<=30;});
    P.line("未来 30 天 "+f30.length+" 家公布业绩"+(fu.length?"；最近的是"+fu.slice(0,4).map(function(r){return r.name+"（"+r.date.slice(5)+" "+r.status+"）";}).join("、"):"")+"。");
    kpi("覆盖公司", String(d.rows.length), "确定 "+d.counts["确定"]+" · 预约 "+d.counts["预约"]+" · 预测 "+d.counts["预测"]);

    // 筛选
    function chips(id, label, opts, cur, set){
      var ch=$(id); ch.innerHTML=""; ch.appendChild(document.createTextNode(label));
      opts.forEach(function(o){ var b=el("button",{cls:o[0]===cur?"on":""},o[1]); b.addEventListener("click",function(){ set(o[0]); LIST_OPEN=false; draw(); }); ch.appendChild(b); });
    }
    function cnt(f){ return dated.filter(f).length; }
    chips("chips","分组：",[["全部","全部 "+dated.length]].concat(d.groups.map(function(g){ return [g,g+" "+cnt(function(r){return r.group===g;})]; })),GROUP,function(v){GROUP=v;});
    chips("chips2","状态：",[["全部","全部"],["确定","确定 "+cnt(function(r){return r.status==="确定";})],["预约","预约 "+cnt(function(r){return r.status==="预约";})],["预测","预测 "+cnt(function(r){return r.status==="预测";})]],STATUS,function(v){STATUS=v;});
    var evs=dated.filter(function(r){ return (GROUP==="全部"||r.group===GROUP)&&(STATUS==="全部"||r.status===STATUS); });

    // 列表（按周分组）
    var L=$("list"); L.innerHTML="";
    if(!evs.length) L.appendChild(el("div",{cls:"placeholder"},"暂无"));
    var lastWk=null, thisWk=ymd(weekStart(today)), nx=new Date(weekStart(today)); nx.setDate(nx.getDate()+7); var nextWk=ymd(nx);
    var total=evs.length, shown=(LIST_OPEN||total<=12)?evs:evs.slice(0,10);
    shown.forEach(function(r){
      var dt=parse(r.date), wk=ymd(weekStart(dt));
      if(wk!==lastWk){ L.appendChild(el("div",{cls:"wk"},wk===thisWk?"本周":(wk===nextWk?"下周":(wk.slice(5)+" 当周")))); lastWk=wk; }
      var row=el("div",{cls:"ev"+(r.status==="预测"?" pred":"")+(r.days<=7&&r.status!=="预测"?" soon":"")});
      row.appendChild(el("span",{cls:"d"},r.date.slice(5)+" 周"+WD[dt.getDay()]));
      var tg=el("span"); tg.appendChild(tag(r.status)); row.appendChild(tg);
      var t=el("span",{cls:"t"}); t.appendChild(el("b",null,r.name+(r.status==="预测"?"（预测）":"")));
      t.appendChild(el("span",{cls:"c"},r.code+(r.period?" · "+r.period:"")+" · "+(r.sub||r.group)));
      t.appendChild(el("small",null,r.status==="预测"?r.note:r.src)); row.appendChild(t);
      row.appendChild(el("span",{cls:"cf"},dayTxt(r.days)));
      L.appendChild(row);
    });
    if(total>12) L.appendChild(Z.moreBtn(LIST_OPEN, total, function(){ LIST_OPEN=!LIST_OPEN; draw(); }));

    // 月历：默认显示下一家公司发布的月份
    if(MONTH===null){ var first=evs.filter(function(r){return r.days>=0;})[0]; var fd=first?parse(first.date):today; MONTH=(fd.getFullYear()-today.getFullYear())*12+fd.getMonth()-today.getMonth(); }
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
      var key=ymd(day), its=evs.filter(function(r){return r.date===key;});
      its.slice(0,3).forEach(function(r){ var n=el("span",{cls:"n"+(r.status==="预测"?" p":(r.status==="预约"?" a":""))},r.name); n.title=r.name+" · "+r.status+(r.status==="预测"?"（"+r.note+"）":""); cell.appendChild(n); });
      if(its.length>3){ var m=el("span",{cls:"more"},"+"+(its.length-3)+" 家"); m.title=its.slice(3).map(function(r){return r.name+"（"+r.status+"）";}).join("、"); cell.appendChild(m); }
      G.appendChild(cell);
    }
    var M=$("month"); M.innerHTML=""; M.appendChild(G);

    // 最近已发布
    Z.table($("recent"), [
      {key:"d",label:"发布日",left:true,fmt:function(r){return r.last_date;},sort:function(r){return parse(r.last_date).getTime();}},
      {key:"n",label:"公司",left:true,fmt:function(r){return r.name;}},
      {key:"c",label:"代码",left:true,fmt:function(r){return r.code;}},
      {key:"p",label:"报告期",fmt:function(r){return r.last_period||"—";}},
      {key:"s",label:"来源",left:true,fmt:function(r){return r.last_src||"";}}
    ], d.recent.filter(function(r){ return GROUP==="全部"||r.group===GROUP; }), {sortKey:"d",sortDir:-1});

    var nd=d.rows.filter(function(r){return !r.date;});
    $("nodata").textContent=nd.length?("暂无日期（缺少历史业绩日，等有公告后自动补上）："+nd.map(function(r){return r.name;}).join("、")):"";
  }

  Z.load("data/earnings_calendar.json").then(function(d){
    // 数据每周一更新一次：距今天数按浏览器当天重算，过期的预测日顺延到今天
    var now=new Date(), t0=new Date(now.getFullYear(),now.getMonth(),now.getDate());
    d.today=ymd(t0);
    d.rows.forEach(function(r){ if(!r.date) return; var n=Math.round((parse(r.date)-t0)/864e5); if(n<0&&r.status==="预测"){ r.date=d.today; n=0; } r.days=n; });
    d.rows.sort(function(a,b){ return (a.date||"9999")<(b.date||"9999")?-1:((a.date||"9999")>(b.date||"9999")?1:0); });
    DATA=d; Z.setMeta({updated:d.generated_at}); draw(); })
   .catch(function(e){ $("banners").appendChild(el("div",{cls:"warn"},"数据加载失败："+e.message+"（第一次运行后才会有数据）")); });
});
