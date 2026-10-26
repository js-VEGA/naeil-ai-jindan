"""
07_make_eval_samples.py — 사람이 하는 검증 자료를 만든다 (API 호출 없음).

1) eval/new_sample_100.csv + eval/labeler_new100.html : 새 표본 100과업. LLM 판정은 일절 넣지 않는다(블라인드).
   파일럿 12개 직업 제외, 직업 분류(group)가 고르게 섞이도록 분류를 돌려 가며 뽑고, 한 직업에서 최대 2과업. 순서를 섞는다.
2) eval/spot_check_30.md : 채점 결과 30개에 대한 사람 확인표(동의/반대/애매). 위 100과업과 겹치지 않게 뽑는다.
추출 방법·시드는 eval/new_sample_100_method.md 에 기록한다.
실행: python pipeline/07_make_eval_samples.py
"""
import csv
import json
import random
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
EVAL = ROOT / "eval"
SEED = 20261026

jobs = {j["jobCd"]: j for j in json.loads((ROOT / "data/raw/job_list.json").read_text("utf-8"))}
tasks = list(csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")))
sc = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
pilot = {r["task_id"].split("-")[0] for r in csv.DictReader(open(ROOT / "seed/pilot/pilot_tasks.csv", encoding="utf-8-sig"))}
rng = random.Random(SEED)

# 후보: 과업으로 판정된(전처리·채점 모두) 과업, 파일럿 직업 제외
cand = defaultdict(lambda: defaultdict(list))  # group → jobCd → [tasks]
for t in tasks:
    s = sc.get(t["task_id"])
    if t["jobCd"] in pilot or not s or s["label"] == "과업아님":
        continue
    cand[jobs[t["jobCd"]]["jobClcdNM"]][t["jobCd"]].append(t)

groups = sorted(cand)
rng.shuffle(groups)
picked, per_job = [], defaultdict(int)
gi = 0
while len(picked) < 100 and gi < 100000:
    g = groups[gi % len(groups)]
    gi += 1
    options = [(cd, [t for t in ts if t not in picked]) for cd, ts in cand[g].items() if per_job[cd] < 2]
    options = [(cd, ts) for cd, ts in options if ts]
    if not options:
        continue
    cd, ts = rng.choice(options)
    picked.append(rng.choice(ts))
    per_job[cd] += 1
rng.shuffle(picked)

EVAL.mkdir(exist_ok=True)
with open(EVAL / "new_sample_100.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["task_id", "jobCd", "job", "group", "task"])
    for t in picked:
        w.writerow([t["task_id"], t["jobCd"], t["jobNm"], jobs[t["jobCd"]]["jobClcdNM"], t["task"]])

tpl = (ROOT / "seed/tools/labeler_template.html").read_text("utf-8")
data = json.dumps([{"id": t["task_id"], "job": t["jobNm"], "task": t["task"]} for t in picked], ensure_ascii=False)
html = tpl.replace("__TASKS__", data).replace('"work24-labeler-v1"', '"work24-labeler-new100-v1"')  # 파일럿 판정 저장소와 섞이지 않게
(EVAL / "labeler_new100.html").write_text(html, "utf-8")

# 사람 확인표 30개: 100과업과 겹치지 않게, 라벨·갈림·확신 낮음을 섞어서
used = {t["task_id"] for t in picked}
pool = [t for t in tasks if t["task_id"] not in used and sc.get(t["task_id"]) and sc[t["task_id"]]["label"] != "과업아님" and t["jobCd"] not in pilot]
def pick(cond, n):
    c = [t for t in pool if cond(sc[t["task_id"]])]
    rng.shuffle(c)
    out = c[:n]
    for t in out:
        pool.remove(t)
    return out
spot = (pick(lambda s: s["split"], 6) + pick(lambda s: s["uncertain"] and not s["split"], 4)
        + pick(lambda s: s["label"] == "E0", 7) + pick(lambda s: s["label"] == "E1", 4) + pick(lambda s: s["label"] == "E2", 9))
rng.shuffle(spot)
LAB = {"E0": "사람 몫(E0)", "E1": "AI 단독(E1)", "E2": "AI+도구(E2)"}
lines = ["# 채점 결과 사람 확인 30개 (사람 검토 증빙)", "",
         f"- 작성 {datetime.now():%Y-%m-%d %H:%M}, 시드 {SEED}. 새 표본 100과업(eval/new_sample_100.csv)과 겹치지 않는다.",
         "- 방법: 줄마다 마지막 칸에 **동의 / 반대 / 애매** 중 하나를 적는다. 반대가 몰리는 유형(전화 응대, 측정·검사 등)은 아래 메모에 적는다.",
         "- 판단 질문: 같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?", "",
         "| # | 직업 | 과업 | AI 판정 | 3회 결과 | 확신 | 근거(AI) | 내 판단(동의/반대/애매) |", "|---|---|---|---|---|---|---|---|"]
for i, t in enumerate(spot, 1):
    s = sc[t["task_id"]]
    flag = "갈림" if s["split"] else ("확신 낮음" if s["uncertain"] else "")
    lines.append(f"| {i} | {t['jobNm']} | {t['task'].replace('|', '/')} | {LAB.get(s['label'], s['label'])} | {'·'.join(s['runs'])} {flag} | {s['confidence']} | {s['reason'].replace('|', '/')} | |")
lines += ["", "## 반대가 몰리는 유형 메모", "", "-", ""]
(EVAL / "spot_check_30.md").write_text("\n".join(lines), "utf-8")

gcount = len({jobs[t["jobCd"]]["jobClcdNM"] for t in picked})
(EVAL / "new_sample_100_method.md").write_text(f"""# 새 표본 100과업 추출 방법
- 시드 {SEED}, 생성 {datetime.now():%Y-%m-%d %H:%M}, 스크립트 pipeline/07_make_eval_samples.py
- 후보: 492개 직업 중 파일럿 12개 직업을 뺀 직업의 과업(전처리·채점에서 '과업 아님'이 아닌 것)
- 직업 분류(고용24 직업분류, 137개)를 무작위 순서로 돌려 가며 한 분류에서 직업 1개, 그 직업에서 과업 1개를 뽑음. 한 직업에서 최대 2과업. 결과는 {gcount}개 분류, {len({t['jobCd'] for t in picked})}개 직업에 걸침.
- 100과업의 순서를 섞어 저장. LLM 판정·사람 판정(파일럿)은 파일에 포함하지 않음(블라인드).
- 판정 도구: eval/labeler_new100.html (seed/tools/labeler_template.html 기반, 저장소 키만 변경). 판정 JSON을 eval/human_labels_new100.json 으로 저장.
""", "utf-8")
print(f"새 표본 {len(picked)}과업, 직업 {len({t['jobCd'] for t in picked})}개, 분류 {gcount}개 / 확인표 {len(spot)}개 / 겹침 {len(used & {t['task_id'] for t in spot})}")
