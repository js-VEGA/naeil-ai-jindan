// 화면 시험: 실제 브라우저로 주요 흐름을 휴대폰·PC 크기에서 따라가며 오류·가로 넘침을 찾는다.
// 왜: 서버 함수 시험은 화면이 깨지는 것을 못 잡는다. AI·고용24 호출은 가짜 응답으로 바꿔 비용과 트래픽을 쓰지 않는다.
// 실행(web 폴더): npm run build, npx vite preview --port 4173 를 띄운 뒤 npm run e2e
// 브라우저 경로가 다르면 CHROME_PATH 환경변수로 알려 준다.
import puppeteer from 'puppeteer-core'

const BASE = process.env.BASE_URL || 'http://localhost:4173'
const CHROME = process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const JOB = 'K000007487' // 회계사무원
const wait = (ms) => new Promise((r) => setTimeout(r, ms))

const fake = (url, body) => {
  if (url.includes('/api/context')) {
    const items = JSON.parse(body).tasks.map((t, i) => ({ id: t.id, label: i === 0 ? 'E0' : t.label, role: '', notMine: false, changed: i === 0, reason: '시험 응답이에요' }))
    return { ok: true, read: ['직원 6명'], items, verified: false }
  }
  if (url.includes('/api/courses')) return { ok: true, source: 'live', total: 1, aiTotal: 1, courses: [{ trprId: 'a', trprDegr: '1', title: '시험 과정', subTitle: '시험 기관', traStartDate: '2026-11-10', titleLink: 'https://example.com' }] }
  if (url.includes('/api/findjob')) return { ok: true, picks: [{ jobCd: JOB, jobNm: '회계사무원', why: '시험 응답' }], verified: false }
  if (url.includes('/api/plan')) return { ok: true, summary: '시험 계획', phases: [{ label: '1~30일', goal: '시험 목표', steps: [{ text: '시험 할 일', courseId: null }] }], caution: '', verified: false }
  return { ok: true }
}

async function run(browser, width, height, mobile) {
  const name = `${width}px`
  const p = await browser.newPage()
  await p.setViewport({ width, height, isMobile: mobile, hasTouch: mobile })
  const errs = []
  p.on('pageerror', (e) => errs.push(`page: ${e.message.slice(0, 120)}`))
  p.on('console', (m) => { if (m.type() === 'error') errs.push(`console: ${m.text().slice(0, 120)}`) })
  await p.evaluateOnNewDocument(() => { navigator.clipboard.writeText = async (t) => { window.copied = t } }) // 복사된 글을 시험에서 읽으려고 바꾼다
  await p.setRequestInterception(true)
  let planBody = null
  p.on('request', (rq) => {
    if (rq.url().includes('/api/plan')) planBody = JSON.parse(rq.postData())
    return rq.url().includes('/api/')
      ? rq.respond({ status: 200, contentType: 'application/json', body: JSON.stringify(fake(rq.url(), rq.postData())) })
      : rq.continue()
  })
  const fails = []
  const must = (ok, what) => { if (!ok) fails.push(`${name}: ${what}`) }
  const click = (s, t) => p.evaluate((a, b) => { const e = [...document.querySelectorAll(a)].find((x) => x.textContent.includes(b)); e?.click(); return !!e }, s, t)
  const noOverflow = async (what) => must(await p.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${what} 가로 넘침`)

  await p.goto(BASE, { waitUntil: 'networkidle0' })
  must(await p.$('input[type="search"]'), '검색창 없음')
  await p.type('input[type="search"]', '선생님')
  await wait(200)
  must((await p.$$('.results li')).length > 0, '동의어 검색 결과 없음')
  await noOverflow('첫 화면')

  // 하는 일로 찾기: 기다리는 동안 입력 칸 대신 기다림 화면이 나오고, 끝나면 결과가 나온다
  await p.goto(BASE, { waitUntil: 'networkidle0' })
  if (width >= 900) {
    // 두 칸 배치: 하는 일로 찾기가 처음부터 펼쳐져 있고, 오른쪽 상자 아래가 왼쪽 단계 목록과 맞는다
    must(await p.evaluate(() => Math.abs(document.querySelector('.search-card').getBoundingClientRect().bottom - document.querySelector('.how').getBoundingClientRect().bottom) < 2), '오른쪽 상자 높이가 왼쪽과 다름')
  } else {
    must(await click('.ai-open', '하는 일로 찾기'), '하는 일로 찾기 없음')
    await wait(200)
  }
  await p.type('#aifind-t', '장부를 정리하고 세금계산서를 발행해요')
  must(await click('.aifind .btn', '가까운 직업 찾기'), '찾기 버튼 없음')
  await wait(150)
  must(await p.$('.find-wait .fw-reel'), '기다림 화면 없음')
  must((await p.$$('.fw-slots li')).length === 3, '결과 자리 3칸 없음')
  await noOverflow('하는 일로 찾기 기다림')
  await wait(800)
  must(!(await p.$('.find-wait')) && (await p.$$('.aifind .results li')).length > 0, '찾은 직업 없음')
  must(await p.evaluate(() => !document.querySelector('header').textContent.includes('로그인')), '머리글 로그인 문구가 남음')

  await p.goto(`${BASE}/#/${JOB}`, { waitUntil: 'networkidle0' })
  await wait(500)
  must((await p.$$('.task-row')).length > 0, '과업 목록 없음')
  must((await p.$$('.sum-share dd')).length === 2, '노출 비중 두 칸 없음')
  must(await p.evaluate(() => document.querySelector('.foot')?.textContent.includes('출처')), '출처 꼬리말 없음')
  await noOverflow('진단 결과')
  // 넓은 화면은 요약과 위치 카드가 같은 높이이고 상세가 처음부터 열려 있다. 휴대폰은 시트가 저절로 열리면 안 된다
  if (width >= 1024) {
    must(await p.$('.side .detail'), '넓은 화면에서 첫 과업 상세가 안 보임')
    must(await p.evaluate(() => Math.abs(document.querySelector('.summary').offsetHeight - document.querySelector('.top-pos .position').offsetHeight) < 2), '요약과 위치 카드 높이가 다름')
  } else {
    must(!(await p.$('.side.open')) && !(await p.evaluate(() => document.body.style.overflow)), '휴대폰에서 상세 시트가 저절로 열림')
  }
  // 세그먼트: 누르면 흰 판이 미끄러지고, 끝나면 애니메이션이 남지 않는다
  must(await p.evaluate(async () => {
    document.querySelector('.summary .seg button').click()
    await new Promise(requestAnimationFrame)
    await new Promise(requestAnimationFrame)
    return document.getAnimations().some((a) => a.effect?.pseudoElement === '::before')
  }), '세그먼트 판이 움직이지 않음')
  await wait(900)
  must(await p.evaluate(() => !document.getAnimations().some((a) => a.effect?.pseudoElement)), '세그먼트 애니메이션이 끝나지 않음')
  await p.evaluate(() => document.querySelectorAll('.summary .seg button')[1].click())
  await wait(300)
  must(await click('.tabs button', '내 상황'), '내 상황 탭 없음')
  await wait(200)
  must(await p.evaluate(() => !document.querySelector('main .desc a[href="#/privacy"]')), '내 상황 안내에 처리방침 링크가 남음')
  must(await click('.tabs button', '진단 결과'), '진단 결과 탭 없음')
  await wait(200)

  await click('.task-row', '')
  await wait(400)
  must(await p.$('.detail'), '과업 상세 안 열림')
  must(await p.evaluate(() => document.querySelector('.detail')?.textContent.includes('공식 이의 신청')), '이의 신청 없음')
  await p.keyboard.press('Escape')
  await wait(300)

  must(await click('.tabs button', '내 상황'), '내 상황 탭 없음')
  await wait(200)
  await p.type('#ctx', '직원 6명 세무회계 사무소예요')
  must(await click('.block-btn', '다시 진단'), '다시 진단 버튼 없음')
  await wait(1500)
  must((await p.$$('.task-row .badge.rev')).length > 0, '내 상황 반영 뒤 변경 표시 없음')

  // 예시 상황: 입력 없이 한 번 눌러 같은 재판정 흐름을 타고, 전후 비교 카드가 나온다
  await p.reload({ waitUntil: 'networkidle0' })
  await wait(400)
  must((await p.$$('.ex-btn')).length === 2, '예시 버튼이 2개가 아님')
  // 순서: 시간 요약(AI를 활용하면 하루에) → 예시 상황 상자 → 과업별 진단(11/4 사용자 요청. 예전에는 예시 상자가 요약 위에 있었다)
  must(await p.evaluate(() => {
    const top = (s) => document.querySelector(s).getBoundingClientRect().top
    return top('.summary') < top('.callout') && top('.callout') < top('.result-grid')
  }), '요약 → 예시 상자 → 과업별 진단 순서가 아님')
  await noOverflow('예시 버튼')
  must(await click('.ex-btn', '다른 사람이'), '맡지 않는 일 예시 없음')
  await wait(1000)
  must(await p.evaluate(() => document.querySelector('.diff-quote')?.textContent.includes('예시 상황')), '전후 비교 카드 없음')
  must((await p.$$('.diff-nums dd')).length === 3 && (await p.$$('.diff-list li')).length > 0, '전후 숫자나 바뀐 과업이 없음')
  must(!(await p.$('.callout')), '다시 진단한 뒤에도 예시 안내가 남음')
  await noOverflow('전후 비교')
  must(await click('.seg-row button', '일반 진단'), '일반 진단 버튼 없음')
  await wait(100)
  must(!(await p.$('.diff')), '일반 진단에서 비교 카드가 남음')
  must(await click('.seg-row button', '내 상황 반영'), '내 상황 반영 버튼 없음')
  await wait(100)

  must(await click('.tabs button', '직업 정보'), '직업 정보 탭 없음')
  await wait(300)
  await noOverflow('직업 정보')
  // 직업의 특징: 숫자만 나오지 않게 항목마다 설명·5점 점수·전체 직업 중 위치가 있어야 한다
  for (const t of ['지식', '환경', '능력']) {
    must(await click('.traits-head button', t), `${t} 탭 없음`)
    await wait(100)
    must(await p.evaluate(() => { const r = [...document.querySelectorAll('.traits li')]; return r.length > 0 && r.every((l) => l.querySelector('.tr-desc').textContent && /\/ 5$/.test(l.querySelector('.tr-score').textContent) && /전체 직업 중 (상위|하위) \d+%/.test(l.querySelector('.tr-top').textContent)) }), `${t} 탭 항목 설명 없음`)
  }
  await noOverflow('직업의 특징')

  must(await click('.tabs button', '다음'), '다음 단계 탭 없음')
  await wait(300)
  must((await p.$$('.path-card')).length === 3, '경로 카드 3개가 아님')
  // 능력단위 역량을 모두 고르면 칩이 칸에 들어간다. 긴 이름의 칩이 넘치지 않는지 본다
  await p.evaluate(() => document.querySelectorAll('.unit-seg').forEach((s, i) => s.querySelectorAll('button')[i % 3].click()))
  await wait(200)
  // 칩 안 글자가 세로로 쌓이면(칸 너비가 무너지면) 높이가 비정상으로 커진다
  must(await p.evaluate(() => [...document.querySelectorAll('.q-items .chip')].every((c) => c.getBoundingClientRect().height < 120)), '칩 글자가 세로로 쌓임')
  must(await p.evaluate(() => [...document.querySelectorAll('.q-items .chip')].every((c) => c.getBoundingClientRect().right <= document.documentElement.clientWidth)), '매트릭스 칩이 화면 밖으로 넘침')
  await noOverflow('매트릭스')
  // 회계사무원은 노출 88%, 감소 응답 73%라 경로 규칙상 이동 검토가 앞에 온다
  must(await p.evaluate(() => [...document.querySelectorAll('.path-list > li')].sort((a, b) => a.style.order - b.style.order)[0].textContent.includes('이동 검토')), '이동 검토가 앞에 오지 않음')
  must(await p.evaluate(() => document.querySelector('.path-card.main')?.textContent.includes('기본 추천')), '기본 추천 표시 없음')
  await noOverflow('다음 단계')

  must(await click('.path-card', '남아서 적응'), '남아서 적응 카드 없음')
  await wait(500)
  must(await p.evaluate(() => document.querySelector('.sub:not([hidden]) > h2')?.nextElementSibling?.matches('.flow')), '과업→NCS→과정 연결이 경로 제목 바로 아래에 없음')
  must((await p.$$('.flow li')).length === 3, '연결 그림 칸이 3개가 아님')
  must(await p.evaluate(() => document.querySelector('.sub:not([hidden]) .list-title')?.textContent.includes('시험 과정')), '훈련과정 목록 없음')
  await noOverflow('남아서 적응')
  await click('.back-btn', '처음으로')
  await wait(200)

  // 결론 카드 → 90일 계획: 버튼 한 번으로 계획이 나오고, 고른 역량이 먼저 볼 순서대로 AI 요청에 들어간다
  must(await p.$('.mx-verdict .mxv-h'), '결론 카드 없음')
  await noOverflow('결론 카드')
  must(await click('.mx-verdict .btn', '90일 계획'), '계획 만들기 버튼 없음')
  await wait(1000)
  must(await p.evaluate(() => document.querySelector('.sub:not([hidden]) .plan90-from')?.textContent.includes('부터 시작')), '계획이 역량 결론을 반영하지 않음')
  must(planBody?.competency?.length > 0, '계획 요청에 역량 결과가 없음')
  const qo = ['check', 'base', 'adapt', 'keep']
  must((planBody?.competency || []).every((c, i, a) => !i || qo.indexOf(a[i - 1].quad) <= qo.indexOf(c.quad)), '역량 순서가 우선 점검부터가 아님')
  await noOverflow('역량 반영 계획')
  // 상담에 가져갈 한 장: 보이는 칸과 복사된 글이 같고, 내 상황 문장은 고를 때만 들어간다
  must(await click('.sub:not([hidden]) .plan90 .link', '한 장 보기'), '한 장 보기 버튼 없음')
  await wait(700)
  must((await p.$$('.take-row')).length === 5, '요약 칸이 5개가 아님')
  must(await p.evaluate(() => !document.querySelector('.take-empty')), '계획을 만들었는데 빈 칸이 남음')
  await noOverflow('상담에 가져갈 한 장')
  must(await click('.take-wrap .btn', '요약 복사'), '복사 버튼 없음')
  await wait(100)
  const copied = await p.evaluate(() => window.copied || '')
  for (const t of ['[내 진단]', '[먼저 볼 역량]', '[훈련과정]', '시험 과정', '[90일 계획 초안, AI 작성]', '시험 계획', '[상담 때 물어볼 점]', '출처: 고용24']) must(copied.includes(t), `복사 내용에 ${t} 없음`)
  must(!copied.includes('다른 담당자가 맡아요'), '내 상황 문장이 기본으로 복사됨')
  await p.evaluate(() => document.querySelector('.take-opt input').click())
  await wait(100)
  must(await click('.take-wrap .btn', '복사'), '두 번째 복사 버튼 없음')
  await wait(100)
  must((await p.evaluate(() => window.copied || '')).includes('다른 담당자가 맡아요'), '고른 뒤에도 내 상황 문장이 복사되지 않음')

  // 검증 결과 페이지: 잘못된 숫자보다 페이지가 깨지는 것을 잡는다
  await p.goto(`${BASE}/#/method`, { waitUntil: 'networkidle0' })
  await wait(300)
  must(await p.evaluate(() => document.querySelectorAll('.doc-sec').length === 10), '검증 결과 페이지 절 수가 다름')
  must(await p.evaluate(() => document.body.textContent.includes('212D07')), '공공데이터 표 없음')
  await noOverflow('검증 결과')

  // 없는 직업 코드와 처리방침
  await p.goto(`${BASE}/#/K999999999`, { waitUntil: 'networkidle0' })
  await wait(300)
  must(await p.evaluate(() => /불러오지 못했어요/.test(document.body.textContent)), '없는 직업 안내 없음')
  errs.splice(0, errs.length, ...errs.filter((e) => !e.includes('404'))) // 위에서 일부러 만든 404 는 오류가 아니다
  await p.goto(`${BASE}/#/privacy`, { waitUntil: 'networkidle0' })
  await wait(300)
  must(await p.evaluate(() => document.body.textContent.includes('개인정보 처리방침')), '처리방침 없음')
  await noOverflow('처리방침')

  errs.forEach((e) => fails.push(`${name}: ${e}`))
  await p.close()
  return fails
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new', args: process.env.CI ? ['--no-sandbox'] : [] })
const fails = [...await run(browser, 360, 720, true), ...await run(browser, 1440, 900, false)]
await browser.close()
fails.forEach((f) => console.log('실패', f))
console.log(fails.length ? `실패 ${fails.length}건` : '화면 시험 통과(360px, 1440px)')
process.exit(fails.length ? 1 : 0)
