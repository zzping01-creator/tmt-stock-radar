/* 观点跟踪（加密数据）：投资逻辑、改观条件、牛熊目标价 + 触发检查。依赖 assets/site.js（ZZ）和 assets/vault.js（ZZV）。
   数据：data/views.enc.json（scripts/views.py 生成，和行业跟踪同一把钥匙）。条件在浏览器里用公开数据检查：
   latest.json（价格、预期修正、综合分、拥挤度）、assets/peband_bbg.js（全站统一的下一年 PE，要先加载）、squeeze.json（淡仓）、earnings_calendar.json、
   data/prices/<基准>.csv（相对收益）、我的模型 SOTP、行业跟踪 kpi（同样解密）。 */
(function(){
  "use strict";
  var Z=window.ZZ, el=Z.el, isN=Z.isNum, P=null, VIEWS=null;
  function j(u){ return fetch(u+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); }); }
  function txt(u){ return fetch(u+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.text(); }); }
  function today(){ var d=new Date(Date.now()+8*3600e3); return d.toISOString().slice(0,10); }
  function days(a,b){ return Math.round((Date.parse(b)-Date.parse(a))/864e5); }

  var M={
    price:{name:"现价", unit:"", near:"rel5"},
    ret:{name:"建立观点以来涨跌", unit:"%", near:2},
    rel:{name:"建立观点以来相对基准", unit:"%", near:2},
    eps30:{name:"EPS 预期 30 天修正", unit:"%", near:2},
    eps90:{name:"EPS 预期 90 天修正", unit:"%", near:2},
    breadth:{name:"上调广度（30 天）", unit:"%", near:5},
    pe:{name:"下一年 PE", unit:"x", near:"rel5"},
    pe_z:{name:"PE 相对 5 年均值（σ）", unit:"σ", near:0.3},
    score:{name:"综合分", unit:"", near:5},
    crowd:{name:"拥挤度", unit:"", near:5},
    short:{name:"淡仓占流通股", unit:"%", near:"rel10"},
    short_chg4:{name:"淡仓 4 周变化", unit:"%", near:5},
    kpi:{name:"近 3 月同比", unit:"%", near:2},
    kpi1:{name:"单月同比", unit:"%", near:2}
  };

  /* 公开数据（只读一次） */
  function ctx(){
    if(P) return P;
    var soft=function(p){ return p.catch(function(){ return null; }); };
    P=Promise.all([j("data/latest.json"), null, soft(j("data/squeeze.json")), soft(j("data/earnings_calendar.json")), soft(j("data/my_models/index.json")), soft(j("data/us.json"))]).then(function(a){
      var C={latest:a[0], S:{}, PB:{}, SQ:{}, EC:{}, MM:a[4]||{}, bench:{}, model:{}, ind:{}};
      (a[0].stocks||[]).forEach(function(s){ C.S[s.code]=s; });
      ((a[2]||{}).stocks||[]).forEach(function(s){ C.SQ[s.code]=s; });
      ((a[3]||{}).rows||[]).forEach(function(r){ if(!C.EC[r.code]) C.EC[r.code]=r; });
      /* 全球股市：字段名不同，补成和自选股一样 */
      C.US={}; C.urel={};
      ((a[5]||{}).stocks||[]).forEach(function(s){ if(C.S[s.code]) return; C.US[s.code]=1;
        C.S[s.code]={code:s.code, name:s.cn||s.name, price:s.price, benchmark:s.benchmark, signal:s.signal, score:s.score, crowd:s.crowd, currency:s.ccy, pe_fy1:s.pe_fy1, _us:true,
          eps_rev_30d:s.eps_rev_30d, eps_rev_90d:s.eps_rev_90d, rev_breadth:s.rev_breadth};
        if(s.next_earnings&&!C.EC[s.code]) C.EC[s.code]={code:s.code, date:s.next_earnings, status:"确定"}; });
      return C;
    });
    return P;
  }
  /* data/views.enc.json：v2 按股票分别加密 {v:2, items:{代码:{key,iv,ct,at,src}}}；v1 是整份加密的旧格式 */
  var RAW=null;
  function views(){
    if(VIEWS) return VIEWS;
    var ZV=window.ZZV;
    VIEWS=fetch("data/views.enc.json?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(r.status===404) return null; if(!r.ok) throw new Error(r.status); return r.json(); })
      .then(function(e){
        RAW=e;
        if(!e) return {};
        if(e.v!==2) return ZV.decryptBlob(e).then(function(d){ return d.views||{}; });
        var codes=Object.keys(e.items||{});
        return Promise.all(codes.map(function(c){ return ZV.decryptBlob(e.items[c]); })).then(function(a){ var o={}; codes.forEach(function(c,i){ o[c]=a[i]; o[c]._at=e.items[c].at; o[c]._src=e.items[c].src; }); return o; });
      }).catch(function(e){ VIEWS=null; throw e; });
    return VIEWS;
  }
  function reset(){ VIEWS=null; }
  /* 每只股票额外要读的：基准价格、我的模型 SOTP、行业跟踪 */
  function extra(C, code, V){
    var s=C.S[code]||{}, b=s._us?null:(V.set_bench||s.benchmark), jobs=[];  /* 全球股市没有基准价格文件，相对收益用个股明细里的相对走势 */
    if(b && C.bench[b]===undefined){ C.bench[b]=txt("data/prices/"+encodeURIComponent(b)+".csv").then(function(t){ var L=t.trim().split("\n"), x=L[L.length-1].split(","); return {d:x[0], v:+x[1]}; }).catch(function(){ return null; }); }
    if(b) jobs.push(C.bench[b]);
    if(window.ZZPB) jobs.push((C.US[code]?ZZPB.us():ZZPB.watch()).then(function(m){ C.PB[code]=m[code]||{}; }).catch(function(){}));
    if(C.MM[code] && C.model[code]===undefined){ C.model[code]=j("data/my_models/"+encodeURIComponent(code)+".json").then(function(m){ var t=((m.sotp||{}).totals||[]).filter(function(x){ return /^TP/.test(x.k); }).pop(); return t?t.v[0]:null; }).catch(function(){ return null; }); }
    if(C.model[code]) jobs.push(C.model[code]);
    var needK=(V.change_mind||[]).some(function(c){ return c&&c.when&&/^kpi/.test(c.when.trim()); });
    if(needK && C.ind[code]===undefined){ C.ind[code]=window.ZZV.get(code).catch(function(){ return null; }); }
    if(C.ind[code]) jobs.push(C.ind[code]);
    if(C.US[code]){
      if(V.set_rel&&C.urel[code]===undefined) C.urel[code]=j("data/us/detail/"+encodeURIComponent(code)+".json").then(function(d){ var r=((d.chart||{}).rel||[]).filter(isN); C.urel[code]=r.length?r[r.length-1]:null; }).catch(function(){ C.urel[code]=null; });
      if(C.urel[code]&&C.urel[code].then) jobs.push(C.urel[code]);
    }
    return Promise.all(jobs).then(function(){
      return Promise.all([b?C.bench[b]:null, C.model[code]||null, C.ind[code]||null]);
    });
  }

  function factor(s,k){ if(s._us) return isN(s[k])?s[k]:null; var out=null; ["fundamental","technical","flow"].forEach(function(L){ ((s.layers||{})[L]||{factors:[]}).factors.forEach(function(f){ if(f.key===k) out=f.raw; }); }); return out; }
  function metric(C, code, V, X, key){
    var s=C.S[code]||{}, m=key.split(":"), k=m[0], id=m[1];
    var pb=C.PB[code]||{}, sq=C.SQ[code]||{}, bp=X[0];
    var ret=isN(s.price)&&isN(V.set_price)&&V.set_price>0? (s.price/V.set_price-1)*100 : null;
    switch(k){
      case "price": return s.price;
      case "ret": return ret;
      case "rel": if(V.set_rel&&isN(C.urel&&C.urel[code])) return (C.urel[code]/V.set_rel-1)*100;
        return isN(ret)&&bp&&isN(V.set_bench_px)&&V.set_bench_px>0? ret-(bp.v/V.set_bench_px-1)*100 : null;
      case "eps30": return factor(s,"eps_rev_30d");
      case "eps90": return factor(s,"eps_rev_90d");
      case "breadth": return factor(s,"rev_breadth");
      case "pe": return isN(pb.pe)?pb.pe:null;
      case "pe_z": return isN(pb.z)?pb.z:null;
      case "score": return s.score;
      case "crowd": return s.crowd;
      case "short": return sq.sfc_pct;
      case "short_chg4": return sq.sfc_chg4;
      case "kpi": case "kpi1":
        var D=X[2]; if(!D) return null;
        var K=(D.kpis||[]).filter(function(x){ return x.id===id; })[0]; if(!K||!K.st) return null;
        var y=k==="kpi"?K.st.yoy3:K.st.yoy1; return isN(y)? y*100 : null;
    }
    return null;
  }
  function mname(C, code, key, X){
    var m=key.split(":"), k=m[0];
    if(k==="kpi"||k==="kpi1"){ var D=X[2], K=D&&(D.kpis||[]).filter(function(x){ return x.id===m[1]; })[0]; return (K?K.name:m[1])+" "+M[k].name; }
    return (M[k]||{}).name||key;
  }
  function tpf(v){ return isN(v)? Z.f(v, Math.abs(v)>=100?0:(Math.abs(v)>=10?1:2)) : "—"; }
  function fmt(key,v){ var k=key.split(":")[0], u=(M[k]||{}).unit; if(!isN(v)) return "—";
    if(k==="price") return Z.f(v, v>=100?1:2);
    if(u==="%") return Z.sgn(v,1)+"%"; if(u==="x") return Z.f(v,1)+"x"; if(u==="σ") return Z.sgn(v,2)+"σ"; return Z.f(v,0); }
  function nearOf(key,thr,v){ var n=(M[key.split(":")[0]]||{}).near; if(n==="rel5") return Math.abs(v-thr)<=Math.abs(thr)*0.05; if(n==="rel10") return Math.abs(v-thr)<=Math.abs(thr)*0.10; return Math.abs(v-thr)<=n; }
  var RE=/^\s*([a-z_][a-z0-9_]*(?::[A-Za-z0-9_]+)?)\s*(<=|>=|<|>)\s*(-?\d+(?:\.\d+)?)\s*%?\s*$/;
  function cmp(op,a,b){ return op==="<"?a<b:op===">"?a>b:op==="<="?a<=b:a>=b; }

  /* 检查一只股票：返回改观条件逐条状态 + 自动提醒 */
  function evaluate(C, code, V, X){
    var s=C.S[code]||{}, t=today(), out={code:code, name:s.name||V.name||code, rules:[], auto:[], level:0};
    var LV={hit:3, near:2, info:1, ok:0, na:0, manual:0};
    (V.change_mind||[]).forEach(function(c){
      if(typeof c==="string") c={text:c};
      var r={text:c.text||c.when||"", when:c.when||"", state:"manual"};
      var m=c.when&&RE.exec(c.when);
      if(m){ var v=metric(C,code,V,X,m[1]), thr=+m[3]; r.key=m[1]; r.op=m[2]; r.thr=thr; r.v=v; r.mn=mname(C,code,m[1],X); r.vf=fmt(m[1],v); r.tf=fmt(m[1],thr);
        r.state=!isN(v)?"na":(cmp(m[2],v,thr)?"hit":(nearOf(m[1],thr,v)?"near":"ok")); }
      out.rules.push(r);
    });
    var px=s.price, tp=isN(V.tp)?V.tp:X[1], st=V.stance||"";
    out.tp=tp; out.tpSrc=isN(V.tp)?"":(isN(X[1])?"我的模型 SOTP":"");
    function au(level,text,kind){ out.auto.push({level:level, text:text, kind:kind}); }
    if(isN(px)){
      if(isN(V.bull_tp)){ if(px>=V.bull_tp) au("hit","股价 "+fmt("price",px)+" 已到牛市目标价 "+V.bull_tp,"目标价"); else if(px>=V.bull_tp*0.95) au("near","股价离牛市目标价 "+V.bull_tp+" 不到 5%","目标价"); }
      if(isN(V.bear_tp)){ if(px<=V.bear_tp) au("hit","股价 "+fmt("price",px)+" 已跌到熊市目标价 "+V.bear_tp,"目标价"); else if(px<=V.bear_tp*1.05) au("near","股价离熊市目标价 "+V.bear_tp+" 不到 5%","目标价"); }
      if(isN(tp)){
        if(st==="多"&&px>=tp) au("hit","股价已到基准目标价 "+tpf(tp)+"：复核是否上调目标价或减仓","目标价");
        else if(st==="空"&&px<=tp) au("hit","股价已到空头目标价 "+tpf(tp)+"：复核是否回补","目标价");
      }
    }
    if(V.review){ var dr=days(t,String(V.review)); if(dr<=0) au("hit","到复核日期（"+V.review+"）","复核"); else if(dr<=14) au("near",dr+" 天后到复核日期（"+V.review+"）","复核"); }
    var e=C.EC[code]; if(e&&e.date){ var de=days(t,e.date); if(de>=0&&de<=14) au("info",de+" 天后业绩（"+e.date+(e.status&&e.status!=="确定"?"，"+e.status:"")+"）：业绩前过一遍观点","业绩"); }
    if(V.updated){ var du=days(String(V.updated),t); if(du>90) au("info","观点 "+du+" 天没更新","过期"); }
    if((st==="多"&&s.signal==="谨慎")||(st==="空"&&s.signal==="积极")) au("info","打分信号「"+s.signal+"」（综合分 "+Z.f(s.score,0)+"）与观点方向相反","打分");
    out.rules.forEach(function(r){ out.level=Math.max(out.level,LV[r.state]); });
    out.auto.forEach(function(a){ out.level=Math.max(out.level,LV[a.level]); });
    out.nHit=out.rules.filter(function(r){ return r.state==="hit"; }).length+out.auto.filter(function(a){ return a.level==="hit"; }).length;
    out.nNear=out.rules.filter(function(r){ return r.state==="near"; }).length+out.auto.filter(function(a){ return a.level==="near"; }).length;
    var ret=metric(C,code,V,X,"ret"), rel=metric(C,code,V,X,"rel"); out.ret=ret; out.rel=rel; out.px=px; out.ccy=s.currency;
    return out;
  }

  /* 全部观点 + 检查结果 */
  function all(){
    return Promise.all([views(), ctx()]).then(function(a){
      var V=a[0], C=a[1], codes=Object.keys(V);
      return Promise.all(codes.map(function(c){ return extra(C,c,V[c]).then(function(X){ return {code:c, V:V[c], E:evaluate(C,c,V[c],X)}; }); }))
        .then(function(rows){ return {rows:rows, C:C}; });
    });
  }
  /* 提醒清单：触发 > 接近 > 提示 */
  function alerts(rows){
    var out=[], R={hit:3, near:2, info:1};
    rows.forEach(function(x){ var E=x.E;
      E.rules.forEach(function(r){ if(r.state==="hit"||r.state==="near") out.push({code:x.code, name:E.name, level:r.state, kind:"改观条件", text:r.text, detail:r.mn+" "+r.vf+"（条件 "+r.op+" "+r.tf+"）"}); });
      E.auto.forEach(function(a){ out.push({code:x.code, name:E.name, level:a.level, kind:a.kind, text:a.text, detail:""}); });
    });
    out.sort(function(a,b){ return R[b.level]-R[a.level]; });
    return out;
  }

  var LVN={hit:"触发", near:"接近", info:"提示", ok:"未触发", na:"无数据", manual:"自己判断"};
  function lvTag(l){ return el("span",{cls:"vw-lv "+l},LVN[l]); }
  function pctS(v){ return Z.span(isN(v)?Z.sgn(v,1)+"%":"—", Z.cls(v)); }
  function stTag(st){ return el("span",{cls:"vw-st "+(st==="多"?"l":st==="空"?"s":"n")},st||"—"); }

  /* 价格标尺：熊 — 基准 — 牛，标出现价 */
  function ruler(px, bear, tp, bull){
    var pts=[px,bear,tp,bull].filter(isN); if(pts.length<2) return null;
    var lo=Math.min.apply(null,pts), hi=Math.max.apply(null,pts), pad=(hi-lo)*0.08||1; lo-=pad; hi+=pad;
    var w=el("div",{cls:"vw-rl"}), bar=el("div",{cls:"vw-rb"}); w.appendChild(bar);
    function pos(v){ return ((v-lo)/(hi-lo)*100).toFixed(2)+"%"; }
    if(isN(bear)&&isN(bull)){ var z=el("div",{cls:"vw-rz"}); z.style.left=pos(bear); z.style.width=((bull-bear)/(hi-lo)*100).toFixed(2)+"%"; bar.appendChild(z); }
    function mk(v,lab,c){ if(!isN(v)) return; var m=el("div",{cls:"vw-rm "+c}); m.style.left=pos(v); m.appendChild(el("span",null,lab+" "+tpf(v))); bar.appendChild(m); }
    mk(bear,"熊","b"); mk(tp,"基准","t"); mk(bull,"牛","u"); mk(px,"现价","p");
    return w;
  }

  /* 一只股票的观点块（打分页个股卡片、观点跟踪页共用） */
  function renderCard(box, x, opt){
    opt=opt||{}; var V=x.V, E=x.E; box.innerHTML="";
    var h=el("div",{cls:"vw-h"}); h.appendChild(el("b",null,opt.title||"我的观点")); h.appendChild(stTag(V.stance));
    if(V.rating) h.appendChild(el("span",{cls:"vw-rt"},V.rating));
    if(V.conviction) h.appendChild(el("span",{cls:"vw-m"},"信心 "+V.conviction));
    h.appendChild(el("span",{cls:"vw-m"},"更新 "+(V.updated||"—")+(V.horizon?" · 期限 "+V.horizon:"")+(V.review?" · 复核 "+V.review:"")));
    if(E.level>=2) h.appendChild(lvTag(E.nHit?"hit":"near"));
    if(opt.link) { var a=el("a",{cls:"vw-lk",href:opt.link},opt.linkText||"观点跟踪 →"); h.appendChild(a); }
    box.appendChild(h);
    if(V.summary) box.appendChild(el("p",{cls:"vw-sum"},String(V.summary)));

    var K=el("div",{cls:"vw-k"});
    function kp(k,b,sm,c){ var d=el("div"); d.appendChild(el("i",null,k)); var bb=el("b",{cls:c||""}); if(typeof b==="string") bb.textContent=b; else bb.appendChild(b); d.appendChild(bb); if(sm) d.appendChild(el("small",null,sm)); K.appendChild(d); }
    var px=E.px, up=function(t){ return isN(t)&&isN(px)? (t/px-1)*100 : null; };
    kp("现价", fmt("price",px), E.ccy||"");
    if(isN(E.tp)) kp("基准目标价", tpf(E.tp), "空间 "+(isN(up(E.tp))?Z.sgn(up(E.tp),0)+"%":"—")+(E.tpSrc?" · "+E.tpSrc:""), up(E.tp)>=0?"up":"dn");
    if(isN(V.bull_tp)) kp("牛市", tpf(V.bull_tp), "空间 "+Z.sgn(up(V.bull_tp),0)+"%");
    if(isN(V.bear_tp)) kp("熊市", tpf(V.bear_tp), "空间 "+Z.sgn(up(V.bear_tp),0)+"%");
    if(isN(V.bull_tp)&&isN(V.bear_tp)&&isN(px)&&V.bear_tp<px){ var rr=(V.bull_tp-px)/(px-V.bear_tp); kp("上下空间比", Z.f(rr,1), "牛市空间 ÷ 熊市跌幅"); }
    if(V.set_date) { var d=el("span"); d.appendChild(pctS(E.ret)); kp("建立以来", d, V.set_date+" @ "+fmt("price",V.set_price)+(isN(E.rel)?" · 相对 "+Z.sgn(E.rel,1)+"%":"")); }
    box.appendChild(K);
    var rl=ruler(px,V.bear_tp,E.tp,V.bull_tp); if(rl) box.appendChild(rl);

    var G=el("div",{cls:"vw-g"});
    [[(V.bear_case||[]).length?"看多理由":"投资逻辑","thesis"],["看空理由","bear_case"],["催化剂","catalysts"],["主要风险","risks"]].forEach(function(p){ var a=V[p[1]]; if(!a||!a.length) return; var d=el("div"); d.appendChild(el("h4",null,p[0])); var ul=el("ul"); a.forEach(function(z){ if(z) ul.appendChild(el("li",null,String(z))); }); d.appendChild(ul); G.appendChild(d); });
    if(G.children.length) box.appendChild(G);
    function grid(title, heads, rows, cls){ if(!rows.length) return; box.appendChild(el("h4",null,title));
      var t=el("table",{cls:"vw-t vw-dp "+cls}), th=el("tr"); heads.forEach(function(z){ th.appendChild(el("th",{cls:"l"},z)); }); t.appendChild(el("thead")).appendChild(th); var tb=el("tbody"); t.appendChild(tb);
      rows.forEach(function(r){ var tr=el("tr"); r.forEach(function(z,i){ var td=el("td",{cls:"l wrap","data-h":heads[i]}); if(i===0) td.appendChild(el("b",null,z||"")); else td.textContent=z||"—"; tr.appendChild(td); }); tb.appendChild(tr); }); box.appendChild(t); }
    grid("关键分歧",["分歧","多方怎么看","空方怎么看","看什么能分出对错"],(V.debates||[]).map(function(z){ return [z.q,z.bull,z.bear,z.watch]; }),"");
    var ST={"牛":V.bull_tp,"基准":E.tp,"熊":V.bear_tp};
    grid("牛 / 基准 / 熊情景",["情景","假设","目标价怎么算"],(V.scenarios||[]).map(function(z){ var v=ST[z.name]; return [z.name+(isN(v)?" "+tpf(v)+(isN(px)?"（"+Z.sgn(up(v),0)+"%）":""):""),z.assume,z.calc]; }),"");

    if(E.rules.length){
      box.appendChild(el("h4",null,"什么情况下改观点"));
      var t=el("table",{cls:"vw-t"}), th=el("tr"); ["条件","检查","当前","状态"].forEach(function(z,i){ th.appendChild(el("th",{cls:i<2?"l":""},z)); }); t.appendChild(el("thead")).appendChild(th); var tb=el("tbody"); t.appendChild(tb);
      E.rules.forEach(function(r){ var tr=el("tr",{cls:"vw-"+r.state}); tr.appendChild(el("td",{cls:"l wrap"},r.text));
        tr.appendChild(el("td",{cls:"l"},r.key? r.mn+" "+r.op+" "+r.tf : "—"));
        tr.appendChild(el("td",null,r.key?r.vf:"")); var c=el("td"); c.appendChild(lvTag(r.state)); tr.appendChild(c); tb.appendChild(tr); });
      var sc=el("div",{cls:"vw-sc"}); sc.appendChild(t); box.appendChild(sc);
    }
    if(E.auto.length){ var ul2=el("ul",{cls:"vw-au"}); E.auto.forEach(function(a){ var li=el("li"); li.appendChild(lvTag(a.level)); li.appendChild(document.createTextNode(a.text)); ul2.appendChild(li); }); box.appendChild(ul2); }
    if(V.note) box.appendChild(el("div",{cls:"vw-n"},String(V.note)));
    var H=V.history||[]; if(H.length>1 && !opt.noHist){
      var s=H.slice().reverse().map(function(z){ return z.date+"："+(z.stance||"")+(z.rating?" "+z.rating:"")+(isN(z.tp)?" · 目标 "+z.tp:"")+(isN(z.bull_tp)||isN(z.bear_tp)?" · 牛 "+(z.bull_tp||"—")+" / 熊 "+(z.bear_tp||"—"):"")+(isN(z.price)?" · 当时股价 "+fmt("price",z.price):""); });
      box.appendChild(el("div",{cls:"vw-n"},"变更记录："+s.join("；")));
    }
  }


  /* 个股拆解页的精简卡片：方向、简短 thesis、目标价与距离、已触发 / 接近的提醒；完整内容在观点跟踪页 */
  function renderCompact(box, x){
    var V=x.V, E=x.E, px=E.px; box.innerHTML=""; box.className="vw vw-c";
    var h=el("div",{cls:"vw-h"}); h.appendChild(el("b",null,"我的观点")); h.appendChild(stTag(V.stance));
    if(V.rating) h.appendChild(el("span",{cls:"vw-rt"},V.rating));
    if(V.conviction) h.appendChild(el("span",{cls:"vw-m"},"信心 "+V.conviction));
    h.appendChild(el("span",{cls:"vw-m"},"更新 "+(V.updated||"—")+(V.horizon?" · "+V.horizon:"")));
    h.appendChild(el("a",{cls:"vw-lk",href:"views.html#"+x.code},"完整观点与改观条件 →")); h.appendChild(el("a",{cls:"vw-ed",href:"views.html#edit="+x.code},"编辑"));
    box.appendChild(h);
    var thesis=V.summary||((V.thesis||[]).filter(Boolean).slice(0,2).join("；"));
    box.appendChild(thesis? el("p",{cls:"vw-sum"},thesis) : el("p",{cls:"vw-sum vw-pend"},"投资 thesis 待补（一两句话）"));
    var row=el("div",{cls:"vw-row"});
    function it(lab,v,sub){ var d=el("div"); d.appendChild(el("i",null,lab)); d.appendChild(el("b",null,v)); if(sub) d.appendChild(sub); row.appendChild(d); }
    function dist(t){ if(!isN(t)||!isN(px)) return null; var u=(t/px-1)*100; return Z.span(Z.sgn(u,0)+"%",Z.cls(u)); }
    it("现价",fmt("price",px));
    if(isN(V.bear_tp)) it("熊市",tpf(V.bear_tp),dist(V.bear_tp));
    if(isN(E.tp)) it("基准"+(E.tpSrc?"（模型）":""),tpf(E.tp),dist(E.tp));
    if(isN(V.bull_tp)) it("牛市",tpf(V.bull_tp),dist(V.bull_tp));
    if(V.set_date&&isN(E.ret)){ var s=el("span"); s.appendChild(pctS(E.ret)); if(isN(E.rel)){ s.appendChild(document.createTextNode(" · 相对 ")); s.appendChild(pctS(E.rel)); } it("建立以来（"+V.set_date.slice(5)+"）","",s); }
    box.appendChild(row);
    var rl=ruler(px,V.bear_tp,E.tp,V.bull_tp); if(rl) box.appendChild(rl);
    var L=alerts([x]).filter(function(a){ return a.level!=="info"; });
    if(L.length){ var ul=el("ul",{cls:"vw-au"}); L.forEach(function(a){ var li=el("li"); li.appendChild(lvTag(a.level)); li.appendChild(document.createTextNode(a.text+(a.detail?"（"+a.detail+"）":""))); ul.appendChild(li); }); box.appendChild(ul); }
    else { var n=E.rules.length; box.appendChild(el("div",{cls:"vw-n"},n? n+" 条改观条件都未触发或接近" : "还没写改观条件")); }
  }
  function renderEmpty(box, code){
    box.innerHTML=""; box.className="vw vw-c vw-e";
    var h=el("div",{cls:"vw-h"}); h.appendChild(el("b",null,"我的观点")); h.appendChild(el("span",{cls:"vw-m"},"还没写：方向、一两句投资 thesis、牛 / 基准 / 熊目标价、改观条件，口述给 Claude 即可"));
    h.appendChild(el("a",{cls:"vw-lk",href:"views.html#edit="+code},"写观点 →")); box.appendChild(h);
  }
  function lockMsg(box,title){ box.innerHTML=""; box.appendChild(el("div",{cls:"vw-n"},(title||"我的观点")+"：口令已失效，请刷新页面重新输入进站口令")); }

  /* 打分页个股卡片：精简观点；没写的显示占位（opt.hideEmpty 时隐藏） */
  function mount(box, code, opt){
    opt=opt||{};
    var go=function(){ all().then(function(A){ var x=A.rows.filter(function(r){ return r.code===code; })[0]; box.style.display="";
        if(!x){ if(opt.hideEmpty) box.style.display="none"; else renderEmpty(box,code); return; }
        if(opt.full) renderCard(box,x,{link:"views.html#"+code}); else renderCompact(box,x); })
      .catch(function(e){ if(e.message==="need"){ box.style.display=""; lockMsg(box); window.ZZV.onUnlock(go); } else box.style.display="none"; }); };
    go();
  }
  /* 首页：提醒清单 */
  function mountAlerts(box, opt){
    opt=opt||{};
    var go=function(){ all().then(function(A){ box.innerHTML="";
        if(!A.rows.length){ box.appendChild(el("div",{cls:"note"},"还没有写观点。把某只股票的投资逻辑、改观条件、牛熊目标价发给我，就会在这里提醒。")); return; }
        var L=alerts(A.rows).filter(function(a){ return opt.all||a.level!=="info"; });
        var nh=A.rows.filter(function(r){ return r.E.nHit; }).length;
        if(!L.length){ box.appendChild(el("div",{cls:"note"},A.rows.length+" 只有观点，改观条件都没有触发或接近。")); return; }
        L.slice(0,opt.limit||6).forEach(function(a){ var d=el("div"); d.appendChild(lvTag(a.level)); var t=el("div",{style:"flex:1;min-width:0"}); var ln=el("a",{href:"views.html#"+a.code},a.name); t.appendChild(ln); t.appendChild(document.createTextNode(" "+a.text)); if(a.detail) t.appendChild(el("div",{cls:"vw-d"},a.detail)); d.appendChild(t); box.appendChild(d); });
        if(L.length>(opt.limit||6)) box.appendChild(el("div",{cls:"note"},"另有 "+(L.length-(opt.limit||6))+" 条，见观点跟踪页"));
      }).catch(function(e){ box.innerHTML=""; if(e.message==="need"){ lockMsg(box,"观点提醒"); window.ZZV.onUnlock(go); } else box.appendChild(el("div",{cls:"note"},"读取失败："+e.message)); }); };
    go();
  }

  var css=".vw{border:1px solid #333;border-left:4px solid #800000;margin:10px 0 12px;padding:10px 12px;background:#fff}"+
    ".vw-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 10px;margin-bottom:8px}.vw-h b{font-size:15px;color:#222}.vw-m{font-size:12px;color:#777}.vw-rt{font-size:12.5px;font-weight:600}.vw-lk{margin-left:auto;font-size:12px}"+
    ".vw-st{display:inline-block;font-size:11.5px;line-height:18px;padding:0 7px;color:#fff;background:#777}.vw-st.l{background:#800000}.vw-st.s{background:#2f7d55}"+
    ".vw-lv{display:inline-block;font-size:11px;line-height:17px;padding:0 5px;border:1px solid #bbb;color:#777;white-space:nowrap;margin-right:6px;vertical-align:1px}.vw-lv.hit{background:#800000;border-color:#800000;color:#fff}.vw-lv.near{border-color:#111;color:#111;font-weight:600}.vw-lv.info{border-color:#b5b5b5;color:#555}.vw-lv.ok{border-color:#ddd;color:#999}"+
    ".vw-k{display:grid;grid-template-columns:repeat(auto-fit,minmax(118px,1fr));gap:1px;background:#e4e4e4;border:1px solid #e4e4e4;margin-bottom:8px}.vw-k>div{background:#fff;padding:6px 9px}.vw-k i{display:block;font-style:normal;font-size:11px;color:#777}.vw-k b{display:block;font-size:17px;font-variant-numeric:tabular-nums}.vw-k b.up{color:#800000}.vw-k b.dn{color:#2f7d55}.vw-k small{display:block;font-size:10.5px;color:#777;line-height:1.3}"+
    ".vw-rl{padding:22px 8px 20px;margin-bottom:2px}.vw-rb{position:relative;height:4px;background:#e4e4e4}.vw-rz{position:absolute;top:0;height:4px;background:#e6c5c5}"+
    ".vw-rm{position:absolute;top:-4px;width:2px;height:12px;margin-left:-1px;background:#777}.vw-rm span{position:absolute;bottom:13px;left:50%;transform:translateX(-50%);font-size:10.5px;color:#777;white-space:nowrap}"+
    ".vw-rm.u{background:#800000}.vw-rm.u span{color:#800000}.vw-rm.b{background:#2f7d55}.vw-rm.b span{color:#2f7d55}.vw-rm.p{background:#111;width:3px;height:16px;top:-6px}.vw-rm.p span{color:#111;font-weight:700;bottom:auto;top:17px}"+
    ".vw-g{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:4px 18px}.vw h4{margin:8px 0 3px;font-size:13px}.vw ul{margin:0;padding-left:18px}.vw li{font-size:13px;line-height:1.55;white-space:normal}"+
    ".vw-t{width:100%;border-collapse:collapse}.vw-t th{font-size:11.5px;padding:4px 6px;text-align:right;color:#555;background:none!important;border-bottom:1px solid #ccc;font-weight:600}.vw-t td{font-size:12.5px;padding:4px 6px;text-align:right;border-bottom:1px solid #eee;font-variant-numeric:tabular-nums}.vw-t .l{text-align:left}.vw-t td.wrap{white-space:normal;min-width:160px}.vw-t tr.vw-hit td{background:#fbf1f1}"+
    ".vw-ed{font-size:12px;border:1px solid #800000;padding:0 6px;line-height:18px}.vw-sum{margin:0 0 8px;font-size:13.5px;line-height:1.6;color:#222;white-space:normal}.vw-pend{color:#999;font-style:italic}"+
    ".vw-c{padding:8px 12px}.vw-e{border-color:#ddd;border-left-color:#ccc;background:#fcfcfc}.vw-e .vw-h{margin:0}.vw-e b{font-size:13px;color:#777}"+
    ".vw-row{display:flex;flex-wrap:wrap;gap:4px 22px;margin-bottom:2px}.vw-row>div{min-width:70px}.vw-row i{display:block;font-style:normal;font-size:11px;color:#777}.vw-row b{font-size:15px;font-variant-numeric:tabular-nums;margin-right:6px}.vw-row span{font-size:12px}"+
    ".vw-dp td{vertical-align:top;line-height:1.55}.vw-dp td:first-child{width:19%;min-width:0}.vw-dp td.wrap{min-width:0}@media(max-width:600px){.vw .vw-dp{min-width:0}.vw-dp thead{display:none}.vw-dp tr{display:block;border-bottom:1px solid #ccc;padding:4px 0}.vw-dp td{display:block;border:0;padding:2px 0}.vw-dp td:first-child{width:auto}.vw-dp td+td:before{content:attr(data-h)\"：\";color:#777;font-size:11.5px}}"+
    ".vw-sc{overflow-x:auto;-webkit-overflow-scrolling:touch}@media(max-width:600px){.vw-t{min-width:520px}}ul.vw-au{list-style:none;padding:0;margin:8px 0 0}ul.vw-au li{font-size:12.5px;padding:2px 0}.vw-n{font-size:11.5px;color:#777;margin-top:6px;line-height:1.5;white-space:normal}.vw-d{font-size:11.5px;color:#777}";
  var st=document.createElement("style"); st.textContent=css; document.head.appendChild(st);

  window.ZZVIEW={tpf:tpf, reset:reset, metricOK:function(w){ var m=RE.exec(w||""); if(!m) return false; var k=m[1].split(":")[0]; return !!M[k]&&(k.indexOf("kpi")===0? m[1].indexOf(":")>0 : m[1].indexOf(":")<0); }, ctx:ctx, all:all, alerts:alerts, renderCard:renderCard, renderCompact:renderCompact, mount:mount, mountAlerts:mountAlerts, lvTag:lvTag, stTag:stTag, fmt:fmt, M:M};
})();
