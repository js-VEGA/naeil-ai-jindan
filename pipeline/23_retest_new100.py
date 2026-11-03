"""
기획안 9쪽 약속: '판정자 미확보 시 개발자가 1주 뒤 다시 판정해 자기 일치도와 공식 기준선 비교만 보고하며, κ 목표 달성은 주장하지 않는다.'
첫 판정(eval/human_labels_new100.csv, 10/27 밤)과 같은 100과업을 다시 판정해 자기 일치도를 잰다.

  --build   eval/labeler_new100_retest.html 을 만든다. 첫 판정과 같은 도구(seed/tools/labeler_template.html)지만
            (1) 순서를 새로 섞고 (2) 브라우저 저장소 이름을 바꿔 첫 답이 미리 채워지지 않게 한다(블라인드).
  --report  eval/human_labels_new100_retest.csv(도구의 'CSV 복사' 결과)로 첫 판정·AI와의 일치도를 eval/retest_new100_report.md 에 쓴다.

AI 판정은 이 스크립트가 판정 도구에 넣지 않는다. 사람 판정은 채점 프롬프트에 쓰지 않는다(채점은 이미 끝났다).
"""
import argparse
import csv
import json
import random
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
FIRST = EVAL / "human_labels_new100.csv"
SECOND = EVAL / "human_labels_new100_retest.csv"
HTML = EVAL / "labeler_new100_retest.html"
REPORT = EVAL / "retest_new100_report.md"
FIRST_AT = "2026-10-27 23:27"  # 첫 판정 결과를 저장소에 올린 시각(git 기록)


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def build():
    rows = list(csv.DictReader(open(EVAL / "new_sample_100.csv", encoding="utf-8-sig")))
    random.Random(20261102).shuffle(rows)  # 첫 판정과 다른 순서
    data = json.dumps([{"id": r["task_id"], "job": r["job"], "task": r["task"]} for r in rows], ensure_ascii=False)
    tpl = (ROOT / "seed/tools/labeler_template.html").read_text("utf-8")
    assert '"work24-labeler-v1"' in tpl
    html = tpl.replace("__TASKS__", data).replace('"work24-labeler-v1"', '"work24-labeler-new100-retest-v1"')
    HTML.write_text(html, "utf-8")
    print(f"과업 {len(rows)}개 → {HTML}")


def report():
    first = {r["task_id"]: r for r in csv.DictReader(open(FIRST, encoding="utf-8-sig"))}
    second = {r["task_id"]: r for r in csv.DictReader(open(SECOND, encoding="utf-8-sig"))}
    scored = json.loads((ROOT / "data/processed/scored_tasks.json").read_text("utf-8"))
    ids = [i for i in first if second.get(i, {}).get("label") in ("E0", "E1", "E2") and first[i]["label"] in ("E0", "E1", "E2")]
    miss = len(first) - len(ids)
    exp = lambda lab: "노출" if lab in ("E1", "E2") else "사람"
    f3, s3 = [first[i]["label"] for i in ids], [second[i]["label"] for i in ids]
    fb, sb = [exp(x) for x in f3], [exp(x) for x in s3]
    ai = [exp(scored[i]["label"]) for i in ids]
    pct = lambda a, b: sum(x == y for x, y in zip(a, b)) / len(a) * 100
    flips = [i for i in ids if exp(first[i]["label"]) != exp(second[i]["label"])]
    lines = [f"# 새 표본 100과업 자기 재판정 ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"같은 판정자(개발자)가 첫 판정({FIRST_AT}) 뒤 다시 판정했다. 순서를 새로 섞고 첫 답은 보지 않았다. 비교 가능 {len(ids)}개(누락 {miss}개).", "",
             "| 비교 | 노출 여부 일치율 | 노출 여부 κ | 3분류 일치율 | 3분류 κ |", "|---|---|---|---|---|",
             f"| 첫 판정 ↔ 재판정(자기 일치도) | {pct(fb, sb):.1f}% | **{kappa(fb, sb):.2f}** | {pct(f3, s3):.1f}% | {kappa(f3, s3):.2f} |",
             f"| 첫 판정 ↔ AI | {pct(fb, ai):.1f}% | {kappa(fb, ai):.2f} | - | - |",
             f"| 재판정 ↔ AI | {pct(sb, ai):.1f}% | {kappa(sb, ai):.2f} | - | - |", "",
             f"노출로 본 과업 비율: 첫 판정 {fb.count('노출') / len(ids) * 100:.0f}%, 재판정 {sb.count('노출') / len(ids) * 100:.0f}%, AI {ai.count('노출') / len(ids) * 100:.0f}%.", "",
             f"## 노출 여부가 바뀐 과업 {len(flips)}개", ""]
    lines += [f"- {first[i]['job']}: {first[i]['label']} → {second[i]['label']} — {first[i]['task'][:70]}" for i in flips]
    to_exp = sum(exp(second[i]["label"]) == "노출" for i in flips)
    to_ai = sum(exp(second[i]["label"]) == exp(scored[i]["label"]) for i in flips)
    stable = [i for i in ids if i not in flips]
    stable_ai = sum(exp(first[i]["label"]) == exp(scored[i]["label"]) for i in stable)
    lines += ["", f"바뀐 방향: 사람 → 노출 {to_exp}개, 노출 → 사람 {len(flips) - to_exp}개. 바뀐 과업 중 재판정이 AI와 같아진 것 {to_ai}개.",
              f"두 번 모두 같게 본 과업 {len(stable)}개 중 AI와 노출 여부가 같은 것 {stable_ai}개({stable_ai / len(stable) * 100:.0f}%).",
              "", "주의: 첫 판정과 재판정 사이에 판정자가 서비스를 만들며 AI 판정과 근거를 많이 봤다. 재판정이 AI 쪽으로 움직인 것은 그 영향일 수 있어 "
              "'재판정 ↔ AI' 값은 성과로 쓰지 않는다. 공식 사람 비교는 AI 결과를 보기 전의 첫 판정(κ 0.51)을 유지한다."]
    lines += ["", "해석: 자기 일치도는 한 사람의 판정이 시간이 지나도 같은지를 본다. 사람끼리의 합의(2인 판정)를 대신하지 못하므로 κ 목표(0.6) 달성 근거로 쓰지 않는다(기획안 9쪽)."]
    REPORT.write_text("\n".join(lines), "utf-8")
    print("\n".join(lines[:9]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.build:
        build()
    if a.report:
        report()
    if not (a.build or a.report):
        sys.exit("--build 또는 --report")
