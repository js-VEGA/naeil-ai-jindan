"""
06_build_web_data.py — 집계된 채점 결과를 웹이 읽는 정적 JSON으로 만든다 (API 호출 없음).

출력
  web/public/data/jobs/index.json    직업 목록(검색·분류용 가벼운 파일) + 채점 메타
  web/public/data/jobs/{jobCd}.json  직업 1개의 과업·판정·근거 (사용자가 고른 직업만 불러온다)
왜 나누나: 전 직업을 한 파일에 담으면 약 1.5MB 라 첫 화면이 느려지고, 휴대폰 데이터도 낭비된다.
화면 규칙: '과업아님'은 판정에서 빼되 문장은 보여 준다. 노출 비율은 화면에서 사용자가 체크한 과업 기준으로 다시 계산한다.
"""
import csv
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from haeyo import all_sentences

# 고용24 '하는 일' 원문의 띄어쓰기·낱말 겹침 오류만 화면용으로 고친다(뜻은 그대로. 채점 입력 원본은 손대지 않는다).
# 예: '원가 ,품질' → '원가, 품질', '준비한다 .' → '준비한다.', '필요한 필요한' → '필요한'(11/3 전수 점검)
def tidy_src(s):
    s = re.sub(r"\s+,\s*", ", ", s)
    s = re.sub(r"\s+\.", ".", s)
    return re.sub(r"([가-힣]{2,}) \1(?= )", r"\1", s)

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
OUT = ROOT / "web" / "public" / "data" / "jobs"


def course_keyword(name: str) -> str:
    """훈련과정 임시 검색어: '요양 보호사 및 간병인' → '요양보호사'. 과업→NCS 연결을 만들기 전까지의 임시 방편."""
    n = re.sub(r"\(.*$", "", name)
    n = re.split(r"\s*(?:및|·|,)\s*", n)[0]
    return re.sub(r"\s+", "", n)[:20] or name[:20]


def main():
    jobs_meta = {j["jobCd"]: j for j in json.loads((ROOT / "data/raw/job_list.json").read_text("utf-8"))}
    tasks = list(csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")))
    sc = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    run_meta = [r for r in json.loads((ROOT / "data/run_meta.json").read_text("utf-8"))["runs"] if r["name"] == "batch_score_jobbatch"][-1]
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    by_job = {}
    for t in tasks:
        by_job.setdefault(t["jobCd"], []).append(t)
    # 10_ncs_pick.py 가 고른 NCS 세분류(훈련과정 조회용). 없으면 빈 목록 → 화면이 직업명 키워드로 대체한다.
    picks = json.loads((PROC / "ncs_picks.json").read_text("utf-8"))
    ncs_name = {c: v["name"] for c, v in json.loads((PROC / "ncs_catalog.json").read_text("utf-8"))["세분류"].items()}
    # 11_adjacent_jobs.py 의 인접 직업 3개. 화면에서 비교할 수 있게 그 직업의 노출 비율(job_scores.csv)을 함께 넣는다.
    adj = json.loads((PROC / "adjacent.json").read_text("utf-8"))
    sc_job = {r["jobCd"]: r for r in csv.DictReader(open(PROC / "job_scores.csv", encoding="utf-8-sig"))}
    # 14_short_titles.py 가 만든 방 이름(없으면 화면이 문장 앞부분으로 대신한다)
    st_f = PROC / "short_titles.json"
    short = json.loads(st_f.read_text("utf-8")) if st_f.exists() else {}
    # 15_job_profile.py 의 '고용24가 본 이 직업의 모습'(능력·지식·업무환경·활동)
    profiles = json.loads((PROC / "job_profiles.json").read_text("utf-8"))
    # 17_job_facts.py 의 '일의 조건'(212D04 임금·만족도·전망, 212D01 되는 길, 212D50 직업사전)
    facts = json.loads((PROC / "job_facts.json").read_text("utf-8"))
    # 18_task_ncs_map.py 의 과업→NCS 능력단위(역량×노출 매트릭스용). 아직 없으면 비워 두고 화면이 과업 단위로 대신한다.
    tn_f, nu_f = PROC / "task_ncs.json", PROC / "ncs_units.json"
    task_ncs = json.loads(tn_f.read_text("utf-8")) if tn_f.exists() else {}
    ncs_units = json.loads(nu_f.read_text("utf-8")) if nu_f.exists() else {}
    # 19_task_coach.py 의 쉬운 말(직업 한 줄 요약, 과업별 짧은 근거·AI 몫·사람 몫). 없으면 화면이 원래 근거를 쓴다
    tc_f = PROC / "task_coach.json"
    coach = json.loads(tc_f.read_text("utf-8")) if tc_f.exists() else {"jobs": {}, "tasks": {}}
    # 20_adjacent_why.py 의 '겹치는 일·새로 익힐 일'
    aw_f = PROC / "adjacent_why.json"
    adj_why = json.loads(aw_f.read_text("utf-8")) if aw_f.exists() else {}
    # 21_ai_course_fields.py 의 '노출 과업 → AI 과정이 있는 NCS 세분류'(기획안 3.3 훈련 연결)
    af_f = PROC / "ai_fields.json"
    ai_fields = json.loads(af_f.read_text("utf-8")) if af_f.exists() else {}
    index, n_tasks, n_files = [], 0, 0
    for cd, ts in by_job.items():
        m = jobs_meta[cd]
        rows = []
        for t in ts:
            s = sc.get(t["task_id"])
            if s is None:
                raise SystemExit(f"채점 결과 없음: {t['task_id']} → python pipeline/05_aggregate.py 다시 실행")
            rows.append({"id": t["task_id"], "text": tidy_src(t["task"]), "short": short.get(t["task_id"], ""), "label": s["label"], "role": s.get("role", ""),
                         # 근거는 AI가 해라체·메모체로 쓴 것이라 화면 말투에 맞춰 끝말만 바꾼다(채점 결과 원본은 그대로 둔다)
                         "confidence": s.get("confidence", ""), "reason": all_sentences(s.get("reason", "")),
                         "runs": s.get("runs", []), "split": bool(s.get("split")), "uncertain": bool(s.get("uncertain"))})
            rows[-1].update(coach["tasks"].get(t["task_id"], {}))
            tn = task_ncs.get(t["task_id"])
            if tn:
                rows[-1]["unit"], rows[-1]["fit"] = tn["unit"], tn["fit"]
        used = list(dict.fromkeys(r["unit"] for r in rows if r.get("unit")))
        job = {"jobCd": cd, "jobNm": m["jobNm"], "group": m["jobClcdNM"], "courseKeyword": course_keyword(m["jobNm"]),
               "summary": coach["jobs"].get(cd, ""),
               "aiFields": ai_fields.get(cd, []),
               "profile": profiles.get(cd, {}),
               "facts": facts.get(cd, {}),
               # 인접 직업 비교 그래프용: 노출 비율과 중간 임금(212D04)을 함께 넣는다
               "adjacent": [{"jobCd": a["jobCd"], "jobNm": jobs_meta[a["jobCd"]]["jobNm"], "source": a["source"],
                            "exposure": round(float(sc_job[a["jobCd"]]["exposure"]), 3),
                            "sal": (facts.get(a["jobCd"], {}).get("sal") or {}).get("mid"),
                            **adj_why.get(cd, {}).get(a["jobCd"], {})} for a in adj.get(cd, []) if a["jobCd"] in sc_job],
               "exposure": round(float(sc_job[cd]["exposure"]), 3) if cd in sc_job else None,
               "units": [{"code": u, "name": ncs_units[u]["name"], "def": ncs_units[u]["def"][:140]} for u in used if u in ncs_units],
               # 고른 세분류 + 능력단위가 속한 다른 세분류(18b 가 후보를 넓혀 다른 세분류 단위가 붙을 수 있다 → 그 훈련과정도 조회되게)
               "ncs": [{"code": c, "name": ncs_name.get(c, c)}
                       for c in dict.fromkeys(picks.get(cd, []) + [u[:8] for u in used if u in ncs_units])], "tasks": rows}
        (OUT / f"{cd}.json").write_text(json.dumps(job, ensure_ascii=False, separators=(",", ":")), "utf-8")
        valid = [r for r in rows if r["label"] != "과업아님"]
        # e: 직업 단위 노출 과업 비율(일반 진단). '492개 직업 중 위치' 그래프에 쓴다
        index.append({"jobCd": cd, "jobNm": m["jobNm"], "group": m["jobClcdNM"], "n": len(valid),
                      "e": round(float(sc_job[cd]["exposure"]), 3) if cd in sc_job else None})
        n_tasks += len(rows)
        n_files += 1
    index.sort(key=lambda j: (j["group"], j["jobNm"]))
    meta = {
        "builtAt": datetime.now().isoformat(timespec="seconds"),
        "scorer": f"{run_meta['modelsSeen'] and list(run_meta['modelsSeen'])[0]} (엔노이아 에이전트 v{run_meta['agentVersion']}), 판정 기준 v0.2, 3번 판정해 가장 많이 나온 값, 채점일 {run_meta['at'][:10]}",
        "rubricQuestion": "같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?",
        "source": "출처: 고용24 OpenAPI(한국고용정보원) — 직업정보 상세 '하는 일'(212D02)",
        "nJobs": n_files, "nTasks": n_tasks,
    }
    (OUT / "index.json").write_text(json.dumps({"meta": meta, "jobs": index}, ensure_ascii=False, separators=(",", ":")), "utf-8")
    # AI 직업 찾기(/api/findjob)가 읽는 직업 목록. 서버 함수는 public 폴더를 못 읽어서 api 폴더에 따로 둔다
    (ROOT / "web" / "api" / "_jobs.json").write_text(
        json.dumps([[j["jobCd"], j["jobNm"], j["group"]] for j in index], ensure_ascii=False, separators=(",", ":")), "utf-8")
    size = sum(f.stat().st_size for f in OUT.glob("*.json"))
    groups = sorted({j["group"] for j in index})
    print(f"직업 {n_files}개, 과업 {n_tasks}개, 분류 {len(groups)}개, 총 {size/1e6:.2f}MB (index {(OUT/'index.json').stat().st_size/1e3:.0f}KB, 직업 파일 평균 {size/n_files/1e3:.1f}KB)")


if __name__ == "__main__":
    main()
