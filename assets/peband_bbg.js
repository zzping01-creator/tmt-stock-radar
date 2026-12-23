/* 下一年 PE 的唯一来源（2026-12-23，用户：统一估值口径）。个股页、全球股市、配对、空头候选、首页、观点跟踪的 PE、
   5 年均值 / σ / 分位都从这里取，不要在页面里另算。
   - data/bbg/pe_eps.enc.json：近 5 年每个月末 + 每周快照的 BEst「下一财年」EPS（时点值，已换成每港股 / 每美股代码；scripts/bbg_hist.py 生成）
   - 公开的周线股价 data/pe_band_px.json（自选股）、data/us/peband_px.json（全球股市），周线汇率 data/fx_weekly.json
   - 最后一周的股价换成 latest.json / us.json 的现价，和页面上显示的股价一致
   口径：每个快照用于之后的周，取「快照所在财年的下一财年」（月末快照按下个月算）；快照超过 62 天不沿用；
   EPS≤0、PE>300、超过自身中位数 3 倍的点不画、不计均值；不足 52 周没有 band。
   来源规则：一只股票只用一家。BBG 有当前 EPS 就全部用 BBG；没有 BBG 或口径对不上才整只退回 iFinD（港股）/ Yahoo（美股）。
   ZZPB.watch() / ZZPB.us() → Promise<{代码: {pe, z, mean, sd, pctile, fy, src, band, why}}>。依赖 site.js、vault.js。 */
(function(){
  var P=null, W=null, U=null, STALE=62, LOCKED=false, CBS=[];
  function isN(v){ return typeof v==="number"&&isFinite(v); }
  function J(u){ return fetch(u+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); }); }
  function soft(p){ return p.catch(function(){ return null; }); }
  function load(){
    if(P) return P;
    if(!window.ZZV) return Promise.reject(new Error("novault"));
    P=Promise.all([ZZV.getPath("data/bbg/pe_eps.enc.json"), soft(J("data/fx_weekly.json"))])
      .then(function(a){ return {eps:a[0]||{}, fx:(a[1]&&a[1].usd_per)||{}}; })
      .catch(function(e){ P=null; if(e&&e.message==="need") LOCKED=true; throw e; });
    return P;
  }
  function day(s){ return Date.UTC(+s.slice(0,4),+s.slice(5,7)-1,+s.slice(8,10))/864e5; }
  function iso(n){ return new Date(n*864e5).toISOString().slice(0,10); }
  function monday(s){ var n=day(s), w=(new Date(n*864e5).getUTCDay()+6)%7; return iso(n-w); }
  function usdPer(D,ccy,w){
    if(!ccy||ccy==="USD") return 1;
    var f=D.fx[ccy]; if(!f||!f.dates.length) return null;
    var lo=0, hi=f.dates.length-1, k=-1;
    while(lo<=hi){ var m=(lo+hi)>>1; if(f.dates[m]<=w){ k=m; lo=m+1; } else hi=m-1; }
    return f.v[k<0?0:k];
  }
  function fxConv(D,from,to,w){ if(from===to) return 1; var a=usdPer(D,from,w), b=usdPer(D,to,w); return isN(a)&&isN(b)&&b?a/b:null; }
  function r2(x,d){ return isN(x)?Math.round(x*Math.pow(10,d))/Math.pow(10,d):null; }

  /* 周线股价接上现价：同一周替换，更新的一周追加 */
  function withLast(px,last){
    var ds=px.dates.slice(), ps=px.price.slice();
    while(ds.length&&!isN(ps[ps.length-1])){ ds.pop(); ps.pop(); }
    if(last&&isN(last.price)&&last.date&&ds.length&&(!last.ccy||last.ccy===px.ccy)){
      var w=monday(last.date), e=ds[ds.length-1];
      if(w>e){ ds.push(w); ps.push(last.price); } else if(w===e) ps[ps.length-1]=last.price;
    }
    return {dates:ds, price:ps, ccy:px.ccy};
  }

  /* 返回与 pe_band.json 同形的对象；没有 band 时返回 {err, cur, eps} */
  function band(code, px0, D, opt){
    opt=opt||{};
    var it=(D.eps.items||{})[code];
    if(!it) return {err:"BBG 没有这只的预测"};
    var px=withLast(px0,opt.last), snap=[], ds=D.eps.dates;
    it.e.forEach(function(v,i){ if(v!==null) snap.push([ds[i],v,it.fy[i]]); });   // 0 = 有快照但下一财年没数
    if(!snap.length||!px.dates.length) return {err:"BBG 没有这只的预测"};
    var n=px.dates.length, eps=new Array(n), pe=new Array(n), j=-1, today=opt.today||new Date().toISOString().slice(0,10), L=snap[snap.length-1], fy=null;
    for(var i=0;i<n;i++){
      var w=px.dates[i];
      while(j+1<snap.length&&snap[j+1][0]<=w) j++;
      var s=j>=0?snap[j]:null, e=null;
      if(i===n-1&&day(today)-day(L[0])<=STALE) s=L;  // 最后一周用最新快照
      if(s&&day(w)-day(s[0])<=STALE&&s[1]){ var f=fxConv(D,it.c,px.ccy,w); if(isN(f)){ e=s[1]*f; if(i===n-1) fy=s[2]; } }
      eps[i]=e;
      pe[i]=isN(e)&&e>0&&isN(px.price[i])&&px.price[i]/e<=300?px.price[i]/e:null;
    }
    var vv=pe.filter(isN).sort(function(a,b){return a-b;});
    var med=vv.length?(vv.length%2?vv[(vv.length-1)/2]:(vv[vv.length/2-1]+vv[vv.length/2])/2):null, nx=0;
    if(isN(med)) for(i=0;i<n;i++) if(isN(pe[i])&&pe[i]>3*med){ pe[i]=null; nx++; }
    var raw=isN(eps[n-1])&&eps[n-1]>0?px.price[n-1]/eps[n-1]:null;
    // 和原口径差太多时，再和 BBG 自己给的 PE 比；都对不上才当单位问题
    function off(a,b){ return isN(a)&&isN(b)&&b>0&&(a/b>2.2||a/b<0.45); }
    if(off(raw,opt.ref)&&(!isN(it.pe)||off(raw,it.pe))) return {err:"BBG 与原口径当前 PE 相差 "+(raw/opt.ref).toFixed(1)+" 倍，疑似单位不一致", unit:true};
    var val=[], first=null;
    for(i=0;i<n;i++) if(isN(pe[i])){ val.push(pe[i]); if(first===null) first=px.dates[i]; }
    if(val.length<52) return {err:isN(eps[n-1])&&eps[n-1]<=0?"BBG 下一财年预计仍亏损":"BBG 可用历史不足一年", cur:r2(pe[n-1],2), eps:eps[n-1], fy:fy};
    var mu=val.reduce(function(a,b){return a+b;},0)/val.length;
    var sd=Math.sqrt(val.reduce(function(a,b){return a+(b-mu)*(b-mu);},0)/(val.length-1)), cur=pe[n-1];
    return {dates:px.dates, pe:pe.map(function(x){return r2(x,2);}), price:px.price, eps_ntm:eps.map(function(x){return r2(x,4);}),
      mean:r2(mu,2), sd:r2(sd,2), cur:r2(cur,2), pctile:isN(cur)?Math.round(val.filter(function(x){return x<cur;}).length/val.length*100):null,
      z:isN(cur)&&sd?r2((cur-mu)/sd,2):null, n_weeks:val.length, n_excl:nx, start:first.slice(0,7), eps:eps[n-1], fy:fy,
      ccy:px.ccy, fy_end:it.fe, basis:"bbg", eps_field:it.k, eps_ccy:it.c, snap_to:L[0]};
  }

  /* 原口径（iFinD / Yahoo）的 band：只把当前值换成现价口径 */
  function refresh(o,lastOld,last){
    if(!o) return null;
    var r={}; Object.keys(o).forEach(function(k){ r[k]=o[k]; });
    if(isN(o.cur)&&last&&isN(last.price)&&isN(lastOld)&&lastOld>0){
      r.cur=r2(o.cur*last.price/lastOld,2); if(isN(o.mean)&&o.sd) r.z=r2((r.cur-o.mean)/o.sd,2);
      if(o.pe&&o.pe.length){ r.pe=o.pe.slice(); r.price=(o.price||[]).slice(); if(isN(r.pe[r.pe.length-1])){ r.pe[r.pe.length-1]=r.cur; if(r.price.length) r.price[r.price.length-1]=last.price; }
        var v=r.pe.filter(isN); r.pctile=Math.round(v.filter(function(x){return x<r.cur;}).length/v.length*100); }
    }
    return r;
  }
  /* 一只股票的统一结果：整只只用一家 */
  function pick(code, px, D, old, last, yahooPe, oldSrc){
    var lp=null; if(px) for(var i=px.price.length-1;i>=0;i--) if(isN(px.price[i])){ lp=px.price[i]; break; }
    if(!px&&last&&isN(last.price)&&last.date) px={dates:[monday(last.date)],price:[last.price],ccy:last.ccy};  // 没有周线历史的，只算当前值
    var o=refresh(old,lp,last), G=px&&D?band(code,px,D,{ref:old&&old.cur,last:last}):{err:D?"没有周线股价":"BBG 未解锁"};
    if(!G.err) return {pe:G.cur, z:G.z, mean:G.mean, sd:G.sd, pctile:G.pctile, fy:G.fy, eps:G.eps, src:"BBG", band:G, why:""};
    if(!G.unit&&isN(G.eps)) return {pe:G.cur, z:null, mean:null, sd:null, pctile:null, fy:G.fy, eps:G.eps, src:"BBG", band:null, why:G.err};
    if(o) return {pe:isN(o.cur)?o.cur:null, z:isN(o.z)?o.z:null, mean:o.mean, sd:o.sd, pctile:o.pctile, fy:null, src:oldSrc(o), band:o, why:G.err};
    return {pe:isN(yahooPe)?yahooPe:null, z:null, mean:null, sd:null, pctile:null, fy:null, src:"Yahoo", band:null, why:G.err};
  }
  function watch(){
    if(W) return W;
    W=Promise.all([soft(J("data/pe_band_px.json")), soft(J("data/pe_band.json")), J("data/latest.json"), soft(load())]).then(function(a){
      var px=(a[0]||{}).stocks||{}, old=(a[1]||{}).stocks||{}, sk=(a[1]||{}).skipped||{}, M={};
      (a[2].stocks||[]).forEach(function(s){ var c=s.code;
        M[c]=pick(c,px[c],a[3],old[c],{price:s.price,date:s.as_of,ccy:s.currency},s.pe_fy1,function(o){ return o.basis==="fy_next"?"iFinD":"Yahoo"; });
        M[c].avg5=isN(s.pe_5y_avg)?s.pe_5y_avg:null; if(M[c].why&&!M[c].band&&sk[c]) M[c].why+="；原口径："+sk[c]; });
      return M;
    }).catch(function(e){ W=null; throw e; });
    return W;
  }
  function us(){
    if(U) return U;
    U=Promise.all([soft(J("data/us/peband_px.json")), J("data/us.json"), soft(load())]).then(function(a){
      var X=a[0]||{}, wk=X.weeks||[], ST=X.stocks||{}, M={};
      (a[1].stocks||[]).forEach(function(s){ var c=s.code, x=ST[c], px=null, old=null;
        if(x){ px={dates:wk.slice(x.i,x.i+x.p.length), price:x.p, ccy:x.c}; old=x.o; }
        M[c]=pick(c,px,a[2],old,{price:s.price,date:s.as_of,ccy:s.ccy},s.pe_fy1,function(){ return "Yahoo"; }); });
      return M;
    }).catch(function(e){ U=null; throw e; });
    return U;
  }
  /* 锁着时先用原口径，解锁后重算；fn 是页面的重画函数，可能被调用两次 */
  function run(x){ x.w().then(x.fn).catch(function(e){ if(window.console) console.warn("PE 口径读取失败",e); }); }
  function onReady(which,fn){ var x={w:which,fn:fn}; CBS.push(x); run(x); }
  window.addEventListener("zzunlock",function(){ if(!LOCKED) return; LOCKED=false; W=U=null; CBS.forEach(run); });
  window.ZZPB={load:load, band:band, watch:watch, us:us, onReady:onReady};
})();
