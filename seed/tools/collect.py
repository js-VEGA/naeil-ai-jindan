"""
고용24 직업정보 파일럿 수집 스크립트

- 직업정보 목록(492개)에서 파일럿 직업을 찾고
- 직업정보 상세 3종을 수집한다: 하는 일(dtlGb=2), 능력/지식/환경(dtlGb=5), 업무활동(dtlGb=7)
- 결과: data/jobs.json(원자료), data/tasks.csv(과업 단위), data/activities.csv(업무활동 점수)

실행 전:  set WORK24_JOB_KEY=<직업정보 인증키>   (Windows)
          export WORK24_JOB_KEY=<직업정보 인증키> (Mac/Linux)
인증키를 코드에 직접 쓰지 말 것. GitHub에 올리면 그대로 노출된다.
"""
import csv
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = "https://www.work24.go.kr/cm/openApi/call/wk"
KEY = os.environ.get("WORK24_JOB_KEY")

# 파일럿 직업: 노출도가 높을 것 / 중간 / 낮을 것을 섞어 12개 (결과를 보기 전에 고정)
PILOT = [
    "회계사무원", "텔레마케터", "번역가", "웹개발자(웹 프로그래머)",   # 높을 것으로 예상
    "비서", "신문기자", "사회복지사", "초등학교교사",                  # 중간
    "간호사", "요양 보호사 및 간병인", "용접원(용접기조작원)", "시설 및 특수 경비원",  # 낮을 것으로 예상
]
# 참고: '경비원(건물관리원)'(K000008486)은 업무활동 점수가 전부 0이고 하는 일 내용이 건물 보수여서 제외함

OUT = Path(__file__).parent / "data"


def get_xml(endpoint: str, params: dict) -> ET.Element:
    url = f"{BASE}/{endpoint}?{urlencode(params)}"
    with urlopen(url, timeout=20) as r:
        body = r.read().decode("utf-8")
    root = ET.fromstring(body)
    err = root.find("error")
    if err is None:
        err = root.find("e")
    if root.tag == "GO24" and err is not None:
        raise RuntimeError(f"API 오류: {err.text}")
    return root


def flatten(root: ET.Element) -> dict:
    """상세 응답을 {scalar 필드..., 'groups': {태그명: [레코드...]}} 형태로 평탄화."""
    out, groups = {}, {}
    for child in root:
        if len(child):  # 하위 요소가 있으면 레코드 그룹
            rec = {sub.tag: (sub.text or "").strip() for sub in child}
            groups.setdefault(child.tag, []).append(rec)
        else:
            out[child.tag] = (child.text or "").strip()
    out["groups"] = groups
    return out


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def pick_jobs(job_list: list[dict]) -> list[dict]:
    picked = []
    for target in PILOT:
        exact = [j for j in job_list if norm(j["jobNm"]) == norm(target)]
        part = [j for j in job_list if norm(target) in norm(j["jobNm"])]
        cand = exact or part
        if not cand:
            print(f"[경고] '{target}' 없음 → 건너뜀 (목록에서 비슷한 이름을 찾아 PILOT 수정)")
            continue
        if len(cand) > 1 and not exact:
            print(f"[참고] '{target}' 후보 {[c['jobNm'] for c in cand]} → 첫 번째 사용")
        picked.append(cand[0] | {"target": target})
    return picked


def split_tasks(exec_job: str) -> list[str]:
    """'하는 일' 텍스트를 과업 단위로 분리. '-' 불릿 우선, 없으면 문장 단위."""
    parts = [p.strip(" -\n") for p in re.split(r"\s*-\s*(?=\S)", exec_job) if p.strip(" -\n")]
    if len(parts) <= 1:
        parts = [p.strip() for p in re.split(r"(?<=다\.)\s+", exec_job) if p.strip()]
    return parts


def main():
    if not KEY:
        sys.exit("환경변수 WORK24_JOB_KEY가 없습니다.")
    OUT.mkdir(exist_ok=True)

    root = get_xml("callOpenApiSvcInfo212L01.do",
                   {"authKey": KEY, "returnType": "XML", "target": "JOBCD"})
    job_list = [{k: (j.findtext(k) or "").strip() for k in ("jobClcd", "jobClcdNM", "jobCd", "jobNm")}
                for j in root.iter("jobList")]
    print(f"직업정보 목록: {len(job_list)}개")
    (OUT / "job_list.json").write_text(json.dumps(job_list, ensure_ascii=False, indent=1), "utf-8")

    jobs, task_rows, act_rows = [], [], []
    for job in pick_jobs(job_list):
        rec = {"jobCd": job["jobCd"], "jobNm": job["jobNm"], "target": job["target"]}
        for gb in (2, 5, 7):
            # 공식 명세(2026-09-29 확인): 상세 탭마다 요청 URL이 다르다 (하는 일 212D02, 능력·지식·환경 212D05, 업무활동 212D07).
            # 212D01에 dtlGb만 바꿔 부르면 FAQ Q8의 '엔드포인트 임의 조작'으로 볼 여지가 있어 공식 URL을 쓴다.
            detail = get_xml(f"callOpenApiSvcInfo212D0{gb}.do",
                             {"authKey": KEY, "returnType": "XML", "target": "JOBDTL",
                              "jobGb": 1, "jobCd": job["jobCd"], "dtlGb": gb})
            rec[f"dtl{gb}"] = flatten(detail)
            time.sleep(1.0)  # 공식 FAQ Q8: 비정상 빈도 호출은 IP 즉시 차단 → 1초 간격 유지
        jobs.append(rec)

        tasks = split_tasks(rec["dtl2"].get("execJob", ""))
        for i, t in enumerate(tasks, 1):
            task_rows.append({"jobCd": job["jobCd"], "jobNm": job["jobNm"],
                              "task_id": f"{job['jobCd']}-{i:02d}", "task": t})

        for group, recs in rec["dtl7"]["groups"].items():
            for r in recs:
                name = next((v for k, v in r.items() if k.endswith("NmCmpr") or k.endswith("Nm")), "")
                score = next((v for k, v in r.items() if "Status" in k), "")
                act_rows.append({"jobCd": job["jobCd"], "jobNm": job["jobNm"],
                                 "group": group, "activity": name, "score": score})
        print(f"  {job['jobNm']}: 과업 {len(tasks)}개, 업무활동 {sum(len(v) for v in rec['dtl7']['groups'].values())}개")

    (OUT / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False, indent=1), "utf-8")
    for name, rows in (("tasks.csv", task_rows), ("activities.csv", act_rows)):
        if rows:
            with open(OUT / name, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    print(f"완료: 직업 {len(jobs)}개, 과업 {len(task_rows)}개 → {OUT}")


if __name__ == "__main__":
    main()
