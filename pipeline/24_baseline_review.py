"""
기획안 5장 약속: 'LLM 판정은 공식 기준선과 사람 검토로 점검한다(기준선과 크게 어긋나는 직업은 사람이 검토)'.
AI 노출 비율의 순위와 공식 기준선(업무활동 정보처리형 8 − 신체·대면형 8, 채점 전 고정)의 순위가 가장 크게 어긋난
직업을 방향별로 5개씩 골라, 사람이 과업별 판정을 검토하게 한다.

  --build   eval/baseline_review.html 과 정답 키 없이 고른 목록 eval/baseline_review_jobs.json 을 만든다
  --report  eval/baseline_review_result.csv 로 직업별 검토 결과와 '틀렸다'고 본 과업 비율을 eval/baseline_review_report.md 에 쓴다

이 검토는 AI 판정을 보여 주고 맞는지 묻는 '사후 검토'다(블라인드 판정이 아님). 결과는 서비스 판정을 고치는 데 쓰지 않고 보고만 한다.
"""
import argparse
import csv
import importlib.util
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
JOBS = ROOT / "web/public/data/jobs"
HTML = EVAL / "baseline_review.html"
PICK = EVAL / "baseline_review_jobs.json"
RESULT = EVAL / "baseline_review_result.csv"
REPORT = EVAL / "baseline_review_report.md"
PER_SIDE = 5

spec = importlib.util.spec_from_file_location("bc", ROOT / "pipeline/09_baseline_check.py")
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)  # 기준선 계산을 그대로 쓴다(ρ 0.67 을 낸 것과 같은 식)


def pick():
    exp = {r["jobCd"]: (r["jobNm"], float(r["exposure"])) for r in csv.DictReader(open(ROOT / "data/processed/job_scores.csv", encoding="utf-8-sig"))}
    cds, xs, ys = [], [], []
    for cd, (_, e) in exp.items():
        f = ROOT / "data/raw/212D07" / f"{cd}.xml"
        b = bc.baseline(f, "in") if f.exists() else None
        if b is not None:
            cds.append(cd)
            xs.append(e)
            ys.append(b)
    n = len(cds)
    rx, ry = bc.ranks(xs), bc.ranks(ys)
    # 순위를 0~100 백분위로 바꿔 차이를 본다. +면 AI가 기준선보다 노출을 높게 본 직업
    rows = [{"jobCd": cd, "jobNm": exp[cd][0], "exposure": xs[i], "aiPct": rx[i] / n * 100, "basePct": ry[i] / n * 100,
             "gap": (rx[i] - ry[i]) / n * 100} for i, cd in enumerate(cds)]
    rows.sort(key=lambda r: r["gap"])
    return rows[-PER_SIDE:][::-1] + rows[:PER_SIDE], n


def rank_text(pct):
    """순위 백분위(0~100, 클수록 높음)를 사이트와 같은 '상위·하위 N%'로 바꾼다."""
    top = max(1, round(100 - pct))
    return f"상위 {top}%" if top <= 50 else f"하위 {max(1, 100 - top)}%"


PAGE = """<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>기준선과 어긋난 직업 검토</title>
<style>
:root{--ink:#1e2124;--muted:#58616a;--line:#cdd1d5;--bg:#f4f5f6;--p:#0b50d0;--p50:#ecf2fe;--bad:#de3412;--badbg:#fdefec}
*{box-sizing:border-box}body{margin:0;font:16px/1.6 "Malgun Gothic",system-ui,sans-serif;color:var(--ink);background:var(--bg);word-break:keep-all}
main{max-width:900px;margin:0 auto;padding:24px 16px 120px}h1{font-size:1.4rem;margin:0 0 8px}
.guide,.job{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin-bottom:16px}
.guide b{color:var(--p)}.job h2{font-size:1.15rem;margin:0}.gap{margin:4px 0 12px;padding:8px 12px;border-radius:8px;background:var(--p50);font-size:.92rem}
.task{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;padding:10px 0;border-top:1px solid #e6e8ea}
.task.bad{background:var(--badbg)}.lab{font-size:.8rem;font-weight:700;padding:2px 8px;border-radius:6px;white-space:nowrap;align-self:start}
.lab.ai{background:var(--p);color:#fff}.lab.hu{background:#e6e8ea}.tt{font-weight:700}.why{grid-column:2;font-size:.88rem;color:var(--muted)}
.tog{grid-column:2;justify-self:start;font:inherit;font-size:.86rem;min-height:36px;padding:0 12px;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer}
.task.bad .tog{border-color:var(--bad);color:var(--bad);font-weight:700}
.overall{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
.overall span{font-weight:700;margin-right:6px;align-self:center}.overall button{font:inherit;font-size:.92rem;min-height:40px;padding:0 14px;border-radius:8px;border:1px solid var(--line);background:#fff;cursor:pointer}
.overall button.on{background:var(--p);border-color:var(--p);color:#fff;font-weight:700}
.bar{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid var(--line);padding:12px 16px;display:flex;gap:12px;align-items:center;justify-content:center;flex-wrap:wrap}
.bar button{font:inherit;font-weight:700;min-height:44px;padding:0 20px;border-radius:8px;border:0;background:var(--p);color:#fff;cursor:pointer}.bar button:disabled{opacity:.4}
</style>
<main>
<h1>기준선과 어긋난 직업 검토</h1>
<div class="guide">
<p>공식 업무활동 점수(고용24)로 본 순위와 AI 판정 순위가 가장 크게 어긋난 직업 __N__개예요. 직업마다 과업별 AI 판정을 읽고 <b>틀렸다고 보는 과업만 '틀림'</b>을 누른 뒤, 아래에서 직업 전체 평가를 골라 주세요.</p>
<p>판정 기준: <b>같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?</b> 줄일 수 있으면 'AI가 거드는 일', 어려우면 '사람 중심'.</p>
<p style="font-size:.86rem;color:#58616a">답은 이 브라우저에만 저장돼요. 다 고르면 '결과 내려받기'를 눌러 eval/baseline_review_result.csv 로 저장해 주세요.</p>
</div>
<div id="list"></div>
</main>
<div class="bar"><span id="cnt"></span><button id="dl" disabled>결과 내려받기</button></div>
<script>
const DATA = __DATA__;
const LS = "work24-baseline-review-v1";
let st = { bad: {}, overall: {} }; try { st = Object.assign(st, JSON.parse(localStorage.getItem(LS) || "{}")) } catch (e) {}
const save = () => { try { localStorage.setItem(LS, JSON.stringify(st)) } catch (e) {} };
const OV = [["ok", "판정이 대체로 맞음"], ["some", "일부 틀림"], ["wrong", "대체로 틀림"]];
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e };
function draw() {
  const list = document.getElementById("list"); list.innerHTML = "";
  DATA.forEach((j, n) => {
    const box = el("section", "job");
    box.append(el("h2", null, (n + 1) + ". " + j.jobNm), el("p", "gap", j.gapText));
    j.tasks.forEach((t) => {
      const row = el("div", "task" + (st.bad[t.id] ? " bad" : ""));
      row.append(el("span", "lab " + (t.ai ? "ai" : "hu"), t.ai ? "AI가 거드는 일" : "사람 중심"), el("span", "tt", t.text), el("span", "why", "AI 근거: " + t.reason));
      const b = el("button", "tog", st.bad[t.id] ? "틀림 (다시 누르면 취소)" : "이 판정은 틀림");
      b.onclick = () => { st.bad[t.id] = !st.bad[t.id]; save(); draw() };
      row.append(b); box.append(row);
    });
    const ov = el("div", "overall"); ov.append(el("span", null, "이 직업 전체:"));
    OV.forEach(([v, l]) => { const b = el("button", st.overall[j.jobCd] === v ? "on" : "", l); b.onclick = () => { st.overall[j.jobCd] = v; save(); draw() }; ov.append(b) });
    box.append(ov); list.append(box);
  });
  const n = DATA.filter((j) => st.overall[j.jobCd]).length;
  document.getElementById("cnt").textContent = n + " / " + DATA.length + "개 직업 평가";
  document.getElementById("dl").disabled = n < DATA.length;
}
document.getElementById("dl").onclick = () => {
  const rows = ["jobCd,task_id,ai_exposed,marked_wrong,overall"];
  DATA.forEach((j) => j.tasks.forEach((t) => rows.push([j.jobCd, t.id, t.ai ? 1 : 0, st.bad[t.id] ? 1 : 0, st.overall[j.jobCd]].join(","))));
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\\ufeff" + rows.join("\\n")], { type: "text/csv" }));
  a.download = "baseline_review_result.csv"; a.click();
};
draw();
</script>
</html>
"""


def build():
    rows, n = pick()
    data = []
    for r in rows:
        job = json.loads((JOBS / f"{r['jobCd']}.json").read_text("utf-8"))
        tasks = [t for t in job["tasks"] if t["label"] != "과업아님"]
        side = "AI가 기준선보다 높게" if r["gap"] > 0 else "AI가 기준선보다 낮게"
        r["gapText"] = (f"{side} 봤어요. AI 노출 과업 {r['exposure'] * 100:.0f}%는 {n}개 직업 중 {rank_text(r['aiPct'])}, "
                        f"공식 업무활동의 정보처리 비중은 {rank_text(r['basePct'])}예요.")
        data.append({"jobCd": r["jobCd"], "jobNm": r["jobNm"], "gapText": r["gapText"],
                     "tasks": [{"id": t["id"], "text": t["text"], "ai": t["label"] in ("E1", "E2"), "reason": t.get("reason", "")} for t in tasks]})
    HTML.write_text(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False)).replace("__N__", str(len(data))), "utf-8")
    PICK.write_text(json.dumps([{k: r[k] for k in ("jobCd", "jobNm", "exposure", "aiPct", "basePct", "gap")} for r in rows], ensure_ascii=False, indent=1), "utf-8")
    print(f"직업 {len(data)}개, 과업 {sum(len(d['tasks']) for d in data)}개 → {HTML}")
    for d in data:
        print(" ", d["jobNm"], len(d["tasks"]), "|", d["gapText"])


def report():
    picks = {r["jobCd"]: r for r in json.loads(PICK.read_text("utf-8"))}
    res = list(csv.DictReader(open(RESULT, encoding="utf-8-sig")))
    by = {}
    for r in res:
        by.setdefault(r["jobCd"], []).append(r)
    OV = {"ok": "대체로 맞음", "some": "일부 틀림", "wrong": "대체로 틀림"}
    lines = [f"# 기준선과 어긋난 직업 사람 검토 ({datetime.now():%Y-%m-%d %H:%M})", "",
             "AI 노출 비율 순위와 공식 업무활동 기준선 순위의 차이가 가장 큰 직업을 방향별 5개씩 골라 개발자 1명이 과업별 AI 판정을 검토했다(AI 판정을 보고 판단한 사후 검토).", "",
             "| 직업 | 어긋난 방향 | AI 노출 비율 | 과업 | 틀렸다고 본 과업 | 직업 전체 |", "|---|---|---|---|---|---|"]
    tot = wrong = 0
    for cd, p in picks.items():
        rs = by.get(cd, [])
        w = sum(r["marked_wrong"] == "1" for r in rs)
        tot += len(rs)
        wrong += w
        lines.append(f"| {p['jobNm']} | {'AI가 높게' if p['gap'] > 0 else 'AI가 낮게'} | {p['exposure'] * 100:.0f}% | {len(rs)} | {w} | {OV.get(rs[0]['overall'], '-') if rs else '-'} |")
    ov = [by[cd][0]["overall"] for cd in picks if by.get(cd)]
    lines += ["", f"합계: 과업 {tot}개 중 {wrong}개({wrong / tot * 100:.0f}%)를 틀렸다고 봤다. 직업 전체 평가는 대체로 맞음 {ov.count('ok')}개, 일부 틀림 {ov.count('some')}개, 대체로 틀림 {ov.count('wrong')}개.",
              "", "한계: 판정자 1명이 AI 판정을 보고 검토해 AI 쪽으로 기울 수 있다. 기준선과 어긋난 직업만 골랐으므로 전체 직업의 오류율이 아니다. 결과로 서비스 판정을 고치지 않았다."]
    REPORT.write_text("\n".join(lines), "utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.build:
        build()
    if a.report:
        report()
