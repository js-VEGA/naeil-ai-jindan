"""
03_rescore82.py — 엔노이아(Claude Sonnet 5-5, 에이전트 v2)로 파일럿 82과업을 3회 채점하고 파일럿 결과와 일치도를 잰다.

왜 하나: 서비스 채점 모델이 파일럿 때 모델과 '같은 버전'인지 보장할 수 없어서(CLAUDE.md 채점 규칙) 82과업으로 다시 잰다.
블라인드: 프롬프트에는 직업명·과업 문장만 들어간다. 사람 라벨은 채점이 모두 끝난 '뒤' 비교에만 읽는다.

실행:  python pipeline\\03_rescore82.py            # 3회 × 82과업 = 246회 호출, 이어하기 가능(eval/rescore82/ 에 저장)
       python pipeline\\03_rescore82.py --limit 3  # 시험: 처음 3과업만
결과:  eval/rescore82/run{1,2,3}.json, eval/rescore82_report.md, data/run_meta.json 에 실행 기록 추가
"""
import argparse
import csv
import json
import math
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia
import scoring
from scoring import ROOT

SEED = ROOT / "seed" / "pilot"
OUT = ROOT / "eval" / "rescore82"
REPEATS = 3
WORKERS = 4  # 동시 호출 수. ennoia.py 가 호출 시작 간격도 따로 벌린다


def load_tasks():
    return list(csv.DictReader(open(SEED / "pilot_tasks.csv", encoding="utf-8-sig")))


def run_all(tasks):
    OUT.mkdir(parents=True, exist_ok=True)
    models = Counter()
    for rep in range(1, REPEATS + 1):
        f = OUT / f"run{rep}.json"
        done = json.loads(f.read_text("utf-8")) if f.exists() else {}
        todo = [t for t in tasks if t["task_id"] not in done]
        print(f"[run{rep}] 남은 과업 {len(todo)}/{len(tasks)}", flush=True)

        def work(t):
            try:
                return t["task_id"], scoring.score_one(t["job"], t["task"])
            except ennoia.EnnoiaError as e:
                return t["task_id"], {"error": str(e)}

        with ThreadPoolExecutor(WORKERS) as ex:
            for i, (tid, res) in enumerate(ex.map(work, todo), 1):
                if "error" in res:
                    print(f"  [오류] {tid}: {res['error']}")
                    continue
                done[tid] = res
                models[res["model"]] += 1
                if i % 20 == 0:
                    f.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
        f.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
    return models


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in set(a) | set(b))
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def exposed(l):
    return int(l in ("E1", "E2"))


def report(tasks):
    runs = [json.loads((OUT / f"run{r}.json").read_text("utf-8")) for r in range(1, REPEATS + 1)]
    ids = [t["task_id"] for t in tasks if all(t["task_id"] in r for r in runs)]
    # 3회 최빈값(셋이 모두 다르면 첫 회 값) + 갈림 여부
    final, split = {}, set()
    for t in ids:
        labs = [r[t]["label"] for r in runs]
        top, c = Counter(labs).most_common(1)[0]
        final[t] = labs[0] if c == 1 else top
        if len(set(labs)) > 1:
            split.add(t)
    # 사람 라벨(채점 끝난 뒤에만 읽는다)
    human = {k: v["label"] for k, v in json.loads((SEED / "human_labels.json").read_text("utf-8")).items()}
    pilot1 = {r["task_id"]: r["label"] for r in csv.DictReader(open(SEED / "llm_labels_claude_run1.csv", encoding="utf-8-sig"))}
    valid = [t for t in ids if final[t] != "과업아님" and t in human]
    hb = [exposed(human[t]) for t in valid]
    fb = [exposed(final[t]) for t in valid]
    agree = sum(x == y for x, y in zip(hb, fb)) / len(valid)
    k_bin = kappa(hb, fb)
    k_3 = kappa([human[t] for t in valid], [final[t] for t in valid])
    v1 = [t for t in valid if t in pilot1 and pilot1[t] != "과업아님"]
    k_pilot = kappa([exposed(pilot1[t]) for t in v1], [exposed(final[t]) for t in v1])
    same_bin = sum(len({exposed(r[t]["label"]) for r in runs if r[t]["label"] != "과업아님"}) == 1 for t in ids) / len(ids)
    same_3 = sum(len({r[t]["label"] for r in runs}) == 1 for t in ids) / len(ids)
    dist = Counter(final.values())

    # 직업 단위 노출 비율(노출 과업 / 과업 아님 제외)
    jobs = {}
    for t in tasks:
        if t["task_id"] in final and final[t["task_id"]] != "과업아님":
            jobs.setdefault(t["job"], []).append(exposed(final[t["task_id"]]))
    job_lines = "\n".join(f"| {j} | {sum(v)}/{len(v)} | {sum(v)/len(v):.2f} |" for j, v in sorted(jobs.items()))

    md = f"""# 엔노이아 82과업 재측정 ({datetime.now():%Y-%m-%d %H:%M})
- 모델: {', '.join(sorted({r[t]['model'] for r in runs for t in ids}))} / 에이전트 v{ennoia.AGENT_VERSION} / 프롬프트 해시 {scoring.PROMPT_SHA}
- 과업 {len(ids)}개 × {REPEATS}회. 최빈값 분포: {dict(dist)}. 3회 중 하나라도 다른 과업 {len(split)}개

| 지표 | 값 |
|---|---|
| 사람 판정 대비 노출 여부 일치율 (n={len(valid)}) | {agree:.1%} |
| 사람 판정 대비 노출 여부 Cohen's κ | {k_bin:.2f} (파일럿 첫 채점 0.63, 재채점 6회 0.58~0.62) |
| 사람 판정 대비 3등급 κ | {k_3:.2f} (파일럿 0.36) |
| 파일럿 첫 채점(Claude) 대비 노출 여부 κ (n={len(v1)}) | {k_pilot:.2f} |
| 3회 일치율: 노출 여부 / 3등급 | {same_bin:.1%} / {same_3:.1%} (파일럿 재채점 98.7% / 94.9%) |

사람 라벨은 채점이 끝난 뒤 비교에만 썼다. 사람 라벨의 한계(과업당 수 초 판정, 판정자 1명)는 seed/pilot/pilot_result_v0.1.md 참고.

## 직업별 노출 과업 비율 (최빈값)
| 직업 | 노출/과업 | 비율 |
|---|---|---|
{job_lines}
"""
    (ROOT / "eval" / "rescore82_report.md").write_text(md, "utf-8")
    print(md)
    return {"n": len(ids), "kappa_binary_vs_human": round(k_bin, 3), "agree_binary": round(agree, 3),
            "kappa_3class_vs_human": round(k_3, 3), "kappa_vs_pilot_run1": round(k_pilot, 3),
            "same3_binary": round(same_bin, 3), "same3_3class": round(same_3, 3), "n_split": len(split)}


def record_meta(models, stats):
    f = ROOT / "data" / "run_meta.json"
    meta = json.loads(f.read_text("utf-8")) if f.exists() else {"runs": []}
    meta["runs"].append({
        "name": "rescore82", "at": datetime.now().isoformat(timespec="seconds"),
        "via": "엔노이아 에이전트 API", "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION,
        "modelsSeen": dict(models), "promptSha": scoring.PROMPT_SHA, "repeats": REPEATS,
        "rubric": "seed/rubric/scoring_rubric.md + v02_rules.txt", "temperature": "에이전트 기본값(미지정)", "result": stats,
    })
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    tasks = load_tasks()
    if a.limit:
        tasks = tasks[: a.limit]
    models = run_all(tasks)
    if a.limit:
        for t in tasks:
            r = json.loads((OUT / "run1.json").read_text("utf-8")).get(t["task_id"])
            print(t["job"], "|", t["task"][:40], "→", r)
        return
    stats = report(load_tasks())
    record_meta(models, stats)


if __name__ == "__main__":
    main()
