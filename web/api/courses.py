"""
GET /api/courses  — 국민내일배움카드 훈련과정 목록(고용24 310L01) 조회 서버 함수 (Vercel Python)

왜 서버 함수인가: 인증키(훈련과정 키)를 브라우저에 내려보내지 않으려면 서버에서만 호출해야 한다.

쿼리 파라미터 (모두 선택, 형식이 틀리면 400)
  keyword  과정명 검색어 (한글·영문·숫자·공백, 20자 이내)
  ncs      NCS 코드 (숫자 2·4·6·8자리 → 대·중·소·세분류)
  size     받을 건수 1~20 (기본 5)
  kind     card(내일배움카드 310L01, 기본) | employer(사업주훈련 311L01)
  응답의 aiTotal: 같은 조건에서 과정명에 AI 가 든 과정 수. NCS 로 조회할 때는 그 과정을 앞에 놓는다(기획안 3.3 'AI 활용 과정부터').
  개강일 범위는 서버가 '오늘 ~ 90일 뒤'로 고정한다(조합을 줄여 캐시가 잘 맞게 하고, 임의 조회를 막는다).

캐시와 실패 대비 (CLAUDE.md 절대 규칙 4)
  1) Vercel CDN 캐시: 성공 응답에 Cache-Control s-maxage=21600(6시간) → 같은 조건은 6시간 동안 고용24를 다시 부르지 않는다.
  2) 함수 인스턴스 메모리 캐시(같은 6시간). 인스턴스가 살아 있는 동안만 유효한 보조 캐시.
  3) 실시간 호출이 실패하면 _snapshots/courses.json 저장본에서 같은 조건을 찾아 보여 준다(source: "snapshot").
  4) 고용24 실제 호출 횟수 제한: 임의 검색어를 반복하면 캐시를 비켜 고용24를 계속 부르게 되고, 이상 트래픽은 IP 차단 대상이다(공식 FAQ Q8).
     IP당 시간당 LIVE_PER_HOUR, 인스턴스당 하루 LIVE_DAILY 를 넘으면 고용24를 부르지 않고 저장본으로 넘어간다.

로컬 시험 (프로젝트 루트, .env 의 키 사용, 실제 호출 1회):
  python web\\api\\courses.py 회계
"""
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen

# 공식 명세 URL. 키는 API마다 따로 발급되어 환경변수 이름이 다르다.
# 311L01 의 요청 파라미터는 310L01 과 같다고 '추정'했다(명세 항목명이 거의 같음). 실제 호출로 확인 필요.
KINDS = {
    "card": ("https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo310L01.do", "WORK24_TOMORROW_LEARNING_CARD_TRAIN_KEY"),
    "employer": ("https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo311L01.do", "WORK24_EMPLOYER_TRAIN_KEY"),
}
SNAPSHOT = Path(__file__).resolve().parent / "_snapshots" / "courses.json"
TTL = 6 * 3600
LIVE_PER_HOUR = 60
LIVE_DAILY = 3000
_cache: dict = {}  # (keyword, ncs, size, 시작일) → (저장 시각, 결과)
_live_hits: dict = defaultdict(deque)  # IP → 고용24를 실제로 부른 시각(메모리에만, 1시간 뒤 지운다)
_live_day = {"d": "", "n": 0}

# 화면에 필요한 항목만 골라 내려보낸다(응답 크기를 줄이고, 불필요한 정보 노출을 피한다)
FIELDS = ("trprId", "trprDegr", "title", "subTitle", "titleLink", "address", "traStartDate", "traEndDate",
          "realMan", "courseMan", "ncsCd", "grade", "eiEmplRate3", "eiEmplRate6", "trainTarget")
KEYWORD_RE = re.compile(r"^[0-9A-Za-z가-힣 ]{1,20}$")
NCS_PARAM = {2: "srchNcs1", 4: "srchNcs2", 6: "srchNcs3", 8: "srchNcs4"}  # 코드 길이 → 명세의 파라미터 이름


class BadRequest(ValueError):
    pass


def parse_args(qs: dict) -> dict:
    """입력 검사. 허용한 형식 밖이면 고용24를 부르지 않고 바로 400 을 돌려준다."""
    keyword = (qs.get("keyword", [""])[0] or "").strip()
    ncs = (qs.get("ncs", [""])[0] or "").strip()
    size_s = (qs.get("size", ["5"])[0] or "5").strip()
    kind = (qs.get("kind", ["card"])[0] or "card").strip()
    if kind not in KINDS:
        raise BadRequest("kind 는 card 또는 employer")
    if keyword and not KEYWORD_RE.match(keyword):
        raise BadRequest("keyword 형식 오류")
    if ncs and not (ncs.isdigit() and len(ncs) in NCS_PARAM):
        raise BadRequest("ncs 형식 오류(숫자 2·4·6·8자리)")
    if not keyword and not ncs:
        raise BadRequest("keyword 또는 ncs 중 하나는 필요")
    if not size_s.isdigit() or not 1 <= int(size_s) <= 20:
        raise BadRequest("size 는 1~20")
    return {"keyword": keyword, "ncs": ncs, "size": int(size_s), "kind": kind}


def fetch(args: dict, key: str, title: str = "") -> dict:
    """고용24를 1회 부른다. title 은 과정명 검색어(공식 파라미터 srchTraProcessNm)."""
    today = date.today()
    params = {
        "authKey": key, "returnType": "XML", "outType": "1", "pageNum": 1, "pageSize": args["size"],
        "srchTraStDt": today.strftime("%Y%m%d"), "srchTraEndDt": (today + timedelta(days=90)).strftime("%Y%m%d"),
        "sort": "ASC", "sortCol": "2",
    }
    if title or args["keyword"]:
        params["srchTraProcessNm"] = title or args["keyword"]
    if args["ncs"]:
        params[NCS_PARAM[len(args["ncs"])]] = args["ncs"]
    req = Request(f"{KINDS[args['kind']][0]}?{urlencode(params)}", headers={"User-Agent": "naeil-ai-jindan/0.1"})
    with urlopen(req, timeout=8) as r:  # 사용자를 오래 기다리게 하지 않도록 8초에서 끊고 저장본으로 넘어간다
        body = r.read().decode("utf-8", errors="replace")
    root = ET.fromstring(body)
    err = root.find("error")
    if err is not None and (err.text or "").strip():
        raise RuntimeError("API 오류 응답")  # 오류 원문에는 키 관련 정보가 있을 수 있어 그대로 옮기지 않는다
    total = None
    for el in root.iter("scn_cnt"):
        if (el.text or "").strip().isdigit():
            total = int(el.text.strip())
            break
    if total is None:
        raise RuntimeError("응답에서 총건수(scn_cnt)를 찾지 못함")
    courses = []
    for el in root.iter():
        kids = {c.tag: (c.text or "").strip() for c in el}
        if "trprId" in kids:
            row = {k: kids.get(k, "") for k in FIELDS}
            # 응답의 링크는 화면에서 그대로 눌리는 주소라, http(s) 가 아닌 값(javascript: 등)은 고용24 첫 화면으로 바꾼다
            if not re.match(r"https?://", row["titleLink"], re.I):
                row["titleLink"] = "https://www.work24.go.kr"
            courses.append(row)
    return {"total": total, "courses": courses[: args["size"]]}


def query_live(args: dict, key: str) -> dict:
    res = fetch(args, key)
    if not args["ncs"]:
        return res
    # 과업에서 고른 NCS 세분류 안의 AI 과정을 앞에 놓는다. 이 조회가 실패해도 일반 목록은 그대로 보여 준다(6시간 캐시라 호출은 조건당 2회)
    try:
        ai = fetch(args, key, "AI")
    except Exception as e:
        print(f"[courses] AI 과정 조회 실패: {type(e).__name__}")
        return res
    seen = {(c["trprId"], c["trprDegr"]) for c in ai["courses"]}
    merged = ai["courses"] + [c for c in res["courses"] if (c["trprId"], c["trprDegr"]) not in seen]
    return {"total": res["total"], "aiTotal": ai["total"], "courses": merged[: args["size"]]}


def snapshot_key(args: dict) -> str:
    return f"{args['kind']}|kw={args['keyword']}|ncs={args['ncs']}"


def from_snapshot(args: dict) -> dict | None:
    try:
        snap = json.loads(SNAPSHOT.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    hit = snap.get("items", {}).get(snapshot_key(args))
    if not hit:
        return None
    return {"total": hit.get("total", 0), "aiTotal": hit.get("aiTotal"), "courses": hit.get("courses", [])[: args["size"]],
            "snapshotAt": snap.get("savedAt", "")}


def live_allowed(ip: str) -> bool:
    now = time.time()
    for k in [k for k, v in _live_hits.items() if not v or now - v[-1] > 3600]:
        del _live_hits[k]
    q = _live_hits[ip]
    while q and now - q[0] > 3600:
        q.popleft()
    today = time.strftime("%Y%m%d")
    if _live_day["d"] != today:
        _live_day.update(d=today, n=0)
    if len(q) >= LIVE_PER_HOUR or _live_day["n"] >= LIVE_DAILY:
        return False
    q.append(now)
    _live_day["n"] += 1
    return True


def get_courses(args: dict, ip: str = "") -> tuple[int, dict, str]:
    """(HTTP 상태, 본문, Cache-Control) 을 돌려준다."""
    ck = (args["kind"], args["keyword"], args["ncs"], args["size"], date.today().isoformat())
    hit = _cache.get(ck)
    if hit and time.time() - hit[0] < TTL:
        return 200, {"ok": True, "source": "live-cache", **hit[1]}, "public, s-maxage=21600, stale-while-revalidate=86400"

    key = os.environ.get(KINDS[args["kind"]][1], "").strip()
    if key and live_allowed(ip):
        try:
            res = query_live(args, key)
            _cache[ck] = (time.time(), res)
            return 200, {"ok": True, "source": "live", **res}, "public, s-maxage=21600, stale-while-revalidate=86400"
        except Exception as e:  # 네트워크·파싱·API 오류 모두 저장본으로 넘어간다
            print(f"[courses] 실시간 조회 실패: {type(e).__name__}")  # 서버 로그에는 종류만 남긴다(키 미포함)
    snap = from_snapshot(args)
    if snap:
        return 200, {"ok": True, "source": "snapshot", **snap}, "public, s-maxage=300"
    return 503, {"ok": False, "source": "none", "total": 0, "courses": []}, "no-store"


class handler(BaseHTTPRequestHandler):
    """Vercel 이 이 클래스 이름(handler)을 찾아 요청을 넘겨준다."""

    def do_GET(self):
        try:
            args = parse_args(parse_qs(urlparse(self.path).query))
            ip = (self.headers.get("x-forwarded-for", "") or self.client_address[0]).split(",")[0].strip()
            status, body, cache = get_courses(args, ip)
        except BadRequest as e:
            status, body, cache = 400, {"ok": False, "error": str(e)}, "no-store"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    # 로컬 시험용: 프로젝트 루트의 .env 에서 키를 읽는다(값은 출력하지 않음)
    import sys
    env = Path(__file__).resolve().parents[2] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    kw = sys.argv[1] if len(sys.argv) > 1 else "회계"
    status, body, cache = get_courses(parse_args({"keyword": [kw], "size": ["3"]}))
    print(status, body.get("source"), "총", body.get("total"), "건")
    for c in body.get("courses", []):
        print(" -", c["title"], "|", c["subTitle"], "|", c["traStartDate"])
