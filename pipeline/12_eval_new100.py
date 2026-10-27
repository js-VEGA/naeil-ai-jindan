"""
12_eval_new100.py — 새 표본 100과업의 '사람 판정'과 서비스에 쓰는 'AI 판정(3회 최빈값)'의 일치도를 잰다 (API 호출 없음).

사람 판정은 AI 채점이 끝난 뒤에야 읽는다(블라인드 유지). 입력: eval/human_labels_new100.csv (판정 도구의 'CSV 복사' 결과를 그대로 저장한 것)
지표: 3분류(E0/E1/E2) 일치율·Cohen κ, 이분(노출 E1+E2 vs 사람 몫 E0) 일치율·κ, '확신 없음' 표시 과업 제외 시 값, 혼동행렬, 불일치 목록.
왜 이분도 보나: 서비스의 핵심 수치는 '노출 과업 비율'이라 E1/E2 구분보다 E0와의 구분이 더 중요하다.
출력: eval/new100_report.md
"""
import csv
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def kappa(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def main():
    human = {r["task_id"]: r for r in csv.DictReader(open(ROOT / "eval/human_labels_new100.csv", encoding="utf-8-sig"))}
    ai = json.loads((ROOT / "data/processed/scored_tasks.json").read_text("utf-8"))
    rows = []
    for tid, h in human.items():
        a = ai.get(tid)
        if a and h["label"] in ("E0", "E1", "E2") and a["label"] in ("E0", "E1", "E2"):
            rows.append((tid, h, a))
    skipped = len(human) - len(rows)
    H = [h["label"] for _, h, _ in rows]
    A = [a["label"] for _, _, a in rows]
    Hb = ["노출" if x != "E0" else "사람" for x in H]
    Ab = ["노출" if x != "E0" else "사람" for x in A]
    sure = [(h, a) for _, h, a in rows if h.get("unsure") != "1"]
    n = len(rows)
    L = [f"# 새 표본 100과업 사람–AI 일치도 ({datetime.now():%Y-%m-%d %H:%M})", "",
         f"비교 가능 {n}개 (판정 누락·과업 아님 {skipped}개 제외). AI = 직업 단위 묶음 채점 3회 최빈값(모델 anthropic/claude-sonnet-5-5).", "",
         "| 지표 | 값 |", "|---|---|",
         f"| 3분류 일치율 | {sum(x == y for x, y in zip(H, A)) / n:.1%} |", f"| 3분류 Cohen κ | {kappa(H, A):.2f} |",
         f"| 이분(노출 vs 사람 몫) 일치율 | {sum(x == y for x, y in zip(Hb, Ab)) / n:.1%} |", f"| 이분 Cohen κ | {kappa(Hb, Ab):.2f} |",
         f"| 사람 노출 비율 / AI 노출 비율 | {Hb.count('노출') / n:.1%} / {Ab.count('노출') / n:.1%} |"]
    if sure:
        hs = ["노출" if h["label"] != "E0" else "사람" for h, _ in sure]
        as_ = ["노출" if a["label"] != "E0" else "사람" for _, a in sure]
        L.append(f"| '확신 없음' 제외({len(sure)}개) 이분 일치율 / κ | {sum(x == y for x, y in zip(hs, as_)) / len(sure):.1%} / {kappa(hs, as_):.2f} |")
    split = [(h["label"] == a["label"]) for _, h, a in rows if a.get("split")]
    if split:
        L.append(f"| AI가 '판단이 갈린' 과업({len(split)}개) 일치율 | {sum(split) / len(split):.1%} |")
    L += ["", "## 혼동행렬 (행: 사람, 열: AI)", "", "| | AI E0 | AI E1 | AI E2 |", "|---|---|---|---|"]
    for hl in ("E0", "E1", "E2"):
        L.append(f"| 사람 {hl} | " + " | ".join(str(sum(1 for x, y in zip(H, A) if x == hl and y == al)) for al in ("E0", "E1", "E2")) + " |")
    L += ["", "## 이분 기준 불일치 과업 (사람 ↔ AI)", ""]
    for tid, h, a in rows:
        if (h["label"] == "E0") != (a["label"] == "E0"):
            L.append(f"- {tid} {h['job']}: 사람 {h['label']} ↔ AI {a['label']} — {h['task'][:60]}")
    (ROOT / "eval" / "new100_report.md").write_text("\n".join(L), "utf-8")
    print("\n".join(L[:14]))


if __name__ == "__main__":
    main()
