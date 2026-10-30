"""
18b_task_ncs_remap_weak.py — '연결 약함'이 많은 직업만 능력단위 후보를 넓혀 다시 잇는다(사용자 승인 D1, 2026-10-30).

왜: 18_task_ncs_map.py 는 10_ncs_pick.py 가 고른 세분류(직업당 최대 3개) 안에서만 후보를 줬다. 그래서 맞는 능력단위가 다른 세분류에 있으면
    (예: 회계사무원의 '재무제표 분석'은 '재무' 세분류 쪽) AI가 어쩔 수 없이 느슨한(low) 단위를 붙였다. 시연 직업 회계사무원이 6개 중 4개가 low였다.
무엇: 대상 = 능력단위 중 '연결 약함'(과업 연결이 모두 low)이 절반 넘는 직업 + 세분류는 있는데 연결된 과업이 0개인 직업.
      후보 = 고른 세분류 → 같은 소분류(앞 6자리) → 같은 중분류(앞 4자리) 순으로 최대 70개. 프롬프트는 18 과 같다.
      새 결과의 적합도 점수(high 3, medium 2, low 1 합)가 기존보다 높을 때만 바꾼다(나빠지는 일은 없게).
출력: task_ncs_raw_weak.jsonl(이어하기용), task_ncs.json·ncs_units.json 갱신, run_meta.json 기록
실행: python pipeline/18b_task_ncs_remap_weak.py          # 대상·예상만
      python pipeline/18b_task_ncs_remap_weak.py --yes
"""
import argparse
import csv
import importlib.util
import json
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
RAW = PROC / "task_ncs_raw_weak.jsonl"
MAX_UNITS = 70
POINT = {"high": 3, "medium": 2, "low": 1}

# 프롬프트는 18 과 똑같이 쓴다(파일 이름이 숫자로 시작해 import 문 대신 경로로 불러온다)
_spec = importlib.util.spec_from_file_location("m18", Path(__file__).with_name("18_task_ncs_map.py"))
m18 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m18)


def score(mp, tids):
    return sum(POINT.get(mp[t]["fit"], 0) for t in tids if t in mp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    picks = json.loads((PROC / "ncs_picks.json").read_text("utf-8"))
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    cur = json.loads((PROC / "task_ncs.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if scored.get(r["task_id"], {}).get("label") != "과업아님":
            tasks[r["jobCd"]].append(r)
    pool = defaultdict(dict)
    for lst in cands.values():
        for u in lst:
            pool[u["detail"]][u["unit"]] = {"unit": u["unit"], "name": u["name"], "def": u.get("def", ""), "detail": u["detail"]}
    details = sorted(pool)

    targets = {}
    for cd, pk in picks.items():
        if not pk or not tasks.get(cd):
            continue
        units = defaultdict(list)
        for t in tasks[cd]:
            if t["task_id"] in cur:
                units[cur[t["task_id"]]["unit"]].append(cur[t["task_id"]]["fit"])
        weak = sum(1 for v in units.values() if all(f == "low" for f in v))
        if not units or weak * 2 > len(units):
            # 고른 세분류 → 같은 소분류 → 같은 중분류
            order = list(pk)
            order += [d for d in details if d[:6] in {p[:6] for p in pk} and d not in order]
            order += [d for d in details if d[:4] in {p[:4] for p in pk} and d not in order]
            us = list(dict.fromkeys(k for d in order for k in pool[d]))[:MAX_UNITS]
            targets[cd] = [pool[k[:8]][k] for k in us]
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd in targets if cd not in done]
    print(f"대상 직업 {len(targets)}개, 이번 호출 {len(todo)}회, 예상 비용 약 ${len(todo) * 0.012:.1f}(10/30 실측 단가 0.011~0.012 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        ts = tasks[cd]
        units = targets[cd]
        ids = {f"{i + 1:02d}": t["task_id"] for i, t in enumerate(ts)}
        valid = {u["unit"] for u in units}
        try:
            r = ennoia.chat(m18.build_prompt(ts[0]["jobNm"], [(k, ts[i]["task"]) for i, k in enumerate(ids)], units))
            out = {}
            for m in ennoia.parse_json(r["text"]).get("map", []):
                tid = ids.get(str(m.get("id", "")).zfill(2))
                u = m.get("unit")
                if tid and u in valid:
                    out[tid] = {"unit": u, "fit": m.get("fit") if m.get("fit") in POINT else "low"}
            return cd, out, r["model"], None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
            return cd, None, "", f"{type(e).__name__}: {e}"

    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, mp, model, err in ex.map(work, todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
                continue
            models[model] += 1
            f.write(json.dumps({"jobCd": cd, "map": mp}, ensure_ascii=False) + "\n")

    # 합치기: 새 결과가 더 좋을 때만 바꾼다
    better = same = 0
    units_out = json.loads((PROC / "ncs_units.json").read_text("utf-8"))
    for l in RAW.read_text("utf-8").splitlines():
        if not l.strip():
            continue
        d = json.loads(l)
        tids = [t["task_id"] for t in tasks[d["jobCd"]]]
        old = {t: cur[t] for t in tids if t in cur}
        if score(d["map"], tids) > score(old, tids):
            for t in tids:
                cur.pop(t, None)
            cur.update(d["map"])
            for v in d["map"].values():
                units_out[v["unit"]] = pool[v["unit"][:8]][v["unit"]]
            better += 1
        else:
            same += 1
    (PROC / "task_ncs.json").write_text(json.dumps(cur, ensure_ascii=False), "utf-8")
    (PROC / "ncs_units.json").write_text(json.dumps(units_out, ensure_ascii=False), "utf-8")
    fits = Counter(v["fit"] for v in cur.values())
    print(f"끝: 호출 성공 {sum(models.values())}, 오류 {n_err}, {round(time.time() - t0)}초 / 바꾼 직업 {better}, 그대로 {same} / "
          f"전체 연결 과업 {len(cur)}개, fit {dict(fits)}")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "task_ncs_remap_weak", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "targets": len(targets), "callsOk": sum(models.values()), "callsError": n_err, "replaced": better, "kept": same,
                             "maxUnits": MAX_UNITS, "promptNote": "pipeline/18_task_ncs_map.py build_prompt, 후보만 같은 소분류·중분류로 넓힘"})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
