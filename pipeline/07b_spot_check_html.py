"""
07b_spot_check_html.py — eval/spot_check_30.md 의 30개를 한 개씩 눌러서 답하는 HTML(eval/spot_check_30.html)로 만든다 (API 호출 없음).

왜 HTML인가: 표 마지막 칸에 손으로 적는 것보다 버튼으로 답하는 편이 빠르고 오타가 없다.
이 점검은 AI 판정과 근거를 '보면서' 하는 것이라 블라인드가 아니다(100과업 라벨링과 다름).
결과: 도구의 'CSV 저장' 버튼 → eval/spot_check_30_result.csv 로 저장. 답은 브라우저(localStorage)에 자동 저장돼서 창을 닫아도 이어서 할 수 있다.
실행: python pipeline/07b_spot_check_html.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rows = []
for line in (ROOT / "eval/spot_check_30.md").read_text("utf-8").splitlines():
    if not re.match(r"^\| \d+ \|", line):
        continue
    c = [x.strip() for x in line.strip().strip("|").split(" | ")]
    if len(c) < 7:
        continue
    rows.append({"n": int(c[0]), "job": c[1], "task": c[2], "ai": c[3], "runs": c[4], "conf": c[5], "why": c[6]})
assert len(rows) == 30, len(rows)

PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>채점 결과 30개 확인</title>
<style>
:root{--ink:#0F1A33;--sub:#44506B;--paper:#EDF1F7;--room:#F8FAFD;--cobalt:#2343A0;--line:#C9D1E0}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:17px/1.65 "Malgun Gothic","Apple SD Gothic Neo",sans-serif;word-break:keep-all}
main{max-width:720px;margin:0 auto;padding:16px 16px 72px}
h1{font-size:1.3rem;margin:8px 0 4px}.sub{color:var(--sub);font-size:.92rem;margin:0 0 12px}
.bar{height:8px;background:var(--line);margin:8px 0 4px}.bar i{display:block;height:100%;background:var(--cobalt)}
.meta{display:flex;justify-content:space-between;font-size:.9rem;color:var(--sub)}
.job{font-size:1rem;font-weight:700;margin:24px 0 4px;color:var(--sub)}.task{font-size:1.35rem;font-weight:800;line-height:1.45;margin:0 0 16px}
.ai{border:2px solid var(--ink);background:var(--room);padding:12px 16px}.ai b{font-size:1.15rem}.ai p{margin:6px 0 0;font-size:.95rem}
.tag{display:inline-block;border:1px solid var(--cobalt);color:var(--cobalt);font-size:.75rem;font-weight:700;padding:0 6px;margin-left:6px}
.btns{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:20px 0}
button{font:inherit;min-height:56px;border:2px solid var(--ink);background:var(--room);color:var(--ink);font-weight:800;cursor:pointer}
button.on{background:var(--ink);color:var(--paper)}button.nav{min-height:44px;font-weight:600;border-width:1px}
textarea{width:100%;font:inherit;font-size:.95rem;border:1px solid var(--ink);background:var(--room);padding:8px;min-height:64px}
.nav-row{display:flex;justify-content:space-between;margin-top:16px;gap:8px}.nav-row button{flex:1}
.done{margin-top:24px;border-top:3px solid var(--ink);padding-top:16px}.done button{width:100%;margin-top:8px;background:var(--cobalt);color:#fff;border-color:var(--cobalt)}
.hint{font-size:.85rem;color:var(--sub)}
</style></head><body><main>
<h1>채점 결과 30개 확인</h1>
<p class="sub">AI 판정과 근거를 읽고 <b>동의 / 반대 / 애매</b> 중 하나를 눌러 주세요. 질문은 하나예요: “같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?” (키보드 1·2·3, 좌우 화살표)</p>
<div class="meta"><span id="pos"></span><span id="cnt"></span></div><div class="bar"><i id="fill"></i></div>
<div id="card"></div>
<div class="btns" id="btns"></div>
<label class="hint" for="memo">메모(선택, 반대나 애매일 때 이유를 한 줄)</label>
<textarea id="memo" placeholder="예: 전화 응대는 AI가 대신하기 어렵다"></textarea>
<div class="nav-row"><button class="nav" id="prev">이전</button><button class="nav" id="next">다음</button></div>
<div class="done" id="done" hidden>
<p><b>30개를 모두 답했어요.</b> 아래 버튼으로 저장해서 <code>eval/spot_check_30_result.csv</code> 로 두고 알려 주세요.</p>
<button id="save">CSV 저장</button><button id="copy" style="background:var(--room);color:var(--ink);border-color:var(--ink)">CSV 복사</button>
<p class="hint" id="msg"></p>
</div>
<script>
const ROWS = __ROWS__;
const KEY = 'spot30-v1';
let st = {}; try { st = JSON.parse(localStorage.getItem(KEY) || '{}') } catch (e) {}
let i = 0;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(st)) } catch (e) {} };
const OPT = ['동의', '반대', '애매'];
const answered = () => ROWS.filter(r => st[r.n] && st[r.n].v).length;
function render() {
  const r = ROWS[i], s = st[r.n] || {};
  document.getElementById('pos').textContent = (i + 1) + ' / 30';
  document.getElementById('cnt').textContent = '답한 것 ' + answered() + '개';
  document.getElementById('fill').style.width = (answered() / 30 * 100) + '%';
  document.getElementById('card').innerHTML =
    '<p class="job"></p><p class="task"></p><div class="ai"><b></b><span class="tag">AI 작성</span><p class="runs"></p><p class="why"></p></div>';
  const c = document.getElementById('card');
  c.querySelector('.job').textContent = r.job;
  c.querySelector('.task').textContent = r.task;
  c.querySelector('b').textContent = 'AI 판정: ' + r.ai;
  c.querySelector('.runs').textContent = '3번 채점: ' + r.runs + ' / 확신 ' + r.conf;
  c.querySelector('.why').textContent = '근거: ' + r.why;
  const b = document.getElementById('btns'); b.innerHTML = '';
  OPT.forEach((o, k) => { const x = document.createElement('button'); x.textContent = (k + 1) + ' ' + o; if (s.v === o) x.className = 'on';
    x.onclick = () => { st[r.n] = { v: o, memo: document.getElementById('memo').value }; save(); if (i < 29) { i++ } render() }; b.appendChild(x) });
  document.getElementById('memo').value = s.memo || '';
  document.getElementById('done').hidden = answered() < 30;
}
const memoSave = () => { const r = ROWS[i]; if (st[r.n]) { st[r.n].memo = document.getElementById('memo').value; save() } };
document.getElementById('memo').addEventListener('input', memoSave);
document.getElementById('prev').onclick = () => { memoSave(); if (i > 0) i--; render() };
document.getElementById('next').onclick = () => { memoSave(); if (i < 29) i++; render() };
document.addEventListener('keydown', (e) => {
  if (e.target.tagName === 'TEXTAREA') return;
  if (['1', '2', '3'].includes(e.key)) document.querySelectorAll('#btns button')[+e.key - 1].click();
  if (e.key === 'ArrowRight') document.getElementById('next').click();
  if (e.key === 'ArrowLeft') document.getElementById('prev').click();
});
const csv = () => {
  const q = (x) => '"' + String(x == null ? '' : x).replace(/"/g, '""') + '"';
  return '\\ufeff' + ['n,job,task,ai,runs,conf,human,memo'].concat(ROWS.map(r => [r.n, r.job, r.task, r.ai, r.runs, r.conf, (st[r.n] || {}).v || '', (st[r.n] || {}).memo || ''].map(q).join(','))).join('\\n');
};
document.getElementById('save').onclick = () => {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([csv()], { type: 'text/csv;charset=utf-8' }));
  a.download = 'spot_check_30_result.csv'; a.click(); document.getElementById('msg').textContent = '다운로드 폴더에 저장했어요. eval 폴더로 옮겨 주세요.';
};
document.getElementById('copy').onclick = async () => {
  try { await navigator.clipboard.writeText(csv()); document.getElementById('msg').textContent = '복사했어요.' } catch (e) { document.getElementById('msg').textContent = '복사가 막혔어요. CSV 저장을 써 주세요.' }
};
i = Math.max(0, ROWS.findIndex(r => !(st[r.n] && st[r.n].v)));
render();
</script></main></body></html>"""

(ROOT / "eval/spot_check_30.html").write_text(PAGE.replace("__ROWS__", json.dumps(rows, ensure_ascii=False)), "utf-8")
print("eval/spot_check_30.html 생성, 문항", len(rows))
