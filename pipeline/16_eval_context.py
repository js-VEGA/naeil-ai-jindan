"""
16_eval_context.py — '내 상황' 입력(/api/context)이 판정을 맞는 방향으로 움직이는지 재는 실험.

왜 이 설계인가: 사람 판정 100개는 '상황 없이' 매겨서, 상황을 넣은 판정이 사람 판정과 더 일치해야 할 이유가 없다.
그래서 정확도 향상을 주장하지 않고 '민감도'를 잰다.
  A = 디지털 도구를 거의 안 쓰는 작은 사업장 (노출이 줄어야 한다)
  B = 전산화가 많이 된 큰 조직 (노출이 같거나 늘어야 한다)
  C = 일과 무관한 문장 (대조군: 판정이 거의 안 변해야 한다. 크게 변하면 AI가 아무 말에나 흔들린다는 뜻)
각 조건 × 직업 100개(사람 판정 표본의 직업) × 3회, 서비스와 같은 프롬프트(web/api/context.py build_prompt)를 쓴다.
블라인드: 호출 단계에서는 사람 라벨을 읽지 않는다. 분석(--report)에서만 읽는다.

실행:  python pipeline/16_eval_context.py                 # 예상만
       python pipeline/16_eval_context.py --yes           # 호출(이어하기 가능)
       python pipeline/16_eval_context.py --report        # 보고서만 만들기
출력: data/processed/ctx_eval/{A,B,C}_run{1,2,3}.jsonl, eval/context_eval_report.md, data/run_meta.json 기록
"""
import argparse
import csv
import json
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "web" / "api"))
sys.path.insert(0, str(ROOT / "pipeline"))
import ennoia  # noqa: E402
from context import build_prompt  # noqa: E402  (서비스와 같은 프롬프트)
from _ai import norm_verdict  # noqa: E402

PROC = ROOT / "data" / "processed"
OUT = PROC / "ctx_eval"
CONDS = {
    "A": "직원 5명 안팎의 작은 사업장이에요. 서류는 대부분 종이로 다루고, 전화와 대면 응대가 많아요. 쓰는 프로그램은 엑셀 정도예요.",
    "B": "직원이 수백 명인 조직이에요. ERP와 전자결재, 업무 자동화 도구를 이미 폭넓게 쓰고, 자료는 거의 전산화되어 있어요.",
    "C": "서울에 살고 있어요. 이 일을 한 지 5년 됐고, 점심에는 보통 커피를 마셔요.",
}
REPEATS = 3
WORKERS = 8
lock = threading.Lock()


def load_jobs():
    """사람 판정 표본에 든 직업 100개와 각 직업의 과업(최대 30개, 표본 과업은 반드시 포함)을 만든다. 라벨은 읽지 않고 task_id 의 직업 코드만 쓴다."""
    ids = [r["task_id"] for r in csv.DictReader(open(ROOT / "eval/human_labels_new100.csv", encoding="utf-8-sig"))]
    keep = {i.rsplit("-", 1)[0]: i for i in ids}
    flt = json.loads((PROC / "task_filter.json").read_text("utf-8"))
    ai = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    by_job = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if r["jobCd"] in keep and flt.get(r["task_id"], {}).get("is_task") and r["task_id"] in ai:
            by_job[r["jobCd"]].append({"id": r["task_id"], "text": r["task"], "label": ai[r["task_id"]]["label"], "jobNm": r["jobNm"]})
    for cd, ts in by_job.items():
        if len(ts) > 30:
            tgt = [t for t in ts if t["id"] == keep[cd]]
            by_job[cd] = (tgt + [t for t in ts if t["id"] != keep[cd]])[:30]
    return by_job, keep


def done(cond, rep):
    f = OUT / f"{cond}_run{rep}.jsonl"
    return {json.loads(l)["jobCd"] for l in f.read_text("utf-8").splitlines() if l.strip()} if f.exists() else set()


def call(cd, ts, cond):
    prompt = build_prompt(ts[0]["jobNm"], CONDS[cond], [{"id": t["id"], "text": t["text"], "label": t["label"]} for t in ts])
    res = ennoia.chat(prompt, timeout=90)
    d = ennoia.parse_json(res["text"])
    items = {}
    for it in d.get("items", []):
        try:
            v = norm_verdict(it)
        except ValueError:
            continue
        items[it.get("id")] = {"label": v["label"], "notMine": bool(it.get("notMine")), "changed": bool(it.get("changed"))}
    return items, res["model"]


def run(a):
    by_job, _ = load_jobs()
    todo_n = sum(len([j for j in by_job if j not in done(c, r)]) for c in CONDS for r in range(1, REPEATS + 1))
    n = min(todo_n, a.max_calls) if a.max_calls else todo_n
    print(f"직업 {len(by_job)}개, 과업 {sum(map(len, by_job.values()))}개, 이번 실행 예상 호출 {n}회, 예상 비용 약 ${n * a.usd_per_call:.0f} (호출당 ${a.usd_per_call} 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    models, ok, err, t0 = Counter(), 0, 0, time.time()
    for rep in range(1, REPEATS + 1):
        for cond in CONDS:
            todo = [(cd, ts) for cd, ts in by_job.items() if cd not in done(cond, rep)]
            if a.max_calls:
                todo = todo[: max(a.max_calls - (ok + err), 0)]
            if not todo:
                continue
            print(f"[{cond} run{rep}] {len(todo)}개", flush=True)
            out = open(OUT / f"{cond}_run{rep}.jsonl", "a", encoding="utf-8")

            def work(item):
                cd, ts = item
                try:
                    return cd, call(cd, ts, cond), None
                except Exception as e:  # noqa: BLE001  호출·파싱 오류는 기록하고 계속한다
                    return cd, None, f"{type(e).__name__}: {e}"[:200]

            with ThreadPoolExecutor(WORKERS) as ex:
                for cd, res, e in ex.map(work, todo):
                    with lock:
                        if e:
                            err += 1
                            with open(OUT / "errors.jsonl", "a", encoding="utf-8") as ef:
                                ef.write(json.dumps({"cond": cond, "run": rep, "jobCd": cd, "error": e}, ensure_ascii=False) + "\n")
                            continue
                        ok += 1
                        models[res[1]] += 1
                        out.write(json.dumps({"jobCd": cd, "items": res[0]}, ensure_ascii=False) + "\n")
                        out.flush()
            out.close()
    meta_f = ROOT / "data" / "run_meta.json"
    meta = json.loads(meta_f.read_text("utf-8"))
    meta["runs"].append({"name": "context_sensitivity", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                         "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                         "conditions": CONDS, "repeats": REPEATS, "callsOk": ok, "callsError": err, "seconds": round(time.time() - t0),
                         "promptNote": "web/api/context.py build_prompt (서비스와 같은 프롬프트)"})
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    print(f"끝: 성공 {ok}, 오류 {err}, {round(time.time() - t0)}초")


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def mode(labels):
    c = Counter(labels).most_common()
    return c[0][0] if len(c) == 1 or c[0][1] > c[1][1] else labels[0]  # 3회가 모두 다르면 1회차


def report():
    by_job, keep = load_jobs()
    ai = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    human = {r["task_id"]: r["label"] for r in csv.DictReader(open(ROOT / "eval/human_labels_new100.csv", encoding="utf-8-sig"))}
    res = {}  # cond → task_id → {labels:[...], notMine:[...]}
    for cond in CONDS:
        res[cond] = defaultdict(lambda: {"labels": [], "notMine": []})
        for rep in range(1, REPEATS + 1):
            f = OUT / f"{cond}_run{rep}.jsonl"
            if f.exists():
                for l in f.read_text("utf-8").splitlines():
                    for tid, v in json.loads(l)["items"].items():
                        res[cond][tid]["labels"].append(v["label"])
                        res[cond][tid]["notMine"].append(v["notMine"])
    all_ids = [t["id"] for ts in by_job.values() for t in ts]
    exp = lambda lab: lab != "E0"  # noqa: E731
    L = [f"# '내 상황' 입력 민감도 실험 ({datetime.now():%Y-%m-%d %H:%M})", "",
         "목적: 상황을 넣으면 판정이 맞는 방향으로 움직이는지 본다. 사람 판정은 상황 없이 매겨졌으므로 '정확도 향상'의 증거가 아니다.", "",
         f"직업 {len(by_job)}개, 과업 {len(all_ids)}개, 조건당 3회 최빈값. 일반 판정 = 서비스의 기본 판정(scored_tasks).", "",
         "## 1. 노출 과업 비율 (전체 과업)", "", "| 조건 | 노출 비율 | 일반 판정과 다른 과업 | 3회 모두 같음 | '내 일 아님' |", "|---|---|---|---|---|"]
    base = [ai[i]["label"] for i in all_ids]
    L.append(f"| 일반(상황 없음) | {sum(map(exp, base)) / len(base):.1%} | - | - | - |")
    mods = {}
    for cond, desc in (("A", "A 작은 사업장·종이"), ("B", "B 큰 조직·전산화"), ("C", "C 무관한 문장(대조군)")):
        ids = [i for i in all_ids if len(res[cond][i]["labels"]) == REPEATS]
        if not ids:
            continue
        m = {i: mode(res[cond][i]["labels"]) for i in ids}
        mods[cond] = m
        diff = sum(m[i] != ai[i]["label"] for i in ids) / len(ids)
        same3 = sum(len(set(res[cond][i]["labels"])) == 1 for i in ids) / len(ids)
        nm = sum(mode([str(x) for x in res[cond][i]["notMine"]]) == "True" for i in ids) / len(ids)
        L.append(f"| {desc} | {sum(exp(m[i]) for i in ids) / len(ids):.1%} | {diff:.1%} | {same3:.1%} | {nm:.1%} |")
    L += ["", "## 2. 사람 판정 100과업과의 일치 (이분: 노출 vs 사람 몫)", "", "| 조건 | 일치율 | κ | AI 노출 비율(사람 28%) |", "|---|---|---|---|"]
    tids = [t for t in human if human[t] in ("E0", "E1", "E2") and t in ai]
    H = [exp(human[t]) for t in tids]
    G = [exp(ai[t]["label"]) for t in tids]
    L.append(f"| 일반(상황 없음) | {sum(x == y for x, y in zip(H, G)) / len(H):.1%} | {kappa(H, G):.2f} | {sum(G) / len(G):.1%} |")
    for cond, m in mods.items():
        ts = [t for t in tids if t in m]
        h = [exp(human[t]) for t in ts]
        g = [exp(m[t]) for t in ts]
        L.append(f"| {cond} | {sum(x == y for x, y in zip(h, g)) / len(h):.1%} | {kappa(h, g):.2f} | {sum(g) / len(g):.1%} |")
    if "A" in mods and "B" in mods:
        ids = [i for i in all_ids if i in mods["A"] and i in mods["B"]]
        rank = {"E0": 0, "E1": 1, "E2": 2}
        lower = sum(rank[mods["A"][i]] < rank[mods["B"][i]] for i in ids)
        higher = sum(rank[mods["A"][i]] > rank[mods["B"][i]] for i in ids)
        L += ["", "## 3. A와 B를 직접 비교 (같은 과업)", "",
              f"- A가 B보다 노출이 낮은 과업 {lower}개({lower / len(ids):.1%}), 높은 과업 {higher}개({higher / len(ids):.1%}), 같은 과업 {len(ids) - lower - higher}개.",
              "- 기대: 낮은 쪽이 높은 쪽보다 훨씬 많고, C(무관한 문장)는 일반 판정과 거의 같아야 한다."]
    (ROOT / "eval/context_eval_report.md").write_text("\n".join(L) + "\n", "utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--max-calls", type=int)
    ap.add_argument("--usd-per-call", type=float, default=0.02)
    a = ap.parse_args()
    report() if a.report else run(a)
