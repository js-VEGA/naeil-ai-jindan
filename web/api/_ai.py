"""
_ai.py — 실시간 AI 함수(context.py, review.py)가 함께 쓰는 도구. 밑줄로 시작해 Vercel 이 주소(라우트)로 만들지 않는다.

지키는 것 (CLAUDE.md 절대 규칙 1·3)
  - 키는 환경변수에서만 읽는다. 사용자가 적은 문장은 저장·로그하지 않는다(캐시 키는 해시만).
  - 전화번호·이메일·주민번호 형태는 거부한다. IP당 시간당 횟수와 인스턴스당 하루 상한을 둔다(서버리스라 '최선의 노력' 수준).
  - 사용자 문장은 프롬프트 안에서 <<< >>> 로 감싸 '자료'로만 다루게 한다(지시문 주입 방지).
"""
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _haeyo import all_sentences  # noqa: E402

HERE = Path(__file__).resolve().parent
# 배치 채점과 같은 루브릭을 쓴다: _score_prompt.txt 에서 [직업] 앞까지가 루브릭과 원칙이다
RUBRIC = (HERE / "_score_prompt.txt").read_text("utf-8").split("[직업]")[0].strip()
PROJECT = os.environ.get("ENNOIA_PROJECT", "KEIS_HACKATHON_12")
AGENT_ID = os.environ.get("ENNOIA_AGENT_ID", "a50d3b7f98")
VERSION = os.environ.get("ENNOIA_AGENT_VERSION", "2")
URL = f"https://api.ennoia.so/api/multi-agents/chat/{AGENT_ID}/{VERSION}/completions/dispatch"
LABELS = {"E0", "E1", "E2"}
ROLES = {"대체형", "보조형", "해당없음"}
PII = re.compile(r"(\d{6}[-\s]?[1-4]\d{6})|(01\d[-\s]?\d{3,4}[-\s]?\d{4})|(0\d{1,2}[-\s]?\d{3,4}[-\s]?\d{4})|([\w.+-]+@[\w-]+\.[\w.]+)")


class Reject(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def same_site(headers) -> bool:
    """다른 사이트가 방문자 브라우저를 시켜 이 API를 부르면(토큰 소모) 응답을 읽지 못해도 호출은 일어난다. 그래서 출처가 다른 호출과,
    브라우저 사전 확인을 피하는 text/plain 호출을 AI를 부르기 전에 막는다. 브라우저 밖 호출은 Origin 을 속일 수 있어 횟수 제한이 따로 맡는다"""
    origin = headers.get("Origin", "")
    if origin and urlparse(origin).netloc != headers.get("Host", ""):
        return False
    return headers.get("Content-Type", "").split(";")[0].strip().lower() == "application/json"


def clean(s, lo, hi, what):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if not lo <= len(s) <= hi:
        raise Reject(400, f"{what}은(는) {lo}자 이상 {hi}자 이하로 적어 주세요.")
    if PII.search(s):
        raise Reject(400, "전화번호·이메일·주민등록번호처럼 보이는 내용은 지우고 다시 보내 주세요.")
    while "<<<" in s or ">>>" in s:  # 지워서 새로 생기는 경계 표시까지 없앤다(예: '>><<<>')
        s = s.replace("<<<", "").replace(">>>", "")
    return s


def plain(s, hi: int) -> str:
    """사용자가 직접 쓰지 않아도 브라우저가 보내는 값(과정명 등)을 프롬프트에 넣기 전에 정리한다.
    브라우저가 보낸 값은 조작될 수 있어서, 줄바꿈과 경계 표시를 없애 프롬프트 구조를 흔들지 못하게 한다. clean 과 달리 길면 거절하지 않고 자른다."""
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    while "<<<" in s or ">>>" in s:
        s = s.replace("<<<", "").replace(">>>", "")
    return s[:hi]


def digest(*parts) -> str:
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


class TTLCache:
    """같은 요청을 다시 보낼 때(두 번 누름, 새로고침) AI를 또 부르지 않으려는 짧은 캐시.
    키는 요청의 해시값이고 원문 문장은 넣지 않는다. 결과는 서버 메모리에만, 최대 ttl초(기본 10분) 둔다.
    개인정보 처리방침에 '최대 10분'으로 적었으므로 꺼낼 때와 넣을 때 모두 만료된 것을 지운다."""

    def __init__(self, ttl: int = 600, max_items: int = 300):
        self.ttl, self.max = ttl, max_items
        self.d: dict = {}

    def _prune(self, now):
        for k in [k for k, (t, _) in self.d.items() if now - t > self.ttl]:
            del self.d[k]

    def get(self, key):
        now = time.time()
        self._prune(now)
        hit = self.d.get(key)
        return hit[1] if hit else None

    def put(self, key, value):
        now = time.time()
        self._prune(now)
        if len(self.d) >= self.max:
            self.d.clear()
        self.d[key] = (now, value)

    def __contains__(self, key):
        return self.get(key) is not None


class Limiter:
    def __init__(self, per_hour: int, daily: int):
        self.per_hour, self.daily = per_hour, daily
        self.hits = defaultdict(deque)  # IP별 호출 시각(이 서버 인스턴스 메모리 안에서만 센다. 디스크·로그에 남기지 않는다)
        self.day = {"d": "", "n": 0}

    def check(self, ip: str):
        now = time.time()
        # 1시간 넘게 호출이 없던 IP는 매번 지운다(개인정보 처리방침: IP는 최대 1시간 메모리에만)
        for k in [k for k, v in self.hits.items() if not v or now - v[-1] > 3600]:
            del self.hits[k]
        q = self.hits[ip]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= self.per_hour:
            raise Reject(429, "한 시간에 쓸 수 있는 횟수를 넘었어요. 잠시 뒤 다시 해 주세요. 저장된 판정으로는 계속 볼 수 있어요.")
        today = time.strftime("%Y%m%d")
        if self.day["d"] != today:
            self.day.update(d=today, n=0)
        if self.day["n"] >= self.daily:
            raise Reject(503, "오늘 실시간 AI 판정 한도에 도달했어요. 저장된 판정으로는 계속 볼 수 있어요.")
        q.append(now)
        self.day["n"] += 1


def ask(prompt: str, timeout: int = 40) -> dict:
    """엔노이아에 1번 묻고 JSON 객체를 돌려준다. 빨리 실패하면 1번 더 시도하되, 전체 시간이 timeout 을 넘지 않게 한다
    (Vercel 함수 제한시간을 넘기면 플랫폼이 HTML 오류를 줘서 화면이 안내 문구를 못 받는다)."""
    key = os.environ.get("ENNOIA_API_KEY", "").strip()
    if not key:
        raise Reject(503, "실시간 AI 판정을 지금은 쓸 수 없어요.")
    data = json.dumps({"multiAgentId": AGENT_ID, "multiAgentVersion": VERSION,
                       "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}]}]}).encode("utf-8")
    t0 = time.monotonic()
    for attempt in range(2):
        left = timeout - (time.monotonic() - t0)
        if left < 8:
            break
        try:
            req = Request(URL, data=data, method="POST", headers={"project": PROJECT, "apiKey": key,
                          "Content-Type": "application/json; charset=utf-8", "Accept": "application/json"})
            with urlopen(req, timeout=left) as r:
                resp = json.loads(r.read().decode("utf-8", errors="replace"))
            content = resp["choices"][0]["message"]["content"]
            text = "".join(c.get("text", "") for c in content if c.get("type") == "text") if isinstance(content, list) else str(content)
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
            m = re.search(r"\{.*\}", text, re.S)
            return {"data": json.loads(m.group(0) if m else text), "model": resp.get("model", "")}
        except Exception:
            if attempt == 1:
                raise Reject(503, "AI 판정을 불러오지 못했어요. 잠시 뒤 다시 해 주세요.")
    raise Reject(503, "AI 판정을 불러오지 못했어요.")


def norm_verdict(d: dict) -> dict:
    """모델 답을 화면이 쓰는 형태로 맞춘다. 이상한 값은 버린다."""
    label = d.get("label")
    if label not in LABELS:
        raise ValueError("label")
    role = d.get("role") if d.get("role") in ROLES else ("해당없음" if label == "E0" else "보조형")
    return {"label": label, "role": role, "reason": all_sentences(str(d.get("reason", "")).strip()[:160])}


class JsonHandler(BaseHTTPRequestHandler):
    """POST JSON 만 받는 공통 처리. 하위 클래스는 NAME, MAX_BODY, run(body, ip) 를 정한다."""
    NAME = "ai"
    MAX_BODY = 8000

    def _send(self, status, body):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            if not same_site(self.headers):
                raise Reject(403, "이 사이트에서만 쓸 수 있어요.")
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 2:
                raise Reject(400, "요청 형식이 올바르지 않아요.")
            if n > self.MAX_BODY:
                raise Reject(400, "요청이 너무 커요.")
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except ValueError:
                raise Reject(400, "요청 형식이 올바르지 않아요.")
            if not isinstance(body, dict):
                raise Reject(400, "요청 형식이 올바르지 않아요.")
            ip = (self.headers.get("x-forwarded-for", "") or self.client_address[0]).split(",")[0].strip()
            out = self.run(body, ip)
            print(f"[{self.NAME}] ok")  # 사용자 문장은 남기지 않는다
            self._send(200, {"ok": True, **out})
        except Reject as e:
            print(f"[{self.NAME}] reject", e.status)
            self._send(e.status, {"ok": False, "error": e.msg})
        except (TypeError, ValueError, AttributeError, KeyError) as e:  # 요청 안의 값이 예상과 다른 모양일 때(예: 숫자 자리에 글자)
            print(f"[{self.NAME}] bad input", type(e).__name__)
            self._send(400, {"ok": False, "error": "요청 형식이 올바르지 않아요."})
        except Exception as e:
            print(f"[{self.NAME}] error", type(e).__name__)
            self._send(500, {"ok": False, "error": "일시적인 오류예요. 잠시 뒤 다시 해 주세요."})

    def do_GET(self):
        self._send(405, {"ok": False, "error": "POST 로만 쓸 수 있어요."})
