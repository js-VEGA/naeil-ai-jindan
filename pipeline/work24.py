"""
고용24 OpenAPI 공통 모듈 (pipeline/ 과 scripts/ 가 같이 쓴다)

왜 따로 두나:
- 키를 읽는 곳, 호출 간격을 지키는 곳, 키를 가리는(redact) 곳을 한 군데로 모아야
  실수로 키가 로그·출력에 새는 일을 막기 쉽다.

규칙 (CLAUDE.md 절대 규칙 1·4)
- 키는 .env 또는 환경변수에서만 읽는다. 값을 print/log 하지 않는다.
- 요청 URL에는 키가 들어가므로 URL 자체를 출력하지 않는다. 로그에는 '엔드포인트 + 키를 뺀 파라미터'만 남긴다.
- 모든 호출 사이에 MIN_INTERVAL초 이상 간격을 둔다(공식 FAQ Q8: 비정상 빈도 호출은 IP 차단).
"""
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent  # 프로젝트 루트
# 고용24 훈련과정 키는 API 종류별로 따로 발급되어 3개다(.env 이름과 같아야 한다)
KEY_JOB = "WORK24_JOB_KEY"                                    # 직업정보 212x
KEY_CARD = "WORK24_TOMORROW_LEARNING_CARD_TRAIN_KEY"          # 내일배움카드 훈련과정 310L01
KEY_EMPLOYER = "WORK24_EMPLOYER_TRAIN_KEY"                    # 사업주훈련 311L01
KEY_WBL = "WORK24_WORK_BASED_LEARNING_TRAIN_KEY"              # 일학습병행(명세 12종에는 없음, 보관만)
KEY_COMMON = "WORK24_COMMON_CODE_KEY"                         # 공통코드 319L01 (서비스별로 키가 따로 발급된다: 2026-10-26 신청 목록 확인)
KEY_JOBDATA = "WORK24_JOB_DATA_KEY"                           # 직무정보(직무데이터사전 215L11)
KEY_ENNOIA = "ENNOIA_API_KEY"
KEY_NAMES = (KEY_JOB, KEY_CARD, KEY_EMPLOYER, KEY_WBL, KEY_COMMON, KEY_JOBDATA, KEY_ENNOIA)

# 공식 명세의 요청 URL (seed/submission_v1/데이터활용명세_폼입력용.txt 와 같아야 한다)
BASE_WK = "https://www.work24.go.kr/cm/openApi/call/wk"
BASE_HR = "https://www.work24.go.kr/cm/openApi/call/hr"

MIN_INTERVAL = 1.1  # 초. 1초 '이상'을 확실히 지키려고 약간 여유를 둔다.


def load_env(path: Path = ROOT / ".env") -> None:
    """ .env 파일을 읽어 os.environ 에 넣는다(이미 있는 값은 덮어쓰지 않음).
    python-dotenv 같은 외부 패키지 없이 'KEY=VALUE' 줄만 해석한다. 값은 어디에도 출력하지 않는다."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def get_key(name: str) -> str | None:
    load_env()
    v = os.environ.get(name, "").strip()
    return v or None


def redact(text: str) -> str:
    """문자열 안에 들어 있는 키 값을 모두 '***' 로 바꾼다. 예외 메시지를 출력하기 전에 반드시 거친다."""
    for n in KEY_NAMES:
        v = os.environ.get(n)
        if v and len(v) >= 4:
            text = text.replace(v, "***")
    return text


def safe_params(params: dict) -> dict:
    """로그용: authKey 를 뺀 파라미터"""
    return {k: v for k, v in params.items() if k.lower() != "authkey"}


class ApiError(RuntimeError):
    """API가 '오류' 응답을 돌려준 경우(키 오류, 파라미터 오류 등). 재시도해도 소용없는 오류."""


class Throttle:
    """호출 간격 지킴이. 프로그램 전체에서 하나만 만들어 모든 호출 앞에 wait() 를 부른다."""

    def __init__(self, interval: float = MIN_INTERVAL):
        self.interval = interval
        self.last = 0.0

    def wait(self):
        gap = time.monotonic() - self.last
        if gap < self.interval:
            time.sleep(self.interval - gap)
        self.last = time.monotonic()


def fetch(base: str, endpoint: str, params: dict, throttle: Throttle, timeout: int = 30) -> str:
    """한 번 호출해 응답 본문(문자열)을 돌려준다. 네트워크 오류는 그대로 올려 보내고,
    호출부(수집 스크립트)가 재시도 여부를 정한다. 예외 메시지에는 키가 들어가지 않게 가린다."""
    throttle.wait()
    url = f"{base}/{endpoint}?{urlencode(params)}"
    req = Request(url, headers={"User-Agent": "naeil-ai-jindan/0.1 (hackathon; contact via repo)"})
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        raise ConnectionError(redact(f"HTTP {e.code} ({endpoint})")) from None
    except URLError as e:
        raise ConnectionError(redact(f"네트워크 오류 ({endpoint}): {e.reason}")) from None


def check_xml(body: str) -> ET.Element:
    """XML 을 해석하고, 고용24 오류 응답이면 ApiError 를 낸다.
    오류 형식: <GO24><error>메시지</error></GO24> (seed/tools/collect.py 에서 확인한 형식)"""
    head = body.lstrip()[:200].lower()
    if head.startswith("<!doctype html") or head.startswith("<html"):
        # XML 대신 HTML 이 오면 차단·점검 페이지일 가능성이 크다 → 즉시 멈추는 쪽이 안전
        raise ApiError("XML 대신 HTML 응답(점검 또는 차단 페이지일 수 있음)")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise ApiError(f"XML 해석 실패: {e}") from None
    err = root.find("error")
    if err is None:
        err = root.find("e")
    if err is not None and (err.text or "").strip():
        raise ApiError(redact(f"API 오류 응답: {(err.text or '').strip()[:200]}"))
    return root


def text_of(el: ET.Element | None, tag: str) -> str:
    return ((el.findtext(tag) if el is not None else "") or "").strip()
