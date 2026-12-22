/* 技术面以周线为主（2026-12-22）：排名表的周线标签、个股页的周线状态 + 周 K 图。
   数据：data/weekly.json（状态、日线时机、关键价位）、data/weekly/<代码>.json（周 OHLCV），由 scripts/weekly.py 生成。
   只展示，不进打分。 */
(function(){
  "use strict";
  var RED="#800000", GREEN="#2f7d55", INK="#111", G2="#777", G3="#b5b5b5", G4="#e4e4e4", UPC="#a33", MA30C="#1f1f1f";
  var ST=null, OHLC={}, RANGE=null, NS="http://www.w3.org/2000/svg";
  var NAME={"1":"上升","0":"震荡","-1":"下降"}, ARW={"1":"↑","0":"→","-1":"↓"}, COL={"1":RED,"0":G2,"-1":GREEN};

  function el(t,cls,txt){ var e=document.createElement(t); if(cls) e.className=cls; if(txt!==undefined&&txt!==null) e.textContent=txt; return e; }
  function isN(v){ return typeof v==="number"&&isFinite(v); }
  function px(v){ return !isN(v)?"—":(Math.abs(v)>=1000?v.toFixed(0):(Math.abs(v)>=100?v.toFixed(1):(Math.abs(v)<2?v.toFixed(3):v.toFixed(2)))); }
  function sg(v,d){ return !isN(v)?"—":(v>0?"+":"")+v.toFixed(d===undefined?1:d)+"%"; }

  var css=el("style"); css.textContent=
    ".wkb{display:inline-block;font-weight:600;font-size:12.5px;white-space:nowrap}.wkb small{display:block;font-weight:400;font-size:11px;color:#777}.wkb small.cf{color:#111;font-weight:600}"+
    ".wk{border:1px solid #b5b5b5;margin:10px 0 12px;padding:10px 12px}.wk-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 12px;margin-bottom:8px}.wk-h b{font-size:15px;color:#800000}.wk-h span{font-size:12px;color:#777}"+
    ".wk-k{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px;background:#e4e4e4;border:1px solid #e4e4e4;margin-bottom:8px}.wk-k div{background:#fff;padding:7px 10px}.wk-k i{display:block;font-style:normal;font-size:11.5px;color:#777}.wk-k b{font-size:17px;font-variant-numeric:tabular-nums}.wk-k small{display:block;font-size:11px;color:#777}"+
    ".wk-t{font-size:12.5px;color:#444;margin:0 0 8px}.wk-t b{color:#111}.wk-b{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:2px 0 4px}.wk-b button{font:inherit;font-size:12px;padding:2px 9px;border:1px solid #b5b5b5;background:#fff;cursor:pointer}.wk-b button.on{background:#800000;border-color:#800000;color:#fff}.wk-b .lg{font-size:11px;color:#777;margin-left:4px}.wk-b .lg em{display:inline-block;width:12px;height:2px;vertical-align:middle;margin:0 3px 0 8px}"+
    ".wk svg{display:block;width:100%}.wk-n{font-size:11.5px;color:#777;margin-top:6px}"+
    "@media (max-width:900px){.wk-k{grid-template-columns:repeat(3,minmax(0,1fr))}}@media (max-width:520px){.wk-k{grid-template-columns:repeat(2,minmax(0,1fr))}}";
  document.head.appendChild(css);

  function load(){
    return fetch("data/weekly.json?ts="+Date.now(),{cache:"no-store"}).then(function(r){ return r.ok?r.json():null; })
      .then(function(j){ ST=j; return j; }).catch(function(){ ST=null; return null; });
  }
  function get(code){ return ST&&ST.stocks?ST.stocks[code]||null:null; }

  /* 排名表里的标签：状态 + 持续周数；日线相反时第二行写明 */
  function badge(code){
    var x=get(code), b=el("span","wkb");
    if(!x||x.state===null||x.state===undefined){ b.textContent="—"; b.style.color=G3; if(x&&x.why) b.title=x.why; return b; }
    b.textContent=ARW[x.state]+" "+NAME[x.state]; b.style.color=COL[x.state];
    b.appendChild(el("small",x.conflict?"cf":"",x.conflict?x.combo:x.weeks+" 周"));
    b.title="周线"+NAME[x.state]+"，已 "+x.weeks+" 周；周收盘相对 30 周线 "+sg(x.dist30)+"（截至 "+x.week_end+" 当周）；"+x.combo;
    return b;
  }

  function mount(box, s, onDaily){
    var x=get(s.code); box.innerHTML="";
    if(!x){ box.appendChild(el("div","wk-n","周线数据还没有生成。")); return; }
    var h=el("div","wk-h"); h.appendChild(el("b",null,"周线定方向，日线看时机"));
    h.appendChild(el("span",null,"周线截至 "+(x.week_end||"—")+" 当周（只用已收完的周）· 日线截至 "+x.as_of+" · 只展示，不影响打分")); box.appendChild(h);
    var K=el("div","wk-k"), has=x.state!==null&&x.state!==undefined, D=x.daily;
    function kp(k,v,sm,c){ var d=el("div"); d.appendChild(el("i",null,k)); var b=el("b",null,v); if(c) b.style.color=c; d.appendChild(b); d.appendChild(el("small",null,sm||" ")); K.appendChild(d); }
    if(has){
      kp("周线方向",ARW[x.state]+" "+NAME[x.state],"已 "+x.weeks+" 周"+(isN(x.prev)?"，之前"+NAME[x.prev]:""),COL[x.state]);
      kp("相对 30 周线",sg(x.dist30),"30 周线 "+px(x.ma30)+"，4 周 "+sg(x.ma30_chg4),x.dist30>=0?RED:GREEN);
    } else { kp("周线方向","—",x.why||"历史不足"); kp("相对 30 周线","—"); }
    if(D) kp("日线时机",D.k===1?"偏强":(D.k===-1?"偏弱":"不明"),(D.above20?"20 日线上方":"20 日线下方")+"，MACD "+(D.macd_up?"金叉":"死叉"),D.k===1?RED:(D.k===-1?GREEN:G2)); else kp("日线时机","—");
    var lv=function(z,none){ return z?sg((z.p/x.price-1)*100)+" · 触及 "+z.n+" 次，最近 "+z.last.slice(0,7):none; };
    kp("下方支撑",x.support?px(x.support.p):"—",lv(x.support,"近 3 年没有更低的波段低点"));
    kp("上方阻力",x.resist?px(x.resist.p):"—",lv(x.resist,"近 3 年没有更高的波段高点"));
    if(has){ var up=x.state===1; kp(x.state===0?"方向分界":(up?"上升失效位":"下降失效位"),px(x.ma30),"周收盘"+(x.state===0?"在 30 周线上 / 下":(up?"跌破":"站上")+" 30 周线")+"，距现价 "+sg((x.ma30/x.price-1)*100)); } else kp("失效位","—");
    box.appendChild(K);
    if(has){
      var t=el("div","wk-t"), msg=[];
      if(x.conflict) msg.push(x.state===-1?"周线向下、日线反弹：先当反弹看，周收盘站上 30 周线（"+px(x.ma30)+"）才说明方向可能改变。":"周线向上、日线回调：大方向没变，看 "+(x.support?px(x.support.p)+" 支撑和 ":"")+"30 周线（"+px(x.ma30)+"）能否守住。");
      if(s.signal==="积极"&&x.state===-1) msg.push("打分是「积极」，但周线仍在下降：分数是和股票池里其他股票比，不代表自身趋势向上。");
      if(msg.length){ t.appendChild(el("b",null,"注意：")); t.appendChild(document.createTextNode(msg.join(" "))); box.appendChild(t); }
    }
    var bar=el("div","wk-b"), ch=el("div"); box.appendChild(bar); box.appendChild(ch);
    if(RANGE===null) RANGE=window.innerWidth<700?1:5;
    function paint(){
      bar.innerHTML="";
      [[5,"周 K 5 年"],[2,"周 K 2 年"],[1,"周 K 1 年"],[0,"日线 1 年"]].forEach(function(r){ var b=el("button",RANGE===r[0]?"on":"",r[1]); b.addEventListener("click",function(){ RANGE=r[0]; paint(); }); bar.appendChild(b); });
      ch.innerHTML="";
      if(RANGE===0){ onDaily(ch); return; }
      var lg=el("span","lg"); [["10 周线",RED],["30 周线",MA30C]].forEach(function(q){ var m=el("em"); m.style.background=q[1]; lg.appendChild(m); lg.appendChild(document.createTextNode(q[0])); }); lg.appendChild(document.createTextNode("　红涨绿跌，虚线 = 支撑 / 阻力")); bar.appendChild(lg);
      var O=OHLC[s.code];
      if(O){ candles(ch,O,x,RANGE); return; }
      ch.appendChild(el("div","empty",O===0?"没有周 K 数据":"周 K 加载中…"));
      if(O===undefined) fetch("data/weekly/"+encodeURIComponent(s.code)+".json?ts="+Date.now(),{cache:"no-store"}).then(function(r){ return r.ok?r.json():0; }).catch(function(){ return 0; }).then(function(j){ OHLC[s.code]=j||0; if(box.isConnected&&RANGE!==0) paint(); });
    }
    box._wkPaint=paint; paint();
    box.appendChild(el("div","wk-n","上升 = 周收盘在 30 周线上方且 30 周线比 4 周前高；下降 = 两项都相反；其余为震荡。日线偏强 = 站上 20 日线且 MACD 金叉。支撑 / 阻力 = 近 3 年周线波段高低点，相距 3% 以内合并。价格按拆股复权，不含股息。"));
  }

  function ema(a,n){ var k=2/(n+1), o=[], p=null; a.forEach(function(v){ p=p===null?v:v*k+p*(1-k); o.push(p); }); return o; }
  function sma(a,n){ var s=0; return a.map(function(v,i){ s+=v; if(i>=n) s-=a[i-n]; return i>=n-1?s/n:null; }); }

  function candles(box,O,x,yrs){
    var N=O.d.length, m10=sma(O.c,10), m30=sma(O.c,30), e12=ema(O.c,12), e26=ema(O.c,26);
    var dif=e12.map(function(v,i){ return v-e26[i]; }), dea=ema(dif,9);
    // MACD 前 26 周没有意义，不画
    var a=Math.max(0,N-Math.round(yrs*52)), n=N-a, W=Math.max(280,box.clientWidth||600), pr=50, pl=4, iw=W-pl-pr, step=iw/n;
    var H1=W<600?210:270, HV=46, HM=80, gap=14, H=H1+HV+HM+gap*2+18, svg=document.createElementNS(NS,"svg");
    svg.setAttribute("viewBox","0 0 "+W+" "+H); svg.setAttribute("height",H);
    function add(t,at,txt){ var e=document.createElementNS(NS,t); for(var k in at) e.setAttribute(k,at[k]); if(txt!==undefined) e.textContent=txt; svg.appendChild(e); return e; }
    function X(i){ return pl+(i-a+0.5)*step; }
    var lo=Infinity, hi=-Infinity, vm=0, mm=0, i;
    for(i=a;i<N;i++){ [O.l[i],O.h[i],O.c[i],m10[i],m30[i]].forEach(function(v){ if(isN(v)){ lo=Math.min(lo,v); hi=Math.max(hi,v); } }); vm=Math.max(vm,O.v[i]||0); if(i>=26) mm=Math.max(mm,Math.abs(dif[i]),Math.abs(dea[i]),Math.abs(2*(dif[i]-dea[i]))); }
    // 跌幅很大的股票用对数轴，近期走势才看得清
    var logY=lo>0&&hi/lo>3, f=logY?Math.log:function(v){return v;}, L=f(lo), U=f(hi), pad=(U-L)*0.04||1; L-=pad; U+=pad;
    function Y(v){ return 6+(H1-6)*(1-(f(v)-L)/(U-L)); }
    for(var g=0;g<=4;g++){ var q=L+(U-L)*g/4, val=logY?Math.exp(q):q, y=Y(val); add("line",{x1:pl,x2:W-pr,y1:y,y2:y,stroke:G4}); add("text",{x:W-pr+4,y:y+3,"font-size":10,fill:G2},px(val)); }
    var lastLab=-99, py=null;
    for(i=a;i<N;i++){ var lab=yrs>=5?O.d[i].slice(0,4):O.d[i].slice(0,7), key=yrs>=5?lab:(yrs===2?lab.slice(0,4)+Math.floor((+lab.slice(5)-1)/3):lab.slice(0,4)+Math.floor((+lab.slice(5)-1)/2)); if(py!==null&&key!==py&&X(i)-lastLab>46&&X(i)<W-pr-20){ add("line",{x1:X(i),x2:X(i),y1:6,y2:H-18,stroke:"#f0f0f0"}); add("text",{x:X(i),y:H-5,"font-size":10,fill:G2,"text-anchor":"middle"},lab); lastLab=X(i); } py=key; }
    [[x.support,GREEN],[x.resist,RED]].forEach(function(z){ if(z[0]&&z[0].p>=lo&&z[0].p<=hi) add("line",{x1:pl,x2:W-pr,y1:Y(z[0].p),y2:Y(z[0].p),stroke:z[1],"stroke-dasharray":"4,3","stroke-width":1}); });
    var bw=Math.max(1,Math.min(9,step*0.68)), vy=H1+gap+HV, my=vy+gap+HM/2;
    for(i=a;i<N;i++){
      var up=O.c[i]>=(isN(O.o[i])?O.o[i]:O.c[i]), c=up?UPC:GREEN, part=O.partial&&i===N-1, op=part?0.45:1;
      if(isN(O.h[i])&&isN(O.l[i])) add("line",{x1:X(i),x2:X(i),y1:Y(O.h[i]),y2:Y(O.l[i]),stroke:c,"stroke-width":1,opacity:op});
      if(isN(O.o[i])){ var y1=Y(Math.max(O.o[i],O.c[i])), y2=Y(Math.min(O.o[i],O.c[i])); add("rect",{x:X(i)-bw/2,y:y1,width:bw,height:Math.max(1,y2-y1),fill:c,opacity:op}); }
      if(vm){ var vh=(O.v[i]||0)/vm*HV; add("rect",{x:X(i)-bw/2,y:vy-vh,width:bw,height:vh,fill:c,opacity:op*0.6}); }
      if(i>=26&&mm){ var hh=2*(dif[i]-dea[i])/mm*HM/2; add("rect",{x:X(i)-bw/2,y:hh>=0?my-hh:my,width:bw,height:Math.max(0.5,Math.abs(hh)),fill:hh>=0?"#d9a0a0":"#a9cbb8"}); }
    }
    function line(arr,fy,c,w,from){ var d="", pen=false; for(var j=Math.max(a,from||0);j<N;j++){ if(!isN(arr[j])){ pen=false; continue; } d+=(pen?"L":"M")+X(j).toFixed(1)+","+fy(arr[j]).toFixed(1); pen=true; } if(d) add("path",{d:d,fill:"none",stroke:c,"stroke-width":w}); }
    line(m10,Y,RED,1.2); line(m30,Y,MA30C,1.7);
    if(mm){ var MY=function(v){ return my-v/mm*HM/2; }; add("line",{x1:pl,x2:W-pr,y1:my,y2:my,stroke:G3,"stroke-dasharray":"3,3"}); line(dif,MY,INK,1.1,26); line(dea,MY,RED,1.1,26); }
    add("text",{x:W-pr+4,y:vy-HV/2+3,"font-size":10,fill:G2},"成交量"); add("text",{x:W-pr+4,y:my+3,"font-size":10,fill:G2},"周MACD");
    if(logY) add("text",{x:pl+2,y:14,"font-size":10,fill:G2},"对数坐标");
    var cr=add("line",{y1:6,y2:H-18,stroke:INK,"stroke-width":0.8,visibility:"hidden"}), hit=add("rect",{x:pl,y:0,width:iw,height:H-18,fill:"transparent"});
    function mv(e){ var r=svg.getBoundingClientRect(), j=Math.max(a,Math.min(N-1,a+Math.floor(((e.clientX-r.left)*W/r.width-pl)/step))); cr.setAttribute("x1",X(j)); cr.setAttribute("x2",X(j)); cr.setAttribute("visibility","visible");
      var chg=j>0?(O.c[j]/O.c[j-1]-1)*100:null;
      ZZ.showTip(e,"<b>"+O.d[j]+" 当周</b>"+(O.partial&&j===N-1?"（未收完）":"")+"<br>开 "+px(O.o[j])+"　高 "+px(O.h[j])+"<br>低 "+px(O.l[j])+"　收 "+px(O.c[j])+"（"+sg(chg)+"）<br>10 周线 "+px(m10[j])+"　30 周线 "+px(m30[j])); }
    function out(){ cr.setAttribute("visibility","hidden"); ZZ.hideTip(); }
    hit.addEventListener("mousemove",mv); hit.addEventListener("mouseleave",out);
    hit.addEventListener("touchstart",function(e){ mv(e.touches[0]); },{passive:true}); hit.addEventListener("touchmove",function(e){ mv(e.touches[0]); },{passive:true}); hit.addEventListener("touchend",out);
    box.innerHTML=""; box.appendChild(svg);
  }
  function redraw(){ document.querySelectorAll(".wk").forEach(function(b){ if(b._wkPaint) b._wkPaint(); }); }
  window.ZZWK={load:load,get:get,badge:badge,mount:mount,redraw:redraw};
})();
