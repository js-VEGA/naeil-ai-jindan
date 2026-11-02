"""
기획안 3.3 약속: '노출 과업 → NCS'로 찾은 AI 과정과 키워드 검색('AI 문서작성')으로 찾은 과정을 비교해
고유 과정 수와 관련 과정 비율을 사람이 판정한다. 사례는 기획안과 같은 사회복지사(노출 과업: 보고서 작성·행정업무).

  --fetch   고용24 310L01(내일배움카드)을 공식 파라미터로 조회해 두 경로의 과정 목록을 저장한다(1.1초 간격, 쪽당 100건)
  --build   두 경로의 고유 과정(같은 과정명은 하나)을 섞어 경로를 가린 판정 도구 eval/course_relevance.html 을 만든다
  --report  판정 결과(eval/course_relevance_result.csv)로 경로별 고유 과정 수와 관련 비율을 eval/course_relevance_report.md 에 쓴다

블라인드: 판정 화면에는 어느 경로에서 나왔는지 보이지 않는다(정답 키는 eval/course_relevance_key.json 에만).
"""
import argparse
import csv
import json
import random
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from work24 import BASE_HR, KEY_CARD, ROOT, Throttle, check_xml, fetch, get_key, load_env  # noqa: E402

PROC = ROOT / "data" / "processed"
RAW = PROC / "course_relevance_raw.json"
HTML = ROOT / "eval" / "course_relevance.html"
KEY = ROOT / "eval" / "course_relevance_key.json"
RESULT = ROOT / "eval" / "course_relevance_result.csv"
REPORT = ROOT / "eval" / "course_relevance_report.md"
SEED = 20261102
CAP = 25  # 경로당 판정 과정 수 상한(고유 과정이 더 많으면 무작위로 뽑는다). 두 경로 합쳐 10~15분 안에 끝나는 양
TASK = "보고서 작성·행정업무"
TASK_TEXT = "사회복지사가 상담·사례관리 기록, 사업 보고서, 행정 서류를 작성하는 일"
ROUTES = {
    # 서비스가 쓰는 경로: 노출 과업을 이은 NCS 세분류(사무행정 02020302) 안에서 과정명에 AI가 든 과정
    "ncs": {"name": "과업 → NCS(사무행정) → AI 과정", "params": {"srchNcs4": "02020302", "srchTraProcessNm": "AI"}},
    # 기획안이 정한 비교 기준: 과정명 키워드 검색
    "kw": {"name": "키워드 'AI 문서작성' 검색", "params": {"srchTraProcessNm": "AI 문서작성"}},
}


def fetch_route(params, key, throttle):
    today = date.today()
    out, page, total = [], 1, None
    while True:
        p = {"authKey": key, "returnType": "XML", "outType": "1", "pageNum": page, "pageSize": 100,
             "srchTraStDt": today.strftime("%Y%m%d"), "srchTraEndDt": (today + timedelta(days=90)).strftime("%Y%m%d"),
             "sort": "ASC", "sortCol": "2", **params}
        root = check_xml(fetch(BASE_HR, "callOpenApiSvcInfo310L01.do", p, throttle))
        if total is None:
            total = int(next((el.text for el in root.iter("scn_cnt") if (el.text or "").strip().isdigit()), "0"))
        rows = [{c.tag: (c.text or "").strip() for c in el} for el in root.iter() if any(c.tag == "trprId" for c in el)]
        out += [{"title": r.get("title", ""), "org": r.get("subTitle", ""), "start": r.get("traStartDate", ""), "ncs": r.get("ncsCd", "")} for r in rows]
        if not rows or len(out) >= total or page >= 30:  # 30쪽(3,000건) 넘게는 부르지 않는다(이상 트래픽 방지)
            return total, out
        page += 1


def do_fetch():
    load_env()
    key = get_key(KEY_CARD)
    if not key:
        sys.exit("WORK24_TOMORROW_LEARNING_CARD_TRAIN_KEY 가 .env 에 없다")
    throttle = Throttle()
    data = {"at": datetime.now().isoformat(timespec="minutes"), "period_days": 90, "routes": {}}
    for k, r in ROUTES.items():
        total, rows = fetch_route(r["params"], key, throttle)
        uniq = sorted({x["title"] for x in rows})
        data["routes"][k] = {"total": total, "rows": rows, "unique": uniq}
        print(f"{r['name']}: 회차 포함 {total}건, 받은 {len(rows)}건, 고유 과정명 {len(uniq)}개")
    RAW.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")


PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>훈련과정 관련도 판정</title>
<style>
:root{--ink:#1e2124;--muted:#58616a;--line:#cdd1d5;--bg:#f4f5f6;--p:#0b50d0;--p50:#ecf2fe}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 "Malgun Gothic",system-ui,sans-serif;color:var(--ink);background:var(--bg);word-break:keep-all}
main{max-width:860px;margin:0 auto;padding:24px 16px 120px}h1{font-size:1.4rem;margin:0 0 8px}
.guide{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin-bottom:16px}
.guide b{color:var(--p)}.task{background:var(--p50);border-radius:8px;padding:10px 14px;margin:8px 0;font-weight:700}
ol{padding:0;margin:0;list-style:none;display:grid;gap:8px}
li{background:#fff;border:1px solid var(--line);border-radius:12px;padding:12px 16px;display:grid;gap:8px}
li.done{border-color:#8bb3f0}.t{font-weight:700}.m{font-size:.86rem;color:var(--muted)}
.opts{display:flex;flex-wrap:wrap;gap:6px}.opts button{font:inherit;font-size:.92rem;min-height:40px;padding:0 14px;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer}
.opts button.on{background:var(--p);border-color:var(--p);color:#fff;font-weight:700}
.bar{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid var(--line);padding:12px 16px;display:flex;gap:12px;align-items:center;justify-content:center;flex-wrap:wrap}
.bar button{font:inherit;font-weight:700;min-height:44px;padding:0 20px;border-radius:8px;border:0;background:var(--p);color:#fff;cursor:pointer}.bar button:disabled{opacity:.4}
</style>
<main>
<h1>훈련과정 관련도 판정</h1>
<div class="guide">
<p>아래 업무를 하는 사회복지사가 <b>이 업무에 AI를 쓰는 데 도움이 될 과정인지</b>만 봐 주세요. 과정명과 기관만 보고 판단하면 돼요(과정을 열어 볼 필요 없음).</p>
<p class="task">__TASK__</p>
<p><b>관련 있음</b>: 이 업무(문서·기록·행정)에 AI를 쓰는 법을 배울 수 있어 보임 · <b>일부 관련</b>: AI나 사무 일반이라 간접적으로 도움 · <b>관련 없음</b>: 이 업무와 무관(예: 다른 분야 전문 기술)</p>
<p class="m">순서는 무작위예요. 답은 이 브라우저에만 저장되고, 다 고르면 '결과 내려받기'를 눌러 파일을 eval/course_relevance_result.csv 로 저장해 주세요.</p>
</div>
<ol id="list"></ol>
</main>
<div class="bar"><span id="cnt"></span><button id="dl" disabled>결과 내려받기</button></div>
<script>
const DATA = __DATA__;
const LS = "work24-course-relevance-v1";
let ans = {}; try { ans = JSON.parse(localStorage.getItem(LS) || "{}") } catch (e) {}
const OPTS = [["2", "관련 있음"], ["1", "일부 관련"], ["0", "관련 없음"]];
const list = document.getElementById("list");
function draw() {
  list.innerHTML = "";
  DATA.forEach((d, i) => {
    const li = document.createElement("li");
    li.className = ans[d.id] ? "done" : "";
    const t = document.createElement("div"); t.className = "t"; t.textContent = (i + 1) + ". " + d.title;
    const m = document.createElement("div"); m.className = "m"; m.textContent = d.org;
    const o = document.createElement("div"); o.className = "opts";
    OPTS.forEach(([v, l]) => {
      const b = document.createElement("button"); b.textContent = l; if (ans[d.id] === v) b.className = "on";
      b.onclick = () => { ans[d.id] = v; try { localStorage.setItem(LS, JSON.stringify(ans)) } catch (e) {} draw() };
      o.appendChild(b);
    });
    li.append(t, m, o); list.appendChild(li);
  });
  const n = DATA.filter((d) => ans[d.id]).length;
  document.getElementById("cnt").textContent = n + " / " + DATA.length + "개 판정";
  document.getElementById("dl").disabled = n < DATA.length;
}
document.getElementById("dl").onclick = () => {
  const esc = (s) => '"' + String(s).replace(/"/g, '""') + '"';
  const rows = ["id,title,score"].concat(DATA.map((d) => [d.id, esc(d.title), ans[d.id]].join(",")));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\\ufeff" + rows.join("\\n")], { type: "text/csv" }));
  a.download = "course_relevance_result.csv"; a.click();
};
draw();
</script>
</html>
"""


def build():
    raw = json.loads(RAW.read_text("utf-8"))
    rnd = random.Random(SEED)
    orgs = {}
    picked = {}
    for k, r in raw["routes"].items():
        for x in r["rows"]:
            orgs.setdefault(x["title"], x["org"])
        u = r["unique"]
        picked[k] = sorted(rnd.sample(u, CAP)) if len(u) > CAP else u
    # 두 경로에 모두 나온 과정은 한 번만 묻는다(경로 키에는 양쪽을 다 적는다)
    titles = sorted(set(picked["ncs"]) | set(picked["kw"]))
    rnd.shuffle(titles)
    data, key = [], {}
    for i, t in enumerate(titles):
        cid = f"c{i + 1:03d}"
        data.append({"id": cid, "title": t, "org": orgs.get(t, "")})
        key[cid] = [k for k in ("ncs", "kw") if t in picked[k]]
    HTML.write_text(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False)).replace("__TASK__", f"{TASK}: {TASK_TEXT}"), "utf-8")
    KEY.write_text(json.dumps({"picked": {k: len(v) for k, v in picked.items()}, "routes": key}, ensure_ascii=False), "utf-8")
    print(f"판정 과정 {len(data)}개(NCS 경로 {len(picked['ncs'])}, 키워드 경로 {len(picked['kw'])}, 겹침 {len(set(picked['ncs']) & set(picked['kw']))}) → {HTML}")


def report():
    raw = json.loads(RAW.read_text("utf-8"))
    key = json.loads(KEY.read_text("utf-8"))
    score = {r["id"]: int(r["score"]) for r in csv.DictReader(open(RESULT, encoding="utf-8-sig"))}
    lines = [f"# 훈련과정 관련도 판정 ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"사례: 사회복지사의 노출 과업 '{TASK}'. 내일배움카드(310L01), 조회 {raw['at']} 기준 {raw['period_days']}일 안에 개강. 판정자 1명(개발자), 경로를 가린 채 판정.", "",
             "| 경로 | 회차 포함 건수 | 고유 과정 | 판정한 과정 | 관련 있음 | 일부 관련 이상 |", "|---|---|---|---|---|---|"]
    for k, r in ROUTES.items():
        ids = [i for i, ks in key["routes"].items() if k in ks and i in score]
        n = len(ids)
        rel = sum(score[i] == 2 for i in ids)
        part = sum(score[i] >= 1 for i in ids)
        pct = lambda x: f"{x}개 ({x / n * 100:.0f}%)" if n else "-"
        lines.append(f"| {r['name']} | {raw['routes'][k]['total']:,} | {len(raw['routes'][k]['unique'])} | {n} | {pct(rel)} | {pct(part)} |")
    lines += ["", f"고유 과정이 {CAP}개를 넘는 경로는 무작위로 {CAP}개를 뽑아 판정했다. 과정명과 기관만 보고 판정했고 과정 내용은 열어 보지 않았다.",
              "한계: 판정자 1명, 사례 직업 1개. 관련 비율은 이 사례의 관찰값이다."]
    REPORT.write_text("\n".join(lines), "utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.fetch:
        do_fetch()
    if a.build:
        build()
    if a.report:
        report()
