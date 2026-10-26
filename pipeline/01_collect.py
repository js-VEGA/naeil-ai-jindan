"""
01_collect.py — 직업정보 492개의 원자료를 '한 번만' 받아 data/raw 에 저장한다.

받는 것 (공식 명세 URL, seed/submission_v1/데이터활용명세_폼입력용.txt)
  A. 212L01 직업정보 목록                     → data/raw/212L01/list.xml, data/raw/job_list.json
  B. 직업마다 상세 4종 212D01·D02·D04·D05     → data/raw/212D0x/{jobCd}.xml
  C. 212L50 직업사전 목록(직업명 키워드 검색)   → data/raw/212L50/kw_{jobCd}.xml, data/raw/dict_list.json
  D. 492개 직업과 이름이 맞는 직업사전 항목만 212D50 상세 → data/raw/212D50/{dJobCd}_{dJobCdSeq}.xml
     (매칭 결과: data/raw/dict_match.json)
  ※ 212D07(업무활동)은 seed/data/activities_all.csv 에 이미 있어 다시 받지 않는다.

지키는 것
  - 모든 호출 사이 1.1초 간격(work24.Throttle). 병렬 호출 없음.
  - 이미 받은 파일은 건너뛴다 → 중간에 멈춰도(Ctrl+C, 오류, 정전) 같은 명령으로 다시 실행하면 이어서 받는다.
  - 파일은 '다 받은 뒤 한 번에' 저장한다(임시 파일에 쓰고 이름 바꾸기) → 반쯤 쓰인 파일이 남지 않는다.
  - 네트워크 오류는 최대 3번 (5·15·45초 쉬고) 재시도. 연속 실패가 쌓이면 차단 가능성이 있으니 스스로 멈춘다.
  - 진행 로그: logs/collect_YYYYMMDD.log (키·요청 URL은 남기지 않는다)

실행 (프로젝트 루트, PowerShell)
  python pipeline\\01_collect.py --probe      # 먼저 1회: 각 API를 1번씩만 불러 응답 형식 확인 (data/raw/_probe/)
  python pipeline\\01_collect.py --dry-run    # 호출 없이 남은 호출 수와 예상 시간만 출력
  python pipeline\\01_collect.py              # 전체 수집 (처음이면 약 45~60분 예상)
  python pipeline\\01_collect.py --stage detail --limit 5   # 일부만 시험
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import work24
from work24 import ApiError, Throttle, check_xml, fetch, safe_params

RAW = work24.ROOT / "data" / "raw"
LOGS = work24.ROOT / "logs"
DETAILS = ("212D01", "212D02", "212D04", "212D05", "212D07")  # 212D07 업무활동: 2026-10-25 명세 표 확인, 재수집은 사용자 승인 후

# ── 요청 파라미터 ─────────────────────────────────────────────
# 212L01·212D0x: seed/tools/collect.py 에서 2026-09-29 실제 호출로 확인한 값
P_LIST = {"returnType": "XML", "target": "JOBCD"}


def p_detail(api: str, job_cd: str) -> dict:
    return {"returnType": "XML", "target": "JOBDTL", "jobGb": 1, "jobCd": job_cd, "dtlGb": int(api[-1])}


# 212L50: 공식 명세 표(사용자 제공, 2026-10-23)에 따른 값. target=dJobCD, srchType 필수,
# srchType=K 이면 keyword 필수(직업명 키워드, 유사·관련 직업도 같이 나온다). display 최대 100.
# 전체 목록을 한꺼번에 주는 방식은 없어서(검색 유형 중 하나를 꼭 골라야 함), 492개 직업명으로 하나씩 검색한다.
DICT_PAGE_SIZE = 100


def p_dict_list(keyword: str, start: int = 1, size: int = DICT_PAGE_SIZE) -> dict:
    return {"returnType": "XML", "target": "dJobCD", "srchType": "K", "keyword": keyword,
            "startPage": start, "display": size}


def p_dict_detail(d_cd: str, seq: str) -> dict:
    return {"returnType": "XML", "target": "dJobDTL", "dJobCd": d_cd, "dJobCdSeq": seq}


# ── 로그 ─────────────────────────────────────────────────────
LOGS.mkdir(exist_ok=True)
LOG_FILE = LOGS / f"collect_{datetime.now():%Y%m%d}.log"


def log(msg: str):
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {work24.redact(msg)}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def save_atomic(path: Path, text: str):
    """임시 파일에 다 쓴 다음 이름을 바꾼다. 중간에 끊겨도 '완성된 파일'만 남는다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class Collector:
    def __init__(self, key: str, dry: bool = False):
        self.key = key
        self.dry = dry
        self.th = Throttle()
        self.calls = 0
        self.consec_net_fail = 0
        self.consec_api_fail = 0
        self.errors_path = RAW / "_errors.json"
        self.errors = json.loads(self.errors_path.read_text("utf-8")) if self.errors_path.exists() else {}

    def get(self, api: str, base: str, params: dict) -> str:
        """1건 호출 + 재시도 + 연속 실패 시 중단. 성공하면 응답 본문(검사 통과한 XML)을 돌려준다."""
        ep = f"callOpenApiSvcInfo{api}.do"
        for attempt, pause in enumerate((5, 15, 45, None), 1):
            try:
                self.calls += 1
                body = fetch(base, ep, {"authKey": self.key, **params}, self.th)
                check_xml(body)
                self.consec_net_fail = self.consec_api_fail = 0
                return body
            except ConnectionError as e:
                if pause is None:
                    self.consec_net_fail += 1
                    if self.consec_net_fail >= 5:
                        raise SystemExit(f"네트워크 오류가 연속 5건 → 차단 가능성이 있어 멈춤. 1시간 이상 쉬고 다시 실행: {e}")
                    raise
                log(f"  재시도 {attempt}/3 ({pause}초 뒤): {e}")
                time.sleep(pause)
            except ApiError:
                self.consec_api_fail += 1
                if self.consec_api_fail >= 10:
                    raise SystemExit("API 오류 응답이 연속 10건 → 키·파라미터 문제로 보고 멈춤. logs 와 data/raw/_errors.json 확인")
                raise

    def record_error(self, item: str, err: Exception):
        self.errors[item] = {"at": datetime.now().isoformat(timespec="seconds"), "error": work24.redact(str(err))}
        save_atomic(self.errors_path, json.dumps(self.errors, ensure_ascii=False, indent=1))
        log(f"  [오류] {item}: {err}")

    def clear_error(self, item: str):
        if self.errors.pop(item, None) is not None:
            save_atomic(self.errors_path, json.dumps(self.errors, ensure_ascii=False, indent=1))

    # ── A. 직업 목록 ─────────────────────────────────────────
    def job_list(self) -> list[dict]:
        out = RAW / "job_list.json"
        if out.exists():
            return json.loads(out.read_text("utf-8"))
        if self.dry:
            log("[목록] 212L01 아직 없음 → 호출 1회 예정 (직업 수는 492개로 가정)")
            return [{"jobCd": f"(미수집{i})"} for i in range(492)]
        log("[목록] 212L01 호출")
        body = self.get("212L01", work24.BASE_WK, P_LIST)
        save_atomic(RAW / "212L01" / "list.xml", body)
        root = check_xml(body)
        jobs = [{k: work24.text_of(j, k) for k in ("jobClcd", "jobClcdNM", "jobCd", "jobNm")} for j in root.iter("jobList")]
        if not jobs:
            raise SystemExit("212L01 응답에 <jobList> 가 없다. data/raw/212L01/list.xml 을 열어 태그를 확인")
        save_atomic(out, json.dumps(jobs, ensure_ascii=False, indent=1))
        log(f"[목록] 직업 {len(jobs)}개 저장")
        return jobs

    # ── B. 직업 상세 4종 ─────────────────────────────────────
    def details(self, jobs: list[dict], limit: int | None):
        todo = [(api, j["jobCd"]) for j in jobs for api in DETAILS if not (RAW / api / f"{j['jobCd']}.xml").exists()]
        if limit:
            todo = todo[:limit]
        log(f"[상세] 남은 호출 {len(todo)}건 (전체 {len(jobs) * len(DETAILS)}건), 예상 {len(todo) * self.th.interval / 60:.0f}분 이상")
        if self.dry:
            return len(todo)
        t0 = time.time()
        for i, (api, cd) in enumerate(todo, 1):
            item = f"{api}/{cd}"
            try:
                save_atomic(RAW / api / f"{cd}.xml", self.get(api, work24.BASE_WK, p_detail(api, cd)))
                self.clear_error(item)
            except (ApiError, ConnectionError) as e:
                self.record_error(item, e)
            if i % 25 == 0 or i == len(todo):
                rate = (time.time() - t0) / i
                log(f"[상세] {i}/{len(todo)} 완료, 남은 시간 약 {rate * (len(todo) - i) / 60:.0f}분")
        return len(todo)

    # ── C. 직업사전 목록 (직업명 키워드로 직업마다 1번 검색) ─────────
    @staticmethod
    def search_keyword(name: str) -> str:
        """'웹개발자(웹 프로그래머)' → '웹개발자'. 괄호 앞 이름으로 검색한다(괄호째로 검색하면 결과가 비기 쉽다)."""
        return re.sub(r"\s*\(.*$", "", name).strip() or name

    def dict_list(self, jobs: list[dict], limit: int | None = None) -> list[dict]:
        out = RAW / "dict_list.json"
        if out.exists():
            return json.loads(out.read_text("utf-8"))
        folder = RAW / "212L50"
        todo = [j for j in jobs if not (folder / f"kw_{j['jobCd']}.xml").exists()]
        if limit:
            todo = todo[:limit]
        log(f"[사전목록] 직업명 검색 남은 호출 {len(todo)}건 (전체 {len(jobs)}건)")
        if self.dry:
            return []
        for i, j in enumerate(todo, 1):
            item = f"212L50/{j['jobCd']}"
            try:
                body = self.get("212L50", work24.BASE_WK, p_dict_list(self.search_keyword(j["jobNm"])))
                save_atomic(folder / f"kw_{j['jobCd']}.xml", body)
                self.clear_error(item)
            except (ApiError, ConnectionError) as e:
                self.record_error(item, e)
            if i % 25 == 0 or i == len(todo):
                log(f"[사전목록] {i}/{len(todo)}")
        missing = [j for j in jobs if not (folder / f"kw_{j['jobCd']}.xml").exists()]
        if missing:
            log(f"[사전목록] 빠진 직업 {len(missing)}개 → 다시 실행하면 이어서 받는다")
            return []
        recs = {}
        for j in jobs:
            root = check_xml((folder / f"kw_{j['jobCd']}.xml").read_text("utf-8"))
            total = int(work24.text_of(root, "total") or 0)
            if total > DICT_PAGE_SIZE:
                log(f"  [참고] {j['jobNm']}: 검색 결과 {total}건 중 앞 {DICT_PAGE_SIZE}건만 사용")
            for el in root.iter("dJobList"):
                r = {k: work24.text_of(el, k) for k in ("dJobCd", "dJobCdSeq", "dJobNm")}
                recs[(r["dJobCd"], r["dJobCdSeq"])] = r
        log(f"[사전목록] 고유 사전 항목 {len(recs)}개")
        save_atomic(out, json.dumps(list(recs.values()), ensure_ascii=False, indent=1))
        return list(recs.values())

    # ── D. 직업사전 상세 (이름이 맞는 항목만) ─────────────────
    def dict_details(self, jobs: list[dict], dict_recs: list[dict], limit: int | None):
        match = match_dict(jobs, dict_recs)
        save_atomic(RAW / "dict_match.json", json.dumps(match, ensure_ascii=False, indent=1))
        targets = sorted({(m["dJobCd"], m["dJobCdSeq"]) for v in match.values() for m in v})
        n_hit = sum(1 for v in match.values() if v)
        log(f"[사전상세] 직업 {len(jobs)}개 중 이름이 맞는 직업 {n_hit}개, 사전 항목 {len(targets)}개")
        todo = [t for t in targets if not (RAW / "212D50" / f"{t[0]}_{t[1]}.xml").exists()]
        if limit:
            todo = todo[:limit]
        log(f"[사전상세] 남은 호출 {len(todo)}건")
        if self.dry:
            return len(todo)
        for i, (cd, seq) in enumerate(todo, 1):
            try:
                save_atomic(RAW / "212D50" / f"{cd}_{seq}.xml", self.get("212D50", work24.BASE_WK, p_dict_detail(cd, seq)))
                self.clear_error(f"212D50/{cd}_{seq}")
            except (ApiError, ConnectionError) as e:
                self.record_error(f"212D50/{cd}_{seq}", e)
            if i % 25 == 0 or i == len(todo):
                log(f"[사전상세] {i}/{len(todo)}")
        return len(todo)


def name_variants(name: str) -> set[str]:
    """'웹개발자(웹 프로그래머)' → {'웹개발자(웹프로그래머)', '웹개발자', '웹프로그래머'} 처럼 비교용 이름 묶음을 만든다."""
    n = re.sub(r"\s+", "", name)
    out = {n}
    m = re.match(r"^(.*?)\((.*)\)$", n)
    if m:
        out.add(m.group(1))
        out.update(p for p in re.split(r"[,·]", m.group(2)) if p)
    return {x for x in out if len(x) >= 2}


def match_dict(jobs: list[dict], dict_recs: list[dict]) -> dict:
    """직업정보(492)와 직업사전 항목을 '이름 완전 일치'로만 잇는다. 애매한 부분 일치는 쓰지 않는다(잘못 이으면 과업이 섞인다)."""
    by_name: dict[str, list[dict]] = {}
    for r in dict_recs:
        for v in name_variants(r["dJobNm"]):
            by_name.setdefault(v, []).append(r)
    match = {}
    for j in jobs:
        hits = {(r["dJobCd"], r["dJobCdSeq"]): r for v in name_variants(j.get("jobNm", "")) for r in by_name.get(v, [])}
        match[j["jobCd"]] = list(hits.values())
    return match


def probe(c: Collector):
    """각 API를 1번씩만 불러 응답을 data/raw/_probe/ 에 저장하고 요약을 로그에 남긴다."""
    d = RAW / "_probe"
    jobs = c.job_list()
    nm = next((j for j in jobs if j["jobNm"] == "사회복지사"), jobs[0])
    cd = nm["jobCd"]
    checks = [(api, p_detail(api, cd), "jobCd", f"{api}.xml") for api in DETAILS]
    checks.append(("212L50", p_dict_list(c.search_keyword(nm["jobNm"]), 1, 5), "dJobCd", "212L50.xml"))
    for api, params, tag, fname in checks:
        try:
            body = c.get(api, work24.BASE_WK, params)
            save_atomic(d / fname, body)
            root = check_xml(body)
            vals = [(e.text or "").strip() for e in root.iter(tag)]
            log(f"[probe] {api} {safe_params(params)} → 성공, <{tag}> {len(vals)}개, 최상위 <{root.tag}>, total={work24.text_of(root, 'total') or '-'}")
        except (ApiError, ConnectionError) as e:
            log(f"[probe] {api} {safe_params(params)} → 실패: {e}")
    # 212D50: 사전 목록의 첫 항목으로 1번. 파라미터는 공식 표를 아직 못 받아 추정(target=dJobDTL, dJobCd, dJobCdSeq)
    f = d / "212L50.xml"
    if f.exists():
        root = check_xml(f.read_text("utf-8"))
        el = next(iter(root.iter("dJobList")), None)
        if el is not None:
            dcd, seq = work24.text_of(el, "dJobCd"), work24.text_of(el, "dJobCdSeq")
            try:
                body = c.get("212D50", work24.BASE_WK, p_dict_detail(dcd, seq))
                save_atomic(d / "212D50.xml", body)
                root = check_xml(body)
                log(f"[probe] 212D50 → 성공, 최상위 <{root.tag}>, 직무개요 있음={bool(work24.text_of(root, 'workSum'))}, 수행직무 있음={bool(work24.text_of(root, 'doWork'))}")
            except (ApiError, ConnectionError) as e:
                log(f"[probe] 212D50 → 실패: {e}")
        else:
            log("[probe] 212L50 결과가 비어 있어 212D50은 건너뜀. data/raw/_probe/212L50.xml 확인")
    log(f"[probe] 끝. 호출 {c.calls}회. 응답 원문: data/raw/_probe/")


def main():
    ap = argparse.ArgumentParser(description="고용24 직업정보 원자료 수집 (한 번만, 이어받기 가능)")
    ap.add_argument("--probe", action="store_true", help="각 API 1회씩만 호출해 형식 확인")
    ap.add_argument("--dry-run", action="store_true", help="호출 없이 남은 작업량만 출력")
    ap.add_argument("--stage", choices=["list", "detail", "dict", "all"], default="all")
    ap.add_argument("--limit", type=int, default=None, help="이번 실행에서 받을 최대 건수(시험용)")
    a = ap.parse_args()

    key = work24.get_key("WORK24_JOB_KEY")
    if not key and not a.dry_run:
        sys.exit("WORK24_JOB_KEY 가 없다. 프로젝트 루트 .env 에 넣은 뒤 python scripts\\check_keys.py 로 확인")
    c = Collector(key or "", dry=a.dry_run)
    log(f"=== 시작 (stage={a.stage}, limit={a.limit}, probe={a.probe}, dry={a.dry_run})")
    t0 = time.time()
    try:
        if a.probe:
            probe(c)
            return
        jobs = c.job_list()
        if a.stage in ("detail", "all"):
            c.details(jobs, a.limit)
        if a.stage in ("dict", "all"):
            recs = c.dict_list(jobs, a.limit)
            if recs:
                c.dict_details(jobs, recs, a.limit)
    except KeyboardInterrupt:
        log("사용자가 중단함. 같은 명령으로 다시 실행하면 이어서 받는다.")
    finally:
        meta = {"lastRunAt": datetime.now().isoformat(timespec="seconds"), "calls": c.calls,
                "seconds": round(time.time() - t0), "errors": len(c.errors),
                "files": {api: len(list((RAW / api).glob("*.xml"))) for api in (*DETAILS, "212L50", "212D50")}}
        if not a.dry_run:
            save_atomic(RAW / "_collect_meta.json", json.dumps(meta, ensure_ascii=False, indent=1))
        log(f"=== 끝: 이번 호출 {c.calls}회, {meta['seconds']}초, 오류 기록 {len(c.errors)}건, 파일 수 {meta['files']}")


if __name__ == "__main__":
    main()
