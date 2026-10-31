"""
15_job_profile.py — 직업마다 '고용24가 본 이 직업의 모습'을 저장해 둔 212D05·212D07에서 뽑는다 (API 호출 없음).

화면(직업 프로필 줄)에 쓰는 값: 능력·지식·업무환경 각 3개와 업무활동 상위 3개,
  그리고 '정보처리형 활동 평균'과 '신체·대면형 활동 평균'(분류표는 채점 전에 고정한 seed/pilot/baseline_rule.json 그대로)과
  492개 직업 안에서의 백분위. 이 기준선은 전 직업 검증에서 AI 노출 비율과 ρ 0.67 로 같은 방향이었다(eval/baseline_check_report.md).
능력·지식·환경 고르는 법: 212D05 는 항목마다 점수가 둘이다. *StatusCmpr 는 직업 내 비교(5점 만점), *Status 는 직업 간 비교(0~100).
  직업 간 값으로 고르면 그 직업에서 덜 중요해도 다른 직업보다 높기만 하면 뽑힌다(사회복지사 '물적자원 관리' 5점 3.4 인데 98).
  그래서 직업 내 5점 순으로 고르고, 직업 간 값은 같은 항목을 직업끼리 줄 세운 '상위 N%'(top)로 바꿔 함께 보인다.
  0~100 값 자체는 순위가 아니다(지식 항목에서 실제 백분위와 평균 9.5점 차이). 그대로 보이지 않는다.
왜 넣나: 평면도가 어떤 직업이든 같은 모양이라는 지적 때문. 직업 고유의 능력·활동 정보를 곁들여 '이 직업은 어떤 일인가'가 보이게 한다.
출력: data/processed/job_profiles.json {jobCd: {abil, knwl, env, actv, info, phys, infoPct, physPct}}
     abil·knwl·env 항목 = {name, s(5점), top(상위 %), desc(고용24 설명)}
"""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from haeyo import to_haeyo

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
rule = json.loads((ROOT / "seed/pilot/baseline_rule.json").read_text("utf-8"))
INFO, PHYS = rule["info_processing"], rule["physical_inperson"]
N_TRAITS = 3
# 항목 종류: (직업 간 블록, 이름 태그, 0~100 태그, 설명 태그, 직업 내 블록, 이름 태그, 5점 태그)
GROUPS = {
    "abil": ("jobAbil", "jobAblNm", "jobAblStatus", "jobAblCont", "jobAbilCmpr", "jobAblNmCmpr", "jobAblStatusCmpr"),
    "knwl": ("Knwldg", "knwldgNm", "knwldgStatus", "knwldgCont", "KnwldgCmpr", "knwldgNmCmpr", "knwldgStatusCmpr"),
    "env": ("jobsEnv", "jobEnvNm", "jobEnvStatus", "jobEnvCont", "jobsEnvCmpr", "jobEnvNmCmpr", "jobEnvStatusCmpr"),
}


def scores(root, blk, nm, st):
    out = {}
    for b in root.iter(blk):
        name = (b.findtext(nm) or "").strip()
        try:
            out[name] = float(b.findtext(st))
        except (TypeError, ValueError):
            continue
    return out


def traits(root, group):
    blk, nm, st, ct, blk5, nm5, st5 = GROUPS[group]
    between, within = scores(root, blk, nm, st), scores(root, blk5, nm5, st5)
    desc = {(b.findtext(nm) or "").strip(): (b.findtext(ct) or "").strip() for b in root.iter(blk)}
    # 점수가 0 이면 값이 없는 직업이다(지식·환경 31개 직업)
    return [(name, s, between[name], desc.get(name, "")) for name, s in within.items() if name and s > 0 and name in between]


def pct(vals, v):
    return round(100 * sum(1 for x in vals if x <= v) / len(vals))


def main():
    jobs = [j["jobCd"] for j in json.loads((RAW / "job_list.json").read_text("utf-8"))]
    out, infos, physs = {}, {}, {}
    raw, spread = {}, {}  # 직업별 전체 항목, 항목별 직업 간 값 목록(순위 계산용)
    for cd in jobs:
        p = {}
        f5, f7 = RAW / "212D05" / f"{cd}.xml", RAW / "212D07" / f"{cd}.xml"
        if f5.exists():
            r = ET.parse(f5).getroot()
            raw[cd] = {g: traits(r, g) for g in GROUPS}
            for g, rows in raw[cd].items():
                for name, _, between, _ in rows:
                    spread.setdefault((g, name), []).append(between)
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
    for cd, groups in raw.items():
        for g, rows in groups.items():
            rows.sort(key=lambda x: (-x[1], -x[2]))
            out[cd][g] = [{"name": re.sub(r"\(.*?\)$", "", name).strip(), "s": s, "desc": to_haeyo(desc),
                           "top": max(1, round((sum(1 for x in spread[(g, name)] if x > between) + 1) / len(spread[(g, name)]) * 100))}
                          for name, s, between, desc in rows[:N_TRAITS]]
    iv, pv = list(infos.values()), list(physs.values())
    for cd in out:
        if cd in infos:
            out[cd]["infoPct"], out[cd]["physPct"] = pct(iv, infos[cd]), pct(pv, physs[cd])
    (ROOT / "data" / "processed" / "job_profiles.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"프로필 {len(out)}개, 활동 지표 있는 직업 {len(infos)}개, 능력 정보 있는 직업 {sum(1 for p in out.values() if p.get('abil'))}개")


if __name__ == "__main__":
    main()
