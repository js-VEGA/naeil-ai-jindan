"""
01b_probe_codes.py — 215L11(직무데이터사전)과 319L01(공통코드: 훈련)을 공식 요청 표대로 '각 1~2회만' 호출해 응답 형식을 확인한다.
(2026-10-25 사용자 제공 명세 표 기준) 응답 원문은 data/raw/_probe/ 에 저장. 반복 실행하지 않는다(FAQ Q8).

  215L11: authKey, word(필수), limit(선택, 기본 5) → JSON  (키: 직무정보 서비스 키 WORK24_JOB_DATA_KEY)
  319L01: authKey, returnType=XML, outType=1, srchType(05=NCS 대분류 ... 08=NCS 세분류), srchOption1·2 선택 → XML (키: 공통코드 서비스 키 WORK24_COMMON_CODE_KEY)
"""
import json
import sys

import work24
from work24 import Throttle, fetch

th = Throttle()
d = work24.ROOT / "data" / "raw" / "_probe"
d.mkdir(parents=True, exist_ok=True)


def call(label, base, ep, params, keyname):
    key = work24.get_key(keyname)
    if not key:
        print(f"[{label}] {keyname} 없음"); return None
    try:
        body = fetch(base, ep, {"authKey": key, **params}, th)
    except ConnectionError as e:
        print(f"[{label}] 실패: {e}"); return None
    (d / f"{label}.txt").write_text(body, "utf-8")
    print(f"[{label}] {keyname} 응답 {len(body)}자 → data/raw/_probe/{label}.txt")
    return body


b = call("215L11_word", work24.BASE_WK, "callOpenApiSvcInfo215L11.do", {"word": "회계", "limit": 3, "returnType": "JSON"}, work24.KEY_JOBDATA)
if b:
    try:
        j = json.loads(b); print("  JSON 최상위 키:", list(j)[:5], "/ result 타입:", type(j.get("result")).__name__)
    except ValueError:
        print("  JSON 아님. 앞부분:", b[:200].replace("\n", " "))
b = call("319L01_ncs_L", work24.BASE_HR, "callOpenApiSvcInfo319L01.do", {"returnType": "XML", "outType": "1", "srchType": "05"}, work24.KEY_COMMON)
if b:
    import xml.etree.ElementTree as ET
    try:
        r = ET.fromstring(b)
        print("  최상위", r.tag, "/ scn_cnt", r.findtext("scn_cnt"), "/ codeName", r.findtext("codeName"),
              "/ 첫 항목", [(e.findtext("rsltCode"), e.findtext("rsltName")) for e in r.iter("scn_list")][:3])
    except ET.ParseError:
        print("  XML 아님. 앞부분:", b[:200].replace("\n", " "))
