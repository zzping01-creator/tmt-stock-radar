/* PE band 的 BBG 版（2026-12-22，用户：非 A 股的财务预测优先用 BBG）。
   BBG 数字只有密文，Actions 解不了，所以在浏览器里算：
   - data/bbg/eps_hist.enc.json：近 5 年每个月末的 BEst EPS（时点值，每港股 / 每美股代码，财报货币）
   - data/bbg/consensus.enc.json 的 hist：之后每周刷新的快照（部分双重上市股是 ADR 代码、每 ADS，按与月末历史的比值自动换算）
   - 公开的 data/pe_band_px.json（自选股周线股价）或调用方给的股价、data/fx_weekly.json（周线汇率）
   口径与 iFinD 版相同：每个快照用于之后的周，取「快照所在财年的下一财年」（月末快照按下个月算）；快照超过 62 天不沿用；
   EPS≤0、PE>300、超过自身中位数 3 倍的点不画、不计均值；不足 52 周不出图。依赖 site.js、vault.js。 */
(function(){
  var P=null, STALE=62, KS=[1,2,3,4,5,8,10];
  function isN(v){ return typeof v==="number"&&isFinite(v); }
  function J(u){ return fetch(u+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); }); }
  function load(){
    if(P) return P;
    if(!window.ZZV) return Promise.reject(new Error("novault"));
    P=Promise.all([ZZV.getPath("data/bbg/eps_hist.enc.json"),
                   ZZV.getPath("data/bbg/consensus.enc.json").catch(function(){ return null; }),
                   J("data/fx_weekly.json").catch(function(){ return null; })])
      .then(function(a){ return {hist:a[0]||{}, snap:a[1], fx:(a[2]&&a[2].usd_per)||{}}; })
      .catch(function(e){
        P=null;
        if(e&&e.message==="need") return new Promise(function(res,rej){
          window.addEventListener("zzunlock",function once(){ window.removeEventListener("zzunlock",once); load().then(res,rej); });
        });
        throw e;
      });
    return P;
  }
  function day(s){ return Date.UTC(+s.slice(0,4),+s.slice(5,7)-1,+s.slice(8,10))/864e5; }
  function curFy(s,fe){ var y=+s.slice(0,4), m=+s.slice(5,7); return m<=fe?y:y+1; }
  function nextDay(s){ var d=new Date((day(s)+1)*864e5); return d.toISOString().slice(0,10); }
  /* 快照用于之后的周：月末快照按下个月所在财年算，其余按当天 */
  function targetFy(s,fe){ var n=nextDay(s); return curFy(n.slice(8,10)==="01"?n:s,fe)+1; }
  function usdPer(D,ccy,w){
    if(!ccy||ccy==="USD") return 1;
    var f=D.fx[ccy]; if(!f||!f.dates.length) return null;
    var lo=0, hi=f.dates.length-1, k=-1;
    while(lo<=hi){ var m=(lo+hi)>>1; if(f.dates[m]<=w){ k=m; lo=m+1; } else hi=m-1; }
    return f.v[k<0?0:k];
  }
  function fxConv(D,from,to,w){ if(from===to) return 1; var a=usdPer(D,from,w), b=usdPer(D,to,w); return isN(a)&&isN(b)&&b?a/b:null; }

  /* 返回与 pe_band.json 同形的对象，或 {err:原因} */
  function band(code, px, D, opt){
    opt=opt||{};
    var it=(D.hist.items||{})[code];
    if(!it) return {err:"BBG 历史里没有这只"};
    var sit=D.snap&&D.snap.items&&D.snap.items[code], sh=D.snap&&D.snap.hist&&D.snap.hist[code];
    var gaap=sit&&sit.b==="GAAP"&&it.eps_g, key=gaap?"eps_g":"eps", ser=it[key]||{}, ccy=it.ccy;
    var fe=px.fy_end||(sit&&sit.fye)||12;
    // 月末历史：日期 → {财年: 值}
    var snaps={};
    Object.keys(ser).forEach(function(fy){ (ser[fy]||[]).forEach(function(p){ if(isN(p[1])) (snaps[p[0]]=snaps[p[0]]||{})[fy]=p[1]; }); });
    var mds=Object.keys(snaps).sort(); if(!mds.length) return {err:"BBG 历史没有 EPS"};
    var last=mds[mds.length-1], kAds=null, nExt=0;
    // 每周快照：先用与月末历史重叠的日期算换算比例（ADS 股数、币种），对上了才接到历史后面
    if(sh&&sh.d&&sh[key]){
      var sccy=(sit&&sit.ccy)||ccy;
      sh.d.forEach(function(d,i){
        if(d>last||kAds!==null) return;
        var md=null; mds.forEach(function(x){ if(x<=d&&day(d)-day(x)<=35) md=x; });
        if(!md) return;
        var fy=String(targetFy(md,fe)), a=(sh[key][fy]||[])[i], b=snaps[md][fy], f=fxConv(D,sccy,ccy,d);
        if(!isN(a)||!isN(b)||!isN(f)||a<=0||b<=0) return;
        var r=a*f/b, best=null;
        KS.forEach(function(k){ var e=Math.abs(Math.log(r/k)); if(best===null||e<best[0]) best=[e,k]; });
        if(best[0]<Math.log(1.15)) kAds=best[1];
      });
      if(kAds!==null) sh.d.forEach(function(d,i){
        if(d<=last) return;
        var f=fxConv(D,sccy,ccy,d); if(!isN(f)) return;
        var o={}; Object.keys(sh[key]).forEach(function(fy){ var v=sh[key][fy][i]; if(isN(v)) o[fy]=v*f/kAds; });
        if(Object.keys(o).length){ snaps[d]=o; nExt++; }
      });
    }
    var ds=Object.keys(snaps).sort();
    var n=px.dates.length, eps=new Array(n), pe=new Array(n), j=-1, today=opt.today||new Date().toISOString().slice(0,10);
    for(var i=0;i<n;i++){
      var w=px.dates[i];
      while(j+1<ds.length&&ds[j+1]<=w) j++;
      var sd=j>=0?ds[j]:null;
      if(i===n-1&&ds.length&&day(today)-day(ds[ds.length-1])<=STALE) sd=ds[ds.length-1];  // 最后一周用最新快照
      var e=null;
      if(sd&&(i===n-1||day(w)-day(sd)<=STALE)){
        var v=snaps[sd][String(targetFy(sd,fe))], f=fxConv(D,ccy,px.ccy,w);
        if(isN(v)&&isN(f)) e=v*f;
      }
      eps[i]=e;
      var p=px.price[i];
      pe[i]=isN(e)&&e>0&&isN(p)&&p/e<=300?p/e:null;
    }
    var vv=pe.filter(isN).sort(function(a,b){return a-b;});
    var med=vv.length?(vv.length%2?vv[(vv.length-1)/2]:(vv[vv.length/2-1]+vv[vv.length/2])/2):null, nx=0;
    if(isN(med)) for(i=0;i<n;i++) if(isN(pe[i])&&pe[i]>3*med){ pe[i]=null; nx++; }
    var val=[], first=null;
    for(i=0;i<n;i++) if(isN(pe[i])){ val.push(pe[i]); if(first===null) first=px.dates[i]; }
    if(val.length<52) return {err:"BBG 下一财年 EPS 为负或可用历史不足一年"};
    var mu=val.reduce(function(a,b){return a+b;},0)/val.length;
    var sd2=Math.sqrt(val.reduce(function(a,b){return a+(b-mu)*(b-mu);},0)/(val.length-1));
    var cur=pe[n-1];
    var r2=function(x,d){ return isN(x)?Math.round(x*Math.pow(10,d))/Math.pow(10,d):null; };
    var out={dates:px.dates, pe:pe.map(function(x){return r2(x,2);}), price:px.price, eps_ntm:eps.map(function(x){return r2(x,4);}),
      mean:r2(mu,2), sd:r2(sd2,2), cur:r2(cur,2), pctile:isN(cur)?Math.round(val.filter(function(x){return x<cur;}).length/val.length*100):null,
      z:isN(cur)&&sd2?r2((cur-mu)/sd2,2):null, n_weeks:val.length, n_excl:nx, start:first.slice(0,7),
      ccy:px.ccy, fy_end:fe, basis:"bbg", eps_field:key, eps_ccy:ccy, hist_to:last, snap_to:ds[ds.length-1], ads:kAds, n_ext:nExt};
    // 和原口径（iFinD / Yahoo）当前值差太多时多半是单位问题，不用
    if(isN(opt.ref)&&isN(cur)&&opt.ref>0&&(cur/opt.ref>2.2||cur/opt.ref<0.45)) return {err:"BBG 与原口径当前 PE 相差 "+(cur/opt.ref).toFixed(1)+" 倍，疑似单位不一致", band:out};
    return out;
  }
  window.ZZPB={load:load, band:band};
})();
