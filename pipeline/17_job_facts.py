"""
17_job_facts.py — 직업 정보 탭에 보여 줄 '일의 조건'을 data/raw 에서 뽑는다 (API 호출 없음).

쓰는 원자료(모두 이미 받아 둔 것): 212D04 임금·직업만족도·전망, 212D01 되는 길·관련 학과·관련 자격, 212D50 직업사전 상세(직업명이 맞는 131개 직업만),
212L50 은 직업명 매칭(dict_match.json)으로 쓴다.
전망은 고용24 문단의 첫 문장(결론)만 싣는다. 문단은 길고 옛 통계가 섞여 있어 예전처럼 140자로 자르면 문장 중간에서 끊겼다(454개 중 334개).
전망·되는 길은 끝말만 해요체로 바꾼다(haeyo.py). 뜻은 그대로다. 화면이 '고용24 문장을 말투만 옮겼다'고 밝힌다.
재직자 설문의 '감소 응답'(다소 감소 + 감소)은 기획안의 경로 안내 규칙에 쓴다(decline). 전망 문장과 방향이 다를 수 있어
(회계사무원: 문장은 '다소 증가', 설문은 감소 응답 73%) 화면에서는 반드시 '재직자 설문'이라고 밝히고 단정하지 않는다.
임금·만족도는 숫자만으로는 높은지 낮은지 알 수 없어 492개 직업 안의 순위(상위 %)를 함께 넣는다.
출력: data/processed/job_facts.json  {jobCd: {sal:{year,low,mid,high,top}, satis, satisTop, outlook, way, majors[], certs[], dict:{...}}}
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from haeyo import first_sentence, to_haeyo

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "job_facts.json"
# 고용24 원문의 명백한 글자 오류. 뜻을 바꾸지 않는 것만 적는다
TYPOS = {"사회복지가사 되기": "사회복지사가 되기", "(제관기조작원)의 다소 감소할": "(제관기조작원)의 고용은 다소 감소할",
         "부서에 따라 차이가 있다, 소규모": "부서에 따라 차이가 있고, 소규모"}  # 문장 가운데 끝말이 섞여 해요체 변환 뒤 어색함


def tidy(s):
    s = re.sub(r"^<[^>]*>\s*", "", s)  # '<에너지시험원> 향후 5년간…' 처럼 앞에 붙은 표시
    for a, b in TYPOS.items():
        s = s.replace(a, b)
    return to_haeyo(s)


def txt(r, tag):
    return re.sub(r"\s+", " ", (r.findtext(tag) or "").strip())


def sentences(s, n):
    parts = re.split(r"(?<=[다요])\.\s+", s.strip())
    return " ".join(p if p.endswith(".") else p + "." for p in parts[:n]).strip()


def main():
    match = json.loads((RAW / "dict_match.json").read_text("utf-8"))
    jobs = json.loads((RAW / "job_list.json").read_text("utf-8"))
    codes = [j["jobCd"] for j in jobs] if isinstance(jobs, list) else list(jobs)
    out = {}
    for cd in codes:
        f4, f1 = RAW / "212D04" / f"{cd}.xml", RAW / "212D01" / f"{cd}.xml"
        if not f4.exists():
            continue
        r4 = ET.parse(f4).getroot()
        rec = {}
        sal = txt(r4, "sal")
        m = re.search(r"조사년도:\s*(\d{4})년.*?하위\(25%\)\s*([\d,]+)만원.*?평균\(50%\)\s*([\d,]+)만원.*?상위\(25%\)\s*([\d,]+)만원", sal)
        if m:
            rec["sal"] = {"year": int(m[1]), "low": int(m[2].replace(",", "")), "mid": int(m[3].replace(",", "")), "high": int(m[4].replace(",", ""))}
        try:  # 값이 71.2 처럼 소수다
            rec["satis"] = float(txt(r4, "jobSatis"))
        except ValueError:
            pass
        first = first_sentence(r4.findtext("jobProspect") or "")
        if first:
            rec["outlook"] = tidy(first)
        ratio = {(p.findtext("jobProspectNm") or "").strip(): p.findtext("jobProspectRatio") for p in r4.iter() if p.find("jobProspectNm") is not None}
        if ratio.get("감소") is not None:
            rec["decline"] = round(float(ratio.get("다소 감소") or 0) + float(ratio["감소"]))
        if f1.exists():
            r1 = ET.parse(f1).getroot()
            way = txt(r1, "way")
            if way:
                rec["way"] = tidy(sentences(way, 1))
            rec["majors"] = [x.findtext("majorNm").strip() for x in r1.iter("relMajorList") if x.findtext("majorNm")][:6]
            rec["certs"] = [re.sub(r"\s*[（(]국가.*?[)）]\s*$", "", x.findtext("certNm").strip()) for x in r1.iter("relCertList") if x.findtext("certNm")][:6]
        for e in match.get(cd, [])[:1]:
            fd = RAW / "212D50" / f"{e['dJobCd']}_{e['dJobCdSeq']}.xml"
            if fd.exists():
                rd = ET.parse(fd).getroot()
                d = {k: txt(rd, k) for k in ("workSum", "eduLevel", "skillYear", "certLic", "connectJob")}
                d = {k: v for k, v in d.items() if v}
                if d:
                    rec["dict"] = d
        out[cd] = rec
    top_of = lambda vals, v: max(1, round((sum(1 for x in vals if x > v) + 1) / len(vals) * 100))
    mids = [v["sal"]["mid"] for v in out.values() if "sal" in v]
    sats = [v["satis"] for v in out.values() if "satis" in v]
    for v in out.values():
        if "sal" in v:
            v["sal"]["top"] = top_of(mids, v["sal"]["mid"])
        if "satis" in v:
            v["satisTop"] = top_of(sats, v["satis"])
    OUT.write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    n = len(out)
    print(f"직업 {n}개, 임금 {sum('sal' in v for v in out.values())}, 만족도 {sum('satis' in v for v in out.values())}, 전망 {sum('outlook' in v for v in out.values())}, "
          f"되는 길 {sum('way' in v for v in out.values())}, 직업사전 {sum('dict' in v for v in out.values())}")


if __name__ == "__main__":
    main()
