/* 观点跟踪 · 网页编辑（2026-12-19）。依赖 site.js（ZZ）、vault.js（ZZV）、views.js（ZZVIEW）。
   保存：在浏览器里用 vault.json 的公钥加密这一只股票的观点 → 用用户自己的 GitHub 细粒度令牌（只给本仓库 Contents 读写，
   只存在本机 localStorage）通过 GitHub API 提交 data/views.enc.json 里这一只的密文（其他股票的密文原样保留）。
   明文不离开浏览器；仓库里只有密文。scripts/views.py 以密文为准：网页改过的股票它会跳过。 */
(function(){
  "use strict";
  var Z=window.ZZ, el=Z.el, isN=Z.isNum, REPO="zzping01-creator/tmt-stock-radar", PATH="data/views.enc.json", TK="zz_gh_token";
  var HIST=["stance","rating","tp","bull_tp","bear_tp"];
  function tok(){ try{ return localStorage.getItem(TK)||""; }catch(e){ return ""; } }
  function setTok(t){ try{ if(t) localStorage.setItem(TK,t); else localStorage.removeItem(TK); }catch(e){} }
  function today(){ return new Date(Date.now()+8*3600e3).toISOString().slice(0,10); }
  function gh(method, url, body){
    return fetch("https://api.github.com/repos/"+REPO+(url?"/"+url:""),{method:method, cache:"no-store", headers:{"Authorization":"Bearer "+tok(),"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}, body:body?JSON.stringify(body):undefined})
      .catch(function(e){ throw new Error("连不上 GitHub（"+e.message+"）：可能是网络或浏览器插件拦截了 api.github.com"); })
      .then(function(r){ return r.json().catch(function(){ return {}; }).then(function(j){ if(!r.ok){ var e=new Error(r.status===401?"令牌无效或已过期":(r.status===403||r.status===404?"令牌没有这个仓库的 Contents 写权限":(r.status===409?"冲突":"GitHub "+r.status+"："+(j.message||"")))); e.status=r.status; throw e; } return j; }); });
  }
  /* 读当前密文文件 → 改一只 → 提交；遇到并发冲突重读一次 */
  function commit(code, blob, msg, tries){
    tries=tries||0;
    return gh("GET","contents/"+PATH+"?ref=main").catch(function(e){ if(e.status===404) return null; throw e; }).then(function(f){
      var cur={v:2, items:{}};
      if(f&&f.content){ try{ var d=JSON.parse(atob(f.content.replace(/\n/g,""))); if(d.v===2) cur=d; }catch(e){} }
      if(blob) cur.items[code]=blob; else delete cur.items[code];
      var keys=Object.keys(cur.items).sort(), items={}; keys.forEach(function(k){ items[k]=cur.items[k]; }); cur.items=items;
      var body={message:msg, content:btoa(JSON.stringify(cur)), branch:"main"}; if(f&&f.sha) body.sha=f.sha;
      return gh("PUT","contents/"+PATH, body);
    }).catch(function(e){ if((e.status===409||e.status===422)&&tries<2) return commit(code,blob,msg,tries+1); throw e; });
  }
  function benchClose(b){ return b? fetch("data/prices/"+encodeURIComponent(b)+".csv?ts="+Date.now()).then(function(r){ return r.text(); }).then(function(t){ var L=t.trim().split("\n"); return +L[L.length-1].split(",")[1]; }).catch(function(){ return null; }) : Promise.resolve(null); }

  /* 与 scripts/views.py stamp() 同一规则：内容变了记 updated；方向 / 评级 / 目标价变了记 history；首次或方向改变时重置建立价 */
  function stamp(code, nv, prev, C){
    var s=C.S[code]||{}, d=today(); prev=prev||{};
    nv.updated=d;
    var H=(prev.history||[]).slice(), last=H[H.length-1]||{}, cur={}; HIST.forEach(function(k){ cur[k]=nv[k]===undefined?null:nv[k]; });
    var changed=HIST.some(function(k){ return (last[k]===undefined?null:last[k])!==cur[k]; });
    if(changed){ var h={date:d}; HIST.forEach(function(k){ h[k]=cur[k]; }); h.price=isN(s.price)?s.price:null; H.push(h); }
    nv.history=H;
    var newStance=last.stance!==undefined&&last.stance!==null&&last.stance!==nv.stance;
    if(!prev.set_date||newStance){
      nv.set_date=d; nv.set_price=isN(s.price)?s.price:null; nv.set_bench=s.benchmark||null;
      return benchClose(s.benchmark).then(function(b){ nv.set_bench_px=b; return nv; });
    }
    ["set_date","set_price","set_bench","set_bench_px"].forEach(function(k){ nv[k]=prev[k]===undefined?null:prev[k]; });
    return Promise.resolve(nv);
  }

  var css=".ve-bg{position:fixed;inset:0;background:rgba(0,0,0,.35);z-index:900;display:flex;align-items:flex-start;justify-content:center;overflow:auto;padding:30px 10px}"+
    ".ve{background:#fff;border-top:4px solid #800000;width:760px;max-width:100%;padding:16px 18px;font-size:13px;box-shadow:0 4px 18px rgba(0,0,0,.15)}"+
    ".ve h2{margin:0 0 10px;font-size:16px;color:#800000}.ve-g{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 12px}@media(max-width:600px){.ve-g{grid-template-columns:repeat(2,minmax(0,1fr))}}"+
    ".ve label{display:block;font-size:11.5px;color:#555;margin-bottom:2px}.ve input,.ve select,.ve textarea{box-sizing:border-box;width:100%;font:inherit;font-size:13px;padding:4px 6px;border:1px solid #bbb}.ve textarea{min-height:58px;resize:vertical;line-height:1.5}"+
    ".ve .full{grid-column:1/-1}.ve small{display:block;font-size:11px;color:#888;margin-top:2px;line-height:1.4}.ve-b{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:12px}"+
    ".ve button{font:inherit;font-size:13px;padding:4px 14px;border:1px solid #800000;background:#fff;color:#800000;cursor:pointer}.ve button.p{background:#800000;color:#fff}.ve button.d{border-color:#999;color:#777;margin-left:auto}.ve button:disabled{opacity:.5}"+
    ".ve-m{font-size:12.5px;color:#800000;min-height:18px;white-space:pre-wrap}.ve-tk{border:1px solid #e4e4e4;background:#fafafa;padding:8px 10px;margin-bottom:10px;font-size:12px;line-height:1.6}.ve-tk ol{margin:4px 0;padding-left:18px}.ve-tk input{width:340px;max-width:100%}";
  var st=document.createElement("style"); st.textContent=css; document.head.appendChild(st);

  function field(g,lab,inp,cls,help){ var d=el("div",{cls:cls||""}); d.appendChild(el("label",null,lab)); d.appendChild(inp); if(help) d.appendChild(el("small",null,help)); g.appendChild(d); return inp; }
  function lines(a){ return (a||[]).filter(function(x){ return x!==null&&x!==undefined&&String(x).trim(); }).map(String).join("\n"); }
  function unlines(t){ return t.split("\n").map(function(x){ return x.trim(); }).filter(Boolean); }

  function tokenBox(box){
    box.innerHTML="";
    var has=!!tok();
    box.appendChild(el("b",null,has?"GitHub 令牌已保存在本机":"第一次在这台设备上保存，需要一个 GitHub 令牌"));
    if(!has){
      var ol=el("ol");
      ["GitHub 网页右上角头像 → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token",
       "Repository access 选 Only select repositories，只勾 tmt-stock-radar；Expiration 选 90 天或 1 年",
       "Permissions → Repository permissions → Contents 设为 Read and write，其他不动；生成后复制 github_pat_ 开头的令牌，粘到下面"].forEach(function(t){ ol.appendChild(el("li",null,t)); });
      box.appendChild(ol);
    }
    var row=el("div"); var inp=el("input",{type:"password",placeholder:has?"换一个令牌（可留空）":"github_pat_…",autocomplete:"off"}); row.appendChild(inp);
    var sv=el("button",null,"保存令牌"); sv.style.marginLeft="6px"; row.appendChild(sv);
    if(has){ var rm=el("button",null,"清除"); rm.style.marginLeft="6px"; rm.onclick=function(){ setTok(""); tokenBox(box); }; row.appendChild(rm); }
    box.appendChild(row);
    var m=el("div",{cls:"ve-m"}); box.appendChild(m);
    sv.onclick=function(){ var t=inp.value.trim(); if(!t) return; setTok(t); m.textContent="校验中…";
      gh("GET","").then(function(r){ if(!(r.permissions&&r.permissions.push)) throw new Error("令牌能读这个仓库，但没有写权限：Contents 要选 Read and write"); tokenBox(box); box.querySelector(".ve-m").textContent="令牌可用"; })
        .catch(function(e){ setTok(""); m.textContent="不能用："+e.message; }); };
    box.appendChild(el("div",{cls:"note"},"令牌只存在这台设备的浏览器里（localStorage），不上传到别处；只能改这个仓库的文件，可随时在 GitHub 上撤销。"));
  }

  /* 打开编辑框。code 为空 = 新增 */
  function open(code, onSaved){
    Promise.all([ZZVIEW.ctx(), ZZVIEW.all()]).then(function(a){
      var C=a[0], rows=a[1].rows, x=rows.filter(function(r){ return r.code===code; })[0], V=x?JSON.parse(JSON.stringify(x.V)):{};
      var bg=el("div",{cls:"ve-bg"}), w=el("div",{cls:"ve"}); bg.appendChild(w); document.body.appendChild(bg);
      bg.addEventListener("click",function(e){ if(e.target===bg) close(); });
      function close(){ bg.remove(); }
      var s=C.S[code]||{};
      w.appendChild(el("h2",null,code?("编辑观点 · "+(s.name||code)+" "+code):"新增观点"));
      var tkb=el("div",{cls:"ve-tk"}); w.appendChild(tkb); tokenBox(tkb);
      var g=el("div",{cls:"ve-g"}); w.appendChild(g);
      var pick=null;
      if(!code){ pick=el("select"); var have={}; rows.forEach(function(r){ have[r.code]=1; });
        (C.latest.stocks||[]).filter(function(t){ return !have[t.code]; }).forEach(function(t){ pick.appendChild(el("option",{value:t.code},t.name+" "+t.code)); });
        field(g,"股票",pick,"full"); }
      var stance=el("select"); ["多","空","中性","观察"].forEach(function(o){ var op=el("option",{value:o},o); if(V.stance===o) op.selected=true; stance.appendChild(op); }); field(g,"方向",stance);
      var rating=field(g,"评级（可空）",el("input",{value:V.rating||""}));
      var conv=el("select"); ["","高","中","低"].forEach(function(o){ var op=el("option",{value:o},o||"—"); if((V.conviction||"")===o) op.selected=true; conv.appendChild(op); }); field(g,"信心",conv);
      var hor=field(g,"期限",el("input",{value:V.horizon||"12 个月"}));
      function num(v){ return el("input",{type:"number",step:"any",value:isN(v)?v:""}); }
      var tp=field(g,"基准目标价",num(V.tp),"","空着 = 用我的模型 SOTP"); var bull=field(g,"牛市目标价",num(V.bull_tp)); var bear=field(g,"熊市目标价",num(V.bear_tp));
      var rev=field(g,"复核日期",el("input",{type:"date",value:V.review||""}));
      var sum=el("textarea"); sum.value=V.summary||""; field(g,"简短 thesis（个股页卡片显示，一两句）",sum,"full");
      var th=el("textarea"); th.value=lines(V.thesis); field(g,"投资逻辑 / 看多理由（一行一条）",th,"full");
      var bc=el("textarea"); bc.value=lines(V.bear_case); field(g,"看空理由（一行一条，可空）",bc,"full");
      var db=el("textarea"); db.style.minHeight="96px"; db.value=(V.debates||[]).map(function(d){ return [d.q,d.bull,d.bear,d.watch].map(function(z){ return z||""; }).join(" | "); }).join("\n");
      field(g,"关键分歧（一行一条，可空）",db,"full","写法：分歧 | 多方怎么看 | 空方怎么看 | 看什么能分出对错");
      var sc=el("textarea"); sc.value=(V.scenarios||[]).map(function(d){ return [d.name,d.assume,d.calc].map(function(z){ return z||""; }).join(" | "); }).join("\n");
      field(g,"牛 / 基准 / 熊情景（一行一条，可空）",sc,"full","写法：牛（或 基准、熊）| 假设 | 目标价怎么算。价格在上面的三个目标价里改");
      var ca=el("textarea"); ca.value=lines(V.catalysts); field(g,"催化剂（一行一条）",ca,"full");
      var ri=el("textarea"); ri.value=lines(V.risks); field(g,"主要风险（一行一条）",ri,"full");
      var cm=el("textarea"); cm.style.minHeight="96px";
      cm.value=(V.change_mind||[]).map(function(c){ if(typeof c==="string") return c; return (c.text||"")+(c.when?" | "+c.when:""); }).join("\n");
      field(g,"什么情况下改观点（一行一条；能自动检查的在后面加「 | 规则」）",cm,"full","规则写法：指标 比较符 数值，如 「EPS 下修超 5% | eps30 < -5」。指标：price ret rel eps30 eps90 breadth pe pe_z score crowd short short_chg4 kpi:指标 kpi1:指标（见页面底部说明）。不加规则的只列出来，自己判断。");
      var note=el("textarea"); note.value=V.note||""; note.style.minHeight="40px"; field(g,"备注",note,"full");
      var b=el("div",{cls:"ve-b"}); w.appendChild(b);
      var save=el("button",{cls:"p"},"保存并提交"), cancel=el("button",null,"取消"), del=x?el("button",{cls:"d"},"删除这只的观点"):null;
      b.appendChild(save); b.appendChild(cancel); if(del) b.appendChild(del);
      var m=el("div",{cls:"ve-m"}); w.appendChild(m);
      cancel.onclick=close;

      function fnum(i){ var v=i.value.trim(); return v===""?null:+v; }
      function busy(on,msg){ save.disabled=on; if(del) del.disabled=on; m.textContent=msg||""; }
      function done(msg){ m.textContent=msg; ZZVIEW.reset(); setTimeout(function(){ close(); if(onSaved) onSaved(); },900); }
      function need(){ if(!tok()){ m.textContent="先在上面保存 GitHub 令牌"; return false; } return true; }

      save.onclick=function(){
        if(!need()) return;
        var c=code||(pick&&pick.value); if(!c){ m.textContent="选一只股票"; return; }
        var errs=[], cmL=[];
        unlines(cm.value).forEach(function(l){ var i=l.lastIndexOf("|");
          if(i>=0){ var t=l.slice(0,i).trim(), r=l.slice(i+1).trim(); if(r&&!ZZVIEW.metricOK(r)) errs.push("规则写法不对："+r); cmL.push(r?{text:t||r, when:r}:{text:t}); }
          else cmL.push({text:l}); });
        function cells(l){ return l.split(/[|｜]/).map(function(z){ return z.trim(); }); }
        var dbL=unlines(db.value).map(function(l){ var a=cells(l); return {q:a[0], bull:a[1]||"", bear:a[2]||"", watch:a.slice(3).join(" | ")}; }).filter(function(d){ return d.q; });
        var scL=unlines(sc.value).map(function(l){ var a=cells(l); if(["牛","基准","熊"].indexOf(a[0])<0) errs.push("情景要以 牛 / 基准 / 熊 开头："+l.slice(0,20)); return {name:a[0], assume:a[1]||"", calc:a.slice(2).join(" | ")}; });
        var nv={stance:stance.value, rating:rating.value.trim(), conviction:conv.value, tp:fnum(tp), bull_tp:fnum(bull), bear_tp:fnum(bear), horizon:hor.value.trim(), review:rev.value||null,
          summary:sum.value.trim(), thesis:unlines(th.value), catalysts:unlines(ca.value), risks:unlines(ri.value), change_mind:cmL, note:note.value.trim()};
        var bcL=unlines(bc.value); if(bcL.length) nv.bear_case=bcL; if(dbL.length) nv.debates=dbL; if(scL.length) nv.scenarios=scL;
        ["tp","bull_tp","bear_tp"].forEach(function(k){ if(nv[k]!==null&&!(isFinite(nv[k])&&nv[k]>0)) errs.push(k+" 要填正数"); });
        if(isN(nv.bull_tp)&&isN(nv.bear_tp)&&nv.bull_tp<=nv.bear_tp) errs.push("牛市目标价应高于熊市目标价");
        if(errs.length){ m.textContent=errs.join("\n"); return; }
        busy(true,"加密并提交中…");
        var prev=x?x.V:null;
        stamp(c, nv, prev, C).then(function(o){ return window.ZZV.encryptBlob(o); }).then(function(blob){
          blob.at=new Date().toISOString().replace(/\.\d+Z$/,"Z"); blob.src="web";
          return commit(c, blob, "观点：网页编辑");
        }).then(function(){ done("已提交。约 1–2 分钟后网站重新部署，其他设备才看得到；本页马上刷新。"); })
          .catch(function(e){ busy(false,"提交失败："+e.message); });
      };
      if(del) del.onclick=function(){
        if(!need()) return;
        if(!window.confirm||!confirm("删除 "+(s.name||code)+" 的观点？（仓库历史里还能找回）")) return;
        busy(true,"提交中…");
        commit(code, null, "观点：网页删除").then(function(){ done("已删除"); }).catch(function(e){ busy(false,"提交失败："+e.message); });
      };
    }).catch(function(e){ alert("打不开编辑："+e.message); });
  }
  window.ZZEDIT={open:open};
})();
