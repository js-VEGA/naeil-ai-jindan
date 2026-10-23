"""
02_split_tasks.py — 직업정보 상세 '하는 일'(212D02)의 수행직무(execJob)를 과업 문장으로 나눈다.

입력: data/raw/job_list.json, data/raw/212D02/{jobCd}.xml   (API 호출 없음)
출력: data/processed/tasks.csv (task_id, jobCd, jobNm, task), data/processed/split_report.json

분리 규칙
  1) '-' 로 시작하는 불릿 단위로 자른다(고용24 execJob 의 기본 형식).
  2) 불릿이 없으면 '~다.' 로 끝나는 문장 단위로 자른다.
  3) 앞뒤 공백·불릿 기호를 지우고, 같은 직업 안의 완전히 같은 문장은 한 번만 남긴다.
  4) 너무 짧은 조각(6자 미만)은 과업이 아니라고 보고 버리되 report 에 센다.
'과업 아님'(담당 분야 설명 등)은 여기서 걸러 내지 않는다. 그건 채점 전 LLM 전처리 단계의 몫이다.
실행:  python pipeline\02_split_tasks.py
"""
import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"


def split_tasks(exec_job: str) -> list[str]:
    parts = [p.strip(" -\n\r\t") for p in re.split(r"(?:^|\n)\s*-\s*", exec_job) if p.strip(" -\n\r\t")]
    if len(parts) <= 1 and not exec_job.lstrip().startswith("-"):
        parts = [p.strip() for p in re.split(r"(?<=다\.)\s+", exec_job) if p.strip()]
    return [re.sub(r"\s+", " ", p) for p in parts]


def main():
    jobs = json.loads((RAW / "job_list.json").read_text("utf-8"))
    rows, rep = [], {"jobs": len(jobs), "no_file": [], "no_execJob": [], "short_dropped": 0, "dup_dropped": 0}
    per_job = {}
    for j in jobs:
        f = RAW / "212D02" / f"{j['jobCd']}.xml"
        if not f.exists():
            rep["no_file"].append(j["jobCd"]); continue
        root = ET.fromstring(f.read_text("utf-8"))
        ex = (root.findtext("execJob") or "").strip()
        if not ex:
            rep["no_execJob"].append(f"{j['jobCd']} {j['jobNm']}"); continue
        seen, n = set(), 0
        for t in split_tasks(ex):
            if len(t) < 6:
                rep["short_dropped"] += 1; continue
            if t in seen:
                rep["dup_dropped"] += 1; continue
            seen.add(t); n += 1
            rows.append({"task_id": f"{j['jobCd']}-{n:02d}", "jobCd": j["jobCd"], "jobNm": j["jobNm"], "task": t})
        per_job[j["jobCd"]] = n
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "tasks.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["task_id", "jobCd", "jobNm", "task"]); w.writeheader(); w.writerows(rows)
    counts = sorted(per_job.values())
    rep.update({"tasks": len(rows), "jobs_with_tasks": len(per_job),
                "tasks_per_job": {"min": counts[0], "median": counts[len(counts) // 2], "max": counts[-1]},
                "jobs_with_1_task": [k for k, v in per_job.items() if v == 1]})
    (OUT / "split_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")
    print(f"직업 {rep['jobs']}개 중 과업이 있는 직업 {len(per_job)}개, 과업 {len(rows)}개")
    print(f"직업당 과업 수: {rep['tasks_per_job']}")
    print(f"파일 없음 {len(rep['no_file'])}, execJob 없음 {len(rep['no_execJob'])}, 짧은 조각 버림 {rep['short_dropped']}, 중복 버림 {rep['dup_dropped']}, 과업 1개뿐인 직업 {len(rep['jobs_with_1_task'])}")


if __name__ == "__main__":
    main()
