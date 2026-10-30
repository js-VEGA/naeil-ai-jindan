"""
18c_ncs_wide_pick.py — 능력단위가 하나도 없는 직업에 NCS 전체에서 맞는 세분류를 찾아 잇는다.

왜: 01d 는 직업명·소분류명 키워드로만 후보를 받아서, 이름이 NCS와 다른 직업(UX/UI디자이너 등)은 후보가 0개였다.
    그래서 120개 직업이 NCS 연결 없이 직업명 검색으로만 훈련과정을 찾았다. 이미 받은 능력단위(5,291개)를 쓰므로 고용24 호출은 없다.
무엇: 직업당 최대 3회 호출. ① 중분류 고르기 → ② 그 안의 세분류 고르기(10 의 프롬프트) → ③ 과업을 능력단위에 잇기(18 의 프롬프트).
보수적으로: 맞는 세분류가 없으면 빈 채로 둔다. medium 이상 연결만 쓰고, 그런 과업이 2개 이상이면서 직업 과업의 30% 이상일 때만 잇는다.
      첫 시험에서 사회과학 연구원에 '주식·채권운용'이 붙는 식의 억지 연결이 나왔다. 틀린 세분류는 엉뚱한 훈련과정 추천으로 이어져서,
      억지로 잇는 것보다 '과업 단위 보기'와 직업명 검색이 낫다. 훈련과정 조회용 세분류도 실제로 쓰인 능력단위의 세분류만 남긴다.
출력: ncs_wide_raw.jsonl(이어하기), ncs_picks.json·task_ncs.json·ncs_units.json 갱신, run_meta.json 기록.
      10_ncs_pick.py 를 다시 돌리면 ncs_picks.json 을 덮어쓰므로 이 스크립트도 다시 돌려야 한다.
실행: python pipeline/18c_ncs_wide_pick.py          # 대상·예상만
      python pipeline/18c_ncs_wide_pick.py --yes
"""
import argparse
import csv
import importlib.util
import json
import math
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
RAW = PROC / "ncs_wide_raw.jsonl"
MAX_UNITS = 60


def load(name, file):
    # 파일 이름이 숫자로 시작해 import 문 대신 경로로 불러온다(프롬프트를 고치지 않고 그대로 쓰려고)
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


m10, m18 = load("m10", "10_ncs_pick.py"), load("m18", "18_task_ncs_map.py")


def mid_prompt(job, tasks, mids):
    return (f"직업 '{job}'의 대표 과업:\n" + "\n".join(f"· {t}" for t in tasks)
            + "\n\n아래는 NCS 중분류 목록이다. 이 직업의 과업과 내용이 가까운 중분류를 최대 3개 고른다. 없으면 빈 목록을 낸다.\n"
            + "\n".join(f"- {c} {n}" for c, n in mids)
            + '\n\nJSON으로만 답한다: {"mids": ["중분류코드4자리", ...]}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    cat = json.loads((PROC / "ncs_catalog.json").read_text("utf-8"))
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    cur = json.loads((PROC / "task_ncs.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if scored.get(r["task_id"], {}).get("label") in ("E0", "E1", "E2"):
            tasks[r["jobCd"]].append(r)
    pool = defaultdict(dict)
    for lst in cands.values():
        for u in lst:
            pool[u["detail"]][u["unit"]] = {"unit": u["unit"], "name": u["name"], "def": u.get("def", ""), "detail": u["detail"]}
    name_mid = {c[-4:]: v["name"] for c, v in cat["중분류"].items()}
    mids = sorted({d[:4] for d in pool})
    mid_list = [(m, name_mid.get(m, "(이름 없음)")) for m in mids]
    targets = [cd for cd, ts in tasks.items() if not any(t["task_id"] in cur for t in ts)]
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd in targets if cd not in done]
    print(f"능력단위 없는 직업 {len(targets)}개, 이번 대상 {len(todo)}개, 중분류 {len(mid_list)}개, 세분류 {len(pool)}개, "
          f"예상 비용 약 ${len(todo) * 3 * 0.012:.1f}(호출 3회·회당 0.012 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        ts = sorted(tasks[cd], key=lambda t: scored[t["task_id"]]["label"] == "E0")
        job, sample = ts[0]["jobNm"], [t["task"] for t in ts[:10]]
        try:
            r = ennoia.chat(mid_prompt(job, sample, mid_list))
            chosen = [m for m in ennoia.parse_json(r["text"]).get("mids", []) if m in mids][:3]
            if not chosen:
                return cd, {"picks": [], "map": {}}, r["model"], None
            groups = [(d, cat["세분류"].get(d, {}).get("name", "(분류명 없음)"), [u["name"] for u in list(pool[d].values())[:3]])
                      for d in sorted(pool) if d[:4] in chosen]
            r = ennoia.chat(m10.build_prompt(job, sample, groups))
            valid = {g[0] for g in groups}
            picks = [p for p in ennoia.parse_json(r["text"]).get("picks", []) if p in valid][:3]
            if not picks:
                return cd, {"picks": [], "map": {}}, r["model"], None
            units = [u for p in picks for u in pool[p].values()][:MAX_UNITS]
            ids = {f"{i + 1:02d}": t["task_id"] for i, t in enumerate(tasks[cd])}
            r = ennoia.chat(m18.build_prompt(job, [(k, tasks[cd][i]["task"]) for i, k in enumerate(ids)], units))
            ok_units = {u["unit"] for u in units}
            mp = {}
            for m in ennoia.parse_json(r["text"]).get("map", []):
                tid, u = ids.get(str(m.get("id", "")).zfill(2)), m.get("unit")
                if tid and u in ok_units:
                    mp[tid] = {"unit": u, "fit": m.get("fit") if m.get("fit") in ("high", "medium", "low") else "low"}
            return cd, {"picks": picks, "map": mp}, r["model"], None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
            return cd, None, "", f"{type(e).__name__}: {e}"

    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, res, model, err in ex.map(work, todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
                continue
            models[model] += 1
            f.write(json.dumps({"jobCd": cd, **res}, ensure_ascii=False) + "\n")
            f.flush()

    picks_all = json.loads((PROC / "ncs_picks.json").read_text("utf-8"))
    units_out = json.loads((PROC / "ncs_units.json").read_text("utf-8"))
    used = weak = none = 0
    for l in RAW.read_text("utf-8").splitlines():
        if not l.strip():
            continue
        d = json.loads(l)
        good = {t: v for t, v in d["map"].items() if v["fit"] != "low"}
        if not d["map"]:
            none += 1
        elif len(good) < max(2, math.ceil(len(tasks[d["jobCd"]]) * 0.3)):
            weak += 1
        else:
            used += 1
            codes = {v["unit"][:8] for v in good.values()}
            picks_all[d["jobCd"]] = [p for p in d["picks"] if p in codes]
            cur.update(good)
            for v in good.values():
                units_out[v["unit"]] = pool[v["unit"][:8]][v["unit"]]
    (PROC / "ncs_picks.json").write_text(json.dumps(picks_all, ensure_ascii=False), "utf-8")
    (PROC / "task_ncs.json").write_text(json.dumps(cur, ensure_ascii=False), "utf-8")
    (PROC / "ncs_units.json").write_text(json.dumps(units_out, ensure_ascii=False), "utf-8")
    print(f"끝: {round(time.time() - t0)}초, 오류 {n_err} / 연결한 직업 {used}, 기준 미달로 버림 {weak}, 맞는 것 없음 {none}")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "ncs_wide_pick", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "targets": len(targets), "errors": n_err, "linked": used, "droppedAllLow": weak, "noMatch": none,
                             "promptNote": "중분류 고르기 + 10_ncs_pick.py·18_task_ncs_map.py build_prompt"})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
