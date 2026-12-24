#!/usr/bin/env python3
"""
Alpha派 PaiPai 逐条问答，答案加密后提交回分支（workflow ap-qa.yml，只在 claude/** 分支上、改 ap_qa_questions.json 时跑）。

  仓库公开：答案用提问方临时生成的 RSA 公钥加密（ap_qa_questions.json 的 pub），私钥只在提问方本地；日志只打印编号和研值。
  逐条提交、等答完、等扣费落账再提交下一条；累计到 cap，或剩余不够再答一条（按已见最大单条估）就停。
  已有密文的编号跳过，可以分批续跑。
"""
import base64
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import alphapai_intel as A  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / "probe_out" / "ap_qa"
HKT = timezone(timedelta(hours=8))
b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731


def seal(pub, obj, path):
    k, iv = AESGCM.generate_key(256), os.urandom(12)
    oaep = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    ct = AESGCM(k).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode(), None)
    path.write_text(json.dumps({"key": b64(pub.encrypt(k, oaep)), "iv": b64(iv), "ct": b64(ct)}))


def commit():
    br = os.environ.get("GITHUB_REF_NAME", "")
    if not br.startswith("claude/"):
        return
    subprocess.run("git add probe_out/ap_qa && git commit -qm 'Alpha派 问答结果（密文）' && "
                   f"git pull -q --rebase origin {br} && git push -q origin HEAD:{br}", shell=True, check=False)


def ask(q, days, today):
    """返回 (结果 or None)。状态 0 / 5 = 失败。"""
    d = A._raw("/alpha/open-api/v1/paipai/qa-text/add",
               {"question": q, "mode": "Flash", "isAutoRoute": True,
                "requestSelectStartTime": (today - timedelta(days=days)).isoformat(),
                "requestSelectEndTime": today.isoformat()}, pause=1.0) or {}
    qid, t0 = d.get("questionId"), time.time()
    while qid and time.time() - t0 < 420:
        time.sleep(6)
        try:
            r = A._raw("/alpha/open-api/v1/paipai/qa-text/status", {"questionId": qid}, pause=0.3) or {}
        except Exception:  # noqa: BLE001
            continue
        if r.get("status") == 1:
            return r
        if r.get("status") in (0, 5):
            return None
    return None


def main():
    if not A.AP_KEY:
        sys.exit("没有 ALPHAPAI_API_KEY")
    cfg = json.loads((HERE / "ap_qa_questions.json").read_text(encoding="utf-8"))
    pub = serialization.load_der_public_key(base64.b64decode(cfg["pub"]))
    OUT.mkdir(parents=True, exist_ok=True)
    today = datetime.now(HKT).date()
    p0 = last = A.points()
    if p0 is None:
        sys.exit("读不到研值余额，停止")
    cap, worst, done, fail = float(cfg["cap"]), 15.0, 0, 0
    for i, it in enumerate(cfg["items"]):
        path = OUT / f"{it['id']}.enc.json"
        if path.exists():
            continue
        if p0 - last + worst > cap:
            print(f"剩余额度不够再答一条（已用 {p0 - last:.0f} / {cap:.0f}），停止", flush=True)
            break
        before = last
        try:
            r = ask(it["q"], it.get("days", 60), today)
        except Exception as e:  # noqa: BLE001
            print(f"{it['id']}: 提交失败 {str(e)[:40]}", flush=True)
            r = None
        for _ in range(6):  # 等扣费落账
            time.sleep(5)
            p = A.points()
            if p is not None:
                last = p
                if p < before:
                    break
        cost = before - last
        worst = max(worst, cost)
        ans = (r or {}).get("answer") or ""
        if len(ans) > 150 and "执行错误" not in ans[:200]:
            refs = [{"n": x.get("rank"), "title": (x.get("title") or "")[:120], "type": x.get("type"),
                     "inst": x.get("instShortName") or "", "date": str(x.get("publishDate") or "")[:10]}
                    for x in (r.get("references") or [])]
            seal(pub, {"id": it["id"], "q": it["q"], "date": today.isoformat(), "answer": ans, "refs": refs, "cost": cost}, path)
            done += 1
            print(f"{it['id']}: 完成，研值 {cost:.1f}，累计 {p0 - last:.0f}", flush=True)
        else:
            fail += 1
            print(f"{it['id']}: 没有答案，研值 {cost:.1f}，累计 {p0 - last:.0f}", flush=True)
        if i % 5 == 4:
            commit()
    commit()
    print(f"完成 {done} 条，失败 {fail} 条，共消耗研值 {p0 - last:.0f}", flush=True)


if __name__ == "__main__":
    main()
