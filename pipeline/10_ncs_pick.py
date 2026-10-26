"""
10_ncs_pick.py — 직업마다 215L11 후보(능력단위)가 속한 NCS 세분류 중, 그 직업의 과업과 맞는 것을 AI가 최대 3개 고른다.

왜 필요한가: 215L11 은 키워드 검색이라 무관한 항목이 섞인다(예: 사회복지 → 스포츠마케팅). 훈련과정 조회(310L01)는 세분류 코드로 하므로,
엉뚱한 코드를 넘기면 엉뚱한 훈련이 추천된다. 그래서 후보를 세분류 단위로 묶어 AI가 거른다. 맞는 것이 없으면 빈 목록(→ 직업명 키워드 검색으로 대체).
입력: ncs_candidates.json, ncs_catalog.json, tasks.csv, scored_tasks.json   출력: data/processed/ncs_picks.json {jobCd: [세분류코드]} + ncs_picks_raw.jsonl
보호장치: --yes 가 없으면 호출 없이 예상만 출력. 이어하기 지원(이미 받은 직업은 건너뜀).
실행:  python pipeline/10_ncs_pick.py            # 예상만
       python pipeline/10_ncs_pick.py --yes
"""
import argparse
import csv
import json
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
RAW = PROC / "ncs_picks_raw.jsonl"
lock = threading.Lock()


def build_prompt(job, tasks, groups):
    lines = [f"- {c} {nm} (예: {', '.join(ex)})" for c, nm, ex in groups]
    return (
        f"직업 '{job}'의 대표 과업:\n" + "\n".join(f"· {t}" for t in tasks)
        + "\n\n아래는 NCS 세분류 후보다. 이 직업의 과업을 수행하는 사람이 능력을 쌓을 때 실제로 관련 있는 세분류만 최대 3개 고른다. "
        "이름이 비슷해도 업무 내용이 다르면 제외한다. 관련 있는 것이 없으면 빈 목록을 낸다.\n"
        + "\n".join(lines)
        + '\n\nJSON으로만 답한다: {"picks": ["세분류코드8자리", ...]}'
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--usd-per-call", type=float, default=0.0193)
    a = ap.parse_args()
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    cat = json.loads((PROC / "ncs_catalog.json").read_text("utf-8"))["세분류"]
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        tasks[r["jobCd"]].append(r)
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()

    jobs = {}
    for cd, lst in cands.items():
        by = defaultdict(list)
        for u in lst:
            by[u["detail"]].append(u["name"])
        groups = [(c, cat[c]["name"] if c in cat else "(분류명 없음)", names[:3]) for c, names in by.items()]
        if groups and tasks.get(cd):
            jobs[cd] = groups
    todo = [cd for cd in jobs if cd not in done]
    print(f"후보가 있는 직업 {len(jobs)}개, 이번 호출 {len(todo)}회, 예상 비용 약 ${len(todo) * a.usd_per_call:.1f} (실측 단가 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        ts = tasks[cd]
        # 노출 과업이 훈련 필요성과 가장 직결되므로 노출 과업을 앞에 두고 10개까지만 보낸다(비용 절감).
        ts = sorted(ts, key=lambda t: scored.get(t["task_id"], {}).get("label") == "E0")[:10]
        try:
            r = ennoia.chat(build_prompt(ts[0]["jobNm"], [t["task"] for t in ts], jobs[cd]))
            picks = [p for p in ennoia.parse_json(r["text"]).get("picks", []) if p in {g[0] for g in jobs[cd]}][:3]
            return cd, picks, None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게 기록만 하고 넘어간다
            return cd, None, f"{type(e).__name__}: {e}"

    n_ok = n_err = 0
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as out:
        for i, (cd, picks, err) in enumerate(ex.map(work, todo), 1):
            with lock:
                if err:
                    n_err += 1
                    print("  오류", cd, err[:80], flush=True)
                    continue
                n_ok += 1
                out.write(json.dumps({"jobCd": cd, "picks": picks}, ensure_ascii=False) + "\n")
                out.flush()
            if i % 50 == 0:
                print(f"  {i}/{len(todo)} (성공 {n_ok}, 오류 {n_err})", flush=True)
    res = {json.loads(l)["jobCd"]: json.loads(l)["picks"] for l in RAW.read_text("utf-8").splitlines() if l.strip()}
    for cd in cands:
        res.setdefault(cd, [])
    (PROC / "ncs_picks.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    print(f"끝: 성공 {n_ok}, 오류 {n_err}, {round(time.time() - t0)}초 / 세분류를 고른 직업 {sum(1 for v in res.values() if v)}개")


if __name__ == "__main__":
    main()
