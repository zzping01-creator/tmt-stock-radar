/* 行业跟踪（加密数据）：口令解密 + 个股卡片「行业跟踪」块 + 跨公司边际变化表。依赖 assets/site.js（ZZ）。
   数据：data/industry_db/<代码>.enc.json（scripts/industry_db.py 生成，RSA-OAEP 包 AES-GCM 密钥），
   私钥在 data/industry_db/vault.json 里，用口令（PBKDF2-SHA256）加密。口令只在本机浏览器里用，不上传。 */
(function(){
  "use strict";
  var Z=window.ZZ, el=Z.el, BASE="data/industry_db/", KEY=null, VAULT=null, IDX=null, CACHE={}, WAIT=[];
  var LS="zzv_pw";
  function ub(s){ var b=atob(s), u=new Uint8Array(b.length); for(var i=0;i<b.length;i++) u[i]=b.charCodeAt(i); return u; }
  function j(u){ return fetch(u+"?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error(r.status); return r.json(); }); }
  function getPw(){ try{ return localStorage.getItem(LS)||sessionStorage.getItem(LS); }catch(e){ return null; } }
  function setPw(pw,keep){ try{ sessionStorage.setItem(LS,pw); if(keep) localStorage.setItem(LS,pw); else localStorage.removeItem(LS); }catch(e){} }
  function clearPw(){ try{ localStorage.removeItem(LS); sessionStorage.removeItem(LS); }catch(e){} KEY=null; CACHE={}; }

  function unlock(pw){
    var S=crypto.subtle;
    return (VAULT?Promise.resolve(VAULT):j(BASE+"vault.json").then(function(v){ VAULT=v; return v; })).then(function(V){
      var p=V.priv;
      return S.importKey("raw",new TextEncoder().encode(pw),"PBKDF2",false,["deriveKey"]).then(function(b){
        return S.deriveKey({name:"PBKDF2",salt:ub(p.salt),iterations:p.iter,hash:"SHA-256"},b,{name:"AES-GCM",length:256},false,["decrypt"]);
      }).then(function(k){ return S.decrypt({name:"AES-GCM",iv:ub(p.iv)},k,ub(p.ct)); })
        .then(function(der){ return S.importKey("pkcs8",der,{name:"RSA-OAEP",hash:"SHA-256"},false,["decrypt"]); })
        .then(function(k){ KEY=k; return k; });
    });
  }
  var UNL=null;  // 同时解多个文件时只推导一次钥匙（PBKDF2 60 万次很慢，首页曾因此要等 6–7 秒）
  function ensureKey(){
    if(KEY) return Promise.resolve(KEY);
    if(UNL) return UNL;
    var pw=getPw(); if(!pw) return Promise.reject(new Error("need"));
    UNL=unlock(pw).then(function(k){ UNL=null; return k; }, function(){ UNL=null; clearPw(); throw new Error("need"); });
    return UNL;
  }
  function get(code){ return getPath(BASE+encodeURIComponent(code)+".enc.json", code); }
  /* 任意密文文件（同一把钥匙），如观点跟踪 data/views.enc.json */
  function getPath(path, ck){
    ck=ck||path;
    if(CACHE[ck]) return Promise.resolve(CACHE[ck]);
    return ensureKey().then(function(){ return j(path); }).then(function(e){
      var S=crypto.subtle;
      return S.decrypt({name:"RSA-OAEP"},KEY,ub(e.key)).then(function(raw){ return S.importKey("raw",raw,"AES-GCM",false,["decrypt"]); })
        .then(function(k){ return S.decrypt({name:"AES-GCM",iv:ub(e.iv)},k,ub(e.ct)); })
        .then(function(buf){ var d=JSON.parse(new TextDecoder().decode(buf)); CACHE[ck]=d; return d; });
    });
  }
  /* 解一个密文块 {key, iv, ct}（要口令） */
  function decryptBlob(e){
    var S=crypto.subtle;
    return ensureKey().then(function(){ return S.decrypt({name:"RSA-OAEP"},KEY,ub(e.key)); })
      .then(function(raw){ return S.importKey("raw",raw,"AES-GCM",false,["decrypt"]); })
      .then(function(k){ return S.decrypt({name:"AES-GCM",iv:ub(e.iv)},k,ub(e.ct)); })
      .then(function(buf){ return JSON.parse(new TextDecoder().decode(buf)); });
  }
  /* 加密成 {key, iv, ct}：只用 vault.json 的公钥，格式与 scripts/vault.py encrypt_to 相同 */
  function b64(u){ var s="", a=new Uint8Array(u); for(var i=0;i<a.length;i+=0x8000) s+=String.fromCharCode.apply(null,a.subarray(i,i+0x8000)); return btoa(s); }
  function encryptBlob(obj){
    var S=crypto.subtle, iv=crypto.getRandomValues(new Uint8Array(12)), raw=crypto.getRandomValues(new Uint8Array(32));
    return (VAULT?Promise.resolve(VAULT):j(BASE+"vault.json").then(function(v){ VAULT=v; return v; })).then(function(V){
      return Promise.all([S.importKey("spki",ub(V.pub),{name:"RSA-OAEP",hash:"SHA-256"},false,["encrypt"]), S.importKey("raw",raw,"AES-GCM",false,["encrypt"])]);
    }).then(function(k){
      return Promise.all([S.encrypt({name:"RSA-OAEP"},k[0],raw), S.encrypt({name:"AES-GCM",iv:iv},k[1],new TextEncoder().encode(JSON.stringify(obj)))]);
    }).then(function(r){ return {key:b64(r[0]), iv:b64(iv), ct:b64(r[1])}; });
  }
  function index(){ return IDX?Promise.resolve(IDX):j(BASE+"index.json").then(function(x){ IDX=x||{}; return IDX; }).catch(function(){ IDX={}; return IDX; }); }

  /* 口令框：解锁成功后通知所有等待的块重画 */
  function lockBox(box, title){
    /* 正常情况下进站口令（assets/gate.js）已经解锁，这里只在口令失效时出现 */
    box.innerHTML="";
    var h=el("div",{cls:"it-h"}); h.appendChild(el("b",null,title||"行业跟踪")); h.appendChild(el("span",null,"口令已失效，请刷新页面重新输入进站口令")); box.appendChild(h);
  }

  /* 进站口令通过后（gate.js 发 zzunlock），重画等待中的块 */
  window.addEventListener("zzunlock",function(){ var w=WAIT; WAIT=[]; w.forEach(function(fn){ try{ fn(); }catch(e){} }); });

  function pct(v,d){ if(!Z.isNum(v)) return "—"; var x=(v*100).toFixed(d===undefined?0:d); if(Number(x)===0) x=Number(0).toFixed(d===undefined?0:d); return (Number(x)>0?"+":"")+x+"%"; }
  function pcs(v,d){ return Z.span(pct(v,d), Z.cls(v)); }
  function num(v,u){ if(!Z.isNum(v)) return "—"; var a=Math.abs(v), d=a>=1000?0:(a>=100?0:(a>=10?1:2)); return Number(v).toLocaleString("en-US",{maximumFractionDigits:d,minimumFractionDigits:0}); }
  function yoySeries(k){ var out=[]; if(k.freq==="M"){ for(var i=Math.max(12,k.v.length-24);i<k.v.length;i++){ var a=k.v[i], b=k.v[i-12]; out.push(Z.isNum(a)&&Z.isNum(b)&&b>0? a/b-1 : null); } } else { for(var q=Math.max(4,k.v.length-12);q<k.v.length;q++){ var x=k.v[q], y=k.v[q-4]; out.push(Z.isNum(x)&&Z.isNum(y)&&y>0? x/y-1 : null); } } return out; }
  function nz(x){ return !/^其他/.test(x.name); }
  function sc(t){ var d=el("div",{cls:"it-sc"}); d.appendChild(t); return d; }
  function tag(s){ var c=s.dir>0?"up":"dn"; return el("span",{cls:"it-tag "+c},s.kind==="模型"?"偏离模型":s.kind); }

  /* 个股卡片里的「行业跟踪」块 */
  function render(box, D){
    box.innerHTML="";
    var h=el("div",{cls:"it-h"}); h.appendChild(el("b",null,"行业跟踪"));
    h.appendChild(el("span",null,"数据至 "+(D.latest||"—")+" · 上传 "+D.updated+(D.version&&D.version.note?" · "+D.version.note:"")));
    box.appendChild(h);

    // 本月要点
    var sig=(D.signals||[]).slice(0,6);
    box.appendChild(el("h4",null,"本月边际变化"));
    if(!sig.length) box.appendChild(el("div",{cls:"it-none"},"本期各指标同比没有明显加速、减速或拐点，也没有偏离我的模型。"));
    else { var ul=el("ul",{cls:"it-sig"}); sig.forEach(function(s){ var li=el("li"); li.appendChild(tag(s)); li.appendChild(document.createTextNode(s.text)); ul.appendChild(li); }); box.appendChild(ul); }

    var g=el("div",{cls:"it-g"}); box.appendChild(g);
    var L=el("div"), R=el("div"); g.appendChild(L); g.appendChild(R);

    // 跟踪 vs 我的模型
    var MK=(D.kpis||[]).filter(function(k){ return k.model; });
    if(MK.length){
      L.appendChild(el("h4",null,"跟踪值 vs 我的模型")); var t=el("table"), th=el("tr");
      ["指标","季度","跟踪 · 季度至今同比","我的模型同比","差"].forEach(function(x,i){ th.appendChild(el("th",{cls:i?"":"l"},x)); }); var tb=el("tbody"); t.appendChild(el("thead")).appendChild(th); t.appendChild(tb);
      MK.forEach(function(k){ var tr=el("tr"), st=k.st, m=k.model, d=Z.isNum(st.qtd)&&Z.isNum(m.yoy)?st.qtd-m.yoy:null;
        tr.appendChild(el("td",{cls:"l"},k.name)); tr.appendChild(el("td",null,m.q+(m.est?"E":"")));
        var c=el("td"); c.appendChild(pcs(st.qtd)); c.appendChild(el("small",null,st.qn+" 个月")); tr.appendChild(c);
        var c2=el("td"); c2.appendChild(pcs(m.yoy)); tr.appendChild(c2);
        var c3=el("td"); var sp=el("span",{cls:Z.isNum(d)&&Math.abs(d)>=0.05?"it-b "+Z.cls(d):Z.cls(d)},Z.isNum(d)?(d>0?"+":"")+(d*100).toFixed(0)+"pp":"—"); c3.appendChild(sp); tr.appendChild(c3);
        tb.appendChild(tr); });
      L.appendChild(sc(t));
      L.appendChild(el("div",{cls:"it-note"},"跟踪同比 = 本季度已有月份合计 ÷ 去年同期同月份合计 − 1；我的模型同比 = 模型当季 ÷ 去年同季 − 1（模型版本 "+(MK[0].model.ver||"—")+"）。流水是充值口径，财报收入有递延，时间上会错开。"));
    }

    // 拉动 / 拖累
    (D.mixes||[]).forEach(function(m){
      if(!(m.up.length||m.down.length)) return;
      var w=el("div",{cls:"it-mix"}); w.appendChild(el("b",null,m.name+" · 近 3 月同比贡献"));
      var line=function(lab,arr){ if(!arr.length) return; var p=el("div"); p.appendChild(el("i",null,lab)); arr.forEach(function(x,i){ if(i) p.appendChild(document.createTextNode("、")); p.appendChild(document.createTextNode(x.name+" ")); p.appendChild(Z.span((x.contrib>0?"+":"")+(x.contrib*100).toFixed(1)+"pp",Z.cls(x.contrib))); }); w.appendChild(p); };
      line("拉动 ",m.up.filter(nz)); line("拖累 ",m.down.filter(nz)); L.appendChild(w);
    });

    // 指标表
    var K=D.kpis||[];
    var t2=el("table"), h2=el("tr");
    ["指标","最新","单月同比","近 3 月","前 3 月","同比走势"].forEach(function(x,i){ h2.appendChild(el("th",{cls:i?"":"l"},x)); });
    t2.appendChild(el("thead")).appendChild(h2); var b2=el("tbody"); t2.appendChild(b2);
    var grp=null;
    K.forEach(function(k){ var st=k.st;
      if(k.group!==grp){ grp=k.group; var gr=el("tr",{cls:"it-grp"}); gr.appendChild(el("td",{cls:"l",colspan:"6"},grp)); b2.appendChild(gr); }
      var tr=el("tr"); var n=el("td",{cls:"l"},k.name); tr.appendChild(n);
      var c=el("td"); c.appendChild(document.createTextNode(num(st.v))); c.appendChild(el("small",null,k.unit+" · "+st.last+(k.stale?"（停更）":""))); tr.appendChild(c); if(k.stale) tr.style.color="#999";
      var noY=!Z.isNum(st.yoy3);
      var a=el("td"); a.appendChild(pcs(st.yoy1)); tr.appendChild(a);
      var b=el("td"); if(noY&&Z.isNum(st.g3)){ b.appendChild(pcs(st.g3)); b.appendChild(el("small",null,"环比前 3 月")); } else b.appendChild(pcs(st.yoy3)); tr.appendChild(b);
      var c4=el("td"); c4.appendChild(pcs(st.yoy3p)); tr.appendChild(c4);
      var s=el("td"); s.appendChild(Z.spark(yoySeries(k),{w:96,h:18})); tr.appendChild(s);
      b2.appendChild(tr); });
    R.insertBefore(el("h4",null,"关键指标"),R.firstChild); R.appendChild(sc(t2));
    R.appendChild(el("div",{cls:"it-note"},"近 3 月 = 最近 3 个月合计的同比；前 3 月 = 再往前 3 个月。同比走势是近 24 个月逐月同比（红正绿负）。"));

    // 新游 pipeline
    var PL=D.pipeline||[], cols=D.pipeline_cols||[];
    if(PL.length){
      var w=el("div"); w.appendChild(el("h4",null,"待上线游戏")); var t3=el("table"), h3=el("tr");
      cols.forEach(function(c,i){ h3.appendChild(el("th",{cls:"l"},c.replace("进度/",""))); }); t3.appendChild(el("thead")).appendChild(h3); var b3=el("tbody"); t3.appendChild(b3);
      PL.forEach(function(r,i){ var tr=el("tr"); if(i>=6) tr.style.display="none"; tr.className="it-pl"; cols.forEach(function(c){ tr.appendChild(el("td",{cls:"l wrap"},r[c]||"")); }); b3.appendChild(tr); });
      w.appendChild(sc(t3));
      if(PL.length>6){ var mb=el("button",{cls:"it-more"},"展开全部 "+PL.length+" 款"); mb.addEventListener("click",function(){ t3.querySelectorAll("tr.it-pl").forEach(function(x){ x.style.display=""; }); mb.remove(); }); w.appendChild(mb); }
      box.appendChild(w);
    }
    if(D.caveat) box.appendChild(el("div",{cls:"it-note"},"口径："+D.caveat));
    if(D.version) box.appendChild(el("div",{cls:"it-note"},"数据库版本："+D.version.file+"（保存于 "+(D.version.file_saved||"—")+"，指纹 "+D.version.sha+"）"));
  }

  /* 入口：在 box 里放某只股票的行业跟踪（没有数据就隐藏） */
  function mount(box, code){
    index().then(function(I){
      if(!I[code]){ box.style.display="none"; return; }
      box.style.display="";
      var go=function(){ get(code).then(function(D){ try{ render(box,D); }catch(e){ box.innerHTML=""; box.appendChild(el("div",{cls:"pend"},"行业跟踪显示出错："+e.message)); } })
        .catch(function(e){ if(e.message==="need"){ lockBox(box); WAIT.push(go); } else { box.innerHTML=""; box.appendChild(el("div",{cls:"pend"},"行业跟踪读取失败："+e.message)); } }); };
      go();
    });
  }

  /* 跨公司：本月边际变化（互联网页） */
  function mountAll(box, opt){
    opt=opt||{};
    index().then(function(I){
      var codes=Object.keys(I);
      if(!codes.length){ box.appendChild(el("div",{cls:"placeholder"},"还没有上传行业数据库")); return; }
      var go=function(){ Promise.all(codes.map(function(c){ return get(c).catch(function(e){ if(e.message==="need") throw e; return null; }); })).then(function(all){
          box.innerHTML="";
          var rows=[]; all.forEach(function(D){ if(!D) return; (D.signals||[]).forEach(function(s){ rows.push({co:D.name,code:D.code,latest:D.latest,s:s}); }); });
          rows.sort(function(a,b){ return b.s.score-a.s.score; });
          var meta=el("div",{cls:"it-note"}); meta.textContent="覆盖："+all.filter(Boolean).map(function(D){ return D.name+"（至 "+D.latest+"）"; }).join("、")+"。按重要性排序：偏离我的模型 > 同比拐点 > 加速 / 减速。"; box.appendChild(meta);
          var t=el("table",{cls:"it-all"}), h=el("tr"); ["公司","类型","边际变化"].forEach(function(x){ h.appendChild(el("th",{cls:"l"},x)); }); t.appendChild(el("thead")).appendChild(h); var b=el("tbody"); t.appendChild(b);
          rows.forEach(function(r,i){ var tr=el("tr"); if(i>=(opt.limit||10)) { tr.style.display="none"; tr.className="it-x"; }
            var a=el("td",{cls:"l"}); var ln=el("a",{href:"score.html#"+r.code},r.co); a.appendChild(ln); tr.appendChild(a);
            var k=el("td",{cls:"l"}); k.appendChild(tag(r.s)); tr.appendChild(k); tr.appendChild(el("td",{cls:"l wrap"},r.s.text)); b.appendChild(tr); });
          box.appendChild(sc(t));
          if(rows.length>(opt.limit||10)){ var mb=el("button",{cls:"it-more"},"展开全部 "+rows.length+" 条"); mb.addEventListener("click",function(){ t.querySelectorAll("tr.it-x").forEach(function(x){ x.style.display=""; }); mb.remove(); }); box.appendChild(mb); }
        }).catch(function(e){ if(e.message==="need"){ lockBox(box,"本月边际变化"); WAIT.push(go); } else { box.innerHTML=""; box.appendChild(el("div",{cls:"pend"},"读取失败："+e.message)); } }); };
      go();
    });
  }

  var css=".it{border:1px solid #333;border-left-width:4px;margin:10px 0 12px;padding:10px 12px;background:#fff}"+
    ".it-h{display:flex;flex-wrap:wrap;align-items:baseline;gap:6px 12px;margin-bottom:6px}.it-h b{font-size:15px;color:#222}.it-h span{font-size:12px;color:#777}.it-out{margin-left:auto;font-size:12px;color:#777}"+
    ".it h4{margin:8px 0 4px;font-size:13px}.it-sig{margin:0 0 6px;padding-left:0;list-style:none}.it-sig li{font-size:13px;line-height:1.55;padding:2px 0}"+
    ".it-tag{display:inline-block;font-size:11px;line-height:16px;padding:0 5px;margin-right:6px;border:1px solid;border-radius:2px;vertical-align:1px}.it-tag.up{color:#800000;border-color:#800000}.it-tag.dn{color:#2f7d55;border-color:#2f7d55}"+
    ".it-g{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:14px;align-items:start}@media(max-width:900px){.it-g{grid-template-columns:minmax(0,1fr)}}"+
    ".it table{width:100%;border-collapse:collapse;table-layout:auto}.it th{font-size:11.5px;padding:4px 6px;text-align:right}.it th.l,.it td.l{text-align:left}.it td{font-size:12px;padding:3px 6px;text-align:right;border-bottom:1px solid #eee;font-variant-numeric:tabular-nums}"+
    ".it td small{display:block;font-size:10.5px;color:#777;line-height:1.1}.it td.wrap{white-space:normal}.it tr.it-grp td{background:#f4f4f4;font-weight:600;font-size:11.5px;color:#555}.it-b{font-weight:700}"+
    ".it-mix{font-size:12.5px;margin:8px 0;line-height:1.6}.it-mix i{font-style:normal;color:#777}.it-note{font-size:11.5px;color:#777;margin:4px 0;line-height:1.5}.it-none{font-size:12.5px;color:#777}"+
    ".it-lock{display:flex;flex-wrap:wrap;gap:8px;align-items:center;font-size:13px}.it-lock input[type=password]{padding:4px 8px;border:1px solid #bbb;width:160px}.it-lock button,.it-more{padding:3px 12px;border:1px solid #800000;background:#800000;color:#fff;cursor:pointer;font-size:12.5px}.it-more{background:#fff;color:#800000;margin-top:6px}.it-msg{color:#800000;font-size:12px}"+
    ".it-all td{vertical-align:top}.it-sc{overflow-x:auto;-webkit-overflow-scrolling:touch}.it-mix,.it-mix div,.it-sig li,.it-note{white-space:normal}.it td.wrap{min-width:110px}@media(max-width:600px){.it-sc table{min-width:520px}}";
  var st=document.createElement("style"); st.textContent=css; document.head.appendChild(st);

  window.ZZV={mount:mount, mountAll:mountAll, index:index, get:get, getPath:getPath, decryptBlob:decryptBlob, encryptBlob:encryptBlob, onUnlock:function(fn){ WAIT.push(fn); }, lock:clearPw};
})();
