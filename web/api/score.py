"""
POST /api/score — 직접 입력한 과업 1개를 실시간으로 채점한다 (엔노이아 에이전트, 배치 채점과 같은 프롬프트).

요청(JSON):  {"job": "직업명(60자 이내)", "task": "과업 문장(5~150자)"}
응답(JSON):  {"ok": true, "label": "E0|E1|E2|과업아님", "role", "confidence", "reason", "verified": false, ...}
             verified=false 는 '검증 전 판정'이라는 뜻이다(화면에 그대로 표시).

개인정보·비용 보호 (CLAUDE.md 절대 규칙 3, PLAN 위험표)
  - 입력 문장은 저장하지도 로그에 남기지도 않는다. 캐시 키는 해시만 쓴다. 서버 로그에는 결과 종류만 남긴다.
  - 전화번호·이메일·주민번호 형태가 보이면 400 으로 거부한다.
  - 호출 제한: IP당 시간당 RATE_PER_HOUR, 인스턴스당 하루 DAILY_CAP. 같은 문장은 캐시(채점 비용 0).
    ※ 서버리스는 인스턴스가 여러 개일 수 있어 이 제한은 '최선의 노력' 수준이다. 최종 안전망은 엔노이아 토큰 한도.
  - 한도를 넘거나 엔노이아가 실패하면 503/429 와 안내 문구를 주고, 화면은 저장된 직업 판정으로 계속 쓸 수 있다.
설정(환경변수): ENNOIA_API_KEY(필수), ENNOIA_AGENT_VERSION(기본 2), SCORE_RUNS(기본 1: 직접 입력은 1회 채점)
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
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ai import TTLCache, plain, same_site  # noqa: E402  (다른 AI 함수와 같은 캐시·입력 정리·출처 확인을 쓴다)
from _haeyo import all_sentences  # noqa: E402

HERE = Path(__file__).resolve().parent
PROMPT = (HERE / "_score_prompt.txt").read_text("utf-8")
PROMPT_SHA = (HERE / "_score_prompt.sha").read_text("utf-8").strip()
PROJECT = os.environ.get("ENNOIA_PROJECT", "KEIS_HACKATHON_12")
AGENT_ID = os.environ.get("ENNOIA_AGENT_ID", "a50d3b7f98")
VERSION = os.environ.get("ENNOIA_AGENT_VERSION", "2")
URL = f"https://api.ennoia.so/api/multi-agents/chat/{AGENT_ID}/{VERSION}/completions/dispatch"
RUNS = max(1, min(3, int(os.environ.get("SCORE_RUNS", "1"))))
RATE_PER_HOUR = int(os.environ.get("SCORE_RATE_PER_HOUR", "20"))
DAILY_CAP = int(os.environ.get("SCORE_DAILY_CAP", "400"))
LABELS = {"E0", "E1", "E2", "과업아님"}

# 문장 해시 → 결과. 문장 자체는 보관하지 않고, 결과도 서버 메모리에 최대 10분만 둔다(_ai.TTLCache)
_cache = TTLCache(ttl=600, max_items=500)
_hits = defaultdict(deque)             # IP → 최근 호출 시각
_day = {"d": "", "n": 0}
PII = re.compile(r"(\d{6}[-\s]?[1-4]\d{6})|(01\d[-\s]?\d{3,4}[-\s]?\d{4})|(0\d{1,2}[-\s]?\d{3,4}[-\s]?\d{4})|([\w.+-]+@[\w-]+\.[\w.]+)")


class Reject(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def check_input(body: dict):
    job = str(body.get("job", "")).strip()
    task = re.sub(r"\s+", " ", str(body.get("task", ""))).strip()
    if not 1 <= len(job) <= 60:
        raise Reject(400, "직업명이 올바르지 않아요.")
    if not 5 <= len(task) <= 150:
        raise Reject(400, "과업은 5자 이상 150자 이하로 적어 주세요.")
    if PII.search(task):
        raise Reject(400, "전화번호·이메일·주민등록번호처럼 보이는 내용은 지우고 다시 보내 주세요.")
    return plain(job, 60), plain(task, 150)


def cache_key(job: str, task: str) -> str:
    return hashlib.sha256(f"{job}\n{task}".encode("utf-8")).hexdigest()


def check_limits(ip: str):
    now = time.time()
    # 1시간 넘게 호출이 없던 IP는 매번 지운다(개인정보 처리방침: IP는 최대 1시간 메모리에만)
    for k in [k for k, v in _hits.items() if not v or now - v[-1] > 3600]:
        del _hits[k]
    q = _hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    if len(q) >= RATE_PER_HOUR:
        raise Reject(429, "한 시간에 쓸 수 있는 횟수를 넘었어요. 잠시 뒤 다시 해 주세요.")
    today = time.strftime("%Y%m%d")
    if _day["d"] != today:
        _day.update(d=today, n=0)
    if _day["n"] >= DAILY_CAP:
        raise Reject(503, "오늘 실시간 AI 판정 한도에 도달했어요. 저장된 판정으로는 계속 볼 수 있어요.")
    q.append(now)
    _day["n"] += 1


def ennoia_once(prompt: str) -> dict:
    key = os.environ.get("ENNOIA_API_KEY", "").strip()
    if not key:
        raise Reject(503, "실시간 AI 판정을 지금은 쓸 수 없어요.")
    data = json.dumps({"multiAgentId": AGENT_ID, "multiAgentVersion": VERSION,
                       "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}]}]}).encode("utf-8")
    req = Request(URL, data=data, method="POST", headers={"project": PROJECT, "apiKey": key,
                  "Content-Type": "application/json; charset=utf-8", "Accept": "application/json"})
    with urlopen(req, timeout=25) as r:
        resp = json.loads(r.read().decode("utf-8", errors="replace"))
    content = resp["choices"][0]["message"]["content"]
    text = "".join(c.get("text", "") for c in content if c.get("type") == "text") if isinstance(content, list) else str(content)
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    m = re.search(r"\{.*\}", text, re.S)
    d = json.loads(m.group(0) if m else text)
    if d.get("label") not in LABELS:
        raise ValueError("label")
    return {"label": d["label"], "role": d.get("role", ""), "confidence": d.get("confidence", ""),
            # 배치와 같은 프롬프트라 근거가 해라체로 온다. 화면 말투에 맞춰 끝말만 바꾼다
            "reason": all_sentences(str(d.get("reason", "")).strip()[:200]), "model": resp.get("model", "")}


def score(job: str, task: str) -> dict:
    h = cache_key(job, task)
    hit = _cache.get(h)
    if hit:
        return {**hit, "cached": True}
    prompt = PROMPT.format(job=job, task=task)
    results = []
    for _ in range(RUNS):
        for attempt in range(2):
            try:
                results.append(ennoia_once(prompt))
                break
            except Reject:
                raise
            except Exception:
                if attempt == 1:
                    raise Reject(503, "AI 판정을 불러오지 못했어요. 잠시 뒤 다시 해 주세요.")
    labs = [r["label"] for r in results]
    top = max(set(labs), key=labs.count)
    pick = next(r for r in results if r["label"] == top)
    out = {**pick, "runs": labs, "split": len(set(labs)) > 1, "verified": False, "promptSha": PROMPT_SHA}
    _cache.put(h, out)
    return {**out, "cached": False}


class handler(BaseHTTPRequestHandler):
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
            if n > 2000:
                raise Reject(400, "요청이 너무 커요.")
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except ValueError:
                raise Reject(400, "요청 형식이 올바르지 않아요.")
            if not isinstance(body, dict):
                raise Reject(400, "요청 형식이 올바르지 않아요.")
            job, task = check_input(body)
            ip = (self.headers.get("x-forwarded-for", "") or self.client_address[0]).split(",")[0].strip()
            if cache_key(job, task) not in _cache:   # 캐시에 있으면 비용이 없으므로 제한을 걸지 않는다
                check_limits(ip)
            res = score(job, task)
            print("[score] ok", res["label"], "cached" if res.get("cached") else "live")  # 문장은 남기지 않는다
            self._send(200, {"ok": True, **res})
        except Reject as e:
            print("[score] reject", e.status)
            self._send(e.status, {"ok": False, "error": e.msg})
        except Exception as e:
            print("[score] error", type(e).__name__)
            self._send(500, {"ok": False, "error": "일시적인 오류예요. 잠시 뒤 다시 해 주세요."})

    def do_GET(self):
        self._send(405, {"ok": False, "error": "POST 로만 쓸 수 있어요."})
