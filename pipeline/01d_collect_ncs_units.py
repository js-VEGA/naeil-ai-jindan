"""
01d_collect_ncs_units.py — 직무데이터사전(215L11)에서 직업마다 NCS 능력단위 '후보'를 한 번만 받아 저장한다.

공식 명세 표·사용예제(2026-10-25): authKey, word(키워드, 필수), limit(기본 5), returnType=JSON → {"result": {능력단위명: {...}}}
2026-10-26 실측: limit 100까지 동작. 가운뎃점(·)이 들어간 키워드는 빈 응답이라 쓰지 않는다. 결과에 무관한 항목이 섞이므로
(예: '사회복지' 검색에 스포츠마케팅) 이 파일은 '후보'일 뿐이고, 이후 단계에서 AI로 걸러 낸다.
세분류 코드 = 능력단위 코드(ablt_unit, 10자리)의 앞 8자리 (예: 0203020109 → 02030201 회계·감사). 훈련과정 조회(310L01)는 이 세분류로 한다.

키워드: 직업명에서 괄호 뒤·'및' 뒤·가운뎃점을 뺀 핵심 이름, 그리고 212D01의 직업 소분류명(jobSmclNm)이 다르면 그것도 쓴다.
같은 키워드는 한 번만 호출한다(직업 간 공유). 이어받기 가능.
출력: data/raw/215L11/{키워드}.json, data/processed/ncs_candidates.json  {jobCd: [{unit, name, def, lcfn, mcn, scfn, detail}]}
실행: python pipeline/01d_collect_ncs_units.py            (키워드 수만큼 호출, 1.1초 간격)
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import work24
from work24 import Throttle, fetch

RAW = work24.ROOT / "data" / "raw"
OUTDIR = RAW / "215L11"
LIMIT = 30
th = Throttle()
key = work24.get_key(work24.KEY_JOBDATA)


def clean(s: str) -> str:
    s = re.sub(r"\(.*$", "", s)
    s = re.split(r"\s*(?:및|·|,)\s*", s)[0]
    return re.sub(r"[^0-9A-Za-z가-힣 ]", "", s).strip()


def keywords_for(job: dict) -> list[str]:
    ks = [clean(job["jobNm"])]
    f = RAW / "212D01" / f"{job['jobCd']}.xml"
    if f.exists():
        sm = clean(ET.parse(f).getroot().findtext("jobSmclNm") or "")
        if sm and sm not in ks:
            ks.append(sm)
    return [k for k in ks if len(k) >= 2]


def fetch_keyword(word: str) -> dict:
    f = OUTDIR / f"{word}.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    body = fetch(work24.BASE_WK, "callOpenApiSvcInfo215L11.do", {"authKey": key, "word": word, "limit": LIMIT, "returnType": "JSON"}, th)
    try:
        d = json.loads(body)
    except ValueError:
        raise SystemExit(f"JSON 이 아닌 응답(키워드 {word!r}). 앞부분: {body[:120]!r}")
    OUTDIR.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    return d


def main():
    if not key:
        raise SystemExit("WORK24_JOB_DATA_KEY 가 없다")
    jobs = json.loads((RAW / "job_list.json").read_text("utf-8"))
    kw_by_job = {j["jobCd"]: keywords_for(j) for j in jobs}
    uniq = sorted({k for ks in kw_by_job.values() for k in ks})
    todo = [k for k in uniq if not (OUTDIR / f"{k}.json").exists()]
    print(f"직업 {len(jobs)}개, 고유 키워드 {len(uniq)}개, 남은 호출 {len(todo)}회 (약 {len(todo) * 1.1 / 60:.0f}분)", flush=True)
    for i, k in enumerate(todo, 1):
        fetch_keyword(k)
        if i % 50 == 0:
            print(f"  {i}/{len(todo)}", flush=True)
    cands, empty = {}, 0
    for cd, ks in kw_by_job.items():
        seen, lst = set(), []
        for k in ks:
            res = fetch_keyword(k).get("result", {})
            if not isinstance(res, dict) or not res:
                continue
            for name, v in res.items():
                unit = v.get("ablt_unit", "")
                if unit and unit not in seen:
                    seen.add(unit)
                    lst.append({"unit": unit, "name": name, "def": (v.get("ablt_def") or "")[:200], "lcfn": v.get("job_lcfn"),
                                "mcn": v.get("job_mcn"), "scfn": v.get("job_scfn"), "detail": unit[:8], "kw": k})
        cands[cd] = lst
        empty += not lst
    (work24.ROOT / "data" / "processed" / "ncs_candidates.json").write_text(json.dumps(cands, ensure_ascii=False), "utf-8")
    sizes = sorted(len(v) for v in cands.values())
    print(f"후보 저장: 직업 {len(cands)}개, 후보 없는 직업 {empty}개, 직업당 후보 중앙값 {sizes[len(sizes)//2]}개(최대 {sizes[-1]})")


if __name__ == "__main__":
    main()
