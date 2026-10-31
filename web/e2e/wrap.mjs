// 줄바꿈 점검: 화면 폭을 320~1920px 로 바꿔 가며 주요 화면의 글을 줄 단위로 재고 문제를 찾는다.
// 왜: 줄바꿈은 폭마다 달라서 몇 화면을 눈으로 봐서는 놓친다(10/31 S21 점검). 숫자로 재면 어느 폭, 어느 문장인지 바로 나온다.
// 찾는 것: 링크가 두 줄에 걸침, 괄호·조사만 다음 줄로 넘어감, 칸이 좁아 낱말 중간에서 끊김(이 셋은 실패로 친다), 끝줄 외톨이, 짧은 끝줄, 좁게 묶인 글(참고로 알린다).
// 실행(web 폴더): npm run build, npx vite preview --port 4173 를 띄운 뒤 npm run e2e:wrap (5~10분 걸린다. API 는 가짜 응답이다)
import puppeteer from 'puppeteer-core'
const BASE = process.env.BASE_URL || process.argv[2] || 'http://localhost:4173'
const NAMES = (process.argv[3] || '사회복지사|회계사무원|일반행정공무원(조세, 관세, 병무 제외)').split('|')
const WIDTHS = [320, 360, 375, 390, 412, 430, 480, 540, 600, 768, 820, 900, 1024, 1280, 1440, 1920]
const b = await puppeteer.launch({ executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new' })
const idx = (await (await fetch(`${BASE}/data/jobs/index.json`)).json()).jobs
const p = await b.newPage()
await p.setRequestInterception(true)
const courses = { ok: true, source: 'live', total: 9296, aiTotal: 168, courses: [{ trprId: 'a', trprDegr: '1', title: '[AI융복합과정]컴퓨터활용능력 2급 취득 및 AI 업무 활용 과정(필기&실기)', subTitle: '성남 그린컴퓨터아카데미', traStartDate: '2026-11-10', titleLink: 'https://example.com', courseMan: 462000 }] }
p.on('request', (rq) => (rq.url().includes('/api/') ? rq.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(courses) }) : rq.continue()))
const audit = () => p.evaluate(() => {
  const out = []
  const vis = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.closest('[hidden]') && getComputedStyle(e).visibility !== 'hidden' }
  // 글자마다 줄을 나눈다
  const linesOf = (el) => {
    const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT)
    const lines = []
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const t = n.textContent
      for (let i = 0; i < t.length; i++) {
        if (/\s/.test(t[i])) { if (lines.length) lines[lines.length - 1].text += t[i]; continue }
        const r = document.createRange(); r.setStart(n, i); r.setEnd(n, i + 1)
        const c = r.getClientRects()[0]; if (!c) continue
        const last = lines[lines.length - 1]
        if (!last || Math.abs(c.top + c.height / 2 - (last.top + last.h / 2)) > Math.max(c.height, last.h) * 0.6) lines.push({ top: c.top, h: c.height, l: c.left, r: c.right, text: t[i] })
        else { last.r = Math.max(last.r, c.right); last.l = Math.min(last.l, c.left); last.text += t[i] }
      }
    }
    return lines
  }
  document.querySelectorAll('a, button.link, .link, .tag, .badge').forEach((e) => {
    if (!vis(e) || e.closest('.skip')) return
    const ls = linesOf(e)
    if (e.matches('.list-btn, .btn, .cmp-row, .path-card')) return
    if (ls.length > 1) out.push({ k: '링크·태그가 두 줄', t: e.textContent.trim().slice(0, 40) })
  })
  // 칸이 좁으면 한글 낱말 안에서도 끊긴다('사회복지프로 / 그램'). 앞 줄이 띄어쓰기 없이 한글로 끝나고 다음 줄도 한글로 시작하면 그 경우다
  document.querySelectorAll('.chip, .q-act, .q-name, .r-name, .cmp-name, .unit-name, .tr-name, .task-name, .badge, h1, h2, h3, .list-title, b').forEach((e) => {
    if (!vis(e)) return
    const ls = linesOf(e)
    ls.forEach((l, i) => { if (i && /[가-힣]$/.test(ls[i - 1].text) && /^[가-힣]/.test(l.text)) out.push({ k: '낱말 중간 끊김', t: `${ls[i - 1].text.trim().slice(-8)} / ${l.text.trim().slice(0, 8)}` }) })
  })
  document.querySelectorAll('p, li, dd, dt, h1, h2, h3, td, .task-why, .task-name, .pc-line, .pc-title, .list-title, .list-meta, .tr-desc, .tr-name, figcaption, span.fine').forEach((e) => {
    if (!vis(e) || e.querySelector('p, ul, ol, li, div, dl') || e.closest('.skeleton')) return
    const ls = linesOf(e)
    if (ls.length < 2) return
    const last = ls[ls.length - 1].text.trim()
    const box = e.getBoundingClientRect()
    const cs = getComputedStyle(e)
    const inner = box.width - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)
    const widest = Math.max(...ls.map((l) => l.r - l.l))
    const lastW = ls[ls.length - 1].r - ls[ls.length - 1].l
    if (last.replace(/[.,!?)]/g, '').length <= 3) out.push({ k: '외톨이 끝줄', t: `…${ls[ls.length - 2].text.trim().slice(-12)} / ${last}` })
    else if (lastW < inner * 0.14 && ls.length > 1) out.push({ k: '끝줄 너무 짧음', t: `…/ ${last}` })
    // 앞 줄이 띄어쓰기로 끝났으면 낱말 사이에서 바뀐 것이다('이 과업'의 '이'는 조사가 아니다)
    ls.forEach((l, i) => { if (i && !/\s$/.test(ls[i - 1].text) && /^[)\]}’”,.·]|^[가을를은는이에의와과도로]\s/.test(l.text.trim())) out.push({ k: '조사·괄호가 줄 첫머리', t: `${ls[i - 1].text.trim().slice(-10)} / ${l.text.trim().slice(0, 10)}` }) })
    if (cs.textWrap?.includes('balance') && ls.length >= 3 && widest < inner * 0.72) out.push({ k: '지나치게 좁게 묶임', t: e.textContent.trim().slice(0, 30) })
    // 제목·설명이 블록으로 나뉜 카드는 한 문단이 아니다
    if (e.matches('p, li, dd') && !cs.textWrap?.includes('balance') && ls.length >= 3 && ![...e.children].some((c) => getComputedStyle(c).display !== 'inline')) {
      const short = ls.slice(0, -1).filter((l) => l.r - l.l < inner * 0.6).length
      if (short >= 1) out.push({ k: '중간 줄이 짧음', t: ls.slice(0, -1).find((l) => l.r - l.l < inner * 0.6).text.trim().slice(0, 34) })
    }
  })
  return out
})
const issues = {}
const add = (w, scr, list) => list.forEach((x) => { const k = `${x.k} | ${x.t}`; (issues[k] ||= { scr: new Set(), w: new Set() }); issues[k].scr.add(scr); issues[k].w.add(w) })
const tab = async (t) => { await p.evaluate((x) => [...document.querySelectorAll('.tabs button')].find((b) => b.textContent.includes(x))?.click(), t); await new Promise((r) => setTimeout(r, 180)) }
for (const w of WIDTHS) {
  await p.setViewport({ width: w, height: 900 })
  await p.goto(`${BASE}/`, { waitUntil: 'networkidle0' })
  add(w, '첫 화면', await audit())
  for (const d of ['method', 'privacy']) {
    await p.goto(`${BASE}/#/${d}`, { waitUntil: 'networkidle0' }); await new Promise((r) => setTimeout(r, 150))
    add(w, d, await audit())
  }
  for (const nm of NAMES) {
    await p.goto(`${BASE}/#/${idx.find((j) => j.jobNm === nm).jobCd}`, { waitUntil: 'networkidle0' })
    await p.reload({ waitUntil: 'networkidle0' })
    await p.waitForSelector('.tabs button')
    add(w, '결과', await audit())
    await tab('내 상황'); add(w, '내 상황', await audit())
    await tab('직업 정보'); add(w, '직업 정보', await audit())
    await tab('다음')
    await p.evaluate(() => document.querySelectorAll('.unit-seg').forEach((s, i) => s.querySelectorAll('button')[i % 3].click()))
    await new Promise((r) => setTimeout(r, 200))
    add(w, '다음 단계', await audit())
    await p.evaluate(() => [...document.querySelectorAll('.path-card')].find((x) => x.textContent.includes('이동'))?.click()); await new Promise((r) => setTimeout(r, 150))
    add(w, '이동 검토', await audit())
    await p.evaluate(() => document.querySelector('.sub:not([hidden]) .back-btn')?.click()); await new Promise((r) => setTimeout(r, 120))
    await p.evaluate(() => [...document.querySelectorAll('.path-card')].find((x) => x.textContent.includes('남아서'))?.click()); await new Promise((r) => setTimeout(r, 300))
    add(w, '남아서 적응', await audit())
  }
}
const rows = Object.entries(issues).map(([k, v]) => ({ k, w: [...v.w].sort((a, b) => a - b), s: [...v.scr] })).sort((a, b) => b.w.length - a.w.length)
const kinds = {}
rows.forEach((r) => { const t = r.k.split(' | ')[0]; kinds[t] = (kinds[t] || 0) + 1 })
console.log('종류별', JSON.stringify(kinds), '총', rows.length)
rows.slice(0, Number(process.argv[4] || 120)).forEach((r) => console.log(`${r.k}  [${r.s.join(',')}] ${r.w.length === WIDTHS.length ? '전 폭' : r.w.join(',')}`))
await b.close()
process.exit(kinds['링크·태그가 두 줄'] || kinds['조사·괄호가 줄 첫머리'] || kinds['낱말 중간 끊김'] ? 1 : 0)
