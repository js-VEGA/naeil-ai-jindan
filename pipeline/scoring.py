"""
과업 채점 프롬프트와 1건 채점 함수 (배치 채점·82과업 재측정·라이브 채점이 같은 프롬프트를 쓴다)

프롬프트 = seed/rubric/scoring_rubric.md §3 의 템플릿 + 경계 규칙 v0.2(seed/rubric/v02_rules.txt).
파일럿 재채점(2026-10-02)에서 'v0.2·직업명 표시' 조건과 같다.
블라인드: 사람 라벨·이전 채점 결과는 프롬프트에 절대 넣지 않는다(이 파일은 그런 파일을 읽지 않는다).
"""
import hashlib
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
V02 = (ROOT / "seed" / "rubric" / "v02_rules.txt").read_text("utf-8").strip()

PROMPT = """당신은 노동경제학 연구 보조원입니다. 아래 과업이 대규모 언어모델(LLM)에 얼마나 노출되는지 루브릭에 따라 채점하세요.

[루브릭]
- E0: LLM이나 LLM 기반 도구로도 같은 품질을 유지하며 과업 시간을 50% 이상 줄일 수 없음 (신체 수행, 현장 판단, 대면 돌봄, 법적 책임이 핵심인 과업)
- E1: 텍스트 입출력 LLM 단독으로 같은 품질을 유지하며 과업 시간을 50% 이상 줄일 수 있음
- E2: LLM에 추가 소프트웨어(문서 검색, 표 계산, 이미지 인식, 업무 시스템 연동, 음성 등)를 결합하면 50% 이상 줄일 수 있음. 지금 없어도 합리적 개발로 만들 수 있는 수준까지 포함
- role: E1/E2이면 "대체형"(AI가 대부분 수행, 사람은 검수) 또는 "보조형"(사람 주도, AI는 초안·검색·계산 보조), E0이면 "해당없음"

[원칙]
- 과업 문장만 근거로 판단하고, 직업명에 대한 통념에 의존하지 마세요.
- 물리적 부분과 정보 처리 부분이 섞이면 시간 비중이 큰 쪽으로 판단하세요.
- 법·윤리상 사람이 해야 하는 행위(서명, 최종 판정, 신체 접촉)는 E0 쪽으로 판단하세요.
- 확신이 낮으면 confidence를 "low"로 표시하세요.

__V02__

[직업] {job}
[과업] {task}

JSON 한 개로만 답하세요(설명·코드 울타리 없이):
{{"label": "E0|E1|E2|과업아님", "role": "대체형|보조형|해당없음", "confidence": "high|medium|low", "reason": "근거 한 문장(마침표 하나, 80자 이내)"}}""".replace("__V02__", V02)

PROMPT_SHA = hashlib.sha256(PROMPT.encode("utf-8")).hexdigest()[:12]
LABELS = {"E0", "E1", "E2", "과업아님"}


def score_one(job: str, task: str) -> dict:
    """과업 1개를 1회 채점. 형식이 틀리면 1번 더 시도한다. 반환: label, role, confidence, reason, model"""
    last = None
    for _ in range(2):
        r = ennoia.chat(PROMPT.format(job=job, task=task))
        try:
            d = ennoia.parse_json(r["text"])
            if d.get("label") in LABELS:
                return {"label": d["label"], "role": d.get("role", ""), "confidence": d.get("confidence", ""),
                        "reason": str(d.get("reason", "")).strip(), "model": r["model"]}
            last = f"label 값 이상: {d.get('label')!r}"
        except ValueError:
            last = "JSON 해석 실패"
    raise ennoia.EnnoiaError(last or "형식 오류")


# ── B 방식: 직업 1개의 과업 전부를 한 호출에서 채점 ───────────────────────────
# 왜: 엔노이아 호출은 입력 토큰의 약 3천이 고정 부담이라(2026-10-23 실측) 과업마다 부르면 비용이 크다.
# 위험: 한 호출 안에서 앞 과업 판정이 뒤 과업에 영향을 줄 수 있다 → 82과업으로 A 방식과 일치도를 먼저 비교한다
#       (pipeline/03c_rescore82_jobbatch.py). 루브릭·원칙 문구는 A 와 같은 것을 그대로 쓴다.
_HEAD = PROMPT.split("[직업] {job}")[0]
PROMPT_JOB = _HEAD + """[직업] {job}
[과업 목록] 아래 과업을 각각 서로 독립적으로 채점하세요. 한 과업의 판정이 다른 과업의 판정에 영향을 주면 안 됩니다.
{items}

JSON 한 개로만 답하세요(설명·코드 울타리 없이). 모든 번호를 빠짐없이, 번호 순서대로:
{{"results": [{{"n": 1, "label": "E0|E1|E2|과업아님", "role": "대체형|보조형|해당없음", "confidence": "high|medium|low", "reason": "근거 한 문장(마침표 하나, 80자 이내)"}}, ...]}}"""
PROMPT_JOB_SHA = hashlib.sha256(PROMPT_JOB.encode("utf-8")).hexdigest()[:12]


def score_job(job: str, tasks: list[str]) -> list[dict]:
    """직업 1개의 과업 문장 목록을 1회 채점(호출 1번). 입력 순서대로 결과 리스트를 돌려준다.
    번호가 빠지거나 label 이 이상하면 1번 더 시도하고, 그래도 안 되면 EnnoiaError."""
    items = "\n".join(f"{i}. {t}" for i, t in enumerate(tasks, 1))
    last = None
    for _ in range(2):
        r = ennoia.chat(PROMPT_JOB.format(job=job, items=items))
        try:
            res = {int(x["n"]): x for x in ennoia.parse_json(r["text"])["results"]}
            if set(res) == set(range(1, len(tasks) + 1)) and all(res[i].get("label") in LABELS for i in res):
                return [{"label": res[i]["label"], "role": res[i].get("role", ""), "confidence": res[i].get("confidence", ""),
                         "reason": str(res[i].get("reason", "")).strip(), "model": r["model"]} for i in range(1, len(tasks) + 1)]
            last = "번호 누락 또는 label 값 이상"
        except (ValueError, KeyError, TypeError):
            last = "JSON 해석 실패"
    raise ennoia.EnnoiaError(last or "형식 오류")
