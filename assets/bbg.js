/* Bloomberg 一致预期（加密）：解密 data/bbg/consensus.enc.json，给预期修正页、催化剂页用。依赖 assets/site.js、assets/vault.js。
   数据由 scripts/bbg.py 从用户每周在公用终端刷新的模板生成；口令即进站口令。
   口径：fy0 = 还没公布的本财年（与 Yahoo 0y 同），FY1 = fy0+1（与 Yahoo +1y、预期修正页"下一财年"同）；
   1M / 3M = 当前 vs 模板里 BDH 取的约 21 / 63 个交易日前；EPS 按公司「惯用利润口径」取经调整或 GAAP。 */
(function(){
  "use strict";
  var Z=window.ZZ, P=null, WAIT=[];
  function load(){
    if(P) return P;
    if(!window.ZZV) return Promise.reject(new Error("novault"));
    P=ZZV.getPath("data/bbg/consensus.enc.json").catch(function(e){
      P=null;
      if(e&&e.message==="need") return new Promise(function(res,rej){
        window.addEventListener("zzunlock",function once(){ window.removeEventListener("zzunlock",once); load().then(res,rej); });
      });
      throw e;
    });
    return P;
  }
  /* 5 年月度历史的派生结果（scripts/bbg_hist.py 算好加密）：配对页 3 个月修正、修正广度页月度历史 */
  var PH=null;
  function hist(){
    if(PH) return PH;
    if(!window.ZZV) return Promise.reject(new Error("novault"));
    PH=ZZV.getPath("data/bbg/hist_derived.enc.json").catch(function(e){
      PH=null;
      if(e&&e.message==="need") return new Promise(function(res,rej){
        window.addEventListener("zzunlock",function once(){ window.removeEventListener("zzunlock",once); hist().then(res,rej); });
      });
      throw e;
    });
    return PH;
  }
  function isN(v){ return typeof v==="number"&&isFinite(v); }
  function epsKey(it){ return it&&it.b==="GAAP"?"eps_g":"eps"; }
  /* 变化率 %：前值 ≤0 或很小时不给（与 Yahoo 修正同样处理） */
  function chg(a,b){ if(!isN(a)||!isN(b)||b<=0||a<=0) return null; return (a/b-1)*100; }
  function blk(it,where,per,k){ var src=where?it[where]:it; if(!src) return null; var b=(per.length===4?src.y:src.q)||{}; var x=b[per]; return x&&isN(x[k])?x[k]:null; }
  function rev(it,per,k,h){ return chg(blk(it,null,per,k), blk(it,h,per,k)); }
  function dpp(it,per,k,h){ var a=blk(it,null,per,k), b=blk(it,h,per,k); return isN(a)&&isN(b)?a-b:null; }
  /* 一行摘要：预期修正页用 */
  function row(code,it){
    var e=epsKey(it), f1=String(it.fy0+1), f0=String(it.fy0), f2=String(it.fy0+2);
    var eps=blk(it,null,f1,e), sd=blk(it,null,f1,"sd"), n=blk(it,null,f1,"n");
    var tp=it.s&&it.s.tp, tp1=it.h1&&it.h1.s&&it.h1.s.tp;
    return {code:code, name:it.n, grp:it.g, watch:it.w, basis:it.b, ccy:it.ccy, fy1:+f1, fye:it.fye,
      eps:eps, n:n, disp:isN(sd)&&isN(eps)&&Math.abs(eps)>0?sd/Math.abs(eps)*100:null,
      e1m:rev(it,f1,e,"h1"), e3m:rev(it,f1,e,"h3"), e0_1m:rev(it,f0,e,"h1"), e2_1m:rev(it,f2,e,"h1"),
      s1m:rev(it,f1,"sales","h1"), s3m:rev(it,f1,"sales","h3"), b1m:rev(it,f1,"ebit","h1"), b3m:rev(it,f1,"ebit","h3"),
      gm3m:dpp(it,f1,"gm","h3"), pe:it.s&&it.s.pe, tp:tp, tp1m:chg(tp,tp1), loss:isN(eps)&&eps<=0};
  }
  /* 走势：FY1 EPS 各时点（3 个月前、1 个月前、每次刷新…）相对前一时点的变化 % */
  function trend(D,code,it){
    var h=D.hist&&D.hist[code]; if(!h) return null; var e=epsKey(it), s=(h[e]||{})[String(it.fy0+1)]; if(!s) return null;
    var out=[]; for(var i=1;i<s.length;i++) out.push(chg(s[i],s[i-1]));
    return {dates:h.d, vals:s, chg:out};
  }
  /* 本季（下次要公布的财季）：催化剂页用 */
  function quarter(it){
    var q=it&&it.qn; if(!q||!it.q[q]) return null; var x=it.q[q], e=epsKey(it);
    return {q:q, v:x, e1m:rev(it,q,e,"h1"), e3m:rev(it,q,e,"h3"), s1m:rev(it,q,"sales","h1"), s3m:rev(it,q,"sales","h3"),
      b1m:rev(it,q,"ebit","h1"), n1m:rev(it,q,"ni","h1"), gm3m:dpp(it,q,"gm","h3"), gm1m:dpp(it,q,"gm","h1"), eps:x[e], ekey:e};
  }
  function qlabel(q){ return q? q.slice(0,4)+" 财年 Q"+q.slice(-1) : "—"; }
  window.ZZBBG={load:load, hist:hist, row:row, trend:trend, quarter:quarter, qlabel:qlabel, rev:rev, epsKey:epsKey};
})();
