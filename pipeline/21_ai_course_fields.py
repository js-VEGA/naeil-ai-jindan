"""
21_ai_course_fields.py — 노출 과업을 'AI 활용 과정이 실제로 있는 NCS 세분류'로 잇는다(기획안 3.3의 핵심 연결).

왜: 기획안의 차별점은 "직업 분야로 찾으면 AI 과정 0건이지만, 노출 과업을 NCS로 옮기면 후보가 보인다"이다(사회복지사 → 사무행정).
    그런데 18 의 능력단위 연결은 직업 자기 분야 안에서만 고르므로 사회복지사의 보고서 과업이 사회복지 NCS에 붙어 AI 과정이 0개로 나왔다.
    AI 활용 훈련은 직업 분야가 아니라 '그 일의 성격'(문서, 회계, 데이터)으로 찾아야 한다.
무엇: ① --collect: 고용24 310L01 에서 과정명에 AI 가 든 90일 안 개강 과정을 1번 훑어 세분류별 과정 수를 센다(호출 간격 1.2초, 저장 후 재사용).
      ② --yes: 직업마다 노출 과업을 주고, AI 과정이 있는 세분류 중 맞는 것을 최대 2개 고른다(직업당 1회 호출). 후보 밖 코드는 버린다.
출력: ai_course_fields.json(세분류별 과정 수), ai_fields_raw.jsonl(이어하기), ai_fields.json {jobCd: [{code, name, tasks[]}]}, run_meta.json 기록
실행: python pipeline/21_ai_course_fields.py --collect
      python pipeline/21_ai_course_fields.py --yes --only 사회복지사,회계사무원   # 일부 시험
      python pipeline/21_ai_course_fields.py --yes
"""
import argparse
import csv
import json
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import ennoia
import work24

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
FIELDS = PROC / "ai_course_fields.json"
RAW = PROC / "ai_fields_raw.jsonl"
URL = "https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo310L01.do"
GAP = 1.2  # 고용24 호출 간격(초). 이상 트래픽 차단을 피한다
MAX_PAGES = 80
MIN_COURSES = 3  # 과정이 2개 이하인 세분류는 후보에서 뺀다(글자만 일치한 경우가 많다)


def collect():
    today = date.today()
    key = work24.get_key(work24.KEY_CARD)
    seen, total = {}, None
    for page in range(1, MAX_PAGES + 1):
        q = {"authKey": key, "returnType": "XML", "outType": "1", "pageNum": page, "pageSize": 100, "srchTraProcessNm": "AI",
             "srchTraStDt": today.strftime("%Y%m%d"), "srchTraEndDt": (today + timedelta(days=90)).strftime("%Y%m%d"), "sort": "ASC", "sortCol": "2"}
        with urlopen(Request(f"{URL}?{urlencode(q)}", headers={"User-Agent": "naeil-ai-jindan/0.1"}), timeout=20) as r:
            root = ET.fromstring(r.read().decode("utf-8", errors="replace"))
        if total is None:
            total = next((int(e.text) for e in root.iter("scn_cnt") if (e.text or "").strip().isdigit()), 0)
        rows = [{c.tag: (c.text or "").strip() for c in el} for el in root.iter() if el.find("trprId") is not None]
        for x in rows:
            seen[(x["trprId"], x.get("trprDegr", ""))] = x
        print(f"  {page}쪽 누적 {len(seen)}/{total}", flush=True)
        if not rows or len(seen) >= total:
            break
        time.sleep(GAP)
    cat = json.loads((PROC / "ncs_catalog.json").read_text("utf-8"))["세분류"]
    by = defaultdict(set)
    for x in seen.values():
        code = (x.get("ncsCd") or "")[:8]
        if len(code) == 8:
            by[code].add(x["trprId"])
    fields = {c: {"name": cat[c]["name"], "courses": len(v)} for c, v in by.items() if c in cat}
    FIELDS.write_text(json.dumps({"at": today.isoformat(), "rows": len(seen), "total": total, "fields": fields}, ensure_ascii=False), "utf-8")
    print(f"끝: 회차 {len(seen)}/{total}, 세분류 {len(fields)}개, 과정 {sum(f['courses'] for f in fields.values())}개")


def build_prompt(job, tasks, fields):
    tl = "\n".join(f"{i + 1:02d}. {t}" for i, t in enumerate(tasks))
    fl = "\n".join(f"- {c} {f['name']}" for c, f in fields)
    return f"""직업 '{job}'에서 아래 과업은 AI를 활용해 시간을 줄일 수 있다고 판정됐다.
이 사람이 그 과업에 AI를 쓰는 법을 배우려면 어떤 NCS 세분류의 'AI 활용 과정'을 들으면 좋은지 고른다.
직업 이름이 아니라 그 과업의 일 성격으로 고른다. 그 일과 무관한 세분류는 고르지 않는다.
보고서·공문·기록·서류 같은 문서 업무는 '사무행정'이 가장 먼저 맞는다. 인사·총무는 채용, 급여, 자산 관리 일일 때만 고른다.
자료 집계·분석은 '빅데이터분석', 홍보물·문안은 '광고콘텐츠제작'이나 'PR', 코딩은 '응용SW엔지니어링'처럼 일이 같은 분야로 고른다.
맞는 것이 없으면 빈 목록을 낸다. 최대 2개이고, 각각 어떤 과업과 이어지는지 과업 번호를 적는다.

[과업]
{tl}

[AI 과정이 있는 NCS 세분류]
{fl}

JSON 한 개로만 답한다(설명·코드 울타리 없이):
{{"picks": [{{"code": "세분류코드8자리", "tasks": ["01"]}}]}}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--collect", action="store_true")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    if a.collect:
        return collect()
    data = json.loads(FIELDS.read_text("utf-8"))
    fields = sorted(((c, f) for c, f in data["fields"].items() if f["courses"] >= MIN_COURSES), key=lambda x: -x[1]["courses"])
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    short = json.loads((PROC / "short_titles.json").read_text("utf-8"))
    tasks = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if scored.get(r["task_id"], {}).get("label") in ("E1", "E2"):
            tasks[r["jobCd"]].append(r)
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    done = {json.loads(l)["jobCd"] for l in RAW.read_text("utf-8").splitlines() if l.strip()} if RAW.exists() else set()
    todo = [cd for cd, ts in tasks.items() if cd not in done and (not only or ts[0]["jobNm"] in only)]
    print(f"노출 과업이 있는 직업 {len(tasks)}개, 이번 대상 {len(todo)}개, 후보 세분류 {len(fields)}개, 예상 비용 약 ${len(todo) * 0.012:.1f}(호출당 0.012 가정, 추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return
    valid = {c for c, _ in fields}

    def work(cd):
        ts = tasks[cd]
        names = [short.get(t["task_id"]) or t["task"][:40] for t in ts]
        try:
            r = ennoia.chat(build_prompt(ts[0]["jobNm"], names, fields))
            picks = []
            for p in ennoia.parse_json(r["text"]).get("picks", [])[:2]:
                if p.get("code") in valid:
                    idx = [int(x) - 1 for x in p.get("tasks", []) if str(x).isdigit() and 0 < int(x) <= len(names)]
                    if idx:
                        picks.append({"code": p["code"], "name": data["fields"][p["code"]]["name"], "tasks": [names[i] for i in idx]})
            return cd, picks, r["model"], None
        except Exception as e:  # 한 직업의 실패가 전체를 막지 않게
            return cd, None, "", f"{type(e).__name__}: {e}"

    models, n_err = Counter(), 0
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex, open(RAW, "a", encoding="utf-8") as f:
        for cd, picks, model, err in ex.map(work, todo):
            if err:
                n_err += 1
                print("  오류", cd, err[:80], flush=True)
                continue
            models[model] += 1
            f.write(json.dumps({"jobCd": cd, "picks": picks}, ensure_ascii=False) + "\n")
            f.flush()
    out = {}
    for l in RAW.read_text("utf-8").splitlines():
        if l.strip():
            d = json.loads(l)
            if d["picks"]:
                out[d["jobCd"]] = d["picks"]
    (PROC / "ai_fields.json").write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    print(f"끝: {round(time.time() - t0)}초, 오류 {n_err} / 이어진 직업 {len(out)}/{len(tasks)}개")
    if models:
        meta_f = ROOT / "data" / "run_meta.json"
        meta = json.loads(meta_f.read_text("utf-8"))
        meta["runs"].append({"name": "ai_course_fields", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                             "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": dict(models),
                             "jobs": len(todo), "errors": n_err, "only": a.only, "fieldsAt": data["at"]})
        meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
