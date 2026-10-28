"""
14_short_titles.py — 평면도의 방 이름(과업 짧은 제목, 12자 이내)을 직업 단위로 1번씩 AI에게 만들게 한다.

왜: 방에는 과업 문장 전체가 들어가지 않는다. 문장 앞부분을 자르면 "발생한 거래 즉 자산"처럼 뜻이 안 통해서,
    '계정과목 분류'처럼 무엇을 하는 일인지 바로 읽히는 이름이 필요하다. 판정에는 쓰지 않는다(이름만 만든다).
보호장치: --yes 가 없으면 호출 없이 예상만 출력. 이어하기(이미 만든 직업은 건너뜀).
출력: data/processed/short_titles.json {task_id: 제목}
실행: python pipeline/14_short_titles.py --yes
"""
import argparse
import csv
import json
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "processed" / "short_titles.json"
lock = threading.Lock()

PROMPT = """직업 '{job}'의 과업 문장마다, 업무 평면도의 방 이름으로 쓸 짧은 제목을 만든다.
- 12자 이내 명사구. 무엇을 하는 일인지 바로 읽혀야 한다(예: "계정과목 분류", "장부 기입·대사", "고객 세무 상담").
- 문장에 없는 내용을 더하지 않는다. 같은 직업 안에서 제목이 겹치지 않게 한다.
- 대괄호 속 세부 직업명([…])은 빼도 된다.

{lines}

JSON 한 개로만 답한다(설명·코드 울타리 없이): {{"titles": {{"과업 id": "제목", ...}}}}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    by_job = defaultdict(list)
    for r in csv.DictReader(open(ROOT / "data/processed/tasks.csv", encoding="utf-8-sig")):
        by_job[r["jobCd"]].append(r)
    done = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}
    todo = [cd for cd, ts in by_job.items() if any(t["task_id"] not in done for t in ts)]
    print(f"직업 {len(by_job)}개 중 남은 {len(todo)}개 → 호출 {len(todo)}회, 예상 약 ${len(todo) * 0.02:.0f} (추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes")
        return

    def work(cd):
        ts = by_job[cd]
        lines = "\n".join(f"[{t['task_id']}] {t['task']}" for t in ts)
        try:
            d = ennoia.parse_json(ennoia.chat(PROMPT.format(job=ts[0]["jobNm"], lines=lines))["text"])
            return {k: str(v).strip()[:16] for k, v in (d.get("titles") or {}).items() if k in {t["task_id"] for t in ts} and str(v).strip()}
        except Exception as e:  # 한 직업이 실패해도 나머지는 계속한다. 다시 실행하면 빠진 것만 채운다
            print("  오류", cd, type(e).__name__, flush=True)
            return {}

    n = 0
    with ThreadPoolExecutor(8) as ex:
        for res in ex.map(work, todo):
            with lock:
                done.update(res)
                n += 1
                if n % 50 == 0:
                    OUT.write_text(json.dumps(done, ensure_ascii=False), "utf-8")
                    print(f"  {n}/{len(todo)}", flush=True)
    OUT.write_text(json.dumps(done, ensure_ascii=False), "utf-8")
    total = sum(len(v) for v in by_job.values())
    print(f"끝: 제목 {len(done)}/{total}개")


if __name__ == "__main__":
    main()
