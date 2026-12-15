/* ZZ工作台 · 公共脚本：顶栏导航、格式化、折线图/柱状图 */
(function(){
  "use strict";
  var RED="#800000", INK="#111", G2="#777", G3="#b5b5b5", G4="#e4e4e4";
  // 一级菜单；有 sub 的在光标移上去（手机上点一下）时展开二级菜单，点一级菜单本身进第一个子页面
  var PAGES=[
    {id:"home", name:"首页", href:"index.html"},
    {id:"score", name:"自选股", href:"score.html"},
    {id:"consensus", name:"Consensus", sub:[
      {id:"revisions", name:"预期修正", href:"revisions.html"}]},
    {id:"flows", name:"资金面", sub:[
      {id:"southbound", name:"港股通", href:"southbound.html"},
      {id:"ccass", name:"CCASS 大户", href:"ccass.html"},
      {id:"etf", name:"ETF 资金", href:"etf.html"},
      {id:"crowding", name:"拥挤度", href:"crowding.html"},
      {id:"f13", name:"13F 机构持仓", href:"13f.html"},
      {id:"funds", name:"基金持仓", href:"funds.html"}]},
    {id:"tech", name:"技术面", sub:[
      {id:"verify", name:"信号验证", href:"verify.html"}]},
    {id:"calendar_top", name:"重要事件日历", sub:[
      {id:"calendar", name:"催化剂与解禁", href:"calendar.html"}]},
    {id:"private", name:"Alpha派", href:"private.html"}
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
        s.values.forEach(function(v,i){ if(!isNum(v)) return; var y=Y(v); add("rect",{x:X(i)-bw/2,y:Math.min(y,y0),width:bw,height:Math.max(0.5,Math.abs(y-y0)),fill:v>=0?s.color:(s.color2||INK)}); });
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
  function moreBtn(open, total, fn){
    var b=el("button",{cls:"more-btn",type:"button"},open?"收起 ▲":"展开更多（共 "+total+" 条）▼");
    b.addEventListener("click",fn); var w=el("div",{cls:"more"}); w.appendChild(b); return w;
  }

  window.ZZ={el:el,f:f,sgn:sgn,cls:cls,sigCls:sigCls,isNum:isNum,header:header,setMeta:setMeta,load:load,foot:foot,
    chart:chart,legend:legend,bars:bars,table:table,span:span,moreBtn:moreBtn,C:{RED:RED,INK:INK,G2:G2,G3:G3,G4:G4}};
})();
