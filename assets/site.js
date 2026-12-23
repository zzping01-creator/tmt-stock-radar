/* ZZ工作台 · 公共脚本：顶栏导航、格式化、折线图/柱状图 */
(function(){
  "use strict";
  var RED="#800000", INK="#111", G2="#777", G3="#b5b5b5", G4="#e4e4e4", GREEN="#2f7d55";
  // 辅助色（多条线 / 分组时用），低饱和，和暗红主色搭配
  var PAL=["#800000","#3e5c76","#2a8c82","#b8860b","#7b6d8d","#8a8a8a","#c46a4a","#5b7f3a"];
  // 一级菜单；有 sub 的在光标移上去（手机上点一下）时展开二级菜单，点一级菜单本身进第一个子页面
  var PAGES=[
    {id:"home", name:"首页", href:"index.html"},
    {id:"stock_top", name:"个股", sub:[
      {id:"score", name:"自选股打分", href:"score.html"},
      {id:"us", name:"全球股市", href:"us.html"},
      {id:"views", name:"观点跟踪", href:"views.html"},
      {id:"pairs", name:"配对与相对价值", href:"pairs.html"},
      {id:"short", name:"做空", href:"short.html"}]},
    {id:"earn_top", name:"预期与业绩", sub:[
      {id:"revisions", name:"预期修正", href:"revisions.html"},
      {id:"catalyst", name:"业绩分析", href:"catalyst.html"},
      {id:"calendar", name:"日历与事件", href:"calendar.html"}]},
    {id:"flow_top", name:"资金", sub:[
      {id:"southbound", name:"港股资金", href:"southbound.html"},
      {id:"margin", name:"两融与 ETF", href:"margin.html"},
      {id:"13f", name:"机构持仓", href:"13f.html"},
      {id:"crowding", name:"拥挤度", href:"crowding.html"}]},
    {id:"macro_top", name:"宏观行业", sub:[
      {id:"risk", name:"宏观与风险", href:"risk.html"},
      {id:"ai", name:"AI 行业", href:"ai.html"},
      {id:"internet", name:"互联网", href:"internet.html"}]},
    {id:"more_top", name:"其他", sub:[
      {id:"private", name:"Alpha派", href:"private.html"},
      {id:"verify", name:"信号验证", href:"verify.html"}]}
  ];
  function el(tag, attrs, text){
    var e=document.createElement(tag);
    if(attrs) for(var k in attrs){ if(k==="cls") e.className=attrs[k]; else if(k==="style") e.style.cssText=attrs[k]; else e.setAttribute(k,attrs[k]); }
    if(text!==undefined && text!==null) e.textContent=text;
    return e;
  }
  function isNum(v){ return v!==null && v!==undefined && isFinite(v); }
  function f(v,d){ return isNum(v)? Number(v).toFixed(d===undefined?1:d) : "—"; }
  function sgn(v,d,suf){ if(!isNum(v)) return "—"; var x=Number(v).toFixed(d===undefined?1:d); if(Number(x)===0) x=Number(0).toFixed(d===undefined?1:d); return (Number(v)>0?"+":"")+x+(suf||""); }
  function cls(v){ return !isNum(v)?"na":(v>0?"up":(v<0?"dn":"")); }
  function sigCls(s){ return s==="积极"?"pos":(s==="谨慎"?"cau":"neu"); }

  /* 顶栏：标题 + 导航 + 右侧信息 */
  function header(active, meta){
    var h=el("div",{cls:"zz-head",role:"banner"});
    var inr=el("div",{cls:"in"});
    var t=el("a",{cls:"zz-title",href:"index.html"},"ZZ工作台"); t.style.color=INK; inr.appendChild(t);
    var m=el("div",{cls:"zz-meta",id:"zz-meta"}); inr.appendChild(m);
    h.appendChild(inr);
    var nav=el("nav",{cls:"zz-nav"});
    PAGES.forEach(function(p){
      if(p.sub){
        var isOn=p.sub.some(function(c){return c.id===active;});
        var w=el("div",{cls:"dd"+(isOn?" on":"")});
        var top=el("a",{href:p.sub[0].href,cls:"top"+(isOn?" on":""),"aria-haspopup":"true"},p.name);
        top.appendChild(el("i",{cls:"car"},"▾"));
        var menu=el("div",{cls:"menu"});
        p.sub.forEach(function(c){ menu.appendChild(el("a",{href:c.href,cls:c.id===active?"on":""},c.name)); });
        // 触屏：第一次点只展开菜单，再点才进入
        top.addEventListener("click",function(e){
          if(window.matchMedia("(hover: none)").matches && !w.classList.contains("open")){
            e.preventDefault();
            Array.prototype.forEach.call(nav.querySelectorAll(".dd.open"),function(x){x.classList.remove("open");});
            w.classList.add("open");
          }
        });
        w.appendChild(top); w.appendChild(menu); nav.appendChild(w);
        return;
      }
      if(p.soon){
        var s=el("span",{cls:"soon",title:p.soon+"上线"});
        if(p.lock){ s.innerHTML='<svg aria-hidden="true" width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="#999" stroke-width="2" style="vertical-align:-1px;margin-right:4px"><rect x="5" y="11" width="14" height="10"></rect><path d="M8 11V7a4 4 0 0 1 8 0v4"></path></svg>'; }
        s.appendChild(document.createTextNode(p.name)); s.appendChild(el("small",null,p.soon)); nav.appendChild(s);
      } else {
        nav.appendChild(el("a",{href:p.href,cls:p.id===active?"on":""},p.name));
      }
    });
    h.appendChild(nav);
    document.addEventListener("click",function(e){  // 点菜单以外的地方收起
      if(!e.target.closest || !e.target.closest(".zz-nav .dd")) Array.prototype.forEach.call(nav.querySelectorAll(".dd.open"),function(x){x.classList.remove("open");});
    });
    document.body.insertBefore(h, document.body.firstChild);
    if(meta) setMeta(meta);
  }
  function setMeta(meta){
    var m=document.getElementById("zz-meta"); if(!m) return; m.innerHTML="";
    if(meta.as_of){ var a=el("span"); a.appendChild(document.createTextNode("数据截至 ")); a.appendChild(el("b",{cls:"num"},meta.as_of)); m.appendChild(a); }
    if(meta.updated){ m.appendChild(el("span",null,"更新 "+meta.updated+" HKT")); }
    if(meta.extra){ m.appendChild(el("span",null,meta.extra)); }
  }
  function load(path){
    return fetch(path+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(path+" HTTP "+r.status); return r.json(); });
  }
  function foot(text){
    var main=document.querySelector(".zz-main")||document.body;
    main.appendChild(el("footer",{cls:"zz-foot"},text||"数据来源：Yahoo Finance、东方财富、港交所披露易。模型与统计为机械计算，仅供个人跟踪参考，不构成投资建议或研究评级。"));
  }

  /* 折线图 / 柱状图（SVG，无外部依赖） */
  var tip=null;
  function getTip(){ if(!tip){ tip=el("div",{cls:"tip"}); document.body.appendChild(tip);} return tip; }
  function fmtAxis(v,opt){
    if(opt.unit==="%") return v.toFixed(2)+"%";
    if(opt.unit==="score") return v.toFixed(0);
    if(opt.unit==="yi") return v.toFixed(Math.abs(v)>=100?0:1);
    return Math.abs(v)>=1000? v.toFixed(0) : (Math.abs(v)>=100? v.toFixed(1): v.toFixed(2));
  }
  function chart(box, dates, series, opt){
    opt=opt||{}; box.innerHTML="";
    var W=Math.max(220, box.clientWidth||300), H=opt.h||150, pl=4, pr=48, pt=6, pb=16;
    var all=[]; series.forEach(function(s){ (s.values||[]).forEach(function(v){ if(isNum(v)) all.push(v); }); });
    if(!all.length || dates.length<2){ box.appendChild(el("div",{cls:"empty"},opt.emptyText||"暂无数据")); return; }
    var mn=Math.min.apply(null,all), mx=Math.max.apply(null,all);
    if(opt.min!==undefined) mn=Math.min(mn,opt.min); if(opt.max!==undefined) mx=Math.max(mx,opt.max);
    if(series.some(function(s){return s.type==="bar";})){ mn=Math.min(mn,0); mx=Math.max(mx,0); }  // 柱状图从 0 画起
    if(mx===mn){ mx+=1; mn-=1; } var pad=(mx-mn)*0.06; mn-=pad; mx+=pad;
    var n=dates.length;
    function X(i){ return pl+(W-pl-pr)*i/(n-1); } function Y(v){ return pt+(H-pt-pb)*(1-(v-mn)/(mx-mn)); }
    var NS="http://www.w3.org/2000/svg", svg=document.createElementNS(NS,"svg");
    svg.setAttribute("viewBox","0 0 "+W+" "+H); svg.setAttribute("height",H);
    function add(tag,a){ var e=document.createElementNS(NS,tag); for(var k in a) e.setAttribute(k,a[k]); svg.appendChild(e); return e; }
    for(var g=0; g<=3; g++){ var v=mn+(mx-mn)*g/3, y=Y(v); add("line",{x1:pl,x2:W-pr,y1:y,y2:y,stroke:G4,"stroke-width":1}); var tx=add("text",{x:W-pr+4,y:y+3,"font-size":10,fill:G2}); tx.textContent=fmtAxis(v,opt); }
    (opt.refs||[]).forEach(function(r){ var y=Y(r); add("line",{x1:pl,x2:W-pr,y1:y,y2:y,stroke:G3,"stroke-width":1,"stroke-dasharray":"3,3"}); });
    var t0=add("text",{x:pl,y:H-3,"font-size":10,fill:G2}); t0.textContent=dates[0];
    var t1=add("text",{x:W-pr,y:H-3,"font-size":10,fill:G2,"text-anchor":"end"}); t1.textContent=dates[n-1];
    series.forEach(function(s){
      if(s.type==="bar"){
        var bw=Math.max(1,(W-pl-pr)/n*0.7), y0=Y(0);
        s.values.forEach(function(v,i){ if(!isNum(v)) return; var y=Y(v); add("rect",{x:X(i)-bw/2,y:Math.min(y,y0),width:bw,height:Math.max(0.5,Math.abs(y-y0)),fill:v>=0?s.color:(s.color2||GREEN)}); });
        return;
      }
      var d="", pen=false;
      s.values.forEach(function(v,i){ if(!isNum(v)){ pen=false; return; } d+=(pen?"L":"M")+X(i).toFixed(1)+","+Y(v).toFixed(1); pen=true; });
      add("path",{d:d,fill:"none",stroke:s.color,"stroke-width":s.width||1.4,"stroke-dasharray":s.dash||""});
    });
    var cross=add("line",{y1:pt,y2:H-pb,stroke:INK,"stroke-width":1,visibility:"hidden"});
    var hit=add("rect",{x:pl,y:pt,width:W-pl-pr,height:H-pt-pb,fill:"transparent"});
    function move(ev){
      var r=svg.getBoundingClientRect(), sx=(ev.clientX-r.left)*W/r.width;
      var i=Math.round((sx-pl)/(W-pl-pr)*(n-1)); i=Math.max(0,Math.min(n-1,i));
      cross.setAttribute("x1",X(i)); cross.setAttribute("x2",X(i)); cross.setAttribute("visibility","visible");
      var lines=[dates[i]]; series.forEach(function(s){ var v=s.values[i]; if(isNum(v)) lines.push(s.label+" "+fmtAxis(v,opt)); });
      var tp=getTip(); tp.textContent=lines.join("  ·  "); tp.style.display="block";
      var x=ev.clientX+12; if(x+tp.offsetWidth>window.innerWidth-6) x=ev.clientX-tp.offsetWidth-12; tp.style.left=x+"px"; tp.style.top=(ev.clientY-30)+"px";
    }
    function out(){ cross.setAttribute("visibility","hidden"); getTip().style.display="none"; }
    hit.addEventListener("mousemove",move); hit.addEventListener("mouseleave",out);
    hit.addEventListener("touchstart",function(e){ move(e.touches[0]); },{passive:true});
    hit.addEventListener("touchmove",function(e){ move(e.touches[0]); },{passive:true});
    hit.addEventListener("touchend",out);
    box.appendChild(svg);
  }
  function legend(items){
    var d=el("div",{cls:"lg"});
    items.forEach(function(it){ var s=el("span"); var m=el("em"); m.style.background=it[1]; if(it[2]){ m.style.background="none"; m.style.borderTop="2px dashed "+it[1]; m.style.height="0"; } s.appendChild(m); s.appendChild(document.createTextNode(it[0])); d.appendChild(s); });
    return d;
  }
  /* 横向条形列表：items=[{name, value}]，正值暗红、负值黑色 */
  function bars(box, items, fmt){
    box.innerHTML=""; box.classList.add("bl");
    var mx=0; items.forEach(function(x){ if(isNum(x.value)) mx=Math.max(mx,Math.abs(x.value)); }); if(!mx) mx=1;
    var lastPos=null;
    items.forEach(function(x){
      if(x.sep){ box.appendChild(el("div",{cls:"sep"})); return; }
      var r=el("div",{cls:"r"}); var n=el("span",{title:x.name},x.name); if(x.bold) n.style.fontWeight="700"; r.appendChild(n);
      var b=el("span",{cls:"b"}); var i=el("i",{cls:x.value<0?"k":""}); i.style.width=(Math.abs(x.value||0)/mx*100).toFixed(1)+"%"; b.appendChild(i); r.appendChild(b);
      r.appendChild(el("span",{cls:"num "+cls(x.value),style:"text-align:right"},fmt?fmt(x.value):sgn(x.value)));
      box.appendChild(r);
    });
  }
  /* 可排序表格：cols=[{key,label,cls,fmt(row)->node|string,sort(row)->value,left}] */
  function table(box, cols, rows, opt){
    // 默认只显示前 10 行，点"展开"看全部；opt.limit=0 表示不折叠
    opt=opt||{}; var state={key:opt.sortKey||null, dir:opt.sortDir||-1, open:false};
    var LIM=(opt.limit===undefined)?10:opt.limit;
    function draw(){
      box.innerHTML=""; var t=el("table",{cls:"t"}); var th=el("thead"); var tr=el("tr");
      cols.forEach(function(c){
        var h=el("th",{cls:(c.left?"l ":"")+(c.sort?"sort":"")},c.label+(state.key===c.key?(state.dir>0?" ▲":" ▼"):""));
        if(c.title) h.title=c.title;
        if(c.sort) h.addEventListener("click",function(){ if(state.key===c.key) state.dir=-state.dir; else { state.key=c.key; state.dir=-1; } draw(); });
        tr.appendChild(h);
      });
      th.appendChild(tr); t.appendChild(th);
      var rs=rows.slice();
      if(state.key){ var col=cols.filter(function(c){return c.key===state.key;})[0];
        rs.sort(function(a,b){ var x=col.sort(a), y=col.sort(b); var nx=!isNum(x), ny=!isNum(y); if(nx&&ny) return 0; if(nx) return 1; if(ny) return -1; return (x-y)*state.dir; }); }
      var tb=el("tbody"), total=rs.length;
      if(LIM && !state.open && total>LIM+2) rs=rs.slice(0,LIM);
      rs.forEach(function(r){
        var row=el("tr"); if(opt.onClick){ row.style.cursor="pointer"; row.addEventListener("click",function(){ opt.onClick(r,row); }); }
        if(opt.selected && opt.selected(r)) row.className="sel";
        cols.forEach(function(c){ var td=el("td",{cls:(c.left?"l ":"")+(c.cls||"")}); var v=c.fmt(r); if(v instanceof Node) td.appendChild(v); else td.textContent=v; row.appendChild(td); });
        tb.appendChild(row);
      });
      t.appendChild(tb); box.innerHTML=""; var w=el("div",{cls:"tw"}); w.appendChild(t); box.appendChild(w);
      if(LIM && total>LIM+2) box.appendChild(moreBtn(state.open, total, function(){ state.open=!state.open; draw(); if(!state.open) box.scrollIntoView({block:"nearest"}); }));
    }
    draw(); return {redraw:draw};
  }
  function span(text, c){ return el("span",{cls:c||""},text); }

  /* ===== 颜色刻度：绿（低）→ 浅灰（中）→ 红（高） ===== */
  function mix(a,b,t){ return [0,1,2].map(function(i){ return Math.round(a[i]+(b[i]-a[i])*t); }); }
  var C_LO=[47,125,85], C_MID=[243,243,243], C_HI=[150,20,20];
  function heatColor(v, lo, mid, hi){
    if(!isNum(v)) return null;
    var c;
    if(v>=mid){ var t=hi>mid?Math.min(1,(v-mid)/(hi-mid)):0; c=mix(C_MID,C_HI,Math.pow(t,1.35)); }
    else { var t2=mid>lo?Math.min(1,(mid-v)/(mid-lo)):0; c=mix(C_MID,C_LO,Math.pow(t2,1.35)); }
    return c;
  }
  function rgb(c){ return "rgb("+c.join(",")+")"; }
  function ink(c){ return (c[0]*0.299+c[1]*0.587+c[2]*0.114)<140?"#fff":"#222"; }

  /* 浮动提示（热力图 / 象限图共用；手机上点一下显示） */
  var TIP=null;
  function showTip(e, html){
    if(!TIP){ TIP=el("div",{cls:"zz-tip"}); document.body.appendChild(TIP); document.addEventListener("scroll",function(){ TIP.style.display="none"; },true); }
    TIP.innerHTML=html; TIP.style.display="block";
    var x=(e.touches?e.touches[0].clientX:e.clientX), y=(e.touches?e.touches[0].clientY:e.clientY);
    var w=TIP.offsetWidth, h=TIP.offsetHeight;
    TIP.style.left=Math.max(6,Math.min(window.innerWidth-w-6,x+12))+"px"; TIP.style.top=Math.max(6,(y+h+16>window.innerHeight)?y-h-10:y+14)+"px";
  }
  function hideTip(){ if(TIP) TIP.style.display="none"; }
  function esc(t){ return String(t).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];}); }

  /* 热力图（HTML 表格）：
     opt={rows:[名称], cols:[列名], data:[[值]], lo, mid, hi, fmt(v), showVal, colEvery, limit, rowNote:[...], onClick(ri,ci),
          tipFmt(ri,ci,v), legend:[左文字,右文字], cellW} */
  function heatmap(box, opt){
    box.innerHTML="";
    var state={open:false};
    function draw(){
      box.innerHTML="";
      var nR=opt.rows.length, LIM=opt.limit===undefined?20:opt.limit, fold=LIM&&!state.open&&nR>LIM+3;
      var w=el("div",{cls:"hm-wrap"}), t=el("table",{cls:"hm"}), th=el("thead"), tr=el("tr");
      tr.appendChild(el("th",{cls:"rl"},opt.corner||""));
      var every=opt.colEvery||1;
      opt.cols.forEach(function(c,ci){ var h=el("th",{cls:"cl"+(opt.wrapHead?" wh":"")},(ci%every===0||ci===opt.cols.length-1)?c:""); h.title=c; if(opt.cellW) h.style.minWidth=opt.cellW+"px"; tr.appendChild(h); });
      th.appendChild(tr); t.appendChild(th);
      var tb=el("tbody");
      opt.rows.forEach(function(rn,ri){
        if(fold && ri>=LIM) return;
        var row=el("tr"); var lab=el("td",{cls:"rl"},rn); if(opt.rowNote&&opt.rowNote[ri]) lab.appendChild(el("small",null,opt.rowNote[ri])); row.appendChild(lab);
        opt.cols.forEach(function(cn,ci){
          var v=(opt.data[ri]||[])[ci], c=heatColor(v,opt.lo,opt.mid,opt.hi);
          var td=el("td",{cls:"c"});
          if(c){ td.style.background=rgb(c); td.style.color=ink(c); }
          if(opt.showVal && isNum(v)) td.textContent=opt.fmt?opt.fmt(v):f(v,1);
          if(opt.cellW) td.style.minWidth=opt.cellW+"px";
          var html="<b>"+esc(rn)+"</b> · "+esc(cn)+"<br>"+(opt.tipFmt?opt.tipFmt(ri,ci,v):(isNum(v)?(opt.fmt?opt.fmt(v):f(v,2)):"无数据"));
          td.addEventListener("mousemove",function(e){ showTip(e,html); }); td.addEventListener("mouseleave",hideTip);
          td.addEventListener("click",function(e){ showTip(e,html); if(opt.onClick) opt.onClick(ri,ci); });
          row.appendChild(td);
        });
        tb.appendChild(row);
      });
      t.appendChild(tb); w.appendChild(t); box.appendChild(w);
      var lg=el("div",{cls:"hm-lg"});
      lg.appendChild(el("span",null,(opt.legend||[])[0]||(opt.fmt?opt.fmt(opt.lo):f(opt.lo,1))));
      var bar=el("i"); bar.style.background="linear-gradient(90deg,"+rgb(C_LO)+","+rgb(C_MID)+","+rgb(C_HI)+")"; lg.appendChild(bar);
      lg.appendChild(el("span",null,(opt.legend||[])[1]||(opt.fmt?opt.fmt(opt.hi):f(opt.hi,1))));
      box.appendChild(lg);
      if(fold || (LIM && state.open && nR>LIM+3)) box.appendChild(moreBtn(state.open, nR, function(){ state.open=!state.open; draw(); }));
    }
    draw();
  }

  /* 迷你图：values 数组 → SVG；opt={w,h,type:"bar"|"line"} 柱状按正负着红/绿 */
  function spark(values, opt){
    opt=opt||{}; var W=opt.w||120, H=opt.h||22, NS="http://www.w3.org/2000/svg", svg=document.createElementNS(NS,"svg");
    svg.setAttribute("width",W); svg.setAttribute("height",H); svg.setAttribute("viewBox","0 0 "+W+" "+H); svg.style.verticalAlign="middle";
    var v=(values||[]).map(function(x){return isNum(x)?x:null;}), mx=0; v.forEach(function(x){ if(x!==null) mx=Math.max(mx,Math.abs(x)); }); mx=mx||1;
    function add(tag,a){ var n=document.createElementNS(NS,tag); for(var k in a) n.setAttribute(k,a[k]); svg.appendChild(n); return n; }
    var mid=H/2, bw=W/Math.max(1,v.length);
    add("line",{x1:0,x2:W,y1:mid,y2:mid,stroke:G4});
    v.forEach(function(x,i){ if(x===null) return; var h=Math.max(1,Math.abs(x)/mx*(H/2-1)); add("rect",{x:i*bw+0.5,width:Math.max(1,bw-1),y:x>=0?mid-h:mid,height:h,fill:x>=0?RED:GREEN,opacity:0.85}); });
    return svg;
  }
  /* 按 size 个交易日合并为一段（从最新往前切），返回 {cols, data}；cols 标签为每段的起止日期 */
  function bucket(dates, rows, size){
    var n=dates.length, idx=[]; for(var e=n; e>0; e-=size) idx.unshift([Math.max(0,e-size), e]);
    var cols=idx.map(function(r){ var a=dates[r[0]].slice(5), b=dates[r[1]-1].slice(5); return a===b?a:a+"~"+b; });
    var data=rows.map(function(vals){ return idx.map(function(r){ var s=0, any=false; for(var i=r[0];i<r[1];i++){ if(isNum(vals[i])){ s+=vals[i]; any=true; } } return any?s:null; }); });
    return {cols:cols, data:data};
  }

  /* 象限图（SVG 散点）：
     pts=[{x,y,label,id,size,group,stroke}]（stroke：给点加深色描边，如标记拥挤）；opt={xLabel,yLabel,xMid,yMid,xFmt,yFmt,quads:[右上,左上,左下,右下],h,onClick(p),labelN,colorBy:"quad"|"group",groups:{名:色}} */
  function quadrant(box, pts, opt){
    box.innerHTML=""; opt=opt||{};
    pts=pts.filter(function(p){ return isNum(p.x)&&isNum(p.y); });
    if(!pts.length){ box.appendChild(el("div",{cls:"empty"},"暂无数据")); return; }
    var W=Math.max(300, box.clientWidth||600), H=opt.h||Math.min(460, Math.max(300, W*0.6)), pl=46, pr=14, pt=14, pb=36;
    var xm=isNum(opt.xMid)?opt.xMid:0, ym=isNum(opt.yMid)?opt.yMid:0;
    var xs=pts.map(function(p){return p.x;}).concat([xm]), ys=pts.map(function(p){return p.y;}).concat([ym]);
    function rng(a,lo,hi){ var mn=Math.min.apply(null,a), mx=Math.max.apply(null,a); if(isNum(lo)) mn=Math.min(mn,lo); if(isNum(hi)) mx=Math.max(mx,hi); var pad=(mx-mn)*0.08||1; return [mn-pad,mx+pad]; }
    var rx=rng(xs,opt.xMin,opt.xMax), ry=rng(ys,opt.yMin,opt.yMax);
    if(isNum(opt.xMin)&&opt.xClamp) rx[0]=opt.xMin; if(isNum(opt.xMax)&&opt.xClamp) rx[1]=opt.xMax;
    if(isNum(opt.yMin)&&opt.yClamp) ry[0]=opt.yMin; if(isNum(opt.yMax)&&opt.yClamp) ry[1]=opt.yMax;
    function X(v){ return pl+(v-rx[0])/(rx[1]-rx[0])*(W-pl-pr); } function Y(v){ var t=(v-ry[0])/(ry[1]-ry[0]); return pt+(opt.yInvert?t:1-t)*(H-pt-pb); }
    var NS="http://www.w3.org/2000/svg", svg=document.createElementNS(NS,"svg");
    svg.setAttribute("viewBox","0 0 "+W+" "+H); svg.setAttribute("width","100%"); svg.setAttribute("height",H); svg.style.display="block";
    function add(tag,a,txt){ var n=document.createElementNS(NS,tag); for(var k in a) n.setAttribute(k,a[k]); if(txt!==undefined) n.textContent=txt; svg.appendChild(n); return n; }
    var qx=X(xm), qy=Y(ym);
    var QC=["rgba(128,0,0,0.06)","rgba(62,92,118,0.06)","rgba(47,125,85,0.07)","rgba(184,134,11,0.07)"];
    add("rect",{x:qx,y:pt,width:W-pr-qx,height:qy-pt,fill:QC[0]}); add("rect",{x:pl,y:pt,width:qx-pl,height:qy-pt,fill:QC[1]});
    add("rect",{x:pl,y:qy,width:qx-pl,height:H-pb-qy,fill:QC[2]}); add("rect",{x:qx,y:qy,width:W-pr-qx,height:H-pb-qy,fill:QC[3]});
    add("line",{x1:qx,x2:qx,y1:pt,y2:H-pb,stroke:G3,"stroke-dasharray":"4,3"}); add("line",{x1:pl,x2:W-pr,y1:qy,y2:qy,stroke:G3,"stroke-dasharray":"4,3"});
    add("rect",{x:pl,y:pt,width:W-pl-pr,height:H-pt-pb,fill:"none",stroke:G4});
    var q=opt.quads||[];
    var QT=[RED,"#3e5c76",GREEN,"#9a7209"];
    if(q[0]) add("text",{x:W-pr-6,y:pt+14,"text-anchor":"end","font-size":11,fill:QT[0],"font-weight":700},q[0]);
    if(q[1]) add("text",{x:pl+6,y:pt+14,"font-size":11,fill:QT[1],"font-weight":700},q[1]);
    if(q[2]) add("text",{x:pl+6,y:H-pb-6,"font-size":11,fill:QT[2],"font-weight":700},q[2]);
    if(q[3]) add("text",{x:W-pr-6,y:H-pb-6,"text-anchor":"end","font-size":11,fill:QT[3],"font-weight":700},q[3]);
    // 坐标轴刻度
    // 刻度：两端 + 分界线（分界线离两端太近就不标，避免重叠）
    function ticks(r,m){ var a=[r[0]], s=r[1]-r[0]; if(m>r[0]+s*0.08&&m<r[1]-s*0.08) a.push(m); a.push(r[1]); return a; }
    ticks(rx,xm).forEach(function(v){ add("text",{x:X(v),y:H-pb+14,"text-anchor":"middle","font-size":10,fill:G2},opt.xFmt?opt.xFmt(v):f(v,0)); });
    ticks(ry,ym).forEach(function(v){ add("text",{x:pl-4,y:Y(v)+3,"text-anchor":"end","font-size":10,fill:G2},opt.yFmt?opt.yFmt(v):f(v,0)); });
    add("text",{x:(pl+W-pr)/2,y:H-4,"text-anchor":"middle","font-size":11,fill:G2},(opt.xLabel||"")+" →");
    var yl=add("text",{x:12,y:(pt+H-pb)/2,"text-anchor":"middle","font-size":11,fill:G2,transform:"rotate(-90 12 "+((pt+H-pb)/2)+")"},(opt.yLabel||"")+" →");
    function qcol(p){ if(p.fill) return p.fill; if(opt.colorBy==="group"&&opt.groups) return opt.groups[p.group]||G2; var r=p.x>=xm, u=opt.yInvert?p.y<=ym:p.y>=ym; return r&&u?QT[0]:(!r&&u?QT[1]:(!r&&!u?QT[2]:QT[3])); }
    // 先画点（全部可悬停），再按"离中心越远越优先"放标签：依次尝试 右 / 左 / 上 / 下，避开其他标签和点
    var dx=(rx[1]-rx[0])||1, dy=(ry[1]-ry[0])||1;
    var order=pts.map(function(p,i){ return {i:i,d:Math.abs(p.x-xm)/dx+Math.abs(p.y-ym)/dy}; }).sort(function(a,b){return b.d-a.d;});
    var N=isNum(opt.labelN)?opt.labelN:pts.length;
    var P=pts.map(function(p){ return {cx:X(p.x), cy:Y(p.y), r:p.size||5}; });
    pts.forEach(function(p,i){
      var cx=P[i].cx, cy=P[i].cy, r=P[i].r, col=qcol(p);
      var c=add("circle",{cx:cx,cy:cy,r:p.stroke?r+0.5:r,fill:col,"fill-opacity":0.85,stroke:p.stroke||(p.fill?"#8a8a8a":"#fff"),"stroke-width":p.stroke?2:(p.fill?0.8:1)});
      c.style.cursor="pointer";
      var html="<b>"+esc(p.label)+"</b><br>"+esc(opt.xName||opt.xLabel||"x")+"："+(opt.xFmt?opt.xFmt(p.x):f(p.x,1))+"<br>"+esc(opt.yName||opt.yLabel||"y")+"："+(opt.yFmt?opt.yFmt(p.y):f(p.y,1))+(p.note?"<br>"+esc(p.note):"");
      c.addEventListener("mousemove",function(e){ showTip(e,html); }); c.addEventListener("mouseleave",hideTip);
      c.addEventListener("click",function(e){ showTip(e,html); if(opt.onClick) opt.onClick(p); });
    });
    function tw(t){ var w=0; String(t).split("").forEach(function(ch){ w+=ch.charCodeAt(0)>255?11:6.4; }); return w; }
    var boxes=P.map(function(q){ return [q.cx-q.r,q.cy-q.r,q.cx+q.r,q.cy+q.r]; });
    // 四角的象限名称也当作障碍
    if(q[0]) boxes.push([W-pr-6-tw(q[0]),pt+2,W-pr,pt+18]); if(q[1]) boxes.push([pl,pt+2,pl+6+tw(q[1]),pt+18]);
    if(q[2]) boxes.push([pl,H-pb-18,pl+6+tw(q[2]),H-pb]); if(q[3]) boxes.push([W-pr-6-tw(q[3]),H-pb-18,W-pr,H-pb]);
    function clash(bx,self){ if(bx[0]<pl+1||bx[2]>W-pr-1||bx[1]<pt+1||bx[3]>H-pb-1) return true;
      for(var k=0;k<boxes.length;k++){ if(k===self) continue; var o=boxes[k]; if(bx[0]<o[2]&&bx[2]>o[0]&&bx[1]<o[3]&&bx[3]>o[1]) return true; } return false; }
    var labelsG=document.createElementNS(NS,"g"); labelsG.setAttribute("pointer-events","none");
    order.slice(0,N).forEach(function(o){
      var p=pts[o.i], q=P[o.i], w=tw(p.label), h=12, g=3;
      var cand=[[q.cx+q.r+g, q.cy-h/2],[q.cx-q.r-g-w, q.cy-h/2],[q.cx-w/2, q.cy-q.r-g-h],[q.cx-w/2, q.cy+q.r+g]];
      for(var j=0;j<cand.length;j++){ var bx=[cand[j][0],cand[j][1],cand[j][0]+w,cand[j][1]+h];
        if(!clash(bx,o.i)){ var t=document.createElementNS(NS,"text"); t.setAttribute("x",bx[0]); t.setAttribute("y",bx[1]+h-2); t.setAttribute("font-size",11); t.setAttribute("fill","#333");
          t.setAttribute("paint-order","stroke"); t.setAttribute("stroke","#fff"); t.setAttribute("stroke-width","3"); t.textContent=p.label; labelsG.appendChild(t); boxes.push(bx); break; } }
    });
    svg.appendChild(labelsG);
    box.appendChild(svg);
  }

  /* 色块（按分组排列的小方块，如板块涨跌）：groups=[{name, items:[{label,value,id,note}]}]；opt={lo,mid,hi,fmt,onClick} */
  function tiles(box, groups, opt){
    box.innerHTML=""; var w=el("div",{cls:"tl-wrap"+(opt.rows?" rows":"")});
    groups.forEach(function(g){
      var gb=el("div",{cls:"tl-g"}), hd=el("div",{cls:"tl-h"},g.name);
      if(g.note){ var nt=el("small",null,g.note); if(isNum(g.avg)) nt.style.color=g.avg>0?RED:(g.avg<0?GREEN:G2); hd.appendChild(nt); }
      gb.appendChild(hd);
      var body=el("div",{cls:"tl-b"});
      g.items.forEach(function(it){
        var c=heatColor(it.value,opt.lo,opt.mid,opt.hi)||C_MID, t=el("div",{cls:"tl"});
        t.style.background=rgb(c); t.style.color=ink(c);
        t.appendChild(el("b",null,it.label)); t.appendChild(el("span",null,isNum(it.value)?(opt.fmt?opt.fmt(it.value):f(it.value,1)):"—"));
        var html="<b>"+esc(it.label)+"</b><br>"+(opt.tipLabel||"")+(isNum(it.value)?(opt.fmt?opt.fmt(it.value):f(it.value,2)):"—")+(it.note?"<br>"+esc(it.note):"");
        t.addEventListener("mousemove",function(e){ showTip(e,html); }); t.addEventListener("mouseleave",hideTip);
        t.addEventListener("click",function(e){ showTip(e,html); if(opt.onClick) opt.onClick(it); });
        body.appendChild(t);
      });
      gb.appendChild(body); w.appendChild(gb);
    });
    box.appendChild(w);
    var lg=el("div",{cls:"hm-lg"}); lg.appendChild(el("span",null,opt.fmt?opt.fmt(opt.lo):f(opt.lo,1)));
    var bar=el("i"); bar.style.background="linear-gradient(90deg,"+rgb(C_LO)+","+rgb(C_MID)+","+rgb(C_HI)+")"; lg.appendChild(bar);
    lg.appendChild(el("span",null,opt.fmt?opt.fmt(opt.hi):f(opt.hi,1))); box.appendChild(lg);
  }
  /* 方块地图（squarified treemap）：groups=[{name, note, items:[{label,sub,value,size,id,note}]}]
     方块面积 ∝ size（如市值），颜色按 value（lo/mid/hi，同 tiles）；opt={h,lo,mid,hi,fmt,onClick,tipLabel} */
  function squarify(items, x, y, w, h){
    // items: [{v (面积权重), ...}] → 每项加 {x,y,w,h}
    var out=[], tot=0; items.forEach(function(it){ tot+=it.v; }); if(!tot||w<=0||h<=0) return out;
    var sc=w*h/tot, rest=items.map(function(it){ return {it:it, a:it.v*sc}; });
    function worst(row, side){ var s=0, mx=0, mn=Infinity; row.forEach(function(r){ s+=r.a; mx=Math.max(mx,r.a); mn=Math.min(mn,r.a); }); return Math.max(side*side*mx/(s*s), s*s/(side*side*mn)); }
    while(rest.length){
      var side=Math.min(w,h), row=[rest[0]], i=1;
      while(i<rest.length && worst(row.concat([rest[i]]),side)<=worst(row,side)){ row.push(rest[i]); i++; }
      var s=0; row.forEach(function(r){ s+=r.a; });
      if(w>=h){ var cw=s/h, cy=y; row.forEach(function(r){ var rh=r.a/cw; r.it.x=x; r.it.y=cy; r.it.w=cw; r.it.h=rh; cy+=rh; out.push(r.it); }); x+=cw; w-=cw; }
      else { var ch=s/w, cx=x; row.forEach(function(r){ var rw=r.a/ch; r.it.x=cx; r.it.y=y; r.it.w=rw; r.it.h=ch; cx+=rw; out.push(r.it); }); y+=ch; h-=ch; }
      rest=rest.slice(i);
    }
    return out;
  }
  function treemap(box, groups, opt){
    opt=opt||{}; box.innerHTML="";
    var W=Math.max(300, box.clientWidth||900), H=opt.h||Math.round(Math.min(620, Math.max(380, W*0.5)));
    var wrap=el("div",{cls:"tm"}); wrap.style.cssText="position:relative;width:100%;height:"+H+"px";
    var gs=groups.map(function(g){ var v=0; g.items.forEach(function(it){ v+=Math.max(it.size||0,0); }); return {g:g, v:v}; }).filter(function(x){ return x.v>0; }).sort(function(a,b){ return b.v-a.v; });
    squarify(gs,0,0,W,H).forEach(function(G){
      var gb=el("div",{cls:"tm-g"}); gb.style.cssText="position:absolute;left:"+(G.x/W*100)+"%;top:"+G.y+"px;width:"+(G.w/W*100)+"%;height:"+G.h+"px";
      var hd=el("div",{cls:"tm-h"}); hd.appendChild(el("b",null,G.g.name)); if(G.g.note){ var nt=el("span",null," "+G.g.note); if(isNum(G.g.avg)) nt.style.color=G.g.avg>0?"#ffd5d5":(G.g.avg<0?"#cde8d9":"#ddd"); hd.appendChild(nt); }
      gb.appendChild(hd); wrap.appendChild(gb);
      var top=16, its=G.g.items.filter(function(it){ return (it.size||0)>0; }).map(function(it){ return {v:it.size, it:it}; }).sort(function(a,b){ return b.v-a.v; });
      squarify(its,0,0,G.w,Math.max(1,G.h-top)).forEach(function(R){
        var it=R.it, c=heatColor(it.value,opt.lo,opt.mid,opt.hi)||C_MID, t=el("div",{cls:"tm-c"});
        t.style.cssText="position:absolute;left:"+(R.x/G.w*100)+"%;top:"+(top+R.y)+"px;width:"+(R.w/G.w*100)+"%;height:"+R.h+"px;background:"+rgb(c)+";color:"+ink(c);
        var big=R.w>=46&&R.h>=26;
        if(big){ var fs=Math.max(10,Math.min(18,Math.sqrt(R.w*R.h)/7)); var b=el("b",null,it.label); b.style.fontSize=fs+"px"; t.appendChild(b);
          if(R.h>=40) t.appendChild(el("span",null,isNum(it.value)?(opt.fmt?opt.fmt(it.value):f(it.value,1)):"—")); }
        var html="<b>"+esc(it.label)+"</b>"+(it.sub?" "+esc(it.sub):"")+"<br>"+(opt.tipLabel||"")+(isNum(it.value)?(opt.fmt?opt.fmt(it.value):f(it.value,2)):"—")+(it.note?"<br>"+esc(it.note):"");
        t.addEventListener("mousemove",function(e){ showTip(e,html); }); t.addEventListener("mouseleave",hideTip);
        t.addEventListener("click",function(e){ showTip(e,html); if(opt.onClick) opt.onClick(it); });
        gb.appendChild(t);
      });
    });
    box.appendChild(wrap);
    var lg=el("div",{cls:"hm-lg"}); lg.appendChild(el("span",null,opt.fmt?opt.fmt(opt.lo):f(opt.lo,1)));
    var bar=el("i"); bar.style.background="linear-gradient(90deg,"+rgb(C_LO)+","+rgb(C_MID)+","+rgb(C_HI)+")"; lg.appendChild(bar);
    lg.appendChild(el("span",null,opt.fmt?opt.fmt(opt.hi):f(opt.hi,1))); box.appendChild(lg);
  }
  function moreBtn(open, total, fn){
    var b=el("button",{cls:"more-btn",type:"button"},open?"收起 ▲":"展开更多（共 "+total+" 条）▼");
    b.addEventListener("click",fn); var w=el("div",{cls:"more"}); w.appendChild(b); return w;
  }

  /* 多条序列按日期并集对齐：list=[{d:[...],v:[...]}|null] → {dates, vals:[[...]]}；缺的日期为 null（月度/周度序列混画时用） */
  function align(list){
    var set={}; list.forEach(function(x){ if(x&&x.d) x.d.forEach(function(d){ set[d]=1; }); });
    var dates=Object.keys(set).sort();
    var vals=list.map(function(x){ if(!x||!x.d) return dates.map(function(){return null;}); var m={}; x.d.forEach(function(d,i){ m[d]=x.v[i]; }); return dates.map(function(d){ return m[d]===undefined?null:m[d]; }); });
    return {dates:dates, vals:vals};
  }
  /* 画多条线（数据格式 {d,v}）：items=[[标签, 数据, 颜色, 虚线?, "bar"?]] */
  function lines(box, items, opt){
    items=items.filter(function(it){ return it[1]&&it[1].d&&it[1].d.length; });
    var a=align(items.map(function(it){return it[1];}));
    // 月度和日度混画时，稀疏序列在两点之间连线
    var series=items.map(function(it,i){ var v=a.vals[i].slice(), last=null;
      if(it[4]!=="bar"){ for(var k=0;k<v.length;k++){ if(isNum(v[k])){ if(last!==null&&k-last>1){ for(var j=last+1;j<k;j++) v[j]=v[last]+(v[k]-v[last])*(j-last)/(k-last); } last=k; } } }
      return {label:it[0], values:v, color:it[2]||PAL[i%PAL.length], dash:it[3]?"4,3":"", type:it[4]==="bar"?"bar":undefined}; });
    chart(box, a.dates, series, opt);
  }
  /* 合并页的页内标签：tabs=[{id,name,show(arg, jump)}]，每个标签的内容放在 <div class="tabp" id="tab-<id>">。
     地址 #标签/参数（参数一般是股票代码），可收藏、可后退；开头不是标签名的当作默认（第一个）标签的参数。
     没选中的标签用 .tabp.off 藏起来（仍保留宽度，图表在后台也能按正常宽度画）。
     jump = 从链接带着参数进来（不是点标签切换），页面应滚到该股票的明细。返回 {setArg, refresh} */
  function tabs(bar, list, opt){
    opt=opt||{}; var ids=list.map(function(t){return t.id;}), cur=null, arg=null, byBar=false, W=window.innerWidth;
    bar.className="tabs"; bar.setAttribute("role","tablist"); bar.innerHTML="";
    var links=list.map(function(t){ var a=el("a",{href:"#"+t.id,role:"tab","aria-controls":"tab-"+t.id},t.name);
      a.addEventListener("click",function(e){ if(e.metaKey||e.ctrlKey||e.shiftKey) return; e.preventDefault(); if(t.id!==cur){ byBar=true; location.hash=url(t.id,arg); } });
      bar.appendChild(a); return a; });
    function url(id,a){ return id+(a?"/"+encodeURIComponent(a):""); }
    function parse(){ var h=location.hash.slice(1), i=h.indexOf("/"), id=i<0?h:h.slice(0,i), a=i<0?"":h.slice(i+1);
      if(ids.indexOf(id)<0){ a=h; id=ids[0]; }
      try{ a=decodeURIComponent(a); }catch(e){}
      return [id,a||null]; }
    function show(id,jump){ list.filter(function(t){return t.id===id;})[0].show(arg,!!jump); }
    function go(){ var p=parse(), changed=p[0]!==cur; cur=p[0]; if(p[1]||!changed) arg=p[1];
      list.forEach(function(t,i){ var on=t.id===cur; links[i].className=on?"on":""; links[i].setAttribute("aria-selected",on?"true":"false");
        document.getElementById("tab-"+t.id).classList.toggle("off",!on); });
      show(cur,!!p[1]&&!byBar); byBar=false; }
    window.addEventListener("hashchange",go);
    var tm; window.addEventListener("resize",function(){ if(window.innerWidth===W) return; clearTimeout(tm); tm=setTimeout(function(){ W=window.innerWidth; show(cur); },200); });
    go();
    return { setArg:function(a){ arg=a; if(history.replaceState) history.replaceState(null,"","#"+url(cur,a)); },
      refresh:function(id){ if(id===cur) show(cur); } };
  }
  /* 合并页：每个标签的代码写在 assets/tab_*.js，用 ZZ.page(标签 id, id 前缀, 函数(Z,$,P)) 登记，页面最后调用 ZZ.merge(导航 id, [[标签 id, 名字], …])。
     Z 同 ZZ，但 setMeta / foot 只管本标签；P.line(文字) 写到页首结论；P.pick(代码) 记住选中的股票，换标签时带过去；
     P.arg = 地址里带的代码，P.onArg(代码, jump) 在代码变化时调用（数据读完后再赋值） */
  var PG={};
  function page(id, prefix, fn){ PG[id]={prefix:prefix, fn:fn}; }
  function merge(active, list){
    header(active);
    var cur=null, T=null, ps={}, U=document.getElementById("top");
    function lines(){ var got=list.filter(function(t){ return ps[t[0]].text; }); if(!got.length) return; U.innerHTML="";
      got.forEach(function(t){ var li=el("li"); li.appendChild(el("a",{href:"#"+t[0],style:"font-weight:600"},t[1])); li.appendChild(document.createTextNode("："+ps[t[0]].text)); U.appendChild(li); }); }
    list.forEach(function(t){ var id=t[0], P=ps[id]={root:document.getElementById("tab-"+id), arg:null, onArg:null, meta:null,
      line:function(x){ P.text=x; lines(); }, pick:function(c){ P.arg=c; if(T) T.setArg(c); }}; });
    T=tabs(document.getElementById("tabs"), list.map(function(t){ return {id:t[0], name:t[1], show:function(a,jump){ var P=ps[t[0]]; cur=t[0];
      if(P.meta) setMeta(P.meta);
      if(a&&(a!==P.arg||jump)){ P.arg=a; if(P.onArg) P.onArg(a,jump); } }}; }));
    list.forEach(function(t){ var P=ps[t[0]], z=Object.create(window.ZZ);
      z.setMeta=function(m){ P.meta=m; if(cur===t[0]) setMeta(m); };
      z.foot=function(x){ P.root.appendChild(el("footer",{cls:"zz-foot"},x)); };
      PG[t[0]].fn(z, function(k){ return document.getElementById(PG[t[0]].prefix+k); }, P); });
  }
  /* 单页的页首结论：往 <ul class="sumlist" id=…> 里写几句话，空的跳过 */
  function topline(id, arr){ var U=document.getElementById(id); if(!U) return; U.innerHTML=""; arr.filter(Boolean).forEach(function(x){ U.appendChild(el("li",null,x)); }); }
  /* 口径说明放在页尾、默认折叠：标题是「口径说明」「怎么读」的整段自动收起，各页不用单独写 */
  function foldNotes(){
    Array.prototype.forEach.call(document.querySelectorAll(".zz-main .sec"),function(s){
      var h=s.querySelector(".sec-h h2"); if(!h||["口径说明","怎么读"].indexOf(h.textContent.trim())<0) return;
      var d=el("details",{cls:"method"}); d.appendChild(el("summary",null,h.textContent)); h.parentNode.remove();
      while(s.firstChild) d.appendChild(s.firstChild);
      s.parentNode.replaceChild(d,s); });
  }
  if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",foldNotes); else foldNotes();
  window.ZZ={el:el,f:f,sgn:sgn,cls:cls,sigCls:sigCls,isNum:isNum,header:header,setMeta:setMeta,load:load,foot:foot,
    topline:topline,tabs:tabs,page:page,merge:merge,chart:chart,showTip:showTip,hideTip:hideTip,lines:lines,align:align,legend:legend,bars:bars,table:table,span:span,moreBtn:moreBtn,heatmap:heatmap,quadrant:quadrant,treemap:treemap,spark:spark,bucket:bucket,tiles:tiles,heatColor:heatColor,PAL:PAL,C:{RED:RED,INK:INK,G2:G2,G3:G3,G4:G4,GREEN:GREEN}};
})();
