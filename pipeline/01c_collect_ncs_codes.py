"""
01c_collect_ncs_codes.py — 공통코드: 훈련(319L01)에서 NCS 분류 체계(대·중·소·세분류)를 한 번만 받아 저장한다.

공식 명세 표(2026-10-25 사용자 제공)
  authKey, returnType=XML, outType=1(리스트), srchType 05 대분류 / 06 중분류 / 07 소분류 / 08 세분류,
  srchOption1·2 (검색값). 2026-10-26 실측으로 확인한 계층 조회 방식:
    06 + srchOption1=대분류코드                     → 그 대분류의 중분류
    07 + srchOption1=대분류코드                     → 그 대분류의 소분류
    08 + srchOption1=대분류코드 + srchOption2=중분류 2자리 → 그 중분류의 세분류
키: 공통코드 서비스 키(WORK24_COMMON_CODE_KEY). 호출 간격 1.1초, 이어받기 가능(이미 받은 파일은 건너뜀).
출력: data/raw/319L01/*.xml, data/processed/ncs_catalog.json
  {"대분류": [{code,name}], "중분류": {code:{name,parent}}, "소분류": {...}, "세분류": {code:{name,parent}}}
실행: python pipeline/01c_collect_ncs_codes.py          (약 130회, 3분)
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import work24
from work24 import ApiError, Throttle, check_xml, fetch

RAW = work24.ROOT / "data" / "raw" / "319L01"
OUT = work24.ROOT / "data" / "processed" / "ncs_catalog.json"
th = Throttle()
key = work24.get_key(work24.KEY_COMMON)
calls = 0


def get(name: str, **params):
    """파일이 있으면 읽고, 없으면 1번 호출해 저장한다. 반환: [(코드, 이름)]"""
    global calls
    f = RAW / f"{name}.xml"
    if not f.exists():
        body = fetch(work24.BASE_HR, "callOpenApiSvcInfo319L01.do", {"authKey": key, "returnType": "XML", "outType": "1", **params}, th)
        check_xml(body)
        RAW.mkdir(parents=True, exist_ok=True)
        f.write_text(body, "utf-8")
        calls += 1
    root = ET.fromstring(f.read_text("utf-8"))
    return [((e.findtext("rsltCode") or "").strip(), (e.findtext("rsltName") or "").strip()) for e in root.iter("scn_list")]


def main():
    if not key:
        raise SystemExit("WORK24_COMMON_CODE_KEY 가 없다")
    big = get("L1", srchType="05")
    mid, small, detail = {}, {}, {}
    for code, nm in big:
        for c, n in get(f"L2_{code}", srchType="06", srchOption1=code):
            mid[c] = {"name": n, "parent": code}
        for c, n in get(f"L3_{code}", srchType="07", srchOption1=code):
            small[c] = {"name": n, "parent": c[:4]}
    for c, m in mid.items():
        big_code, mid2 = m["parent"], c[2:4]
        for c8, n8 in get(f"L4_{c}", srchType="08", srchOption1=big_code, srchOption2=mid2):
            detail[c8] = {"name": n8, "parent": c8[:6]}
    cat = {"대분류": [{"code": c, "name": n} for c, n in big], "중분류": mid, "소분류": small, "세분류": detail}
    OUT.write_text(json.dumps(cat, ensure_ascii=False, indent=1), "utf-8")
    print(f"대분류 {len(big)}, 중분류 {len(mid)}, 소분류 {len(small)}, 세분류 {len(detail)} (이번 호출 {calls}회) → {OUT.relative_to(work24.ROOT)}")


if __name__ == "__main__":
    main()
