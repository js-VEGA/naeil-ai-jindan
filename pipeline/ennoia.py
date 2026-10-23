"""
엔노이아(Ennoia) 에이전트 호출 클라이언트 — 배치 채점(pipeline/)과 같은 방식으로 쓴다.

사실로 확인한 것 (2026-10-23 시험 호출)
  - 일괄 응답(Accept: application/json)으로 HTTP 200, 답변은 choices[0].message.content[*].text
  - 응답에 model("anthropic/claude-sonnet-5-5")이 들어 있어 실제 사용 모델을 기록할 수 있다
  - usage 의 토큰 수는 0 으로 와서 호출별 토큰은 알 수 없다

설정
  - 에이전트 ID·프로젝트·버전은 비밀이 아니라 아래 기본값에 둔다(.env 로 덮어쓸 수 있다). 키만 ENNOIA_API_KEY.
  - 버전은 '고정'한다(latest 를 쓰면 채점 도중 에이전트가 바뀔 수 있다). 현재 v2: 시스템 프롬프트는 "요청에 따라 JSON으로만 답한다".
"""
import json
import os
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import work24

PROJECT = os.environ.get("ENNOIA_PROJECT", "KEIS_HACKATHON_12")
AGENT_ID = os.environ.get("ENNOIA_AGENT_ID", "a50d3b7f98")
AGENT_VERSION = os.environ.get("ENNOIA_AGENT_VERSION", "2")
URL = f"https://api.ennoia.so/api/multi-agents/chat/{AGENT_ID}/{AGENT_VERSION}/completions/dispatch"

_lock = threading.Lock()
_last = [0.0]
MIN_INTERVAL = 0.25  # 초. 스레드 여러 개가 동시에 불러도 호출 시작 간격은 이 이상 벌린다


class EnnoiaError(RuntimeError):
    pass


def _wait():
    with _lock:
        gap = time.monotonic() - _last[0]
        if gap < MIN_INTERVAL:
            time.sleep(MIN_INTERVAL - gap)
        _last[0] = time.monotonic()


def chat(prompt: str, retries: int = 3, timeout: int = 120) -> dict:
    """프롬프트 1개를 보내고 {'text', 'model', 'id'} 를 돌려준다. 네트워크·5xx 는 재시도한다."""
    key = work24.get_key(work24.KEY_ENNOIA)
    if not key:
        raise EnnoiaError("ENNOIA_API_KEY 가 없다")
    body = {"multiAgentId": AGENT_ID, "multiAgentVersion": AGENT_VERSION,
            "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}]}]}
    data = json.dumps(body).encode("utf-8")
    last_err = ""
    for attempt in range(1, retries + 1):
        _wait()
        req = Request(URL, data=data, method="POST", headers={
            "project": PROJECT, "apiKey": key, "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json"})
        try:
            with urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read().decode("utf-8", errors="replace"))
            msg = resp["choices"][0]["message"]["content"]
            text = "".join(c.get("text", "") for c in msg if c.get("type") == "text") if isinstance(msg, list) else str(msg)
            if not text.strip():
                raise EnnoiaError("빈 응답")
            return {"text": text, "model": resp.get("model", ""), "id": resp.get("id", "")}
        except HTTPError as e:
            last_err = f"HTTP {e.code}"
            if e.code in (400, 401, 403, 404):  # 재시도해도 소용없는 오류
                raise EnnoiaError(work24.redact(last_err)) from None
        except (URLError, TimeoutError, ConnectionError, KeyError, IndexError, ValueError, EnnoiaError) as e:
            last_err = f"{type(e).__name__}"
        time.sleep(2 * attempt)
    raise EnnoiaError(work24.redact(f"{retries}회 시도 실패: {last_err}"))


def parse_json(text: str) -> dict:
    """답변에서 JSON 객체 하나를 꺼낸다. ```json 울타리가 있거나 앞뒤에 말이 붙어도 처리한다."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            return json.loads(m.group(0))
        raise
