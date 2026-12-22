/* Cloudflare Pages 进站密码（cloudflare/config.json 里 auth=password 时随网站一起部署）。
   在服务器端拦：每个请求（网页、assets、data、单次部署网址）没有有效登录 cookie 就只返回登录页，拿不到任何文件。
   密码来自 Cloudflare 加密环境变量 SITE_PASSWORD（cf_deploy.py 从 GitHub Secrets 写入），没设就全部拒绝。
   cookie = 到期时间 + 用密码签的名，30 天有效；换密码后旧 cookie 全部失效。 */
const COOKIE = "__Host-zz", DAYS = 30, enc = new TextEncoder();
const BASE = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin" };

async function hmac(secret, text) {
  const k = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return [...new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(text)))].map((b) => b.toString(16).padStart(2, "0")).join("");
}
function same(a, b) {
  if (a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}
async function loggedIn(req, secret) {
  const m = (req.headers.get("Cookie") || "").match(new RegExp("(?:^|;\\s*)" + COOKIE + "=(\\d+)\\.([0-9a-f]{64})(?:;|$)"));
  return !!m && +m[1] > Date.now() / 1000 && same(m[2], await hmac(secret, "session:" + m[1]));
}

const PAGE = `<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>登录</title><style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f6f6f6;font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}
form{background:#fff;border:1px solid #ddd;border-top:4px solid #800000;padding:26px 28px;width:300px;max-width:80vw}
h1{margin:0 0 14px;font-size:20px;color:#800000}input{box-sizing:border-box;width:100%;padding:8px 10px;border:1px solid #bbb;font-size:15px;margin-bottom:10px}
button{width:100%;padding:8px 0;border:0;background:#800000;color:#fff;font-size:14px;cursor:pointer}p{min-height:18px;margin:8px 0 0;font-size:12.5px;color:#800000}
</style></head><body><form><h1>登录</h1><input type="text" name="username" value="zz" autocomplete="username" style="display:none"><input type="password" autocomplete="current-password" placeholder="网站密码" autofocus><button>进入</button><p></p></form><script>
var f=document.querySelector("form"),i=f.querySelector("[type=password]"),m=f.querySelector("p");
f.onsubmit=function(e){e.preventDefault();m.textContent="校验中…";fetch("/__login",{method:"POST",body:i.value}).then(function(r){if(r.ok)location.reload();else{m.textContent="密码不对";i.select();}}).catch(function(){m.textContent="网络不通，请重试";});};
</script></body></html>`;

export default {
  async fetch(req, env) {
    const gate = (status, body, extra) => new Response(body, { status, headers: { ...BASE, "X-ZZ-Gate": "1", ...extra } });
    const secret = env.SITE_PASSWORD, path = new URL(req.url).pathname;
    if (!secret) return gate(503, "not configured");
    if (path === "/__login" && req.method === "POST") {
      const given = (await req.text()).slice(0, 500);
      if (!same(await hmac(secret, "pw:" + given), await hmac(secret, "pw:" + secret))) return gate(403, "no");
      const exp = Math.floor(Date.now() / 1000) + DAYS * 86400;
      return gate(200, "ok", { "Set-Cookie": `${COOKIE}=${exp}.${await hmac(secret, "session:" + exp)}; Path=/; Max-Age=${DAYS * 86400}; Secure; HttpOnly; SameSite=Lax` });
    }
    if (path === "/__logout") return gate(302, null, { Location: "/", "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Lax` });
    if (!(await loggedIn(req, secret))) return gate(401, PAGE, { "Content-Type": "text/html; charset=utf-8" });
    const res = await env.ASSETS.fetch(req), out = new Response(res.body, res);
    for (const k in BASE) out.headers.set(k, BASE[k]);
    return out;
  },
};
