"""
09_baseline_check.py — 전 직업(492개)에서 'LLM 노출 비율'이 '공식 업무활동 기준선'과 같은 방향인지 확인한다 (API 호출 없음).

기준선 규칙은 채점 전에 고정된 seed/pilot/baseline_rule.json 을 그대로 쓴다(결과를 보고 바꾸지 않는다):
  기준선 = mean(정보처리형 8개 활동 점수) − mean(신체·대면형 8개 활동 점수), 41개 점수가 모두 0인 직업은 제외.
점수는 212D07 의 두 가지를 모두 계산한다:
  - 직업 내 비교(5점 만점, jobActvImprtncStatusCmpr): 파일럿 때 쓴 값
  - 직업 간 비교(0~100, jobActvImprtncStatus): 직업끼리 비교하는 데 더 적합할 수 있어 함께 본다
LLM 노출 = data/processed/job_scores.csv 의 exposure(노출 과업 비율).
출력: Spearman ρ, 95% 부트스트랩 신뢰구간(5,000회, 시드 고정), 순열검정 단측 p(20,000회)
기록: eval/baseline_check_report.md
"""
import csv
import json
import random
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rule = json.loads((ROOT / "seed/pilot/baseline_rule.json").read_text("utf-8"))
INFO, PHYS = rule["info_processing"], rule["physical_inperson"]


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def pearson(a, b):
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa = sum((x - ma) ** 2 for x in a) ** 0.5
    sb = sum((y - mb) ** 2 for y in b) ** 0.5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb) if sa and sb else float("nan")


def spearman(a, b):
    return pearson(ranks(a), ranks(b))


def baseline(path: Path, scale: str):
    """scale: 'in'(직업 내 5점) 또는 'between'(직업 간 0~100). 41개가 모두 0이면 None."""
    root = ET.parse(path).getroot()
    tag_blk, tag_nm, tag_v = (("jobActvImprtncCmpr", "jobActvImprtncNmCmpr", "jobActvImprtncStatusCmpr") if scale == "in"
                             else ("jobActvImprtnc", "jobActvImprtncNm", "jobActvImprtncStatus"))
    sc = {}
    for blk in root.iter(tag_blk):
        nm = (blk.findtext(tag_nm) or "").strip()
        try:
            sc[nm] = float(blk.findtext(tag_v))
        except (TypeError, ValueError):
            pass
    if not sc or all(v == 0 for v in sc.values()):
        return None
    info = [sc[a] for a in INFO if a in sc]
    phys = [sc[a] for a in PHYS if a in sc]
    if len(info) < len(INFO) or len(phys) < len(PHYS):
        return None
    return sum(info) / len(info) - sum(phys) / len(phys)


def main():
    exp = {r["jobCd"]: float(r["exposure"]) for r in csv.DictReader(open(ROOT / "data/processed/job_scores.csv", encoding="utf-8-sig"))}
    lines = [f"# 전 직업 기준선 검증 ({datetime.now():%Y-%m-%d %H:%M})", "",
             "기준선 규칙은 채점 전에 고정한 seed/pilot/baseline_rule.json(정보처리형 8 − 신체·대면형 8). LLM 노출 = 노출 과업 비율(3회 최빈값, 직업 단위 묶음 채점).", "",
             "| 기준선 점수 | 직업 수 | Spearman ρ | 95% 부트스트랩 CI | 순열검정 단측 p |", "|---|---|---|---|---|"]
    rng = random.Random(20261026)
    for scale, label in (("in", "직업 내 비교(5점)"), ("between", "직업 간 비교(0~100)")):
        xs, ys = [], []
        for cd, e in exp.items():
            f = ROOT / "data/raw/212D07" / f"{cd}.xml"
            b = baseline(f, scale) if f.exists() else None
            if b is not None:
                xs.append(e)
                ys.append(b)
        rho = spearman(xs, ys)
        boots = []
        n = len(xs)
        for _ in range(5000):
            idx = [rng.randrange(n) for _ in range(n)]
            boots.append(spearman([xs[i] for i in idx], [ys[i] for i in idx]))
        boots.sort()
        ge = 0
        rx, ry = ranks(xs), ranks(ys)
        for _ in range(20000):
            p = ry[:]
            rng.shuffle(p)
            ge += pearson(rx, p) >= rho - 1e-12
        lines.append(f"| {label} | {n} | **{rho:.2f}** | {boots[125]:.2f} ~ {boots[4875]:.2f} | {('< 0.0001 (20,000회 중 0회)' if ge == 0 else f'{ge / 20000:.4f}')} |")
        print(label, n, round(rho, 3), round(boots[125], 3), round(boots[4875], 3), ge / 20000)
    lines += ["", "해석 한계: 둘 다 '직업 단위 상관'이며 실제 고용 변화를 예측하지 않는다. 파일럿 12개 직업의 ρ(LLM–기준선 0.52, 95% CI −0.18~0.80)보다 표본이 커졌다.",
              "기준선도 이 연구의 가정(활동 16개를 정보처리형/신체·대면형으로 분류)에 의존하며, 분류표는 채점 전에 고정했다."]
    (ROOT / "eval" / "baseline_check_report.md").write_text("\n".join(lines), "utf-8")


if __name__ == "__main__":
    main()
