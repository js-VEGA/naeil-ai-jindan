"""
19_task_coach.py — 확정된 판정을 사용자가 한눈에 읽을 말로 옮긴다(직업 한 줄 요약 + 과업별 짧은 근거·AI 몫·사람 몫).

왜: 채점 근거(reason)는 평균 43자의 평어체라 휴대폰 목록에서 67%가 두 줄을 넘어 '…'로 잘렸다(10/30 측정).
    또 '줄일 수 있다'까지만 말하고 '무엇을 맡기고 무엇을 내가 하나'를 말하지 않아 다음 행동으로 이어지지 않았다.
무엇: 직업당 1회 호출. 판정은 입력으로만 주고 바꾸지 않는다. 사람 라벨은 넣지 않는다(블라인드 규칙).
검사: 글자 수, 해요체, 금지어(단정·내부 용어), 빠진 과업. 틀리면 다시 묻고, 끝까지 틀린 항목은 버린다(화면은 원래 근거로 돌아간다).
출력: task_coach_raw.jsonl(이어하기), task_coach.json {jobs: {jobCd: 요약}, tasks: {task_id: {why, ai, human}}}, run_meta.json 기록
실행: python pipeline/19_task_coach.py                         # 대상·예상만
      python pipeline/19_task_coach.py --yes --only 회계사무원,간호사   # 일부 시험
      python pipeline/19_task_coach.py --yes
"""
import argparse
import csv
import hashlib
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
RAW = PROC / "task_coach_raw.jsonl"
MAX_SUMMARY, MAX_WHY, MAX_PART = 52, 40, 32
TRIES = 3
# 화면 규칙(CLAUDE.md): 단정 금지. 내부 용어와 제품명도 사용자 글에 넣지 않는다
BANNED = re.compile(r"사라[지진질]|없어[지진질]|대체[되된될]|일자리|실직|해고|E0|E1|E2|LLM|챗GPT|ChatGPT|GPT|클로드|Claude|코파일럿|Copilot|제미나이|Gemini")


def kind(s):
    if s["label"] not in ("E1", "E2"):
        return "사람 중심"
    return "AI 보조" if s.get("role") == "보조형" else "AI 중심"


def build_prompt(job, rows):
    lines = "\n".join(f"{k}. [{kd}] {text}\n   근거: {reason}" for k, kd, text, reason in rows)
    return f"""너는 고용 서비스의 안내 문구를 다듬는 편집자다. 아래는 직업 '{job}'의 과업과 이미 확정된 판정·근거다.
판정을 바꾸거나 다시 판단하지 않는다. 근거와 과업 문장에 없는 사실(수치, 제품·회사명, 법 조항, 자격)을 지어내지 않는다.

[판정의 뜻]
AI 중심: AI가 초안이나 처리를 대부분 하고, 사람은 확인하고 책임진다.
AI 보조: 사람이 주도하고, AI는 검색·계산·초안으로 거든다.
사람 중심: 현장 판단·대면·몸으로 하는 일이 핵심이라 시간을 절반 넘게 줄이기 어렵다.

[쓸 것]
summary: 이 직업의 하루가 어떻게 달라지는지 해요체 한 문장, 공백 포함 {MAX_SUMMARY - 7}자 이내.
  AI가 덜어 주는 일과 사람 몫으로 남는 일을 이 직업의 구체적인 일 이름으로 함께 말한다. 예: "장부 정리는 AI가 덜어 주고, 고객 상담과 최종 판단은 사람 몫으로 남아요."
items: 과업마다 아래 세 가지.
  why: 왜 이 판정인지 쉬운 말로 해요체 한 문장, 공백 포함 {MAX_WHY - 6}자 이내. '~해요'처럼 '요.'로 끝낸다. 과업 이름을 되풀이하지 않는다.
  ai: AI에게 맡길 부분. 명사로 끝나는 짧은 구, 공백 포함 {MAX_PART - 4}자 이내. 예: "거래 내용별 계정과목 초안". 사람 중심 과업에서 맡길 것이 거의 없으면 null.
  human: 사람이 맡을 부분. 명사로 끝나는 짧은 구, 공백 포함 {MAX_PART - 4}자 이내. 예: "애매한 거래 확인과 최종 승인". 항상 쓴다.
  AI 중심 과업의 ai 는 일의 대부분을, AI 보조 과업의 ai 는 검색·계산·초안 같은 거드는 부분만 말한다. 판정과 어긋나게 쓰지 않는다.

[금지]
일이나 직업이 사라진다·없어진다·대체된다는 표현, '일자리', 내부 용어(E0, E1, E2, LLM), 특정 제품·회사 이름, 과장("완벽히", "모두 자동으로").
'AI'는 그대로 쓴다.

[과업]
{lines}

JSON 한 개로만 답한다(설명·코드 울타리 없이):
{{"summary": "...", "items": [{{"id": "01", "why": "...", "ai": "..." , "human": "..."}}]}}"""


def check_summary(s):
    s = str(s or "").strip()
    return s if s and len(s) <= MAX_SUMMARY and s.endswith("요.") and not BANNED.search(s) else None


def check_item(it, kd):
    why, ai, human = (str(it.get(k) or "").strip() for k in ("why", "ai", "human"))
    if not why or len(why) > MAX_WHY or not why.endswith("요.") or BANNED.search(why):
        return None
    if not human or len(human) > MAX_PART or BANNED.search(human) or human.endswith("."):
        return None
    if ai in ("null", "None", "없음", "-"):
        ai = ""
    if len(ai) > MAX_PART or BANNED.search(ai) or ai.endswith("."):
        return None
    if kd != "사람 중심" and not ai:  # AI가 거드는 과업인데 맡길 부분이 없으면 앞뒤가 안 맞는다
        return None
    return {"why": why, "ai": ai or None, "human": human}


def work(cd, ts):
    ids = {f"{i + 1:02d}": t for i, t in enumerate(ts)}
    rows = [(k, kind(t), t["task"], t["reason"]) for k, t in ids.items()]
    best, model, err = {"summary": None, "items": {}}, "", None
    for _ in range(TRIES):
        try:
            r = ennoia.chat(build_prompt(ts[0]["jobNm"], rows))
            d = ennoia.parse_json(r["text"])
            model = r["model"]
            got = {}
            for it in d.get("items", []):
                k = str(it.get("id", "")).zfill(2)
                if k in ids:
                    v = check_item(it, kind(ids[k]))
                    if v:
                        got[ids[k]["task_id"]] = v
            sm = check_summary(d.get("summary"))
            # 시도마다 항목별로 통과한 것을 모은다(전체를 다시 받아도 앞서 통과한 문구를 잃지 않게)
            best["items"] = {**got, **best["items"]}
            best["summary"] = best["summary"] or sm
            if best["summary"] and len(best["items"]) == len(ts):
                break
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
            err = f"{type(e).__name__}: {e}"
    return cd, best, model, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        s = scored.get(r["task_id"], {})
        if s.get("label") in ("E0", "E1", "E2"):
            tasks[r["jobCd"]].append({**r, **s})
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd, ts in tasks.items() if cd not in done and (not only or ts[0]["jobNm"] in only)]
    print(f"직업 {len(tasks)}개, 이번 대상 {len(todo)}개, 예상 비용 약 ${len(todo) * 0.03:.1f}(호출당 0.03 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return
    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, best, model, err in ex.map(lambda c: work(c, tasks[c]), todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
            if best["items"] or best["summary"]:
                models[model] += 1
                f.write(json.dumps({"jobCd": cd, **best}, ensure_ascii=False) + "\n")
                f.flush()
    out = {"jobs": {}, "tasks": {}}
    for l in RAW.read_text("utf-8").splitlines():
        if l.strip():
            d = json.loads(l)
            if d["summary"]:
                out["jobs"][d["jobCd"]] = d["summary"]
            out["tasks"].update(d["items"])
    (PROC / "task_coach.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    n_all = sum(len(v) for v in tasks.values())
    print(f"끝: {round(time.time() - t0)}초, 오류 {n_err} / 요약 {len(out['jobs'])}/{len(tasks)}개, 과업 {len(out['tasks'])}/{n_all}개")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        ph = hashlib.sha256(build_prompt("{job}", [("01", "{kind}", "{task}", "{reason}")]).encode("utf-8")).hexdigest()[:12]
        meta["runs"].append({"name": "task_coach", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models), "promptHash": ph,
                             "jobs": len(todo), "errors": n_err, "only": a.only})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
