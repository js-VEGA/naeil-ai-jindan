"""
다른 계열 LLM의 채점 결과를 사람 판정·Claude 채점과 비교한다. (외부 패키지 불필요, 인증키 불필요)

사용법
  1) prompt_for_other_llm.txt 전체를 다른 LLM(예: GPT, Gemini)에 붙여 넣고, 출력된 CSV를 other.csv로 저장
  2) python score_crossmodel.py other.csv [모델이름]

출력: 노출 여부(E0 대 E1·E2) 일치율·Cohen's κ, 3등급 일치율·κ, 직업별 노출 과업 비율, 직업 단위 Spearman ρ
"""
import csv, json, sys, re, itertools
from collections import Counter, defaultdict
from pathlib import Path

D = Path(__file__).parent / "data"
rows = {r["task_id"]: r for r in csv.DictReader(open(D / "pilot_tasks.csv", encoding="utf-8-sig"))}
ids = sorted(rows)
human = {t: v["label"] for t, v in json.load(open(D / "human_labels.json", encoding="utf-8")).items()}
claude_v01 = {r["task_id"]: r["label"] for r in csv.DictReader(open(D / "llm_labels_claude_run1.csv", encoding="utf-8-sig"))}
claude_v02 = [{x["task_id"]: x["label"] for x in json.load(open(D / f"out_run{i}.json", encoding="utf-8"))} for i in (1, 2, 3)]
claude_v02_mode = {t: Counter(r[t] for r in claude_v02).most_common(1)[0][0] for t in ids}


def load_other(path):
    out = {}
    for line in open(path, encoding="utf-8-sig"):
        line = line.strip().strip("`")
        if not line or line.lower().startswith("task_id") or line.lower().startswith("csv"):
            continue
        parts = [p.strip() for p in re.split(r"[,\t]", line)]
        if len(parts) >= 2 and parts[0] in rows:
            lab = parts[1].replace(" ", "")
            out[parts[0]] = "과업아님" if "과업아님" in lab else lab.upper()
    return out


def kappa(a, b):
    n = len(a)
    cats = set(a) | set(b)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def compare(name, other, ref, ref_name):
    ts = [t for t in ids if t in other and t in ref and other[t] in ("E0", "E1", "E2") and ref[t] in ("E0", "E1", "E2")]
    a3 = [ref[t] for t in ts]; b3 = [other[t] for t in ts]
    a2 = [int(x != "E0") for x in a3]; b2 = [int(x != "E0") for x in b3]
    ag2 = sum(x == y for x, y in zip(a2, b2)) / len(ts)
    ag3 = sum(x == y for x, y in zip(a3, b3)) / len(ts)
    print(f"[{name} vs {ref_name}] n={len(ts)}  노출 여부 일치 {ag2:.1%} κ {kappa(a2, b2):.2f} | 3등급 일치 {ag3:.1%} κ {kappa(a3, b3):.2f}")


def job_ratio(labels):
    num, den = defaultdict(int), defaultdict(int)
    for t in ids:
        l = labels.get(t)
        if l in ("E0", "E1", "E2"):
            den[rows[t]["job"]] += 1
            num[rows[t]["job"]] += int(l != "E0")
    return {j: num[j] / den[j] for j in den}


def ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v); i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x, y):
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** .5; vy = sum((b - my) ** 2 for b in ry) ** .5
    return cov / (vx * vy) if vx and vy else float("nan")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    name = sys.argv[2] if len(sys.argv) > 2 else "다른 모델"
    other = load_other(sys.argv[1])
    miss = [t for t in ids if t not in other]
    print(f"읽은 줄 {len(other)} / 82, 누락 {len(miss)}개 {miss[:5]}")
    print("라벨 분포:", dict(Counter(other.values())))
    compare(name, other, human, "사람")
    compare(name, other, claude_v01, "Claude 첫 채점(v0.1)")
    compare(name, other, claude_v02_mode, "Claude v0.2 3회 최빈값")
    compare("Claude v0.2 3회 최빈값", claude_v02_mode, human, "사람")
    jr = {"사람": job_ratio(human), name: job_ratio(other), "Claude v0.2": job_ratio(claude_v02_mode)}
    jobs = sorted(jr["사람"])
    print("\n직업별 노출 과업 비율 (사람 / %s / Claude v0.2)" % name)
    for j in jobs:
        print(f"  {j:<14} {jr['사람'][j]:.2f} / {jr[name].get(j, float('nan')):.2f} / {jr['Claude v0.2'][j]:.2f}")
    js = [j for j in jobs if j in jr[name]]
    print(f"\n직업 단위 Spearman ρ: {name}–사람 {spearman([jr[name][j] for j in js], [jr['사람'][j] for j in js]):.2f}, "
          f"{name}–Claude v0.2 {spearman([jr[name][j] for j in js], [jr['Claude v0.2'][j] for j in js]):.2f} (직업 {len(js)}개)")
    print("\n문서에 쓸 때: 사람과의 κ, 직업 단위 ρ, 사회복지사·회계사무원 값만 한 문장으로 적고, 'LLM 계열이 달라도 방향이 같았다/달랐다'를 있는 그대로 쓴다.")
