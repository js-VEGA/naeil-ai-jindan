"""
20_adjacent_why.py — 인접 직업마다 '지금 일과 겹치는 부분'과 '새로 익힐 부분'을 두 직업의 실제 과업 목록에서 뽑는다.

왜: 인접 직업 비교는 노출 비율과 임금만 보여 줘서, 왜 이 직업이 가까운지와 옮기려면 무엇이 필요한지를 알 수 없었다.
무엇: 직업당 1회 호출(인접 직업 최대 3개를 묶어서). 두 직업의 과업 이름만 근거로 쓰게 해 지어내지 못하게 한다. 사람 라벨은 넣지 않는다.
검사: 글자 수, 금지어, 없는 직업 코드. 틀리면 다시 묻고 끝까지 틀리면 그 칸은 비운다(화면은 그 줄을 보이지 않는다).
출력: adjacent_why_raw.jsonl(이어하기), adjacent_why.json {jobCd: {인접jobCd: {same, gap}}}, run_meta.json 기록
실행: python pipeline/20_adjacent_why.py                  # 대상·예상만
      python pipeline/20_adjacent_why.py --yes --limit 5   # 앞 5개만 시험
      python pipeline/20_adjacent_why.py --yes
"""
import argparse
import csv
import json
import re
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
RAW = PROC / "adjacent_why_raw.jsonl"
MAX_LEN = 30
TRIES = 3
BANNED = re.compile(r"사라[지진질]|없어[지진질]|대체[되된될]|일자리|실직|해고|E0|E1|E2|LLM")


def build_prompt(job, mine, others):
    blocks = "\n\n".join(f"[{cd}] {nm}의 과업: {', '.join(ts)}" for cd, nm, ts in others)
    return f"""아래는 직업 '{job}'의 과업과, 이 직업에서 옮겨 갈 만한 인접 직업들의 과업이다.
인접 직업마다 두 가지를 쓴다. 적힌 과업만 근거로 삼고, 자격증·학력·기간·임금처럼 적혀 있지 않은 내용은 쓰지 않는다.

same: 지금 일과 겹치는 부분. 명사로 끝나는 짧은 구, 공백 포함 {MAX_LEN - 6}자 이내. 예: "장부와 증빙 자료 정리".
gap: 옮기면 새로 익힐 부분. 명사로 끝나는 짧은 구, 공백 포함 {MAX_LEN - 6}자 이내. 예: "입출금 내역 관리와 급여 계산".
겹치는 부분이 뚜렷하지 않으면 same 을 null 로 둔다. 억지로 만들지 않는다.

[{job}의 과업]
{', '.join(mine)}

{blocks}

JSON 한 개로만 답한다(설명·코드 울타리 없이):
{{"items": [{{"jobCd": "직업코드", "same": "...", "gap": "..."}}]}}"""


def check(v):
    v = str(v or "").strip()
    if v in ("null", "None", "없음", "-"):
        return ""
    return v if len(v) <= MAX_LEN and not v.endswith(".") and not BANNED.search(v) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    adj = json.loads((PROC / "adjacent.json").read_text("utf-8"))
    short = json.loads((PROC / "short_titles.json").read_text("utf-8"))
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    tasks, names = defaultdict(list), {}
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        names[r["jobCd"]] = r["jobNm"]
        if scored.get(r["task_id"], {}).get("label") in ("E0", "E1", "E2"):
            tasks[r["jobCd"]].append(short.get(r["task_id"]) or r["task"][:30])
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd, lst in adj.items() if lst and cd not in done and tasks.get(cd)]
    if a.limit:
        todo = todo[: a.limit]
    print(f"인접 직업이 있는 직업 {len(adj)}개, 이번 대상 {len(todo)}개, 예상 비용 약 ${len(todo) * 0.012:.1f}(호출당 0.012 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        others = [(x["jobCd"], names[x["jobCd"]], tasks[x["jobCd"]][:15]) for x in adj[cd] if tasks.get(x["jobCd"])]
        valid, best, model, err = {o[0] for o in others}, {}, "", None
        for _ in range(TRIES):
            try:
                r = ennoia.chat(build_prompt(names[cd], tasks[cd][:15], others))
                model = r["model"]
                for it in ennoia.parse_json(r["text"]).get("items", []):
                    same, gap = check(it.get("same")), check(it.get("gap"))
                    if it.get("jobCd") in valid and same is not None and gap:
                        best.setdefault(it["jobCd"], {"same": same or None, "gap": gap})
                if len(best) == len(valid):
                    break
            except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
                err = f"{type(e).__name__}: {e}"
        return cd, best, model, err

    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(6) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, best, model, err in ex.map(work, todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
            if best:
                models[model] += 1
                f.write(json.dumps({"jobCd": cd, "items": best}, ensure_ascii=False) + "\n")
                f.flush()
    out = {}
    for l in RAW.read_text("utf-8").splitlines():
        if l.strip():
            d = json.loads(l)
            out[d["jobCd"]] = d["items"]
    (PROC / "adjacent_why.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"끝: {round(time.time() - t0)}초, 오류 {n_err} / 직업 {len(out)}개, 인접 쌍 {sum(len(v) for v in out.values())}개")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "adjacent_why", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "jobs": len(todo), "errors": n_err})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
