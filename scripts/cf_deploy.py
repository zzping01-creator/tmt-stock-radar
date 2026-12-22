"""部署到 Cloudflare Pages（Direct Upload，用 wrangler）。只在 GitHub Actions 里跑，密钥来自 GitHub Secrets。

用法：
  python3 -I scripts/cf_deploy.py plan        daily.yml 用：密钥齐全且 stage=full 时输出 run=true
  python3 -I scripts/cf_deploy.py deploy      按 cloudflare/config.json 的 stage 部署
  python3 -I scripts/cf_deploy.py build 目录   只在本地生成要发布的文件（预览 / 检查用）

stage：
  placeholder  只放 cloudflare/placeholder.html，不含任何数据，用来先设 Cloudflare Access
  full         完整网站。上传前先确认未登录访问（正式网址、数据文件、单次部署网址）都会被拦下，
               有一个没拦住就不上传；上传后再查一遍，没拦住就换回占位页并报错

auth（登录方式）：
  password     cloudflare/_worker.js 在服务器端要密码（GitHub Secret：SITE_PASSWORD，至少 12 位），不用绑卡
  access       Cloudflare Access 邮箱登录（要开通 Zero Trust，需付款信息）

发布的文件从页面代码里自动找：*.html、assets/，以及代码里引用到的 data/ 文件和目录。
抓数缓存、历史 CSV、脚本、说明文件都不发布。日志公开，只打印数量和成功 / 失败，不打印网址。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONF = json.loads((ROOT / "cloudflare/config.json").read_text(encoding="utf-8"))
WRANGLER = "wrangler@4.176.2"
API = "https://api.cloudflare.com/client/v4"
MAX_FILES, MAX_BYTES = 20000, 25 * 1024 * 1024   # Pages 免费版上限
HEADERS = "/*\n  X-Robots-Tag: noindex, nofollow\n  Referrer-Policy: same-origin\n/data/*\n  Cache-Control: no-store\n"


def data_refs():
    """页面和 assets 里出现的 "data/xxx.json" 或 "data/目录/"。"""
    refs = set()
    for f in [*ROOT.glob("*.html"), *(ROOT / "assets").glob("*.js")]:
        refs |= set(re.findall(r"""["'`](data/[^"'`?\s]*)""", f.read_text(encoding="utf-8")))
    return sorted(refs)


def build(out, stage):
    out.mkdir(parents=True, exist_ok=True)
    if CONF["auth"] == "password":
        shutil.copy(ROOT / "cloudflare/_worker.js", out / "_worker.js")
    (out / "_headers").write_text(HEADERS, encoding="utf-8")
    if stage == "placeholder":
        shutil.copy(ROOT / "cloudflare/placeholder.html", out / "index.html")
        return
    for f in ROOT.glob("*.html"):
        shutil.copy(f, out / f.name)
    shutil.copytree(ROOT / "assets", out / "assets", dirs_exist_ok=True)
    for ref in data_refs():
        src, dst = ROOT / ref, out / ref
        if ref == "data/":
            sys.exit("页面里有笼统的 data/ 引用，会把全部数据发布出去，请改成具体文件或子目录")
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True)
        elif src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dst)
        else:
            print(f"提示：页面引用的 {ref} 不存在，跳过")


def check_size(out):
    files = [f for f in out.rglob("*") if f.is_file()]
    big = [f for f in files if f.stat().st_size > MAX_BYTES]
    print(f"待发布 {len(files)} 个文件，共 {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")
    if len(files) > MAX_FILES or big:
        sys.exit(f"超过 Cloudflare Pages 上限：文件数 {len(files)}，超过 25MB 的 {len(big)} 个")


def creds():
    return os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip(), os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()


def project(patch=None):
    """项目信息；不存在返回 None。给了 patch 就先改设置。"""
    acc, tok = creds()
    req = urllib.request.Request(f"{API}/accounts/{acc}/pages/projects/{CONF['project']}",
                                 data=json.dumps(patch).encode() if patch else None, method="PATCH" if patch else "GET",
                                 headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        sys.exit(f"Cloudflare 拒绝了请求（HTTP {e.code}）：请检查两个密钥和 token 权限（Account / Cloudflare Pages / Edit）")


def set_password():
    """写入网站密码，并设成免费额度（每天 10 万次请求）用完时拒绝访问，而不是绕过密码直接放行文件。"""
    pw = os.environ.get("SITE_PASSWORD", "")
    if len(pw) < 12:
        sys.exit("GitHub Secrets 里的 SITE_PASSWORD 没设或少于 12 位，不部署")
    env = {"fail_open": False, "env_vars": {"SITE_PASSWORD": {"type": "secret_text", "value": pw}}}
    proj = project({"deployment_configs": {"production": env, "preview": env}})
    if not proj or proj["deployment_configs"]["production"].get("fail_open") is not False:
        sys.exit("没能把额度用完时的行为设成拒绝访问，不部署")


def wrangler(*args):
    r = subprocess.run(["npx", "--yes", WRANGLER, "pages", *args], capture_output=True, text=True,
                       env={**os.environ, "CI": "1", "WRANGLER_SEND_METRICS": "false"})
    if r.returncode:
        # 输出里可能有网址，只留错误行并去掉网址
        err = [re.sub(r"https?://\S+", "<网址>", x) for x in (r.stdout + r.stderr).splitlines() if "ERROR" in x or "code:" in x]
        sys.exit("wrangler 失败：" + " | ".join(err)[:600])


def upload(out):
    wrangler("deploy", str(out), "--project-name", CONF["project"], "--branch", "main",
             "--commit-message", "deploy", "--commit-dirty=true")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def protected(url):
    """未登录访问是否被拦下：password = 401 且带我们的标记；access = 跳转到 xxx.cloudflareaccess.com。其他任何结果都算没拦住。"""
    try:
        urllib.request.build_opener(NoRedirect).open(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
        return False
    except urllib.error.HTTPError as e:
        if CONF["auth"] == "password":
            return e.code == 401 and e.headers.get("X-ZZ-Gate") == "1"
        host = urllib.parse.urlparse(e.headers.get("Location") or "").hostname or ""
        return e.code in (302, 303, 307) and host.endswith(".cloudflareaccess.com")
    except OSError:
        return False


def access_report(proj):
    """返回没被拦住的项目名称（不含网址）。"""
    dep = proj.get("canonical_deployment") or proj.get("latest_deployment") or {}
    bases = {"正式网址": [f"https://{d}" for d in {proj["subdomain"], *(proj.get("domains") or [])}],
             "单次部署网址": [dep["url"]] if dep.get("url") else []}
    bad = []
    for name, urls in bases.items():
        if not urls:
            bad.append(f"{name}（没取到）")
        for u in urls:
            for label, path in (("网页", "/"), ("数据文件", "/data/latest.json")):
                if not protected(u.rstrip("/") + path):
                    bad.append(f"{name}·{label}")
    return bad


def deploy():
    if not all(creds()):
        print("没有设置 Cloudflare 密钥，跳过（不影响现有网站）")
        return
    stage = CONF["stage"]
    if stage not in ("placeholder", "full"):
        sys.exit(f"cloudflare/config.json 的 stage 不认识：{stage}")
    if CONF["auth"] not in ("password", "access"):
        sys.exit(f"cloudflare/config.json 的 auth 不认识：{CONF['auth']}")
    proj = project()
    if stage == "full":
        bad = access_report(proj) if proj else ["项目还没建，请先部署占位页"]
        if bad:
            sys.exit("登录保护没有全部生效，不上传数据。没拦住：" + "、".join(bad))
        print("上传前检查：未登录访问全部被拦下")
    elif proj is None:
        wrangler("project", "create", CONF["project"], "--production-branch", "main")
        print("已新建 Pages 项目")
    if CONF["auth"] == "password":
        set_password()
    with tempfile.TemporaryDirectory() as t:
        out = Path(t) / "site"
        build(out, stage)
        check_size(out)
        upload(out)
        print(f"部署成功（{stage}）")
        time.sleep(10)
        bad = access_report(project())
        if not bad:
            print("登录保护：未登录访问网页、数据文件、单次部署网址都被拦下")
        elif stage == "placeholder":
            print("登录保护还没有全部生效：" + "、".join(bad))
        else:
            back = Path(t) / "placeholder"
            build(back, "placeholder")
            upload(back)
            sys.exit("上传后发现登录保护失效，已换回占位页。没拦住：" + "、".join(bad))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "plan":
        run = all(creds()) and CONF["stage"] == "full"
        print("Cloudflare：" + ("部署完整网站" if run else "跳过（密钥没设或还在占位页阶段）"))
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a") as f:
                f.write(f"run={'true' if run else 'false'}\n")
    elif cmd == "deploy":
        deploy()
    elif cmd == "build" and len(sys.argv) > 2:
        build(Path(sys.argv[2]), "full")
        check_size(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
