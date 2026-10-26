"""
04b_score_batch_job.py — B 방식: 직업 1개의 과업 전부를 한 호출에서 3회 채점한다 (492직업 × 3회 ≈ 1,476회 호출).

사용 조건: 03c_rescore82_jobbatch.py 의 검증 결과가 '채택 가능'일 때만 쓴다(eval/rescore82_jobbatch_report.md).
보호장치: --yes 가 없으면 호출 없이 예상만 출력. --max-calls 로 이번 실행의 호출 수 상한을 둔다.
출력: data/processed/scores_job/run{1,2,3}.jsonl (한 줄 = 직업 1개 1회 채점 결과, task_id 별 결과 포함). A 방식(scores/)과 섞이지 않게 폴더를 나눈다.
이어하기: 이미 저장된 (회차, jobCd)는 건너뛴다.

실행:  python pipeline/04b_score_batch_job.py                       # 예상만
       python pipeline/04b_score_batch_job.py --yes --max-calls 30  # 30회만 시험
       python pipeline/04b_score_batch_job.py --yes --usd-per-call 0.014   # 전체
"""
import argparse
import csv
import json
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia
import scoring

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
OUT = PROC / "scores_job"
REPEATS = 3
WORKERS = 8
lock = threading.Lock()


def load_done(rep):
    f = OUT / f"run{rep}.jsonl"
    return {json.loads(l)["jobCd"] for l in f.read_text("utf-8").splitlines() if l.strip()} if f.exists() else set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--max-calls", type=int)
    ap.add_argument("--usd-per-call", type=float, default=0.014, help="호출당 예상 단가(추정, 03c 실행 후 실측값으로 바꾼다)")
    a = ap.parse_args()
    flt = json.loads((PROC / "task_filter.json").read_text("utf-8"))
    by_job = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if r["task_id"] not in flt:
            raise SystemExit("'과업 아님' 전처리가 안 된 과업이 있다 → python pipeline/03b_prefilter.py")
        if flt[r["task_id"]]["is_task"]:
            by_job[r["jobCd"]].append(r)
    remaining = sum(len([j for j in by_job if j not in load_done(rep)]) for rep in range(1, REPEATS + 1))
    if a.max_calls:
        remaining = min(remaining, a.max_calls)
    print(f"직업 {len(by_job)}개, 이번 실행 예상 호출 {remaining}회, 예상 비용 약 ${remaining * a.usd_per_call:.0f} (호출당 ${a.usd_per_call} 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    models, n_ok, n_err, t0 = Counter(), 0, 0, time.time()
    for rep in range(1, REPEATS + 1):
        todo = [(cd, ts) for cd, ts in by_job.items() if cd not in load_done(rep)]
        if a.max_calls:
            todo = todo[: max(a.max_calls - (n_ok + n_err), 0)]
        print(f"[run{rep}] 남은 직업 {len(todo)}개", flush=True)
        out = open(OUT / f"run{rep}.jsonl", "a", encoding="utf-8")

        def work(item):
            cd, ts = item
            try:
                return cd, ts, scoring.score_job(ts[0]["jobNm"], [t["task"] for t in ts]), None
            except ennoia.EnnoiaError as e:
                return cd, ts, None, str(e)

        with ThreadPoolExecutor(WORKERS) as ex:
            for i, (cd, ts, res, err) in enumerate(ex.map(work, todo), 1):
                with lock:
                    if err:
                        n_err += 1
                        with open(OUT / "errors.jsonl", "a", encoding="utf-8") as ef:
                            ef.write(json.dumps({"run": rep, "jobCd": cd, "error": err, "at": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")
                        continue
                    n_ok += 1
                    for r in res:
                        models[r["model"]] += 1
                    out.write(json.dumps({"jobCd": cd, "results": {t["task_id"]: r for t, r in zip(ts, res)}}, ensure_ascii=False) + "\n")
                    out.flush()
                if i % 25 == 0:
                    print(f"  run{rep} {i}/{len(todo)} (성공 {n_ok}, 오류 {n_err})", flush=True)
        out.close()
    meta_f = ROOT / "data" / "run_meta.json"
    meta = json.loads(meta_f.read_text("utf-8")) if meta_f.exists() else {"runs": []}
    meta["runs"].append({"name": "batch_score_jobbatch", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                         "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                         "promptSha": scoring.PROMPT_JOB_SHA, "repeats": REPEATS, "callsOk": n_ok, "callsError": n_err,
                         "seconds": round(time.time() - t0), "temperature": "에이전트 기본값(미지정)"})
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    print(f"끝: 성공 {n_ok}, 오류 {n_err}, {round(time.time() - t0)}초")


if __name__ == "__main__":
    main()
