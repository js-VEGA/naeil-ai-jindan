"""
파일럿 12개 직업 → 웹용 데이터(web/public/data/pilot.json) 만들기

입력 (seed/ 는 읽기 전용 원본)
  seed/pilot/pilot_tasks.csv                      과업 82개 (task_id, job, task)
  seed/pilot/pilot_exec.json                      직업명 → [직업코드, 하는 일 원문]
  seed/pilot/rescore_2026-10-02/out_run1~3.json   LLM(Claude) 채점, 루브릭 v0.2, 직업명 표시, 3회
  seed/data/baseline_all.csv                      공식 기준선(업무활동 지수) — 화면에는 아직 안 씀, 참고로만 담는다

왜 run1~3 인가: rescore README 기준으로 run1~3 이 'v0.2 규칙·직업명 표시' 3회 반복이다.
CLAUDE.md 채점 규칙대로 3회 최빈값을 쓰고, 3회가 하나라도 다르면 '판단이 갈리는 과업'(split)으로 표시한다.
사람 라벨(human_labels.json)은 쓰지 않는다(블라인드 원칙, 그리고 서비스는 LLM 판정을 보여 준다).

실행:  python pipeline\\00_build_pilot_web.py
"""
import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PILOT = ROOT / "seed" / "pilot"
OUT = ROOT / "web" / "public" / "data" / "pilot.json"
RUNS = [PILOT / "rescore_2026-10-02" / f"out_run{i}.json" for i in (1, 2, 3)]

# 훈련과정 '시험 연결'용 임시 검색어. 과업→NCS 연결(기획안 3.3)은 다음 단계에서 만든다.
# 화면에도 '임시 키워드 검색'이라고 표시한다.
COURSE_KEYWORD = {
    "회계사무원": "회계", "텔레마케터": "텔레마케팅", "번역가": "번역", "웹개발자": "웹개발",
    "비서": "비서", "신문기자": "기자", "사회복지사": "사회복지", "초등학교교사": "교육",
    "간호사": "간호", "요양 보호사 및 간병인": "요양보호", "용접원": "용접",
    "시설 및 특수 경비원": "경비",
}
# 화면 표시용 직업명: 과업 CSV는 띄어쓰기·괄호가 빠져 있어, 수집 당시 공식 이름(seed/tools/collect.py PILOT)으로 되돌린다
OFFICIAL_NAME = {
    "웹개발자": "웹개발자(웹 프로그래머)", "요양보호사및간병인": "요양 보호사 및 간병인",
    "용접원": "용접원(용접기조작원)", "시설및특수경비원": "시설 및 특수 경비원",
}
COURSE_KW = {k.replace(" ", ""): v for k, v in COURSE_KEYWORD.items()}  # 과업 CSV의 직업명은 띄어쓰기가 없어 맞춰 준다


def main():
    tasks = list(csv.DictReader(open(PILOT / "pilot_tasks.csv", encoding="utf-8-sig")))
    exec_ = json.loads((PILOT / "pilot_exec.json").read_text("utf-8"))
    runs = [{r["task_id"]: r for r in json.loads(p.read_text("utf-8"))} for p in RUNS]
    base = {r["jobCd"]: float(r["baseline"]) for r in csv.DictReader(open(ROOT / "seed/data/baseline_all.csv", encoding="utf-8-sig"))}

    jobs = {}
    n_split = 0
    for t in tasks:
        tid, job = t["task_id"], t["job"]
        rs = [r[tid] for r in runs]
        labels = [r["label"] for r in rs]
        top, cnt = Counter(labels).most_common(1)[0]
        if cnt == 1:  # 3회가 모두 다르면 최빈값이 없다 → 노출 쪽 판정을 보수적으로 고르지 않고 첫 회 값을 쓰되 split 으로 표시
            top = labels[0]
        split = len(set(labels)) > 1
        n_split += split
        # 근거·역할·확신도는 최빈 라벨을 낸 첫 번째 회차의 것을 쓴다(라벨과 근거가 서로 맞도록)
        pick = next(r for r in rs if r["label"] == top)
        jobCd = exec_[job][0]
        j = jobs.setdefault(job, {"jobCd": jobCd, "jobNm": OFFICIAL_NAME.get(job, job), "baseline": base.get(jobCd),
                                  "courseKeyword": COURSE_KW.get(job.replace(" ", ""), job), "tasks": []})
        j["tasks"].append({
            "id": tid, "text": t["task"], "label": top, "role": pick["role"],
            "confidence": pick["confidence"], "reason": pick["reason"],
            "runs": labels, "split": split,
        })

    out = {
        "meta": {
            "builtAt": datetime.now().isoformat(timespec="seconds"),
            "scorer": "Claude (2026-10-02 독립 재채점), 루브릭 v0.2, 3회 최빈값",
            "rubricQuestion": "같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?",
            "source": "출처: 고용24 OpenAPI(한국고용정보원) — 직업정보 상세 '하는 일'(212D02)",
            "nJobs": len(jobs), "nTasks": len(tasks), "nSplit": n_split,
        },
        "jobs": sorted(jobs.values(), key=lambda j: j["jobNm"]),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")

    # 점검용 요약 출력 (직업별 노출 과업 비율 = E1·E2 / 과업아님 제외 과업)
    print(f"직업 {len(jobs)}개, 과업 {len(tasks)}개, 판단이 갈리는 과업 {n_split}개 → {OUT.relative_to(ROOT)}")
    for j in out["jobs"]:
        valid = [t for t in j["tasks"] if t["label"] != "과업아님"]
        exp = sum(t["label"] in ("E1", "E2") for t in valid)
        print(f"  {j['jobNm']:<16} 과업 {len(j['tasks']):>2} (과업아님 {len(j['tasks'])-len(valid)}) 노출 {exp}/{len(valid)} = {exp/len(valid):.2f}")


if __name__ == "__main__":
    main()
