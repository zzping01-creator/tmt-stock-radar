#!/usr/bin/env python3
"""
全球股市（美股等）观点草稿素材：Alpha派 PaiPai 问答逐只生成 AI 简报 → data/us/intel_briefs.json

  一次性 / 手动运行（workflow us-briefs.yml），不在 daily 里跑。
  逐只提交、等答完、查余额后再提交下一只（研值答完才扣，批量提交会超支）；
  累计消耗达到 CAP，或剩余额度不够再答一只（按已见最大单次消耗估）就停。
  公开日志只打印只数和研值，不打印内容。
用法：CODES="AAPL,MSFT" CAP=300 python scripts/ap_us_briefs.py   （CODES 为空则按市值取前 N=30 只）
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alphapai_intel as A  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "us" / "intel_briefs.json"
HKT = timezone(timedelta(hours=8))

Q = ("{name}（{code}）最近一个月卖方研报、机构点评和调研纪要里的核心观点是什么？请用中文分三部分回答，每部分用"
     "“1）”“2）”“3）”开头单独成段：1）主流看法，以及评级、盈利预测或目标价的变化；2）主要分歧和担忧；"
     "3）近期值得关注的催化剂和时间点。每部分 2 到 3 条要点，总共不超过 400 字。")


def main():
    if not A.AP_KEY:
        print("没有 ALPHAPAI_API_KEY，跳过")
        return
    us = json.loads((ROOT / "data" / "us.json").read_text(encoding="utf-8"))["stocks"]
    by = {s["code"]: s for s in us}
    codes = [c.strip() for c in (os.environ.get("CODES") or "").split(",") if c.strip()]
    if not codes:
        n = int(os.environ.get("N") or 30)
        codes = [s["code"] for s in sorted(us, key=lambda s: -(s.get("mcap_usd_b") or 0))[:n]]
    cap = float(os.environ.get("CAP") or 300)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    today = datetime.now(HKT).date()
    p0 = A.points()
    if p0 is None:
        print("读不到研值余额，停止")
        sys.exit(1)
    used, worst, done, fail = 0.0, 12.0, 0, 0
    for code in codes:
        if code not in by:
            print(f"{code}: 不在全球股市名单，跳过")
            continue
        if used + worst > cap:
            print(f"剩余额度不够再答一只（已用 {used:.0f} / 上限 {cap:.0f}），停止")
            break
        s = by[code]
        name = " ".join(x for x in [s.get("cn"), s.get("name")] if x) or code
        before = A.points()
        try:
            d = A._raw("/alpha/open-api/v1/paipai/qa-text/add",
                       {"question": Q.format(name=name, code=code), "mode": "Flash", "isAutoRoute": True,
                        "requestSelectStartTime": (today - timedelta(days=30)).isoformat(),
                        "requestSelectEndTime": today.isoformat()}, pause=1.0) or {}
        except Exception as e:  # noqa: BLE001
            print(f"{code}: 提交失败 {str(e)[:40]}")
            fail += 1
            continue
        qid = d.get("questionId")
        ans = None
        t0 = time.time()
        while qid and time.time() - t0 < 300:
            time.sleep(6)
            try:
                r = A._raw("/alpha/open-api/v1/paipai/qa-text/status", {"questionId": qid}, pause=0.3) or {}
            except Exception:  # noqa: BLE001
                continue
            if r.get("status") == 1:
                ans = r
                break
            if r.get("status") in (0, 5):
                break
        # 等扣费落账再查余额
        cost = None
        for _ in range(6):
            time.sleep(5)
            after = A.points()
            if after is not None and before is not None and before - after > 0:
                cost = before - after
                break
        if cost is None and after is not None:
            cost = max(0.0, (before or after) - after)
        used = p0 - (after if after is not None else p0 - used)
        worst = max(worst, cost or 0)
        if ans and ans.get("answer"):
            refs = [{"n": x.get("rank"), "title": (x.get("title") or "")[:100], "type": x.get("type"),
                     "inst": x.get("instShortName") or "", "date": str(x.get("publishDate") or "")[:10]}
                    for x in (ans.get("references") or [])[:10]]
            old[code] = {"date": today.isoformat(), "answer": A.clean_answer(ans["answer"])[:3000], "refs": refs,
                         "n_refs": len(ans.get("references") or [])}
            done += 1
            print(f"{code}: 完成，引用 {len(ans.get('references') or [])} 条，研值 {cost or 0:.1f}，累计 {used:.0f}")
        else:
            fail += 1
            print(f"{code}: 没有答案，研值 {cost or 0:.1f}，累计 {used:.0f}")
        OUT.write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"完成 {done} 只，失败 {fail} 只，共消耗研值 {used:.0f}")


if __name__ == "__main__":
    main()
