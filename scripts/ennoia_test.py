"""
엔노이아 호출 시험 (1회): 응답 형식을 확인한다. 키는 .env 의 ENNOIA_API_KEY 만 사용하고 출력하지 않는다.

실행:  python scripts/ennoia_test.py            # 일괄 응답(application/json)
       python scripts/ennoia_test.py --stream   # 스트리밍(text/event-stream) 원문 앞부분
"""
import json
import sys
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import work24  # noqa: E402

# 비밀이 아닌 설정값(에이전트 식별 정보). 키는 헤더로만 보낸다.
URL = "https://api.ennoia.so/api/multi-agents/chat/a50d3b7f98/2/completions/dispatch"
PROJECT = "KEIS_HACKATHON_12"
AGENT_ID, VERSION = "a50d3b7f98", "2"

stream = "--stream" in sys.argv
key = work24.get_key(work24.KEY_ENNOIA)
if not key:
    sys.exit("ENNOIA_API_KEY 가 .env 에 없다")
body = {"multiAgentId": AGENT_ID, "multiAgentVersion": VERSION,
        "messages": [{"role": "user", "content": [{"type": "text",
                      "text": 'JSON으로만 답하세요: {"ok": true, "model": "당신이 쓰는 모델 이름"}'}]}]}
req = Request(URL, data=json.dumps(body).encode("utf-8"), method="POST", headers={
    "project": PROJECT, "apiKey": key, "Content-Type": "application/json; charset=utf-8",
    "Accept": "text/event-stream" if stream else "application/json"})
try:
    with urlopen(req, timeout=90) as r:
        print("HTTP", r.status, r.headers.get("Content-Type"))
        text = r.read().decode("utf-8", errors="replace")
except Exception as e:
    sys.exit(work24.redact(f"실패: {type(e).__name__} {e}"))
print(work24.redact(text[:3000]))
