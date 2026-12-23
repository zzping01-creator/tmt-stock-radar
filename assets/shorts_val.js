/* 空头候选：用全站统一的下一年 PE（assets/peband_bbg.js）重算「估值偏高」、空头分和排名。shorts.html 和首页共用。
   算法和 scripts/short_candidates.py 相同：z 值百分位 50%（没有 band 的用 PE 相对 config 5 年均值）+ PE 相对同板块中位数百分位 50%；
   亏损股这一项按 50 分；综合 = 各维度按权重加权，美股没有内部人数据的把权重分给其他项。 */
(function(){
  "use strict";
  function isN(v){ return typeof v==="number"&&isFinite(v); }
  function rank(vals){
    var a=Object.keys(vals).filter(function(k){ return isN(vals[k]); }).map(function(k){ return [k,vals[k]]; }).sort(function(x,y){ return x[1]-y[1]; });
    var n=a.length, out={}, i=0; if(n<5) return out;
    while(i<n){ var j=i; while(j+1<n&&a[j+1][1]===a[i][1]) j++; for(var k=i;k<=j;k++) out[a[k][0]]=((i+j)/2)/(n-1)*100; i=j+1; }
    return out;
  }
  function med(a){ a=a.slice().sort(function(x,y){return x-y;}); var n=a.length; return n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2; }
  function wavg(p){ var s=0,w=0; p.forEach(function(x){ if(isN(x[0])){ s+=x[0]*x[1]; w+=x[1]; } }); return w?s/w:null; }
  function sg(v,d){ return (v>=0?"+":"")+v.toFixed(d); }
  function r1(v){ return isN(v)?Math.round(v*10)/10:null; }
  /* D = short_candidates.json，M = ZZPB.watch() 的结果；改写 D.rows */
  function apply(D,M){
    var z={}, p5={}, sec={}, rel={}, ok={}, rows=D.rows||[];
    rows.forEach(function(r){ var v=M[r.code]||{}; z[r.code]=v.z; ok[r.code]=isN(v.pe)&&(r.n_analysts||0)>=(D.min_analysts||5);  // 覆盖太少的一致预期不拿来做横向比较
      p5[r.code]=ok[r.code]&&isN(v.avg5)&&v.avg5>0?(v.pe/v.avg5-1)*100:null; if(ok[r.code]) (sec[r.sector]=sec[r.sector]||[]).push(v.pe); });
    rows.forEach(function(r){ var v=M[r.code]||{}, S=sec[r.sector]||[]; rel[r.code]=ok[r.code]&&S.length>=3?(v.pe/med(S)-1)*100:null; });
    var Z=rank(z), F=rank(p5), R=rank(rel);
    rows.forEach(function(r){
      var c=r.code, v=M[c]||{}, w=[], d=wavg([[isN(Z[c])?Z[c]:F[c],50],[R[c],50]]);
      r.dims.val=r1(d);
      if(isN(v.pe)) w.push("下一年 PE "+v.pe.toFixed(1)+"x"+(v.src!=="BBG"?"（"+v.src+"）":""));
      if(isN(v.z)) w.push("5 年 z "+sg(v.z,1)); else if(isN(p5[c])) w.push("较 5 年均值 "+sg(p5[c],0)+"%");
      if(isN(rel[c])) w.push("较同板块 "+sg(rel[c],0)+"%");
      r.why.val=w.length?w.join("、"):"亏损或无 PE";
      r.score=r1(wavg(D.dims.map(function(x){ var q=r.dims[x.key]; if(!isN(q)&&(x.key==="rev"||x.key==="val"||x.key==="short")) q=50; return [q,D.weights[x.key]]; })));
    });
    rows.sort(function(a,b){ return (b.score||0)-(a.score||0); });
    rows.forEach(function(r,i){ r.rank=i+1; });
    return D;
  }
  /* 逼空风险全站只用 squeeze.json 一套（拥挤分 0–100 + 高 / 中 / 低）：盖掉 short_candidates.json 里原来的百分位和提示标签。空头分不受影响 */
  function squeeze(D,S){
    var M={}; ((S||{}).stocks||[]).forEach(function(x){ M[x.code]=x; });
    (D.rows||[]).forEach(function(r){ var x=M[r.code]||{};
      r.squeeze=isN(x.crowd)?x.crowd:null; r.risk=x.risk||null;
      r.squeeze_txt=[isN(x.crowd)?"空头拥挤分 "+x.crowd.toFixed(0)+(x.crowd_side?"（"+x.crowd_side+"）":""):"", r.squeeze_txt||"", (x.triggers||[]).length?"触发："+x.triggers.join("、"):""].filter(Boolean).join("；");
      r.tags=(r.risk==="高"?["逼空风险"]:[]).concat((r.tags||[]).filter(function(t){ return t!=="逼空风险"; })); });
    return D;
  }
  window.ZZSV={apply:apply, squeeze:squeeze};
})();
