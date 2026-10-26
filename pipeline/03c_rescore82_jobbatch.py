"""
03c_rescore82_jobbatch.py — B 방식(직업 단위 묶음 채점)이 A 방식(과업별 독립 채점)과 같은 품질인지 82과업으로 비교한다.

호출 수: 파일럿 12개 직업 × 3회 = 36회. 비용은 A 실측 $0.011/호출 기준 약 $0.4~1(추정, 호출당 입력이 더 길어 더 들 수 있음).
보호장치: --yes 가 없으면 아무 호출도 하지 않고 예상 호출 수·비용만 출력한다.

판정 기준(실행 전에 정해 둔다): 채택 = (사람 대비 노출 여부 κ가 A의 0.62에서 ±0.03 이내) 그리고
  (A 최빈값과의 노출 여부 일치율 ≥ 93%) 그리고 (3회 일치율 ≥ 90%). 하나라도 못 미치면 A 로 간다.
블라인드: 프롬프트에는 직업명·과업 문장만 들어간다. 사람 라벨은 채점이 끝난 뒤 비교에만 읽는다.

실행:  python pipeline/03c_rescore82_jobbatch.py            # 예상만 출력(호출 없음)
       python pipeline/03c_rescore82_jobbatch.py --yes      # 실제 36회 호출
결과:  eval/rescore82_jobbatch/run{1,2,3}.json, eval/rescore82_jobbatch_report.md, data/run_meta.json
"""
import argparse
import csv
import importlib.util
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia
import scoring
from scoring import ROOT

SEED = ROOT / "seed" / "pilot"
OUT = ROOT / "eval" / "rescore82_jobbatch"
A_DIR = ROOT / "eval" / "rescore82"
REPEATS = 3
USD_PER_CALL_A = 0.011  # A 방식 실측 단가(2026-10-23, 엔노이아 대시보드)

# A 방식 스크립트의 κ·노출 함수를 그대로 쓴다(파일 이름이 숫자로 시작해 일반 import 가 안 된다)
_spec = importlib.util.spec_from_file_location("a82", Path(__file__).with_name("03_rescore82.py"))
a82 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(a82)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="실제로 호출한다(비용 발생)")
    a = ap.parse_args()
    tasks = a82.load_tasks()
    by_job = defaultdict(list)
    for t in tasks:
        by_job[t["job"]].append(t)
    n_calls = len(by_job) * REPEATS
    print(f"B 방식 검증: 직업 {len(by_job)}개 × {REPEATS}회 = {n_calls}회 호출 (과업 {len(tasks)}개)")
    print(f"예상 비용: 약 ${n_calls * USD_PER_CALL_A:.2f} ~ ${n_calls * USD_PER_CALL_A * 2:.2f} (추정: A 단가의 1~2배)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    OUT.mkdir(parents=True, exist_ok=True)
    models = Counter()
    for rep in range(1, REPEATS + 1):
        f = OUT / f"run{rep}.json"
        done = json.loads(f.read_text("utf-8")) if f.exists() else {}
        todo = [(j, ts) for j, ts in by_job.items() if not all(t["task_id"] in done for t in ts)]
        print(f"[run{rep}] 남은 직업 {len(todo)}/{len(by_job)}", flush=True)

        def work(item):
            job, ts = item
            try:
                return ts, scoring.score_job(job, [t["task"] for t in ts]), None
            except ennoia.EnnoiaError as e:
                return ts, None, str(e)

        with ThreadPoolExecutor(4) as ex:
            for ts, res, err in ex.map(work, todo):
                if err:
                    print(f"  [오류] {ts[0]['job']}: {err}")
                    continue
                for t, r in zip(ts, res):
                    done[t["task_id"]] = r
                    models[r["model"]] += 1
        f.write_text(json.dumps(done, ensure_ascii=False, indent=1), "utf-8")
    stats = report(tasks)
    meta_f = ROOT / "data" / "run_meta.json"
    meta = json.loads(meta_f.read_text("utf-8")) if meta_f.exists() else {"runs": []}
    meta["runs"].append({"name": "rescore82_jobbatch", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                         "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                         "promptSha": scoring.PROMPT_JOB_SHA, "repeats": REPEATS, "calls": n_calls, "result": stats})
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


def report(tasks):
    runs = [json.loads((OUT / f"run{r}.json").read_text("utf-8")) for r in range(1, REPEATS + 1)]
    ids = [t["task_id"] for t in tasks if all(t["task_id"] in r for r in runs)]
    final, split = {}, set()
    for t in ids:
        labs = [r[t]["label"] for r in runs]
        top, c = Counter(labs).most_common(1)[0]
        final[t] = labs[0] if c == 1 else top
        if len(set(labs)) > 1:
            split.add(t)
    # A 방식 최빈값(이미 저장된 결과)
    aruns = [json.loads((A_DIR / f"run{r}.json").read_text("utf-8")) for r in range(1, REPEATS + 1)]
    afinal = {}
    for t in ids:
        labs = [r[t]["label"] for r in aruns]
        top, c = Counter(labs).most_common(1)[0]
        afinal[t] = labs[0] if c == 1 else top
    human = {k: v["label"] for k, v in json.loads((SEED / "human_labels.json").read_text("utf-8")).items()}
    valid = [t for t in ids if final[t] != "과업아님" and t in human]
    hb = [a82.exposed(human[t]) for t in valid]
    fb = [a82.exposed(final[t]) for t in valid]
    k_b = a82.kappa(hb, fb)
    k_a = a82.kappa(hb, [a82.exposed(afinal[t]) for t in valid])
    both = [t for t in ids if final[t] != "과업아님" and afinal[t] != "과업아님"]
    agree_ab = sum(a82.exposed(final[t]) == a82.exposed(afinal[t]) for t in both) / len(both)
    agree3_ab = sum(final[t] == afinal[t] for t in both) / len(both)
    same_bin = sum(len({a82.exposed(r[t]["label"]) for r in runs if r[t]["label"] != "과업아님"}) == 1 for t in ids) / len(ids)
    ok = abs(k_b - k_a) <= 0.03 and agree_ab >= 0.93 and same_bin >= 0.90
    md = f"""# B 방식(직업 묶음) vs A 방식(과업별) 82과업 비교 ({datetime.now():%Y-%m-%d %H:%M})
- B 프롬프트 해시 {scoring.PROMPT_JOB_SHA}, 모델 {', '.join(sorted({r[t]['model'] for r in runs for t in ids}))}, 에이전트 v{ennoia.AGENT_VERSION}
| 지표 | B | A(2026-10-23) | 채택 기준 |
|---|---|---|---|
| 사람 판정 대비 노출 여부 κ (n={len(valid)}) | {k_b:.2f} | {k_a:.2f} | A에서 ±0.03 이내 |
| A 최빈값과 노출 여부 일치율 (n={len(both)}) | {agree_ab:.1%} | - | ≥ 93% |
| A 최빈값과 3등급 일치율 | {agree3_ab:.1%} | - | 참고 |
| 3회 일치율(노출 여부) | {same_bin:.1%} | 95.1% | ≥ 90% |
| 3회 중 갈린 과업 | {len(split)}개 | 5개 | 참고 |

**판정: {'B 채택 가능' if ok else 'B 기준 미달 → A 로 진행'}** (기준은 실행 전에 이 스크립트에 고정해 두었다)
"""
    (ROOT / "eval" / "rescore82_jobbatch_report.md").write_text(md, "utf-8")
    print(md)
    return {"kappa_B": round(k_b, 3), "kappa_A": round(k_a, 3), "agree_AB": round(agree_ab, 3), "same3_B": round(same_bin, 3), "adopt_B": ok}


if __name__ == "__main__":
    main()
