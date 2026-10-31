"""
22_ncs_check.py — 기획안 4장의 'NCS 매칭 적합도'를 사람이 판정할 도구를 만들고, 판정 결과를 집계한다.

목표(기획안): 노출 과업 50개에 붙은 상위 3개 능력단위를 사람이 판정하고 키워드 검색 상위 3개와 비교.
              상위 1개가 적합한 비율 60% 이상, 상위 3개 중 1개 이상이 적합한 비율 90% 이상.
방법: 노출 과업 50개를 직업이 겹치지 않게 뽑는다(시드 고정). AI 상위 3개는 18 과 같은 후보 안에서 순서대로 고르게 한다(과업당 1회 호출).
      키워드 상위 3개는 같은 후보를 과업 문장과 겹치는 낱말 수로 줄 세운다(215L11 키워드 검색 후보를 쓰는 근사).
      둘을 섞어 출처를 숨긴 채 보여 준다(블라인드). 정답표는 eval/ncs_check_50_key.json 에 따로 둔다.
출력: eval/ncs_check_50.html(판정 도구), eval/ncs_check_50_key.json
집계: 판정 도구에서 내려받은 CSV 를 eval/ncs_check_50_result.csv 로 저장한 뒤 python pipeline/22_ncs_check.py --report
실행: python pipeline/22_ncs_check.py --yes

2차(--v2): 1차는 후보 230개 중 228개가 '적합'으로 나와 AI(99%)와 키워드(99%)를 가려내지 못했다. 원인은 도구에 있었다.
  (1) '일부라도 쓰이면 적합'이라는 기준이 너무 넓었다 (2) 후보가 모두 같은 분야라 다 그럴듯했다 (3) 과업마다 후보 전부를 적합/부적합으로 눌러야 했다.
  → 같은 과업·같은 AI/키워드 후보를 쓰고(AI 호출 없음) 기준을 '이 능력이 없으면 그 과업을 해낼 수 없다'로 좁혔다. 기본은 아무것도 안 고른 상태다.
  → 다른 대분류의 능력단위를 과업 12개에 하나씩 몰래 넣는다(함정). 판정이 믿을 만한지 결과만 보고 확인하기 위해서다.
  유효 조건: 함정을 고른 수 1개 이하, 고른 후보 비율 15~85%. 못 미치면 --report 가 수치를 내도 '무효'로 적는다.
출력: eval/ncs_check_50_v2.html, eval/ncs_check_50_v2_key.json. 결과는 eval/ncs_check_50_v2_result.csv 로 저장한다.
"""
import argparse
import csv
import json
import random
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import ennoia

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "processed"
HTML = ROOT / "eval" / "ncs_check_50.html"
KEY = ROOT / "eval" / "ncs_check_50_key.json"
RESULT = ROOT / "eval" / "ncs_check_50_result.csv"
REPORT = ROOT / "eval" / "ncs_check_50_report.md"
HTML2 = ROOT / "eval" / "ncs_check_50_v2.html"
KEY2 = ROOT / "eval" / "ncs_check_50_v2_key.json"
RESULT2 = ROOT / "eval" / "ncs_check_50_v2_result.csv"
SEED = 20261030
N = 50
N_DECOY = 12
RATE_OK = (0.15, 0.85)  # 고른 후보 비율이 이 밖이면 방법 간 차이를 가려낼 수 없다

PAGE2 = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>NCS 매칭 판정 2차</title>
<style>
body{font-family:'Malgun Gothic',system-ui,sans-serif;max-width:760px;margin:0 auto;padding:16px;color:#1e2124;line-height:1.55}
.rule{background:#ecf2fe;border-radius:12px;padding:12px 16px}.rule b{color:#083891}
.top{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #cdd1d5;display:flex;justify-content:space-between;gap:8px;align-items:center;z-index:1}
.card{border:1px solid #cdd1d5;border-radius:12px;padding:16px;margin:16px 0}.card.done{border-color:#0b50d0}.job{font-size:.85rem;color:#58616a}.task{font-weight:700;margin:4px 0 12px}
.u{display:block;width:100%;text-align:left;font:inherit;padding:10px 12px;margin:6px 0;border:1px solid #b1b8be;border-radius:8px;background:#fff;cursor:pointer}.u b{display:block}.u small{color:#464c53}
.u.on{background:#0b50d0;border-color:#0b50d0;color:#fff}.u.on small{color:#fff}
button.none{font:inherit;padding:6px 12px;margin-top:6px;border:1px solid #b1b8be;border-radius:6px;background:#fff;cursor:pointer}button.none.on{background:#464c53;border-color:#464c53;color:#fff}
.save{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid #0b50d0;background:#0b50d0;color:#fff;cursor:pointer}
</style></head><body>
<h1>NCS 매칭 판정 2차</h1>
<div class="rule"><p><b>기준 하나만 봐 주세요.</b> 이 능력이 없으면 그 과업을 해낼 수 없을 때만 고릅니다.</p>
<p>같은 분야라서, 조금 관련 있어서는 고르지 않습니다. 예를 들어 '매장 매출 장부 정리' 과업에 '커피 추출'은 같은 매장 일이지만 고르지 않습니다.</p>
<p>꼭 필요한 후보를 눌러 주세요. 없으면 '해당 없음'을 누릅니다. 고른 수가 0개인 과업이 있어도 정상이고, 어디서 나온 후보인지는 숨겨 두었습니다. 고른 내용은 이 브라우저에 자동 저장됩니다.</p></div>
<div class="top"><span id="n"></span><button class="save" id="dl">결과 내려받기(CSV)</button></div>
<div id="list"></div>
<script>
const DATA = __DATA__;
const KEY = 'ncs_check_50_v2';
let st = { picks: {}, none: {}, t0: 0, t1: 0 };
try { st = Object.assign(st, JSON.parse(localStorage.getItem(KEY) || '{}')); } catch (e) {}
const nEl = document.getElementById('n');
const isDone = (d) => !!st.none[d.id] || d.units.some((u) => st.picks[d.id + '|' + u.unit]);
const draw = () => { nEl.textContent = '판정한 과업 ' + DATA.filter(isDone).length + ' / ' + DATA.length; };
const save = () => {
  st.t0 = st.t0 || Date.now(); st.t1 = Date.now();
  try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {}
  draw();
};
const list = document.getElementById('list');
DATA.forEach((d, i) => {
  const c = document.createElement('section'); c.className = 'card' + (isDone(d) ? ' done' : '');
  c.innerHTML = '<div class="job"></div><div class="task"></div>';
  c.querySelector('.job').textContent = (i + 1) + '. ' + d.job;
  c.querySelector('.task').textContent = d.task;
  const no = document.createElement('button'); no.className = 'none' + (st.none[d.id] ? ' on' : ''); no.textContent = '해당 없음';
  const btns = d.units.map((u) => {
    const id = d.id + '|' + u.unit;
    const b = document.createElement('button'); b.className = 'u' + (st.picks[id] ? ' on' : '');
    const n = document.createElement('b'); n.textContent = u.name;
    const s = document.createElement('small'); s.textContent = u.def;
    b.append(n, s);
    b.onclick = () => {
      if (st.picks[id]) delete st.picks[id]; else st.picks[id] = 1;
      delete st.none[d.id]; no.classList.remove('on');
      b.classList.toggle('on', !!st.picks[id]); c.classList.toggle('done', isDone(d)); save();
    };
    c.append(b); return [b, id];
  });
  no.onclick = () => {
    st.none[d.id] = 1; no.classList.add('on');
    btns.forEach(([b, id]) => { delete st.picks[id]; b.classList.remove('on'); });
    c.classList.add('done'); save();
  };
  c.append(no); list.append(c);
});
draw();
document.getElementById('dl').onclick = () => {
  const rows = ['id,fit'];
  DATA.filter(isDone).forEach((d) => d.units.forEach((u) => { const id = d.id + '|' + u.unit; rows.push(id + ',' + (st.picks[id] ? 1 : 0)); }));
  rows.push('_minutes,' + Math.round((st.t1 - st.t0) / 60000));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join(String.fromCharCode(10))], { type: 'text/csv' }));
  a.download = 'ncs_check_50_v2_result.csv'; a.click();
};
</script></body></html>
"""

PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>NCS 매칭 판정</title>
<style>
body{font-family:'Malgun Gothic',system-ui,sans-serif;max-width:760px;margin:0 auto;padding:16px;color:#1e2124;line-height:1.55}
.top{position:sticky;top:0;background:#fff;padding:8px 0;border-bottom:1px solid #cdd1d5;display:flex;justify-content:space-between;gap:8px;align-items:center}
.card{border:1px solid #cdd1d5;border-radius:12px;padding:16px;margin:16px 0}.job{font-size:.85rem;color:#58616a}.task{font-weight:700;margin:4px 0 12px}
.u{display:flex;gap:12px;justify-content:space-between;align-items:flex-start;padding:10px 0;border-top:1px solid #e6e8ea}.u b{display:block}.u small{color:#464c53}
.btns{display:flex;gap:4px;flex:none}button{font:inherit;padding:6px 12px;border:1px solid #b1b8be;border-radius:6px;background:#fff;cursor:pointer}
button.on{background:#0b50d0;border-color:#0b50d0;color:#fff}button.no.on{background:#464c53;border-color:#464c53}.save{background:#0b50d0;color:#fff;border-color:#0b50d0}
</style></head><body>
<h1>NCS 매칭 판정</h1>
<p>이 일을 잘 해내는 데 그 능력단위가 직접 필요하면 <b>적합</b>, 아니면 <b>부적합</b>을 눌러 주세요. 애매하면 일부라도 직접 쓰이는지로 정해요. 후보는 섞여 있고 어디서 나왔는지는 숨겨 두었어요. 고른 내용은 이 브라우저에 자동 저장돼요.</p>
<div class="top"><span id="n"></span><button class="save" id="dl">결과 내려받기(CSV)</button></div>
<div id="list"></div>
<script>
const DATA = __DATA__;
const KEY = 'ncs_check_50';
let st = {};
try { st = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) {}
const total = DATA.reduce((a, d) => a + d.units.length, 0);
const nEl = document.getElementById('n');
const draw = () => { nEl.textContent = Object.keys(st).length + ' / ' + total; };
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} draw(); };
const list = document.getElementById('list');
DATA.forEach((d, i) => {
  const c = document.createElement('section'); c.className = 'card';
  c.innerHTML = '<div class="job"></div><div class="task"></div>';
  c.querySelector('.job').textContent = (i + 1) + '. ' + d.job;
  c.querySelector('.task').textContent = d.task;
  d.units.forEach((u) => {
    const id = d.id + '|' + u.unit;
    const r = document.createElement('div'); r.className = 'u';
    const t = document.createElement('div');
    const b = document.createElement('b'); b.textContent = u.name;
    const s = document.createElement('small'); s.textContent = u.def;
    t.append(b, s);
    const w = document.createElement('div'); w.className = 'btns';
    [['1', '적합', 'yes'], ['0', '부적합', 'no']].forEach(([v, l, k]) => {
      const x = document.createElement('button'); x.textContent = l; x.className = k + (st[id] === v ? ' on' : '');
      x.onclick = () => { st[id] = v; w.querySelectorAll('button').forEach((y) => y.classList.remove('on')); x.classList.add('on'); save(); };
      w.append(x);
    });
    r.append(t, w); c.append(r);
  });
  list.append(c);
});
draw();
document.getElementById('dl').onclick = () => {
  const rows = ['id,fit'].concat(Object.entries(st).map(([k, v]) => k + ',' + v));
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.join(String.fromCharCode(10))], { type: 'text/csv' }));
  a.download = 'ncs_check_50_result.csv'; a.click();
};
</script></body></html>
"""


def words(s):
    return set(re.findall(r"[가-힣A-Za-z]{2,}", s))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--v2", action="store_true")
    a = ap.parse_args()
    if a.report:
        return report()
    if a.v2:
        return build_v2()
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    picks = json.loads((PROC / "ncs_picks.json").read_text("utf-8"))
    scored = json.loads((PROC / "scored_tasks.json").read_text("utf-8"))
    by_job = defaultdict(list)
    for r in csv.DictReader(open(PROC / "tasks.csv", encoding="utf-8-sig")):
        if scored.get(r["task_id"], {}).get("label") in ("E1", "E2"):
            by_job[r["jobCd"]].append(r)
    pool = {}
    for cd, ts in by_job.items():
        us = {u["unit"]: u for u in cands.get(cd, []) if u["detail"] in picks.get(cd, [])}
        if len(us) >= 4:
            pool[cd] = list(us.values())[:40]
    rnd = random.Random(SEED)
    jobs = sorted(pool)
    rnd.shuffle(jobs)
    sample = [(cd, rnd.choice(by_job[cd])) for cd in jobs[:N]]
    print(f"후보가 있는 직업 {len(pool)}개, 표본 {len(sample)}개, 예상 비용 약 ${len(sample) * 0.012:.1f}(추정)")
    if not a.yes:
        print("호출하지 않았다. 실행하려면 --yes 를 붙인다.")
        return

    def work(item):
        cd, t = item
        units = pool[cd]
        ul = "\n".join(f"- {u['unit']} {u['name']}: {u.get('def', '')[:90]}" for u in units)
        prompt = (f"직업 '{t['jobNm']}'의 과업: {t['task']}\n\n능력단위 후보(코드 이름: 정의):\n{ul}\n\n"
                  "이 과업을 잘 해내는 데 가장 직접 필요한 능력단위를 후보에서 순서대로 3개 고른다.\n"
                  'JSON으로만 답한다: {"top": ["능력단위코드10자리", "...", "..."]}')
        valid = {u["unit"] for u in units}
        r = ennoia.chat(prompt)
        ai = [u for u in ennoia.parse_json(r["text"]).get("top", []) if u in valid][:3]
        tw = words(t["task"])
        kw = sorted(units, key=lambda u: -len(tw & words(u["name"] + " " + u.get("def", ""))))[:3]
        return {"id": t["task_id"], "job": t["jobNm"], "task": t["task"], "ai": ai, "kw": [u["unit"] for u in kw],
                "units": {u["unit"]: {"unit": u["unit"], "name": u["name"], "def": u.get("def", "")[:120]} for u in units}, "model": r["model"]}

    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(work, sample))
    data, key = [], {}
    for d in res:
        ids = list(dict.fromkeys(d["ai"] + d["kw"]))
        rnd.shuffle(ids)
        data.append({"id": d["id"], "job": d["job"], "task": d["task"], "units": [d["units"][u] for u in ids]})
        key[d["id"]] = {"ai": d["ai"], "kw": d["kw"]}
    HTML.write_text(PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False)), "utf-8")
    KEY.write_text(json.dumps(key, ensure_ascii=False), "utf-8")
    meta_f = ROOT / "data" / "run_meta.json"
    meta = json.loads(meta_f.read_text("utf-8"))
    meta["runs"].append({"name": "ncs_check_50", "at": datetime.now().isoformat(timespec="seconds"), "via": "엔노이아 에이전트 API",
                         "agentId": ennoia.AGENT_ID, "agentVersion": ennoia.AGENT_VERSION, "modelsSeen": sorted({d["model"] for d in res}), "tasks": len(res), "seed": SEED})
    meta_f.write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    print(f"끝: 과업 {len(data)}개, 판정할 후보 {sum(len(d['units']) for d in data)}개 → {HTML}")


def build_v2():
    # 1차와 같은 과업·같은 후보를 쓴다. AI 호출이 없고, AI와 키워드를 같은 조건으로 다시 비교할 수 있다
    data = json.loads(re.search(r"const DATA = (\[.*?\]);\n", HTML.read_text("utf-8"), re.S).group(1))
    key = json.loads(KEY.read_text("utf-8"))
    cands = json.loads((PROC / "ncs_candidates.json").read_text("utf-8"))
    pool = {u["unit"]: u for us in cands.values() for u in us if u.get("def")}
    rnd = random.Random(SEED + 2)
    for d in rnd.sample(data, N_DECOY):
        # 함정: 이 과업 후보 어느 것과도 대분류(앞 두 자리)가 다른 능력단위
        big = {u["unit"][:2] for u in d["units"]}
        u = rnd.choice(sorted((u for u in pool.values() if u["unit"][:2] not in big), key=lambda x: x["unit"]))
        d["units"].insert(rnd.randrange(len(d["units"]) + 1), {"unit": u["unit"], "name": u["name"], "def": u["def"][:120]})
        key[d["id"]]["decoy"] = u["unit"]
    HTML2.write_text(PAGE2.replace("__DATA__", json.dumps(data, ensure_ascii=False)), "utf-8")
    KEY2.write_text(json.dumps(key, ensure_ascii=False), "utf-8")
    print(f"끝: 과업 {len(data)}개, 후보 {sum(len(d['units']) for d in data)}개(함정 {N_DECOY}개) → {HTML2}")


def load(path):
    fit, minutes = {}, None
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        if r["id"] == "_minutes":
            minutes = int(r["fit"])
            continue
        tid, unit = r["id"].split("|")
        fit[(tid, unit)] = r["fit"] == "1"
    return fit, minutes


def section(title, key, fit, minutes):
    def rate(src, k):
        ok = [any(fit.get((t, u)) for u in v[src][:k]) for t, v in key.items() if all((t, u) in fit for u in v[src][:k])]
        return sum(ok), len(ok)

    decoys = [(t, v["decoy"]) for t, v in key.items() if "decoy" in v]
    bad = sum(1 for d in decoys if fit.get(d))
    real = {k: v for k, v in fit.items() if k not in set(decoys)}
    share = sum(real.values()) / max(len(real), 1)
    valid = RATE_OK[0] <= share <= RATE_OK[1] and (not decoys or bad <= 1)
    lines = [f"## {title}", "", f"판정 후보 {len(fit)}개, 고른 비율 {share:.1%}" + (f", 함정 고름 {bad}/{len(decoys)}" if decoys else "") + (f", 걸린 시간 {minutes}분" if minutes is not None else ""),
             f"유효 여부: {'유효' if valid else '무효(방법 간 차이를 가려낼 수 없어 결과로 쓰지 않는다)'}", "",
             "| 방법 | 상위 1개 적합 | 상위 3개 중 적합 |", "|---|---|---|"]
    for name, src in (("AI 재정렬", "ai"), ("키워드(겹치는 낱말 수)", "kw")):
        a1, n1 = rate(src, 1)
        a3, n3 = rate(src, 3)
        lines.append(f"| {name} | {a1}/{n1} ({a1 / max(n1, 1):.0%}) | {a3}/{n3} ({a3 / max(n3, 1):.0%}) |")
    return lines + [""]


def report():
    lines = [f"# NCS 매칭 적합도 ({datetime.now():%Y-%m-%d})", "", "목표(기획안): 상위 1개 60% 이상, 상위 3개 중 90% 이상. 판정자 1명, 블라인드(출처를 숨기고 섞음).", ""]
    lines += section("1차: '일부라도 쓰이면 적합'", json.loads(KEY.read_text("utf-8")), *load(RESULT))
    if RESULT2.exists():
        lines += section("2차: '없으면 해낼 수 없을 때만'", json.loads(KEY2.read_text("utf-8")), *load(RESULT2))
    REPORT.write_text("\n".join(lines), "utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
