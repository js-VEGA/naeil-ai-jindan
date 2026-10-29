"""
18_task_ncs_map.py — 과업 하나하나를 NCS 능력단위에 잇는다(기획안 3.3 '과업–NCS 의미 매칭', 기능 ⑥ 역량×노출 매트릭스의 재료).

왜 AI가 필요한가: 능력단위 이름만으로 키워드를 맞추면 엉뚱한 단위가 붙는다(기획안: '세무' 검색 8건 중 1건이 스포츠에이전트).
그래서 과업 문장과 능력단위 '정의'를 AI가 읽고 뜻으로 맞춘다. 맞는 단위가 없으면 null(억지로 붙이지 않는다).

후보 단위: 10_ncs_pick.py 가 고른 세분류(직업당 최대 3개)에 속한 능력단위. 그 직업의 215L11 후보를 먼저 넣고,
          같은 세분류의 다른 직업 후보로 채워 최대 40개. 세분류를 고르지 못한 직업(약 120개)은 매핑하지 않는다(화면이 과업 단위로 대신).
입력: ncs_candidates.json, ncs_picks.json, tasks.csv, scored_tasks.json
출력: data/processed/task_ncs_raw.jsonl(이어하기용), data/processed/task_ncs.json {task_id: {unit, fit}}, data/processed/ncs_units.json {unit: {name, def, detail}}
보호장치: --yes 가 없으면 호출 없이 예상만 출력. 이미 받은 직업은 건너뛴다.
실행:  python pipeline/18_task_ncs_map.py          # 예상만
       python pipeline/18_task_ncs_map.py --yes
"""
import argparse
import csv
import json
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
RAW = PROC / "task_ncs_raw.jsonl"
MAX_UNITS = 40
lock = threading.Lock()


def build_prompt(job, tasks, units):
    # 정의는 앞 90자만: 뜻을 가르기엔 충분하고, 프롬프트가 너무 길어지지 않게 한다
    ul = [f"- {u['unit']} {u['name']}: {u['def'][:90]}" for u in units]
    tl = [f"- {i}: {t}" for i, t in tasks]
    return (
        f"직업 '{job}'의 과업과 NCS 능력단위 후보다.\n\n과업:\n" + "\n".join(tl)
        + "\n\n능력단위 후보(코드 이름: 정의):\n" + "\n".join(ul)
        + "\n\n각 과업마다, 그 과업을 잘 해내는 데 가장 직접 필요한 능력단위를 후보에서 하나 고른다. "
        "이름이 비슷해도 정의가 과업 내용과 다르면 고르지 않는다. 맞는 것이 없으면 null.\n"
        "fit: high(과업이 그 능력단위의 핵심 내용), medium(일부 겹침), low(느슨한 관련).\n"
        'JSON으로만 답한다: {"map": [{"id": "과업번호", "unit": "능력단위코드10자리 또는 null", "fit": "high|medium|low"}]}'
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--usd-per-call", type=float, default=0.0193)
    ap.add_argument("--only", help="직업 코드 하나만(시험용, 결과는 화면에만 출력하고 저장하지 않는다)")
    a = ap.parse_args()
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    picks = json.loads((PROC / "ncs_picks.json").read_text("utf-8"))
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if scored.get(r["task_id"], {}).get("label") != "과업아님":
            tasks[r["jobCd"]].append(r)

    # 세분류별 전체 단위(모든 직업의 후보를 합친 것). 화면에 보일 이름·정의도 여기서 만든다.
    pool = defaultdict(dict)
    for lst in cands.values():
        for u in lst:
            pool[u["detail"]][u["unit"]] = {"unit": u["unit"], "name": u["name"], "def": u.get("def", ""), "detail": u["detail"]}

    jobs = {}
    for cd, pk in picks.items():
        if not pk or not tasks.get(cd):
            continue
        own = [u["unit"] for u in cands.get(cd, []) if u["detail"] in pk]
        rest = [k for d in pk for k in pool[d]]
        order = list(dict.fromkeys(own + rest))[:MAX_UNITS]
        jobs[cd] = [pool[k[:8]][k] for k in order]
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd in jobs if cd not in done]
    print(f"매핑할 직업 {len(jobs)}개(세분류 없음 {sum(1 for v in picks.values() if not v)}개 제외), 이번 호출 {len(todo)}회, "
          f"예상 비용 약 ${len(todo) * a.usd_per_call:.1f} (실측 단가 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        ts = tasks[cd]
        units = jobs[cd]
        ids = {f"{i + 1:02d}": t["task_id"] for i, t in enumerate(ts)}
        valid = {u["unit"] for u in units}
        try:
            r = ennoia.chat(build_prompt(ts[0]["jobNm"], [(k, ts[i]["task"]) for i, k in enumerate(ids)], units))
            out = {}
            for m in ennoia.parse_json(r["text"]).get("map", []):
                tid = ids.get(str(m.get("id", "")).zfill(2))
                u = m.get("unit")
                # 후보에 없는 코드(모델이 지어낸 코드)는 버린다
                if tid and u in valid:
                    out[tid] = {"unit": u, "fit": m.get("fit") if m.get("fit") in ("high", "medium", "low") else "low"}
            return cd, out, r["model"], None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게 기록만 하고 넘어간다
            return cd, None, "", f"{type(e).__name__}: {e}"

    if a.only:
        cd, mp, model, err = work(a.only)
        names = {u["unit"]: u["name"] for u in jobs[a.only]}
        for t in tasks[a.only]:
            v = (mp or {}).get(t["task_id"])
            print(f"  {t['task'][:40]} → {names.get(v['unit']) if v else '-'} ({v['fit'] if v else ''})")
        print("오류:", err, "모델:", model)
        return

    n_ok = n_err = 0
    models = Counter()
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as out:
        for i, (cd, mp, model, err) in enumerate(ex.map(work, todo), 1):
            with lock:
                if err:
                    n_err += 1
                    print("  오류", cd, err[:80], flush=True)
                    continue
                n_ok += 1
                models[model] += 1
                out.write(json.dumps({"jobCd": cd, "map": mp}, ensure_ascii=False) + "\n")
                out.flush()
            if i % 50 == 0:
                print(f"  {i}/{len(todo)} (성공 {n_ok}, 오류 {n_err}, {round(time.time() - t0)}초)", flush=True)

    res = {}
    for l in RAW.read_text("utf-8").splitlines():
        if l.strip():
            res.update(json.loads(l)["map"])
    used = {v["unit"] for v in res.values()}
    units_out = {k: pool[k[:8]][k] for k in used}
    (PROC / "task_ncs.json").write_text(json.dumps(res, ensure_ascii=False), "utf-8")
    (PROC / "ncs_units.json").write_text(json.dumps(units_out, ensure_ascii=False), "utf-8")
    n_tasks = sum(len(tasks[cd]) for cd in jobs)
    fits = Counter(v["fit"] for v in res.values())
    print(f"끝: 성공 {n_ok}, 오류 {n_err}, {round(time.time() - t0)}초 / 매핑 대상 과업 {n_tasks}개 중 단위가 붙은 과업 {len(res)}개, "
          f"쓰인 능력단위 {len(units_out)}개, fit {dict(fits)}")
    if n_ok:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "task_ncs_map", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "callsOk": n_ok, "callsError": n_err, "seconds": round(time.time() - t0), "maxUnits": MAX_UNITS,
                             "promptNote": "pipeline/18_task_ncs_map.py build_prompt (과업 문장 + 능력단위 정의 앞 90자)"})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
