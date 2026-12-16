#!/usr/bin/env python3
"""
回测用：PaiPai 读历史窗口内的研报 / 点评 / 纪要，给情绪打分 → data/mkt/ap_tone.json

  只存分数（情绪 -5~+5、较前一个月变化 -5~+5），不存回答正文。日志只打印数量和研值。
  研值保护：每次提交前查余额，累计消耗达到 AP_TONE_MAX_POINTS（默认 480）立即停止。
  按日期依次跑（同一日期一批 20 只），预算不够时截掉的是最后的日期。
"""
import json
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alphapai_intel as A  # noqa: E402

ROOT = A.ROOT
OUT = ROOT / "data" / "mkt" / "ap_tone.json"
MAX_POINTS = float(os.environ.get("AP_TONE_MAX_POINTS", "480"))
# 截面日期避开业绩季（港股互联网业绩集中在 3 月中、5 月中、8 月中、11 月中）
DATES = ["2026-01-15", "2026-07-10", "2026-10-15", "2026-04-25"]
SAMPLE = ["0700.HK", "9988.HK", "3690.HK", "9618.HK", "9888.HK", "9999.HK", "9961.HK", "1024.HK", "0941.HK",
          "9626.HK", "1698.HK", "2076.HK", "6618.HK", "9901.HK", "0241.HK", "0762.HK", "0728.HK", "0780.HK",
          "2400.HK", "2618.HK"]
Q = ("请只依据 {a} 至 {b} 期间发布的卖方研报、机构点评和调研纪要，判断市场对{name}（{code}）基本面和股价的整体看法。"
     "不要使用这段时间之后的任何信息。只输出两行，不要解释：\n"
     "情绪：一个 -5 到 5 的整数（-5 极度悲观，0 中性，5 极度乐观）\n"
     "变化：一个 -5 到 5 的整数（与此前一个月相比，-5 明显转差，0 无变化，5 明显转好）")
RX_T = re.compile(r"情绪[：:]\s*([+-]?\d+)")
RX_C = re.compile(r"变化[：:]\s*([+-]?\d+)")


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    by = {s["code"]: s for s in cfg["stocks"]}
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {"scores": {}}
    p0 = A.points()
    print(f"研值余额读取：{'成功' if p0 is not None else '失败'}；上限 {MAX_POINTS:.0f}", flush=True)
    if p0 is None:
        return
    used, n_ok, n_fail, stop = 0.0, 0, 0, False
    for d in DATES:
        b = date.fromisoformat(d)
        a = b - timedelta(days=28)
        pend = {}
        for code in SAMPLE:
            key = f"{code}|{d}"
            if key in old["scores"]:
                continue
            p = A.points()
            if p is not None:
                used = p0 - p
            if used + 10 > MAX_POINTS:
                stop = True
                break
            s = by[code]
            try:
                r = A._raw("/alpha/open-api/v1/paipai/qa-text/add",
                           {"question": Q.format(a=a, b=b, name=s["name"], code=code), "mode": "Flash", "isAutoRoute": True,
                            "requestSelectStartTime": a.isoformat(), "requestSelectEndTime": b.isoformat()}, pause=1.5) or {}
                if r.get("questionId"):
                    pend[key] = r["questionId"]
            except Exception as e:  # noqa: BLE001
                n_fail += 1
                print(f"  提交失败 {type(e).__name__}", flush=True)
        t0 = time.time()
        while pend and time.time() - t0 < 900:
            time.sleep(8)
            for key, qid in list(pend.items()):
                try:
                    r = A._raw("/alpha/open-api/v1/paipai/qa-text/status", {"questionId": qid}, pause=0.3) or {}
                except Exception:  # noqa: BLE001
                    continue
                st = r.get("status")
                if st == 1:
                    ans = r.get("answer") or ""
                    mt, mc = RX_T.search(ans), RX_C.search(ans)
                    old["scores"][key] = {"tone": int(mt.group(1)) if mt else None, "chg": int(mc.group(1)) if mc else None,
                                          "refs": len(r.get("references") or [])}
                    n_ok += 1 if mt else 0
                    n_fail += 0 if mt else 1
                    pend.pop(key)
                elif st in (0, 5):
                    n_fail += 1
                    pend.pop(key)
        p = A.points()
        if p is not None:
            used = p0 - p
        old["meta"] = {"points_used": used, "dates": DATES}
        OUT.write_text(json.dumps(old, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  {d}：完成，累计解析成功 {n_ok}、失败 {n_fail}、超时 {len(pend)}；累计研值 {used:.0f}", flush=True)
        if stop:
            print("研值接近上限，停止", flush=True)
            break
    print(f"结束：共 {len(old['scores'])} 条分数；研值 {used:.0f}")


if __name__ == "__main__":
    main()
