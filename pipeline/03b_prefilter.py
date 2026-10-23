"""
03b_prefilter.py — 채점 전에 '과업이 아닌 문장'(담당 분야 설명 등)을 LLM으로 걸러 낸다. (CLAUDE.md 채점 규칙)

왜 직업 단위로 묶나: 엔노이아 호출은 한 번에 입력 토큰의 대부분(2026-10-23 측정: 호출당 평균 4,415토큰)이
고정 부담이라, 과업마다 부르면 비용이 낭비된다. 직업 1개의 과업 전부를 한 번에 판정하게 한다(492회).
이 전처리는 노출도를 매기지 않는다. '행동하는 과업인가'만 본다.

입력: data/processed/tasks.csv    출력: data/processed/task_filter.json {task_id: {"is_task": bool, "why": str}}
이어하기: 이미 판정한 직업은 건너뛴다.
실행:  python pipeline\03b_prefilter.py --pilot     # 파일럿 12개 직업만 (검증용, 12회)
       python pipeline\03b_prefilter.py             # 전 직업
"""
import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "processed" / "task_filter.json"

PROMPT = """아래는 직업 '{job}'의 '하는 일' 문장 목록입니다. 각 문장이 '실제로 수행하는 업무 행위(과업)'인지 판정하세요.

과업 아님으로 볼 것: 담당 분야·전문 영역·근무 형태를 설명하는 문장("~를 전문으로 담당하기도 한다", "~분야에서 일한다", "~에 따라 업무가 다르다")처럼 구체적인 행위가 아닌 문장.
과업으로 볼 것: "~한다"로 끝나더라도 구체적 행위(작성, 상담, 점검, 조작 등)를 하는 문장은 과업이다. 애매하면 과업(true)으로 둔다.

{items}

JSON 한 개로만 답하세요(설명·코드 울타리 없이): {{"results": [{{"n": 1, "is_task": true, "why": "10자 안팎 이유"}}, ...]}}  (모든 번호를 빠짐없이)"""


def judge_job(job_nm: str, tasks: list[dict]) -> dict:
    items = "\n".join(f"{i}. {t['task']}" for i, t in enumerate(tasks, 1))
    for _ in range(2):
        r = ennoia.chat(PROMPT.format(job=job_nm, items=items))
        try:
            res = {int(x["n"]): x for x in ennoia.parse_json(r["text"])["results"]}
            if set(res) == set(range(1, len(tasks) + 1)):
                return {t["task_id"]: {"is_task": bool(res[i]["is_task"]), "why": str(res[i].get("why", ""))[:40]}
                        for i, t in enumerate(tasks, 1)}
        except (ValueError, KeyError, TypeError):
            pass
    raise ennoia.EnnoiaError("번호가 빠지거나 형식 오류")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", action="store_true")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(ROOT / "data/processed/tasks.csv", encoding="utf-8-sig")))
    if a.pilot:
        pil = {r["task_id"].split("-")[0] for r in csv.DictReader(open(ROOT / "seed/pilot/pilot_tasks.csv", encoding="utf-8-sig"))}
        rows = [r for r in rows if r["jobCd"] in pil]
    by_job = defaultdict(list)
    for r in rows:
        by_job[r["jobCd"]].append(r)
    done = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}
    todo = [(cd, ts) for cd, ts in by_job.items() if not all(t["task_id"] in done for t in ts)]
    print(f"직업 {len(by_job)}개 중 남은 {len(todo)}개", flush=True)

    def work(item):
        cd, ts = item
        try:
            return cd, judge_job(ts[0]["jobNm"], ts)
        except ennoia.EnnoiaError as e:
            return cd, str(e)

    with ThreadPoolExecutor(6) as ex:
        for i, (cd, res) in enumerate(ex.map(work, todo), 1):
            if isinstance(res, str):
                print(f"  [오류] {cd}: {res}")
            else:
                done.update(res)
            if i % 25 == 0 or i == len(todo):
                OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
                print(f"  {i}/{len(todo)}", flush=True)
    OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
    ids = {r["task_id"] for r in rows}
    no = [r for r in rows if r["task_id"] in done and not done[r["task_id"]]["is_task"]]
    print(f"판정 {sum(1 for r in rows if r['task_id'] in done)}/{len(ids)}개, 과업 아님 {len(no)}개")
    for r in no[: 30]:
        print(" -", r["jobNm"], "|", r["task"][:60], "|", done[r["task_id"]]["why"])


if __name__ == "__main__":
    main()
