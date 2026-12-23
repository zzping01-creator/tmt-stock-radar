/* 「宏观与风险」页（risk.html）的「中美宏观」标签。Z = 本标签用的 ZZ，$ = 按 id 取本标签里的元素（页面上的 id 带前缀 mc-），
   P = {root, arg, line(结论), pick(代码), onArg}，见 site.js 的 ZZ.merge */
ZZ.page("macro","mc-",function(Z,$,P){
  "use strict";
  var el=Z.el, RED=Z.C.RED, PC=Z.PAL;
Z.foot("数据来源：FRED（圣路易斯联储）、Yahoo Finance、国家统计局官网（经 akshare）、央行与海关数据（经东方财富）、中债、iFinD（两融）。仅供个人跟踪参考，不构成投资建议。");
  var panes={us:"美国",cn:"中国",x:"跨资产"}, cur=P.arg||"us", DATA=null; if(!panes[cur]) cur="us";
  var tabs=$("tabs"), drawn={};
  function show(k){ cur=k; Object.keys(panes).forEach(function(p){ $("pane-"+p).style.display=p===k?"":"none"; });
    Array.prototype.forEach.call(tabs.children,function(b){ b.className=b.dataset.k===k?"on":""; }); if(DATA&&!drawn[k]){ drawn[k]=1; DRAW[k](DATA); } }
  Object.keys(panes).forEach(function(k){ var b=el("button",{type:"button"},panes[k]); b.dataset.k=k; b.addEventListener("click",function(){show(k); P.pick(k);}); tabs.appendChild(b); });

  function card(box, title, items, opt, note){
    var w=el("div",{cls:"cbox"}); w.appendChild(el("h4",null,title));
    var ok=items.filter(function(it){return it[1]&&it[1].d&&it[1].d.length;});
    if(!ok.length) return;
    w.appendChild(Z.legend(ok.map(function(it,i){ return [it[0], it[2]||PC[i], it[3]]; })));
    var c=el("div",{cls:"chart"}); w.appendChild(c); if(note) w.appendChild(el("div",{cls:"note"},note)); box.appendChild(w);
    Z.lines(c, ok, Object.assign({h:190},opt||{}));
  }
  function readTable(box, rows, src){
    var cols=[
      {key:"name",label:"指标",left:true,fmt:function(r){return r.name;}},
      {key:"v",label:"最新",cls:"num",fmt:function(r){ return Z.isNum(r.v)?String(r.v)+(r.unit||""):"—"; }},
      {key:"date",label:"日期",cls:"num",fmt:function(r){return r.date||"";}},
      {key:"prev",label:"前值",cls:"num",fmt:function(r){ return Z.isNum(r.prev)?String(r.prev):"—"; }},
      {key:"d",label:"较前值",cls:"num",fmt:function(r){ if(!Z.isNum(r.v)||!Z.isNum(r.prev)) return "—"; var d=r.v-r.prev, dg=String(r.v).indexOf(".")<0?0:String(r.v).split(".")[1].length; return Z.span(Z.sgn(d,dg),Z.cls(d)); }},
      {key:"c20",label:"20 日变化",cls:"num",fmt:function(r){ return Z.isNum(r.c20)?Z.span(Z.sgn(r.c20,Math.abs(r.c20)>=10?0:2)+(r.c20u||""),Z.cls(r.c20)):"—"; }}
    ];
    if(src) cols.push({key:"src",label:"来源",fmt:function(r){return r.src||"";}});
    Z.table(box, cols, rows, {limit:0});
  }
  var DRAW={
    us:function(M){
      readTable($("ustbl"), M.us.table||[]);
      var C=M.us.charts||{}, b=$("uscharts");
      card(b,"政策利率与美债收益率，%",[["联邦基金",C.rates.DFF,RED],["2Y",C.rates.DGS2,PC[1]],["10Y",C.rates.DGS10,PC[2]],["10Y 实际",C.rates.DFII10,PC[3],1]],{unit:"%"});
      card(b,"收益率曲线，%",[["10Y−2Y",C.curve.T10Y2Y,RED],["10Y−3M",C.curve.T10Y3M,PC[1]]],{unit:"%",refs:[0]},"小于 0 为倒挂；从深度倒挂转正（陡峭化）历史上常在衰退前后出现。");
      card(b,"通胀同比，%",[["CPI",C.infl.cpi,RED],["核心 CPI",C.infl.core_cpi,PC[1]],["核心 PCE",C.infl.core_pce,PC[2]]],{unit:"%",refs:[2]},"虚线为美联储 2% 目标。");
      card(b,"非农新增（千人，柱）",[["非农新增",C.jobs.payrolls,RED,0,"bar"]],{});
      card(b,"失业率，%",[["失业率",C.jobs.unrate,RED]],{unit:"%"});
      if(C.liq.netliq) card(b,"净流动性，万亿美元",[["净流动性",C.liq.netliq,RED],["美联储总资产",C.liq.walcl,PC[1],1]],{},"净流动性 = 美联储总资产 − 财政部 TGA − 隔夜逆回购；上升通常利好风险资产。");
      else card(b,"财政部 TGA 与隔夜逆回购，万亿美元",[["TGA",C.liq.tga,RED],["隔夜逆回购",C.liq.rrp,PC[1]]],{},"TGA 上升 / 逆回购耗尽都会从市场抽走流动性。美联储总资产需要 FRED 数据，接通后自动显示净流动性。");
      card(b,"信用利差，%",[["高收益债",C.credit.hy,RED],["投资级",C.credit.ig,PC[1]]],{unit:"%"});
    },
    cn:function(M){
      readTable($("cntbl"), M.cn.table||[], true);
      var C=M.cn.charts||{}, b=$("cncharts");
      card(b,"PMI",[["制造业",C.pmi.mfg,RED],["非制造业",C.pmi.non,PC[1]]],{refs:[50]},"50 为荣枯线。");
      card(b,"CPI / PPI 同比，%",[["CPI",C.infl.cpi,RED],["PPI",C.infl.ppi,PC[1]],["CPI−PPI",C.infl.gap,PC[3],1]],{unit:"%",refs:[0]});
      card(b,"M1 / M2 同比，%",[["M1",C.money.m1,RED],["M2",C.money.m2,PC[1]],["M1−M2",C.money.gap,PC[3],1]],{unit:"%",refs:[0]},"M1−M2 回升代表资金活化，历史上领先 A 股盈利与风险偏好 1–2 个季度。");
      card(b,"新增人民币贷款（滚动 12 个月），万亿元",[["12 个月合计",C.credit.loans12,RED]],{},"信用脉冲的简化代理。");
      if(C.credit.tsf_yoy&&C.credit.tsf_yoy.d&&C.credit.tsf_yoy.d.length>1)card(b,"社融存量同比，%",[["社融存量同比",C.credit.tsf_yoy,RED]],{unit:"%"},"人民银行每月金融统计数据报告；2025-10 起逐月积累。");
      if(C.retail) card(b,"社会消费品零售总额同比，%",[["当月",C.retail.m,RED],["累计",C.retail.ytd,PC[1],1]],{unit:"%",refs:[0]});
      if(C.prod) card(b,"工业增加值与服务业生产指数同比，%",[["规上工业增加值",C.prod.ip,RED],["服务业生产指数",C.prod.svc,PC[1]]],{unit:"%",refs:[0]});
      if(C.fai) card(b,"固定资产投资累计同比，%",[["全部",C.fai.fai,RED],["民间",C.fai.private,PC[1]],["房地产开发",C.fai.re,PC[2]]],{unit:"%",refs:[0]},"不含农户；均为年初至今累计。");
      if(C.prop) card(b,"房地产累计同比，%",[["开发投资",C.prop.inv,RED],["新房销售面积",C.prop.area,PC[1]],["新房销售额",C.prop.sales,PC[2]]],{unit:"%",refs:[0]},"年初至今累计。");
      if(C.trade) card(b,"进出口同比（美元计），%",[["出口",C.trade.ex,RED],["进口",C.trade.im,PC[1]]],{unit:"%",refs:[0]});
      if(C.trade) card(b,"贸易顺差，亿美元",[["当月顺差",C.trade.bal,RED,0,"bar"]],{});
      if(C.jobs) card(b,"城镇调查失业率，%",[["全国",C.jobs.u,RED],["16–24 岁",C.jobs.youth,PC[1]]],{unit:"%"},"16–24 岁口径为不含在校生。");
      card(b,"中债收益率，%",[["2Y",C.rates.cn2,PC[1]],["10Y",C.rates.cn10,RED],["30Y",C.rates.cn30,PC[2]]],{unit:"%"});
      card(b,"中美 10Y 利差，%",[["中债10Y − 美债10Y",C.rates.spread,RED]],{unit:"%",refs:[0]},"利差越负，人民币和港股流动性压力越大。");
      card(b,"离岸人民币 USDCNH",[["USDCNH",C.cnh,RED]],{});
      card(b,"A 股两融余额，亿元",[["两融余额",C.margin,RED]],{},"快速上升代表杠杆资金追涨，骤降多为去杠杆。");
    },
    x:function(M){
      Z.table($("atbl"), [
        {key:"name",label:"资产",left:true,fmt:function(r){return r.name;}},
        {key:"v",label:"最新",cls:"num",fmt:function(r){return Z.isNum(r.v)?String(r.v):"—";}},
        {key:"c1",label:"1 日",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.c1,2),Z.cls(r.c1));},sort:function(r){return r.c1;}},
        {key:"c5",label:"5 日",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.c5,2),Z.cls(r.c5));},sort:function(r){return r.c5;}},
        {key:"c20",label:"20 日",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.c20,2),Z.cls(r.c20));},sort:function(r){return r.c20;}},
        {key:"ytd",label:"年初至今",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.ytd,1),Z.cls(r.ytd));},sort:function(r){return r.ytd;}},
        {key:"dd",label:"距一年高点",cls:"num",fmt:function(r){return Z.span(Z.sgn(r.dd,1),Z.cls(r.dd));},sort:function(r){return r.dd;}},
        {key:"spark",label:"近 60 日",fmt:function(r){ var v=r.spark||[], b=v[0]; return Z.spark(v.map(function(x){return Z.isNum(x)&&b?(x/b-1)*100:null;}),{w:120,h:22}); }},
        {key:"date",label:"日期",cls:"num",fmt:function(r){return r.date;}}
      ], M.assets||[], {limit:0});
      var c=M.corr; if(c){ Z.heatmap($("corr"), {rows:c.names, cols:c.names, data:c.m, lo:-1, mid:0, hi:1, showVal:true, wrapHead:true, cellW:58, limit:0, fmt:function(v){return v.toFixed(2);}, legend:["−1 负相关","+1 正相关"]}); }
    }
  };
  Z.load("data/macro.json").then(function(M){
    DATA=M; P.onArg=function(k){ if(panes[k]) show(k); }; Z.setMeta({updated:M.generated_at}); $("dt").textContent="更新 "+M.generated_at;
    function g(r,n){ var x=((M[r]||{}).table||[]).filter(function(t){return t.name===n;})[0]; return x&&Z.isNum(x.v)?x:null; }
    function t(l,x,c){ return x?l+" "+x.v+(x.unit||"")+(c&&Z.isNum(x.prev)?"（前值 "+x.prev+(x.unit||"")+"）":""):""; }
    P.line("美国："+[t("核心 CPI",g("us","核心 CPI 同比"),1),t("失业率",g("us","失业率"),1),t("10Y 美债",g("us","美债 10Y"))].filter(Boolean).join("、")+"；中国："+[t("制造业 PMI",g("cn","制造业 PMI"),1),t("PPI",g("cn","PPI 同比"),1),t("社融存量同比",g("cn","社融存量同比"),1)].filter(Boolean).join("、")+"。");
    show(cur);
  }).catch(function(e){ $("dt").textContent="数据还没生成："+e.message; });
});
