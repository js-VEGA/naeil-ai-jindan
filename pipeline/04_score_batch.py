"""
04_score_batch.py — 전 직업 과업을 3회씩 채점한다 (엔노이아 에이전트, 82과업 재측정과 같은 프롬프트).

입력: data/processed/tasks.csv, data/processed/task_filter.json('과업 아님'은 채점하지 않는다)
출력: data/processed/scores/run{1,2,3}.jsonl  (한 줄 = 과업 1건의 1회 채점, 한 건 끝날 때마다 바로 저장)
이어하기: 이미 저장된 (회차, task_id)는 건너뛴다. 중간에 멈춰도 같은 명령으로 이어진다.
동시성: 스레드 WORKERS 개. 실패한 건은 errors.jsonl 에 남기고 다음 실행 때 다시 시도한다.
기록: 시작할 때 data/run_meta.json 에 설정(모델은 첫 응답에서, 프롬프트 해시, 시각)을 남긴다.

실행:  python pipeline\04_score_batch.py --limit 5     # 회차당 5건만 시험
       python pipeline\04_score_batch.py               # 전체 (약 11,600회 호출, 수 시간)
"""
import argparse
import csv
import json
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia
import scoring

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
SCORES = PROC / "scores"
REPEATS = 3
WORKERS = 8
lock = threading.Lock()


def load_done(rep: int) -> set:
    f = SCORES / f"run{rep}.jsonl"
    if not f.exists():
        return set()
    return {json.loads(l)["task_id"] for l in f.read_text("utf-8").splitlines() if l.strip()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="회차당 최대 건수(시험용)")
    ap.add_argument("--yes", action="store_true", help="실제로 호출한다(비용 발생). 없으면 예상 비용만 출력하고 끝낸다")
    ap.add_argument("--max-calls", type=int, default=None, help="이번 실행의 호출 수 상한(안전장치)")
    a = ap.parse_args()
    tasks = list(csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")))
    flt = json.loads((PROC / "task_filter.json").read_text("utf-8")) if (PROC / "task_filter.json").exists() else {}
    missing = [t for t in tasks if t["task_id"] not in flt]
    if missing:
        raise SystemExit(f"'과업 아님' 전처리가 안 된 과업 {len(missing)}개 → 먼저 python pipeline/03b_prefilter.py")
    todo_tasks = [t for t in tasks if flt[t["task_id"]]["is_task"]]
    print(f"전체 과업 {len(tasks)}개 중 채점 대상 {len(todo_tasks)}개(과업 아님 {len(tasks) - len(todo_tasks)}개 제외)", flush=True)
    remaining = sum(len([t for t in todo_tasks if t["task_id"] not in load_done(r)]) for r in range(1, REPEATS + 1))
    if a.limit:
        remaining = min(remaining, a.limit * REPEATS)
    if a.max_calls:
        remaining = min(remaining, a.max_calls)
    print(f"이번 실행 예상 호출 {remaining}회, 예상 비용 약 ${remaining * 0.011:.0f} (A 방식 실측 단가 $0.011/호출 기준, 추정)", flush=True)
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return
    SCORES.mkdir(parents=True, exist_ok=True)
    err_f = SCORES / "errors.jsonl"
    models = Counter()
    t0 = time.time()
    n_ok = n_err = 0

    for rep in range(1, REPEATS + 1):
        done = load_done(rep)
        todo = [t for t in todo_tasks if t["task_id"] not in done]
        if a.limit:
            todo = todo[: a.limit]
        if a.max_calls:
            todo = todo[: max(a.max_calls - (n_ok + n_err), 0)]
        print(f"[run{rep}] 남은 {len(todo)}건", flush=True)
        out = open(SCORES / f"run{rep}.jsonl", "a", encoding="utf-8")

        def work(t):
            try:
                return t, scoring.score_one(t["jobNm"], t["task"]), None
            except ennoia.EnnoiaError as e:
                return t, None, str(e)

        with ThreadPoolExecutor(WORKERS) as ex:
            for i, (t, res, err) in enumerate(ex.map(work, todo), 1):
                with lock:
                    if err:
                        n_err += 1
                        with open(err_f, "a", encoding="utf-8") as ef:
                            ef.write(json.dumps({"run": rep, "task_id": t["task_id"], "error": err, "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
                    else:
                        n_ok += 1
                        models[res["model"]] += 1
                        out.write(json.dumps({"task_id": t["task_id"], **res}, ensure_ascii=False) + "\n")
                        out.flush()
                if i % 100 == 0:
                    rate = (time.time() - t0) / max(n_ok + n_err, 1)
                    print(f"  run{rep} {i}/{len(todo)} (성공 {n_ok}, 오류 {n_err}) 호출당 {rate:.1f}초", flush=True)
        out.close()

    meta_f = ROOT / "data" / "run_meta.json"
    meta = json.loads(meta_f.read_text("utf-8")) if meta_f.exists() else {"runs": []}
    meta["runs"].append({
        "name": "batch_score" + ("_limit" if a.limit else ""), "at": datetime.now().isoformat(timespec="seconds"),
        "via": "엔노이아 에이전트 API", "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION,
        "modelsSeen": dict(models), "promptSha": scoring.PROMPT_SHA, "repeats": REPEATS, "workers": WORKERS,
        "tasksTargeted": len(todo_tasks), "callsOk": n_ok, "callsError": n_err, "seconds": round(time.time() - t0),
        "temperature": "에이전트 기본값(미지정)"})
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    print(f"끝: 성공 {n_ok}, 오류 {n_err}, {round(time.time() - t0)}초")


if __name__ == "__main__":
    main()
