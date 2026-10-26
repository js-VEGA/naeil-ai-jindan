"""
05_aggregate.py — 3회 채점 결과를 과업·직업 단위로 집계한다 (API 호출 없음, 비용 없음).

입력: data/processed/tasks.csv, task_filter.json, scores_job/run{1,2,3}.jsonl (B 방식)  또는 --source scores (A 방식)
규칙 (CLAUDE.md 채점 규칙, seed/rubric/scoring_rubric.md §3):
  - 과업 최종 라벨 = 3회 최빈값. 3회가 모두 다르면 첫 회 값을 쓰고 '판단이 갈림'으로 표시.
  - 3회가 하나라도 다르면 split(판단이 갈리는 과업). low confidence 가 2회 이상이면 uncertain(불확실).
  - 전처리 또는 채점에서 '과업아님'(최빈값)인 과업은 노출 비율 계산에서 뺀다.
  - 직업 노출 비율 = (E1+E2 과업 수) / (과업아님 제외 과업 수)   ← 파일럿 결과 보고서의 주 지표와 같은 정의
  - E1/E2 구분은 '필요한 도구 유형' 참고 정보로만 둔다(점수에 가중하지 않음).
출력: data/processed/scored_tasks.json, data/processed/job_scores.csv, data/processed/aggregate_report.json
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"


def load_runs(source: str):
    runs = []
    for rep in (1, 2, 3):
        d = {}
        f = PROC / source / f"run{rep}.jsonl"
        if f.exists():
            for l in f.read_text("utf-8").splitlines():
                if not l.strip():
                    continue
                x = json.loads(l)
                if "results" in x:       # B 방식: 직업 1줄에 과업 여러 개
                    d.update(x["results"])
                else:                    # A 방식: 과업 1줄
                    d[x["task_id"]] = {k: v for k, v in x.items() if k != "task_id"}
        runs.append(d)
    return runs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="scores_job", choices=["scores_job", "scores"])
    a = ap.parse_args()
    tasks = list(csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")))
    flt = json.loads((PROC / "task_filter.json").read_text("utf-8"))
    runs = load_runs(a.source)
    out, rep = {}, Counter()
    for t in tasks:
        tid = t["task_id"]
        if not flt[tid]["is_task"]:
            out[tid] = {"label": "과업아님", "reason_src": "prefilter", "split": False, "uncertain": False}
            rep["prefilter_excluded"] += 1
            continue
        rs = [r[tid] for r in runs if tid in r]
        if len(rs) < 3:
            rep["missing_runs"] += 1
            continue
        labs = [r["label"] for r in rs]
        top, c = Counter(labs).most_common(1)[0]
        final = top if c >= 2 else labs[0]
        pick = next(r for r in rs if r["label"] == final)
        out[tid] = {"label": final, "role": pick.get("role", ""), "confidence": pick.get("confidence", ""),
                    "reason": pick.get("reason", ""), "runs": labs, "split": len(set(labs)) > 1,
                    "uncertain": sum(r.get("confidence") == "low" for r in rs) >= 2, "model": pick.get("model", "")}
        rep["scored"] += 1
        rep["split"] += out[tid]["split"]
        rep["uncertain"] += out[tid]["uncertain"]
        rep["model_excluded"] += final == "과업아님"
    jobs = {}
    for t in tasks:
        r = out.get(t["task_id"])
        if not r or r["label"] == "과업아님":
            continue
        j = jobs.setdefault(t["jobCd"], {"jobCd": t["jobCd"], "jobNm": t["jobNm"], "n_tasks": 0, "n_exposed": 0, "n_E1": 0, "n_E2": 0, "n_split": 0, "n_uncertain": 0})
        j["n_tasks"] += 1
        j["n_exposed"] += r["label"] in ("E1", "E2")
        j["n_E1"] += r["label"] == "E1"
        j["n_E2"] += r["label"] == "E2"
        j["n_split"] += r["split"]
        j["n_uncertain"] += r["uncertain"]
    for j in jobs.values():
        j["exposure"] = round(j["n_exposed"] / j["n_tasks"], 3)
    # 일부 과업이 아직 채점 전인 직업은 비율이 왜곡되므로 표시한다
    total_by_job = Counter(t["jobCd"] for t in tasks if flt[t["task_id"]]["is_task"])
    for cd, j in jobs.items():
        j["complete"] = j["n_tasks"] + sum(1 for t in tasks if t["jobCd"] == cd and out.get(t["task_id"], {}).get("label") == "과업아님" and out[t["task_id"]].get("reason_src") != "prefilter") >= total_by_job[cd]
    (PROC / "scored_tasks.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    with open(PROC / "job_scores.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["jobCd", "jobNm", "n_tasks", "n_exposed", "n_E1", "n_E2", "n_split", "n_uncertain", "exposure", "complete"])
        w.writeheader(); w.writerows(sorted(jobs.values(), key=lambda x: -x["exposure"]))
    ex = sorted(j["exposure"] for j in jobs.values())
    report = dict(rep)
    report.update({"jobs": len(jobs), "source": a.source,
                   "exposure_quartiles": ([ex[len(ex) * q // 4] for q in (0, 1, 2, 3)] + [ex[-1]]) if ex else []})
    (PROC / "aggregate_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    print(report)


if __name__ == "__main__":
    main()
