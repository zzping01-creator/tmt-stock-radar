/* 全站访问口令门（2026-12-18）。放在每个页面 <head> 最前面，同步执行：先把页面藏起来，口令对了再显示。
   口令 = 行业跟踪的口令：用它解开 data/industry_db/vault.json 里的私钥来校验，网站和仓库里不存口令本身。
   通过后口令存在 sessionStorage（勾"记住本设备"再存 localStorage，键与 assets/vault.js 相同），行业跟踪随之自动解锁。
   局限：这是前端门，仓库和 data/*.json 仍可被直接访问；只有 industry_db 的密文是真正加密的。 */
(function(){
  "use strict";
  var LS="zzv_pw", OK="zzg_ok", d=document, H=d.documentElement;
  H.className+=" zzlock";
  var st=d.createElement("style");
  st.textContent="html.zzlock body{visibility:hidden}"+
    "#zzgate{visibility:visible;position:fixed;inset:0;z-index:99999;background:#f6f6f6;display:flex;align-items:center;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif}"+
    "#zzgate form{background:#fff;border:1px solid #ddd;border-top:4px solid #800000;padding:26px 28px;width:300px;max-width:86vw;box-shadow:0 2px 12px rgba(0,0,0,.06)}"+
    "#zzgate h1{margin:0 0 4px;font-size:20px;color:#800000}#zzgate p{margin:0 0 16px;font-size:12.5px;color:#777}"+
    "#zzgate input[type=password]{box-sizing:border-box;width:100%;padding:8px 10px;border:1px solid #bbb;font-size:15px;margin-bottom:10px}"+
    "#zzgate label{display:block;font-size:12.5px;color:#555;margin-bottom:12px}"+
    "#zzgate button{width:100%;padding:8px 0;border:0;background:#800000;color:#fff;font-size:14px;cursor:pointer}#zzgate button:disabled{opacity:.6}"+
    "#zzgate .m{min-height:18px;margin-top:8px;font-size:12.5px;color:#800000}"+
    "#zzlockbtn{position:fixed;right:10px;bottom:8px;z-index:50;font-size:11.5px;color:#999;background:rgba(255,255,255,.85);padding:2px 6px;border:1px solid #ddd;cursor:pointer}";
  (d.head||H).appendChild(st);

  function ub(s){ var b=atob(s), u=new Uint8Array(b.length); for(var i=0;i<b.length;i++) u[i]=b.charCodeAt(i); return u; }
  function get(k){ try{ return sessionStorage.getItem(k)||localStorage.getItem(k); }catch(e){ return null; } }
  function save(pw,keep){ try{ sessionStorage.setItem(LS,pw); sessionStorage.setItem(OK,"1"); if(keep) localStorage.setItem(LS,pw); }catch(e){} }
  function clear(){ try{ localStorage.removeItem(LS); sessionStorage.removeItem(LS); sessionStorage.removeItem(OK); }catch(e){} }

  /* 校验：用口令解开 vault.json 的私钥，成功即正确 */
  function check(pw){
    var S=window.crypto&&crypto.subtle; if(!S) return Promise.reject(new Error("浏览器不支持"));
    return fetch("data/industry_db/vault.json?ts="+Date.now(),{cache:"no-store"}).then(function(r){ if(!r.ok) throw new Error("vault"); return r.json(); })
      .then(function(V){ var p=V.priv;
        return S.importKey("raw",new TextEncoder().encode(pw),"PBKDF2",false,["deriveKey"]).then(function(b){
          return S.deriveKey({name:"PBKDF2",salt:ub(p.salt),iterations:p.iter,hash:"SHA-256"},b,{name:"AES-GCM",length:256},false,["decrypt"]);
        }).then(function(k){ return S.decrypt({name:"AES-GCM",iv:ub(p.iv)},k,ub(p.ct)); }); });
  }
  function open(){ H.className=H.className.replace(/\s*zzlock/g,""); var g=d.getElementById("zzgate"); if(g) g.remove(); lockBtn();
    try{ window.dispatchEvent(new Event("zzunlock")); }catch(e){} }
  function lockBtn(){ if(d.getElementById("zzlockbtn")) return; var b=d.createElement("span"); b.id="zzlockbtn"; b.title="清除本设备保存的口令"; b.textContent="锁定";
    b.onclick=function(){ clear(); location.reload(); }; d.body.appendChild(b); }

  function gate(){
    if(d.getElementById("zzgate")) return;
    var w=d.createElement("div"); w.id="zzgate";
    w.innerHTML='<form autocomplete="on"><h1>ZZ工作台</h1><p>请输入访问口令</p>'+
      '<input type="text" name="username" value="zz" autocomplete="username" style="display:none">'+
      '<input type="password" autocomplete="current-password" placeholder="口令" autofocus>'+
      '<label><input type="checkbox"> 记住本设备</label><button type="submit">进入</button><div class="m"></div></form>';
    d.body.appendChild(w);
    var f=w.querySelector("form"), inp=w.querySelector("input[type=password]"), cb=w.querySelector("input[type=checkbox]"), bt=w.querySelector("button"), m=w.querySelector(".m");
    setTimeout(function(){ try{ inp.focus(); }catch(e){} },0);
    f.addEventListener("submit",function(ev){ ev.preventDefault(); var pw=inp.value; if(!pw) return; bt.disabled=true; m.textContent="校验中…";
      check(pw).then(function(){ save(pw,cb.checked); open(); })
        .catch(function(e){ bt.disabled=false; m.textContent=e.message==="vault"?"校验文件读取失败，请刷新重试":(e.message==="浏览器不支持"?e.message:"口令不对"); inp.select(); }); });
  }

  function start(){
    var pw=get(LS);
    if(pw && get(OK)){ open(); return; }              // 本次会话已校验过
    if(pw){ check(pw).then(function(){ save(pw,!!localStorage.getItem(LS)); open(); }).catch(function(){ clear(); gate(); }); return; }  // 记住的口令，新会话先校验一次
    gate();
  }
  if(d.readyState==="loading") d.addEventListener("DOMContentLoaded",start); else start();
})();
