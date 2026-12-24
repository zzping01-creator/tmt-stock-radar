/* 个股「分红与股东回报」块：score.html、us.html 共用。数据 data/shareholder.json（scripts/shareholder.py）。
   ZZSR.mount(box, code, {it: BBG 该股, fy1: 下一财年, pe: 与 BBG EPS 同口径的下一财年 PE})；BBG 部分只在浏览器解锁后有。 */
(function(){
  "use strict";
  var P=null, CSS=".sr{margin:10px 0 12px}.sr-h{display:flex;flex-wrap:wrap;gap:2px 10px;align-items:baseline;margin-bottom:6px}.sr-h b{font-size:14px}.sr-h span{font-size:11.5px;color:#777}"
    +".sr-k{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:1px;background:#d9d9d9;border:1px solid #d9d9d9}.sr-k div{background:#fff;padding:7px 10px}.sr-k i{display:block;font-style:normal;font-size:11.5px;color:#666}.sr-k b{font-size:18px;font-variant-numeric:tabular-nums}.sr-k .m b{color:#800000}.sr-k small{display:block;font-size:11px;color:#666;line-height:1.45}"
    +".sr-t{overflow-x:auto;margin-top:8px}.sr table{width:100%;border-collapse:collapse;font-size:12px}.sr th,.sr td{text-align:right;padding:4px 8px;border-bottom:1px solid #eee;white-space:nowrap;font-variant-numeric:tabular-nums}.sr th{color:#666;font-weight:500;background:#fff}.sr th:first-child,.sr td:first-child{text-align:left}.sr-n{font-size:11.5px;color:#666;line-height:1.6;margin-top:5px}";
  function el(t,c,x){ var e=document.createElement(t); if(c) e.className=c; if(x!==undefined) e.textContent=x; return e; }
  function N(v){ return typeof v==="number"&&isFinite(v); }
  function p(v,d){ return N(v)?v.toFixed(d===undefined?1:d)+"%":"—"; }
  function yi(v){ return N(v)?v.toLocaleString("en-US",{maximumFractionDigits:Math.abs(v)<10?1:0}):"—"; }
  function load(){
    if(!P){
      var s=el("style"); s.textContent=CSS; document.head.appendChild(s);
      P=ZZ.load("data/shareholder.json").catch(function(){ return {stocks:{}}; });
    }
    return P;
  }
  function draw(box,r,o){
    box.innerHTML=""; box.className="sr";
    if(!r){ box.style.display="none"; return; }
    box.style.display="";
    var h=el("div","sr-h"); h.appendChild(el("b",null,"分红与股东回报")); h.appendChild(el("span",null,"股东回报率 = 股息率 + 回购收益率；报表口径，只展示，不进打分")); box.appendChild(h);
    var K=el("div","sr-k"); box.appendChild(K);
    function k(t,v,sub,m){ var d=el("div",m?"m":""); d.appendChild(el("i",null,t)); d.appendChild(el("b",null,v)); if(sub) d.appendChild(el("small",null,sub)); K.appendChild(d); }
    k("股东回报率", (r.bb_min?"≥ ":"")+p(r.sy), "股息 "+p(r.dy)+" + 回购 "+p(r.by), true);
    k("股息率（近 12 个月）", p(r.dy), r.dps?"每股 "+(+r.dps.toFixed(r.dps<1?3:2))+" "+r.ccy+" · "+r.n_div+" 次 · 最近除净 "+r.last_ex:"近 12 个月没有派息");
    k("分红率（派息 ÷ 净利润）", p(r.payout,0), r.loss?"近 12 个月亏损，不算":(r.dps?"近 12 个月派息 ÷ 归母净利润":"没有派息"));
    var old=!r.bb_ttm&&r.bb>0;
    k("回购收益率"+(old?"（上一财年数，偏旧）":""), (r.bb_min?"≥ ":"")+p(r.by), r.bb_src?r.bb_src+"：回购"+(r.bb_min?"至少 ":" ")+yi(r.bb)+" 亿 "+r.bb_ccy+"（"+r.bb_from.slice(0,7)+" 至 "+r.bb_end.slice(0,7)+"）"
      :(r.bb?"回购 "+yi(r.bb)+" 亿 "+r.bb_ccy:"没有回购")+"（"+(r.bb_ttm?"截至 "+r.bb_end.slice(0,7)+" 的 12 个月":"截至 "+r.bb_end.slice(0,7)+" 的财年")+"）", old);
    var y=o.it&&o.it.y&&o.it.y[String(o.fy1)], e=y?y[o.it.b==="GAAP"?"eps_g":"eps"]:null;
    if(y&&N(y.dps)&&N(e)&&e>0){
      var po=y.dps/e*100;
      k("下一财年预测（BBG）", N(o.pe)&&o.pe>0?"股息率 "+p(po/o.pe):"分红率 "+p(po,0), "FY"+String(o.fy1).slice(2)+" 每股派息 "+y.dps.toFixed(2)+" "+(o.it.ccy||"")+(N(o.pe)&&o.pe>0?" · 分红率 "+p(po,0):""));
    }
    k("ROE", p(r.roe), "归母净利润 ÷ 平均股东权益");
    var hasT=(r.fy||[]).some(function(f){ return f.div||f.bb; });
    if(hasT){
      var w=el("div","sr-t"), t=el("table"), H=el("tr"), hd=el("thead"), tb=el("tbody");
      ["财年截至","现金分红（亿 "+r.fin_ccy+"）","回购","合计","归母净利润","分红 ÷ 净利润","（分红 + 回购）÷ 净利润"].forEach(function(x){ H.appendChild(el("th",null,x)); });
      hd.appendChild(H); t.appendChild(hd);
      r.fy.forEach(function(f){
        var tr=el("tr"), s=(f.div||0)+(f.bb||0), ok=N(f.ni)&&f.ni>0;
        [f.end.slice(0,7),yi(f.div),yi(f.bb),yi(s),yi(f.ni),ok?p(f.div/f.ni*100,0):"—",ok?p(s/f.ni*100,0):"—"].forEach(function(x){ tr.appendChild(el("td",null,x)); });
        tb.appendChild(tr);
      });
      t.appendChild(tb); w.appendChild(t); box.appendChild(w);
    }
    var n=(r.notes||[]).slice();
    if(!r.bb_ttm&&r.bb>0) n.unshift("回购金额是截至 "+r.bb_end.slice(0,7)+" 的上一财年数，没找到近 12 个月的披露；之后的回购节奏可能已经变了，股东回报率仅供参考");
    (r.next_div||[]).slice().reverse().forEach(function(x){ n.unshift("已宣派、未除净：每股 "+x.amt+" "+x.ccy+(x.special?"（特别股息）":"")+"，除净日 "+x.ex+(x.payday?"，派付日 "+x.payday:"")+"；除净后计入近 12 个月股息率"); });
    if(r.bb_note) n.unshift(r.bb_note);
    if(N(r.hk90)) n.push("港交所披露近 90 天回购 "+r.hk90.toFixed(r.hk90<10?2:1)+" 亿港元，最近一次 "+r.hk90_last);
    n.push((hasT?"表里是当年实际付出的现金，多数公司付的是上一年的股息，所以和上面近 12 个月的分红率会有差别。":"")+"回购是毛额，没有扣股权激励增发。来源 Yahoo。");
    n.forEach(function(x){ box.appendChild(el("div","sr-n","· "+x)); });
  }
  function mount(box,code,o){
    box.style.display="none"; box._sr=code;
    load().then(function(d){ if(box._sr===code) draw(box,(d.stocks||{})[code],o||{}); });
  }
  window.ZZSR={mount:mount};
})();
