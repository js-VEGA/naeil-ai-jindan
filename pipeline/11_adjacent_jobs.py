"""
11_adjacent_jobs.py — 직업마다 '인접 직업 3개'를 구한다 (API 호출 없음, 저장해 둔 212D01·212D05 사용).

방법: ① 212D01 관련 직업(relJobList) 중 우리 492개에 있는 것을 먼저 쓴다(공식 연결).
      ② 3개가 안 되면 212D05 의 '직업 간 비교' 값(능력 44 + 지식 33 + 업무환경 49 = 126개, 0~100)의 코사인 유사도 상위로 채운다.
왜 코사인인가: 직업마다 점수의 전체 수준이 달라도 '어떤 능력이 상대적으로 큰가'의 모양이 같으면 같은 계열로 보기 위해서다.
출력: data/processed/adjacent.json {jobCd: [{jobCd, source: 'official'|'similar'}]}
"""
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
N = 3
TAGS = (("jobAbil", "jobAblNm", "jobAblStatus"), ("knwldg", "knwldgNm", "knwldgStatus"), ("jobsEnv", "jobEnvNm", "jobEnvStatus"))


def vec(cd):
    f = RAW / "212D05" / f"{cd}.xml"
    if not f.exists():
        return None
    v = {}
    root = ET.parse(f).getroot()
    for blk, nm, st in TAGS:
        for b in root.iter(blk):
            try:
                v[f"{blk}:{(b.findtext(nm) or '').strip()}"] = float(b.findtext(st))
            except (TypeError, ValueError):
                pass
    return v if v and any(x for x in v.values()) else None


def group(cd):
    """(중분류, 대분류) 이름. 같은 계열 안에서 먼저 찾아야 '전혀 다른 일'이 인접 직업으로 나오지 않는다."""
    f = RAW / "212D05" / f"{cd}.xml"
    r = ET.parse(f).getroot() if f.exists() else None
    return ((r.findtext("jobMdclNm"), r.findtext("jobLrclNm")) if r is not None else (None, None))


def cos(a, b):
    ks = a.keys() & b.keys()
    num = sum(a[k] * b[k] for k in ks)
    da = math.sqrt(sum(a[k] ** 2 for k in ks))
    db = math.sqrt(sum(b[k] ** 2 for k in ks))
    return num / (da * db) if da and db else 0.0


def main():
    jobs = [j["jobCd"] for j in json.loads((RAW / "job_list.json").read_text("utf-8"))]
    have = set(jobs)
    vecs = {cd: vec(cd) for cd in jobs}
    grp = {cd: group(cd) for cd in jobs}
    out, n_off, n_sim, n_short = {}, 0, 0, 0
    for cd in jobs:
        picks = []
        f = RAW / "212D01" / f"{cd}.xml"
        if f.exists():
            for r in ET.parse(f).getroot().iter("relJobList"):
                rc = (r.findtext("jobCd") or "").strip()
                if rc in have and rc != cd and all(p["jobCd"] != rc for p in picks):
                    picks.append({"jobCd": rc, "source": "official"})
        picks = picks[:N]
        n_off += len(picks)
        if len(picks) < N and vecs[cd]:
            # 정렬 키: 같은 중분류 > 같은 대분류 > 그 외, 그 안에서 코사인 유사도 순
            rank = lambda o: (grp[o][0] == grp[cd][0], grp[o][1] == grp[cd][1])
            sims = sorted(((rank(o), cos(vecs[cd], vecs[o]), o) for o in jobs if o != cd and vecs[o] and all(p["jobCd"] != o for p in picks)), reverse=True)
            sims = [(s, o) for _, s, o in sims]
            for s, o in sims[: N - len(picks)]:
                picks.append({"jobCd": o, "source": "similar"})
                n_sim += 1
        n_short += len(picks) < N
        out[cd] = picks
    (ROOT / "data" / "processed" / "adjacent.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"직업 {len(out)}개: 공식 연결 {n_off}개, 유사도로 채움 {n_sim}개, 3개 미만인 직업 {n_short}개")


if __name__ == "__main__":
    main()
