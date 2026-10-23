"""
대조 조회: '과업→NCS 연결'이 단순 키워드 검색보다 나은지 재보기 위한 훈련과정 조회 (고용24 OpenAPI 310L01)

실행 전 (인증키를 코드에 쓰지 말 것):
  Windows:   set WORK24_TRAIN_KEY=<국민내일배움카드 훈련과정 인증키>
  Mac/Linux: export WORK24_TRAIN_KEY=<국민내일배움카드 훈련과정 인증키>
실행:  python control_check.py

하는 일
  A. NCS 세분류 02020302(사무행정) + 과정명 'AI'        <- 기획안의 147건 조건
  B. 키워드만: 과정명 'AI 문서작성'                     <- 대조
  C. 키워드만: 과정명 '문서작성'                         <- 대조(참고)
  각 조건의 총건수(scn_cnt)를 출력하고, 상위 N건(기본 100)의 고유 과정(trprId) 수를 세어
  control_A.csv / control_B.csv 로 저장한다. CSV의 'relevant' 열은 사람이 Y/N으로 채운다
  (사회복지사의 문서 업무 AI 활용에 쓸 만한 과정인가). 채운 뒤 Y 비율을 A와 B에서 비교한다.

주의
  - 파라미터 이름은 공식 명세(310L01) 기준이다. 응답 구조가 다르면 '응답 원문을 확인하세요'가 뜨니
    raw_*.xml 을 열어 태그 이름을 확인하고 알려 달라.
  - 호출은 조건당 몇 번뿐이다(IP 차단 방지: 공식 FAQ Q8). 반복 실행하지 말 것.
  - 개강일 범위(2026-10-01~12-31)는 기획안의 조회 예시와 같다. 날짜가 지나 건수가 달라지면 그 날짜를 같이 적는다.
"""
import csv
import os
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from urllib.request import urlopen

KEY = os.environ.get("WORK24_TRAIN_KEY")
BASE = "https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo310L01.do"
ST, END = "20261001", "20261231"
TOP_N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
PAGE = 100  # 한 번에 받는 건수(명세 허용 범위 안에서 조정)


def call(extra, page=1, size=PAGE):
    p = {"authKey": KEY, "returnType": "XML", "outType": "1", "pageNum": page, "pageSize": size,
         "srchTraStDt": ST, "srchTraEndDt": END, "sort": "ASC", "sortCol": "2"}
    p.update(extra)
    with urlopen(f"{BASE}?{urlencode(p)}", timeout=30) as r:
        return r.read().decode("utf-8")


def parse(body):
    root = ET.fromstring(body)
    total = None
    for el in root.iter():
        if el.tag == "scn_cnt" and (el.text or "").strip().isdigit():
            total = int(el.text.strip()); break
    recs = []
    for el in root.iter():
        kids = {c.tag: (c.text or "").strip() for c in el}
        if "trprId" in kids:
            recs.append(kids)
    return total, recs


def run(label, extra, fname):
    body = call(extra)
    open(f"raw_{label}.xml", "w", encoding="utf-8").write(body)
    total, recs = parse(body)
    if total is None:
        print(f"[{label}] 응답 원문을 확인하세요(raw_{label}.xml). 총건수 태그를 못 찾음")
        return None
    got = list(recs)
    page = 1
    while len(got) < min(TOP_N, total) and recs:
        page += 1
        time.sleep(1.0)
        _, recs = parse(call(extra, page))
        got += recs
    got = got[:TOP_N]
    uniq = {r["trprId"] for r in got}
    print(f"[{label}] 총건수(회차 포함) {total:,} | 받은 {len(got)}건 중 고유 과정(trprId) {len(uniq)}개")
    with open(fname, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trprId", "trprDegr", "title", "ncsCd", "traStartDate", "relevant(Y/N, 사람이 채움)"])
        for r in got:
            w.writerow([r.get("trprId"), r.get("trprDegr"), r.get("title"), r.get("ncsCd"), r.get("traStartDate"), ""])
    return total


if __name__ == "__main__":
    if not KEY:
        sys.exit("환경변수 WORK24_TRAIN_KEY 가 없다. 인증키는 코드에 쓰지 말고 환경변수로 넣는다.")
    print(f"개강일 {ST}~{END}, 상위 {TOP_N}건 기준")
    run("A_ncs_AI", {"srchNcs4": "02020302", "srchTraProcessNm": "AI"}, "control_A.csv")
    time.sleep(1.5)
    run("B_kw_AI문서작성", {"srchTraProcessNm": "AI 문서작성"}, "control_B.csv")
    time.sleep(1.5)
    run("C_kw_문서작성", {"srchTraProcessNm": "문서작성"}, "control_C.csv")
    print("\n다음: control_A.csv, control_B.csv의 relevant 열을 Y/N으로 채우고 Y 비율을 비교한다.")
    print("기획안에는 '결과'를 있는 그대로 쓴다(NCS 경로가 낫지 않아도 그렇게 쓰면 정직한 한계가 된다).")
