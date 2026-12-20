/* ZZ工作台 · 个股搜索：按公司名 / 简称 / 英文名 / 股票代码（700、0700、00700、700.HK、BABA）找自选股，回车或点击进入 score.html#代码 */
(function(){
  "use strict";
  // 常用简称、英文名、拼音缩写；名单外的股票只按 latest.json 里的名称、代码、子行业匹配
  var ALIAS={
    "0700.HK":["腾讯","tencent","tx","企鹅"],
    "9988.HK":["阿里","alibaba","ali","阿里巴巴集团","baba"],
    "9999.HK":["网易","netease","wy"],
    "9618.HK":["京东","jd","jingdong"],
    "3690.HK":["美团","meituan","mt"],
    "PDD":["拼多多","pinduoduo","temu","pdd holdings"],
    "9888.HK":["百度","baidu","bd"],
    "1024.HK":["快手","kuaishou","ks"],
    "9961.HK":["携程","trip.com","ctrip","xc"],
    "0780.HK":["同程","tongcheng","同程艺龙"],
    "1698.HK":["腾讯音乐","tme","tencent music"],
    "9626.HK":["b站","哔哩哔哩","bilibili","bili","小破站"],
    "2076.HK":["boss","boss直聘","kanzhun","看准"],
    "YMM":["满帮","full truck alliance","运满满"],
    "PONY":["小马智行","pony.ai","pony"],
    "GCT":["大健云仓","gigacloud"],
    "9899.HK":["网易云音乐","网易云","cloud music","netease cloud music"],
    "9911.HK":["赤子城","newborn town"],
    "6618.HK":["京东健康","jd health"],
    "0241.HK":["阿里健康","alibaba health","ali health"],
    "1797.HK":["东方甄选","东方甄选控股","koolearn","新东方在线"],
    "2618.HK":["京东物流","jd logistics"],
    "2400.HK":["心动","xd","xd inc","taptap"],
    "VIPS":["唯品会","vipshop"],
    "TAL":["好未来","tal education","学而思"],
    "9901.HK":["新东方","new oriental","xdf"],
    "9991.HK":["宝尊","baozun"],
    "9898.HK":["微博","weibo","新浪微博"],
    "2390.HK":["知乎","zhihu"],
    "0941.HK":["中国移动","移动","china mobile"],
    "0728.HK":["中国电信","电信","china telecom"],
    "0762.HK":["中国联通","联通","china unicom"],
    "0772.HK":["阅文","china literature","起点"],
    "2518.HK":["汽车之家","autohome"],
    "0777.HK":["网龙","netdragon"],
    "1896.HK":["猫眼","maoyan"],
    "DOYU":["斗鱼","douyu"],
    "HUYA":["虎牙","huya"],
    "0020.HK":["商汤","sensetime","商汤科技"],
    "MOMO":["挚文","陌陌","momo","hello group"],
    "2590.HK":["极智嘉","geek+","geekplus"],
    "9880.HK":["优必选","ubtech"],
    "0136.HK":["儒意","中国儒意","china ruyi"],
    "2513.HK":["智谱","zhipu","glm","智谱ai"],
    "0100.HK":["minimax","稀宇","海螺"],
    "9698.HK":["万国数据","万国","gds"],
    "IQ":["爱奇艺","iqiyi"]
  };
  function norm(s){ return String(s||"").toLowerCase().replace(/[\s　]+/g,"").replace(/．/g,"."); }

  function build(stocks){
    return stocks.map(function(s){
      var keys=[norm(s.name)].concat((ALIAS[s.code]||[]).map(norm));
      var codes=[norm(s.code)];
      if(s.cons_code && s.cons_code!==s.code) codes.push(norm(s.cons_code));
      var m=/^(\d+)\.hk$/.exec(norm(s.code));
      if(s.cn) keys.push(norm(s.cn));
      return {s:s, keys:keys, codes:codes, num:m?parseInt(m[1],10):null,
              sub:norm(s.sub), sector:norm(s.sector)};
    });
  }

  // 分数越高越靠前；0 = 不匹配
  function score(it, q){
    if(!q) return 0;
    // 纯数字或 数字.hk：按港股代码数值比（700 / 0700 / 00700 / 700.HK 都是腾讯）
    var mm=/^0*(\d{1,5})(\.hk)?$/.exec(q);
    if(mm && it.num!==null){
      var n=parseInt(mm[1],10);
      if(n===it.num) return 100;
      if(!mm[2] && String(it.num).indexOf(mm[1])===0) return 40;  // 前缀，如 "98" → 9888 / 9898 / 9880
    }
    var best=0, i, k;
    for(i=0;i<it.codes.length;i++){ k=it.codes[i];
      if(k===q || k.replace(/\.hk$/,"")===q) best=Math.max(best,100);
      else if(k.indexOf(q)===0 && /[a-z]/.test(q)) best=Math.max(best,60); }
    for(i=0;i<it.keys.length;i++){ k=it.keys[i];
      if(k===q) best=Math.max(best, i===0?95:90);
      else if(k.indexOf(q)===0) best=Math.max(best, 75-Math.min(10,k.length-q.length));
      else if(q.length>=2 && k.indexOf(q)>0) best=Math.max(best,50);
      else if(q.length>=2 && q.indexOf(k)>=0 && k.length>=2) best=Math.max(best,45); }  // "腾讯控股有限公司" 含 "腾讯控股"
    if(!best && q.length>=2 && (it.sub.indexOf(q)>=0 || it.sector.indexOf(q)>=0)) best=20;  // 子行业关键词：游戏、电商…
    return best;
  }

  function mount(host, opt){
    opt=opt||{};
    var Z=window.ZZ, el=Z.el;
    var box=el("div",{cls:"zz-search"});
    var inp=el("input",{type:"search",placeholder:opt.placeholder||"搜索个股：腾讯 / 0700.HK / 700 / BABA / 游戏 …　按 / 键聚焦",autocomplete:"off",spellcheck:"false","aria-label":"搜索个股"});
    var list=el("div",{cls:"zz-sr",role:"listbox"});
    box.appendChild(inp); box.appendChild(list); host.appendChild(box);
    var IDX=[], hits=[], cur=0;

    function href(s){ return (s._us?"us.html#":"score.html#")+encodeURIComponent(s.code); }
    function go(s){ location.href=href(s); }
    function render(){
      list.innerHTML="";
      var q=norm(inp.value);
      if(!q){ list.style.display="none"; return; }
      hits=IDX.map(function(it){ return {it:it, sc:score(it,q)}; }).filter(function(h){ return h.sc>0; })
        .sort(function(a,b){ return b.sc-a.sc || (b.it.s.mcap_hkd_b||0)-(a.it.s.mcap_hkd_b||0); }).slice(0,8);
      if(cur>=hits.length) cur=0;
      if(!hits.length){
        list.appendChild(el("div",{cls:"none"},"自选股和美股板块里都没有找到「"+inp.value.trim()+"」。可搜公司名、简称、英文名或代码；不在名单里的股票暂时没有个股页。"));
      }
      hits.forEach(function(h,i){
        var s=h.it.s, r=el("a",{cls:"zsi"+(i===cur?" on":""),href:href(s),role:"option"});
        r.appendChild(el("b",null,s._us&&s.cn?s.cn+" "+s.name:s.name));
        var c=s.code+(s.cons_code&&s.cons_code!==s.code?" · "+s.cons_code:"");
        r.appendChild(el("span",{cls:"cd"},c));
        r.appendChild(el("span",{cls:"sb"},[s.sector,s.sub].filter(Boolean).join(" · ")));
        if(Z.isNum(s.chg_1d)) r.appendChild(el("span",{cls:"ch "+(s.chg_1d>0?"up":(s.chg_1d<0?"dn":""))},(s.chg_1d>0?"+":"")+s.chg_1d.toFixed(1)+"%"));
        r.addEventListener("mouseenter",function(){ cur=i; mark(); });
        list.appendChild(r);
      });
      list.style.display="block";
    }
    function mark(){ Array.prototype.forEach.call(list.querySelectorAll(".zsi"),function(x,i){ x.classList.toggle("on",i===cur); }); }
    inp.addEventListener("input",function(){ cur=0; render(); });
    inp.addEventListener("focus",render);
    inp.addEventListener("keydown",function(e){
      if(e.key==="ArrowDown"){ if(hits.length){ cur=(cur+1)%hits.length; mark(); } e.preventDefault(); }
      else if(e.key==="ArrowUp"){ if(hits.length){ cur=(cur-1+hits.length)%hits.length; mark(); } e.preventDefault(); }
      else if(e.key==="Enter"){ if(hits[cur]) go(hits[cur].it.s); e.preventDefault(); }
      else if(e.key==="Escape"){ inp.value=""; render(); inp.blur(); }
    });
    document.addEventListener("click",function(e){ if(!box.contains(e.target)) list.style.display="none"; });
    document.addEventListener("keydown",function(e){
      if(e.key==="/" && document.activeElement!==inp && !/INPUT|TEXTAREA|SELECT/.test((document.activeElement||{}).tagName||"") && !(document.activeElement||{}).isContentEditable){ inp.focus(); e.preventDefault(); }
    });
    // latest.json 没有子行业，从 crowding.json 补（与首页热力图同一来源）
    // 美股板块（data/us.json）也一起搜，进 us.html#代码；sub 用公司描述（如"HBM存储"），按关键词也能搜到
    Promise.all([Z.load("data/latest.json"), Z.load("data/crowding.json").catch(function(){ return {stocks:[]}; }), Z.load("data/us.json").catch(function(){ return {stocks:[]}; })]).then(function(a){
      var sub={}; (a[1].stocks||[]).forEach(function(x){ if(x.sub) sub[x.code]=x.sub; });
      var st=(a[0].stocks||[]).map(function(x){ return x.sub||!sub[x.code]? x : Object.assign({},x,{sub:sub[x.code]}); });
      (a[2].stocks||[]).forEach(function(x){ st.push({code:x.code, name:x.name, cn:x.cn, _us:true, sector:"美股 · "+x.sector, sub:x.desc, chg_1d:x.chg_1d, mcap_hkd_b:isFinite(x.mcap_usd_b)?x.mcap_usd_b*78:0}); });
      IDX=build(st); if(document.activeElement===inp) render();
    });
    return inp;
  }
  window.ZZSEARCH={mount:mount, _score:score, _build:build, _norm:norm};
})();
