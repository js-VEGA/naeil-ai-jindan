"""
19b_coach_review.py — 19_task_coach.py 가 쓴 문구를 '검토자' 프롬프트로 다시 읽어 판정과 어긋나거나 지어낸 내용을 걸러 낸다.

왜: 글자 수·금지어 검사는 뜻이 맞는지를 못 본다. 예컨대 'AI 보조' 과업인데 'AI가 다 처리해요'라고 쓰거나, 근거에 없는 사실을 넣어도 통과한다.
    3천 개가 넘는 문장을 사람이 다 읽을 수 없어서, 쓴 쪽과 다른 관점(틀린 곳을 찾는 검토자)으로 한 번 더 본다.
무엇: 직업당 1회 호출. 걸린 과업은 문구를 지운다 → 화면은 원래 채점 근거로 돌아가므로 판정 정보가 사라지지 않는다. 걸린 요약도 지운다.
출력: coach_review_raw.jsonl(이어하기, 걸린 이유 포함), task_coach.json 갱신(원본은 task_coach_raw.jsonl 에 남는다), run_meta.json 기록
      --fix-summaries: 걸린 요약과, AI 몫 과업이 없는데 'AI가 덜어/거들' 이라고 쓴 요약을 근거 과업만 보여 주고 다시 쓴다.
      (검토자가 잡은 7건이 모두 이 유형이라 글자 패턴으로 전수 검사를 더했다.)
실행: python pipeline/19b_coach_review.py          # 대상·예상만
      python pipeline/19b_coach_review.py --yes
      python pipeline/19b_coach_review.py --fix-summaries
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
RAW = PROC / "coach_review_raw.jsonl"


def kind(s):
    if s["label"] not in ("E1", "E2"):
        return "사람 중심"
    return "AI 보조" if s.get("role") == "보조형" else "AI 중심"


def build_prompt(job, summary, rows):
    lines = "\n".join(f"{k}. [{kd}] 과업: {text}\n   채점 근거: {reason}\n   쉬운 근거: {v['why']}\n   AI 몫: {v['ai'] or '(없음)'}\n   사람 몫: {v['human']}"
                      for k, kd, text, reason, v in rows)
    return f"""너는 고용 서비스 문구의 검토자다. 아래는 직업 '{job}'의 과업과 확정 판정, 채점 근거, 그리고 다른 편집자가 쓴 쉬운 문구다.
판정이 옳은지는 따지지 않는다. 문구가 판정과 채점 근거를 제대로 옮겼는지만 본다. 틀린 곳이 없으면 비워 둔다. 말투나 표현 취향은 지적하지 않는다.

[판정의 뜻]
AI 중심: AI가 초안이나 처리를 대부분 하고, 사람은 확인하고 책임진다.
AI 보조: 사람이 주도하고, AI는 검색·계산·초안으로 거든다.
사람 중심: 현장 판단·대면·몸으로 하는 일이 핵심이라 시간을 절반 넘게 줄이기 어렵다.

[문제로 볼 것]
A 판정과 어긋남: 사람 중심인데 AI가 주로 한다고 쓰거나, AI 보조인데 AI가 대부분 처리한다고 쓰거나, AI 중심인데 사람이 주도한다고 씀.
B 지어낸 내용: 과업 문장과 채점 근거에 없는 구체적 사실(수치, 제도, 자격, 업무)을 넣음.
C 뜻이 안 통함: 문장이 끊기거나 무슨 말인지 알 수 없음.
D 위험한 단정: 직업이나 일이 곧 사라진다는 식으로 읽힘, 또는 의료·법률 판단을 AI에게 맡기라고 읽힘.

[직업 요약]
{summary}

[과업]
{lines}

JSON 한 개로만 답한다(설명·코드 울타리 없이):
{{"summaryProblem": null, "bad": [{{"id": "01", "type": "A|B|C|D", "note": "무엇이 문제인지 20자 이내"}}]}}
요약이 전체 과업 판정과 어긋나면 summaryProblem 에 이유를 쓴다."""


def fix_summaries(scored, coach, tasks):
    """요약이 없거나 근거 없이 AI 역할을 말한 직업만 다시 쓴다. 검토를 통과한 다른 문구는 건드리지 않는다."""
    claim = re.compile(r"AI[가는]\s*(덜|거들|맡|처리|돕)|는 AI")
    todo = []
    for cd, ts in tasks.items():
        s = coach["jobs"].get(cd)
        has_ai = any(coach["tasks"].get(t["task_id"], {}).get("ai") for t in ts) or any(t["label"] in ("E1", "E2") for t in ts)
        if not s or (not has_ai and claim.search(s)):
            todo.append(cd)
    print(f"다시 쓸 요약 {len(todo)}개")

    def work(cd):
        ts = tasks[cd]
        ex = [t["task"][:50] for t in ts if t["label"] in ("E1", "E2")]
        hu = [t["task"][:50] for t in ts if t["label"] == "E0"]
        rule = (f"AI가 거드는 과업: {' / '.join(ex)}\n요약의 AI 역할은 이 과업에 있는 일만 말한다."
                if ex else "이 직업에는 AI로 시간을 크게 줄일 과업이 없다. 'AI로 크게 줄일 일은 적고, ○○은 사람 몫이에요.' 꼴로 쓰고, AI가 하는 일을 지어내지 않는다.")
        prompt = (f"직업 '{ts[0]['jobNm']}'의 하루가 어떻게 달라지는지 해요체 한 문장으로 쓴다. 공백 포함 45자 이내, '요.'로 끝낸다.\n{rule}\n"
                  f"사람 중심 과업: {' / '.join(hu) or '(없음)'}\n"
                  "사라진다·대체된다 같은 표현과 내부 용어를 쓰지 않는다. 과업에 없는 일을 넣지 않는다.\n"
                  'JSON 한 개로만 답한다: {"summary": "..."}')
        for _ in range(3):
            try:
                t = str(ennoia.parse_json(ennoia.chat(prompt)["text"]).get("summary", "")).strip()
                if t.endswith("요.") and len(t) <= 52 and not re.search(r"사라[지진질]|없어[지진질]|대체[되된될]|일자리", t) and (ex or not claim.search(t.replace("AI로 크게 줄일 일은 적고", ""))):
                    return cd, t
            except Exception:  # 끝내 실패하면 요약 없이 둔다(화면은 요약 줄을 보이지 않는다)
                pass
        return cd, None

    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(work, todo))
    for cd, t in res:
        if t:
            coach["jobs"][cd] = t
            print(" ", ts_name(tasks, cd), ":", t)
        else:
            coach["jobs"].pop(cd, None)
    (PROC / "task_coach.json").write_text(json.dumps(coach, ensure_ascii=False), "utf-8")
    print(f"끝: 요약 {len(coach['jobs'])}개")


def ts_name(tasks, cd):
    return tasks[cd][0]["jobNm"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--fix-summaries", action="store_true")
    a = ap.parse_args()
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    coach = json.loads((PROC / "task_coach.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if r["task_id"] in coach["tasks"]:
            tasks[r["jobCd"]].append({**r, **scored[r["task_id"]]})
    if a.fix_summaries:
        return fix_summaries(scored, coach, tasks)
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd in tasks if cd not in done]
    print(f"직업 {len(tasks)}개, 이번 대상 {len(todo)}개, 예상 비용 약 ${len(todo) * 0.02:.1f}(호출당 0.02 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(cd):
        ts = tasks[cd]
        ids = {f"{i + 1:02d}": t["task_id"] for i, t in enumerate(ts)}
        rows = [(k, kind(ts[i]), ts[i]["task"], ts[i]["reason"], coach["tasks"][ts[i]["task_id"]]) for i, k in enumerate(ids)]
        try:
            r = ennoia.chat(build_prompt(ts[0]["jobNm"], coach["jobs"].get(cd, "(없음)"), rows))
            d = ennoia.parse_json(r["text"])
            bad = [{"task_id": ids[str(b.get("id", "")).zfill(2)], "type": str(b.get("type", ""))[:1], "note": str(b.get("note", ""))[:60]}
                   for b in d.get("bad", []) if str(b.get("id", "")).zfill(2) in ids]
            return cd, {"summaryProblem": d.get("summaryProblem"), "bad": bad}, r["model"], None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
            return cd, None, "", f"{type(e).__name__}: {e}"

    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, res, model, err in ex.map(work, todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
                continue
            models[model] += 1
            f.write(json.dumps({"jobCd": cd, **res}, ensure_ascii=False) + "\n")
            f.flush()

    types, n_sum = Counter(), 0
    for l in RAW.read_text("utf-8").splitlines():
        if not l.strip():
            continue
        d = json.loads(l)
        for b in d["bad"]:
            types[b["type"]] += 1
            coach["tasks"].pop(b["task_id"], None)
        if d["summaryProblem"]:
            n_sum += 1
            coach["jobs"].pop(d["jobCd"], None)
    (PROC / "task_coach.json").write_text(json.dumps(coach, ensure_ascii=False), "utf-8")
    print(f"끝: {round(time.time() - t0)}초, 오류 {n_err} / 걸린 과업 {sum(types.values())}개 {dict(types)}, 걸린 요약 {n_sum}개 / "
          f"남은 과업 {len(coach['tasks'])}개, 요약 {len(coach['jobs'])}개")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "coach_review", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "jobs": len(todo), "errors": n_err, "flagged": dict(types), "summaryFlagged": n_sum})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
