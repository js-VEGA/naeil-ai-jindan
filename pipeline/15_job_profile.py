"""
15_job_profile.py — 직업마다 '고용24가 본 이 직업의 모습'을 저장해 둔 212D05·212D07에서 뽑는다 (API 호출 없음).

화면(직업 프로필 줄)에 쓰는 값: 직업 간 비교(0~100) 기준 상위 능력 4개, 상위 지식 3개, 업무환경 3개, 업무활동 상위 3개,
  그리고 '정보처리형 활동 평균'과 '신체·대면형 활동 평균'(분류표는 채점 전에 고정한 seed/pilot/baseline_rule.json 그대로)과
  492개 직업 안에서의 백분위. 이 기준선은 전 직업 검증에서 AI 노출 비율과 ρ 0.67 로 같은 방향이었다(eval/baseline_check_report.md).
왜 넣나: 평면도가 어떤 직업이든 같은 모양이라는 지적 때문. 직업 고유의 능력·활동 정보를 곁들여 '이 직업은 어떤 일인가'가 보이게 한다.
출력: data/processed/job_profiles.json {jobCd: {abil, knwl, env, actv, info, phys, infoPct, physPct}}
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
rule = json.loads((ROOT / "seed/pilot/baseline_rule.json").read_text("utf-8"))
INFO, PHYS = rule["info_processing"], rule["physical_inperson"]


def top(root, blk, nm, st, n):
    rows = []
    for b in root.iter(blk):
        name = (b.findtext(nm) or "").strip()
        try:
            v = float(b.findtext(st))
        except (TypeError, ValueError):
            continue
        if name:
            rows.append((v, name))
    rows.sort(key=lambda x: -x[0])
    return [{"name": nm_, "v": round(v)} for v, nm_ in rows[:n] if v > 0]


def pct(vals, v):
    return round(100 * sum(1 for x in vals if x <= v) / len(vals))


def main():
    jobs = [j["jobCd"] for j in json.loads((RAW / "job_list.json").read_text("utf-8"))]
    out, infos, physs = {}, {}, {}
    for cd in jobs:
        p = {}
        f5, f7 = RAW / "212D05" / f"{cd}.xml", RAW / "212D07" / f"{cd}.xml"
        if f5.exists():
            r = ET.parse(f5).getroot()
            p["abil"] = top(r, "jobAbil", "jobAblNm", "jobAblStatus", 4)
            p["knwl"] = top(r, "Knwldg", "knwldgNm", "knwldgStatus", 3)
            p["env"] = top(r, "jobsEnv", "jobEnvNm", "jobEnvStatus", 3)
        if f7.exists():
            r = ET.parse(f7).getroot()
            sc = {}
            for b in r.iter("jobActvImprtnc"):
                try:
                    sc[(b.findtext("jobActvImprtncNm") or "").strip()] = float(b.findtext("jobActvImprtncStatus"))
                except (TypeError, ValueError):
                    pass
            if sc and any(sc.values()):
                p["actv"] = [{"name": n, "v": round(v)} for n, v in sorted(sc.items(), key=lambda x: -x[1])[:3] if v > 0]
                i = [sc[a] for a in INFO if a in sc]
                h = [sc[a] for a in PHYS if a in sc]
                if len(i) == len(INFO) and len(h) == len(PHYS):
                    p["info"], p["phys"] = round(sum(i) / len(i)), round(sum(h) / len(h))
                    infos[cd], physs[cd] = p["info"], p["phys"]
        out[cd] = p
    iv, pv = list(infos.values()), list(physs.values())
    for cd in out:
        if cd in infos:
            out[cd]["infoPct"], out[cd]["physPct"] = pct(iv, infos[cd]), pct(pv, physs[cd])
    (ROOT / "data" / "processed" / "job_profiles.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"프로필 {len(out)}개, 활동 지표 있는 직업 {len(infos)}개, 능력 정보 있는 직업 {sum(1 for p in out.values() if p.get('abil'))}개")


if __name__ == "__main__":
    main()
