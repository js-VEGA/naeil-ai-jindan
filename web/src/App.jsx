// 화면 흐름: 첫 화면(직업 찾기 + AI 사용 안내) → 직업 진단(진단 결과, 내 상황, 직업 정보, 다음 단계)
// 디자인 규칙은 docs/DESIGN.md. 대한민국 정부 디자인 시스템(KRDS)의 색·서체·부품 규격을 따라 고용24 같은 공공 누리집에 바로 붙일 수 있게 했다.
// 차별점은 하나: 과업 단위 진단을 '내 상황' 한두 문장으로 AI가 즉시 다시 판단한다(근거·재심·이의 신청 포함).
// React 개념 메모
// - useState: 화면이 기억하는 값. 바뀌면 화면이 다시 그려진다.
// - useEffect: 화면이 그려진 '뒤에' 할 일(데이터 불러오기 등). 정리 함수 말고는 아무것도 돌려주지 않는다.
// - useMemo: 계산 결과를 기억해 두고, 재료가 바뀔 때만 다시 계산한다.
import { useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import Privacy from './Privacy.jsx'
import Method from './Method.jsx'
import { aliasTerms } from './aliases.js'

const SOURCE = '출처: 고용24 OpenAPI(한국고용정보원)'
// 이의 신청 받을 주소(구글 폼). Vercel 환경변수 VITE_APPEAL_URL 로 바꿀 수 있다. 키가 아니라 공개 주소다.
const APPEAL_URL = import.meta.env.VITE_APPEAL_URL || 'https://forms.gle/7PjkdKsEPyV4f6zJ8'
// 직업명은 index.json 과 글자까지 같아야 한다(괄호 포함). 다르면 칩이 조용히 빠진다(10/30 점검: 보험모집인·웹 개발자 2개가 빠져 있었음)
const QUICK = ['회계사무원', '사회복지사', '간호사', '경리사무원', '보험모집인(보험설계사/FC)', '영양사', '약사', '경찰관', '웹개발자(웹 프로그래머)']
// 시간 비중: 많이 3, 보통 2, 적게 1, 안 해요 0(시간 계산에서 빠진다)
const WEIGHTS = [[3, '많이'], [2, '보통'], [1, '적게'], [0, '안 해요']]
const DAY_HOURS = [6, 8, 10]
// 줄어드는 시간 비율(추정): AI 중심은 판정 기준(절반 이상 단축)의 하한인 1/2, AI 보조는 사람이 주도해서 더 적게 1/4로 센다.
// 같은 '노출'이라도 내 상황에 따라 AI 중심 → AI 보조로 바뀌면 숫자에 드러나야 한다(라이브 시험에서 발견, 2026-10-29).
const CUT = { major: 1 / 2, assist: 1 / 4, human: 0, away: 0 }
// 새 표본 100과업 검증(eval/new100_report.md): 사람과 AI의 노출 판정 비교. 화면에 숨기지 않는다.
const CHECK = { n: 100, agree: 78, human: 28, ai: 38 }

// 서버 함수 호출. 서버 제한시간(vercel.json maxDuration)보다 조금 길게 기다린 뒤 끊는다.
// 왜: 네트워크가 멈추면 브라우저는 몇 분씩 기다려 '보통 3~7초' 기다림 화면이 끝나지 않는다(11/3 라이브 점검에서 157초 1건).
// AbortController 는 진행 중인 fetch 를 취소하는 브라우저 기능이다. 취소되면 AbortError 가 난다
async function callApi(url, body, sec) {
  const ac = new AbortController()
  const id = setTimeout(() => ac.abort(), sec * 1000)
  try {
    const r = await fetch(url, body === undefined ? { signal: ac.signal }
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ac.signal })
    const d = await r.json().catch(() => ({}))
    return { r, d }
  } finally {
    clearTimeout(id)
  }
}
const netError = (e) => (e?.name === 'AbortError' ? '응답이 너무 늦어요. 잠시 뒤 다시 해 주세요.' : '인터넷 연결을 확인하고 다시 해 주세요.')

const isTask = (t) => t.label !== '과업아님'
const isExposed = (t) => t.label === 'E1' || t.label === 'E2'
// AI 근거 문장에 가끔 섞이는 내부 라벨(E0/E1/E2)은 사용자에게 의미가 없어 풀어서 보여 준다
// 'LLM'은 일반 사용자에게 낯선 말이라 '생성형 AI'로 바꿔 보인다
// 바꾼 낱말의 받침에 맞춰 뒤 조사도 고른다(LLM으로 → 생성형 AI로, E0로 → 사람 중심으로). 전수 점검에서 'AI으로'·'중심로'가 보여 고침(2026-11-03)
const TERMS = { LLM: ['생성형 AI', false], E0: ['사람 중심', true], E1: ['AI 단독', true], E2: ['AI+도구', false] } // [보일 말, 받침 있음]
const JOSA = [['이에요', '예요'], ['이며', '며'], ['이고', '고'], ['이나', '나'], ['이라', '라'], ['으로', '로'], ['이', '가'], ['은', '는'], ['을', '를'], ['과', '와']]
const JOSA_RE = new RegExp(`\\b(LLM|E[012])\\b(${JOSA.flat().sort((a, b) => b.length - a.length).join('|')})?`, 'g')
const cleanReason = (s) => (s || '').replace(JOSA_RE, (m, w, j, at, all) => {
  const [word, batchim] = TERMS[w]
  if (!j) return word
  // '이' 뒤에 글자가 붙으면 주격이 아니라 '이다'(LLM이지만 → 생성형 AI지만)
  if (j === '이' && /[가-힣]/.test(all[at + m.length] || '')) return word + (batchim ? '이' : '')
  const pair = JOSA.find((p) => p.includes(j))
  return word + pair[batchim ? 0 : 1]
})
// 이름 뒤 조사를 고르려고 받침을 본다. '일반행정공무원(조세, 관세 제외)'처럼 괄호로 끝나면 괄호 앞 글자로 읽는다
const hasBatchim = (w) => { const c = w.replace(/\([^)]*\)$/, '').trim().slice(-1).charCodeAt(0) - 0xAC00; return !(c >= 0 && c < 11172 && c % 28 === 0) }
// 과업 이름: 과업 문장의 첫 마디(쉼표·'하고' 앞)만. 전체 문장은 과업을 누르면 보인다
const shortName = (s) => {
  const t = (s || '').replace(/^\[[^\]]*\]\s*/, '').split(/[,，]|하고 |하며 |하여 /)[0].replace(/[.。]$/, '').trim()
  return t.length > 22 ? `${t.slice(0, 21)}…` : t
}
const nameOf = (t) => t.short || shortName(t.text)
// 목록에 보이는 근거: 쉬운 말로 다듬은 한 문장(why). 내 상황·다시 판단으로 바뀐 과업은 그 판정의 근거를 그대로 보여 준다
const whyOf = (t) => (t.why && !t.changed ? t.why : cleanReason(t.reason))
// 과업의 종류: AI 중심(AI가 대부분 하고 사람은 검토) / AI 보조(사람이 하고 AI가 거듦) / 사람 중심 / 내 일 아님
const kindOf = (t) => (t.notMine ? 'away' : !isExposed(t) ? 'human' : t.role === '보조형' ? 'assist' : 'major')
const KIND = {
  major: { name: 'AI 중심', explain: 'AI가 초안이나 처리를 대부분 하고, 사람은 확인하고 책임지는 일이에요.' },
  assist: { name: 'AI 보조', explain: '사람이 주도하고, AI는 검색·계산·초안으로 거드는 일이에요.' },
  human: { name: '사람 중심', explain: '현장 판단, 대면, 몸으로 하는 일처럼 AI로 시간을 절반 넘게 줄이기 어려운 일이에요.' },
  away: { name: '내 일 아님', explain: '내 상황에서는 하지 않는 일이라 시간 계산에서 뺐어요.' },
}
const fmtHours = (h) => {
  const m = Math.round((h * 60) / 5) * 5
  return m >= 60 ? `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ''}` : `${m}분`
}
const reduceMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
// 넓은 화면인지. 창 크기를 바꾸면 따라간다
function useWide(px = 1024) {
  const query = `(min-width: ${px}px)`
  const [wide, setWide] = useState(() => !!window.matchMedia?.(query).matches)
  useEffect(() => {
    const m = window.matchMedia?.(query)
    if (!m) return undefined
    const on = (e) => setWide(e.matches)
    m.addEventListener('change', on)
    return () => m.removeEventListener('change', on)
  }, [query])
  return wide
}
// 숫자가 바뀌면 0.6초 동안 이전 값에서 새 값으로 굴러가듯 바뀐다(내 상황 반영 뒤 무엇이 바뀌었는지 눈에 띄게). 움직임 줄이기면 바로 바뀐다
// requestAnimationFrame: 브라우저가 다음 화면을 그리기 직전에 함수를 불러 주는 기능(부드러운 애니메이션용)
function useCountUp(v) {
  const [shown, setShown] = useState(v)
  const cur = useRef(v)
  useEffect(() => {
    if (reduceMotion() || cur.current === v) { cur.current = v; setShown(v); return undefined }
    const a = cur.current
    const t0 = performance.now()
    let raf
    const step = (now) => {
      const k = Math.min(1, (now - t0) / 600)
      cur.current = a + (v - a) * (1 - (1 - k) ** 3)
      setShown(cur.current)
      if (k < 1) raf = requestAnimationFrame(step)
    }
    raf = requestAnimationFrame(step)
    return () => cancelAnimationFrame(raf)
  }, [v])
  return shown
}
// 화면 전환 애니메이션: 브라우저가 지원하면(View Transitions) 부드럽게 바꾸고, 아니면 그냥 바꾼다
const withTransition = (fn) => {
  if (!document.startViewTransition || reduceMotion()) return fn()
  // 연달아 누르면 앞 전환이 취소되며 AbortError 로 끝난다. 화면은 이미 바뀌었으므로 오류로 남기지 않는다
  document.startViewTransition(() => flushSync(fn)).ready.catch(() => {})
}

export default function App() {
  const [data, setData] = useState(null) // 직업 목록(가벼운 index)과 채점 메타
  const [error, setError] = useState('')
  const [loadingJob, setLoadingJob] = useState(false)
  const [job, setJob] = useState(null)
  const [page, setPage] = useState('main') // main | privacy (개인정보 처리방침) | method (진단 방법과 검증 결과)

  // 직업 목록(정적 JSON, 약 55KB)을 한 번 불러온다. 서버에 아무것도 보내지 않는다.
  useEffect(() => {
    fetch('/data/jobs/index.json')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then(setData)
      .catch(() => setError('직업 목록을 불러오지 못했어요. 새로고침해 주세요.'))
  }, [])

  // 화면이 바뀌면 맨 위로, 그리고 새 화면 제목으로 포커스를 옮긴다(키보드·스크린리더 사용자도 바뀐 걸 알 수 있게)
  useEffect(() => {
    window.scrollTo(0, 0)
    const h = document.querySelector('main h1')
    if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }) }
  }, [job, page])

  // 고른 직업의 과업·판정 파일만 따로 불러온다(전 직업을 한 번에 받으면 느리다)
  // 요청 번호: 직업을 빠르게 바꾸거나 첫 화면으로 돌아갔을 때, 늦게 도착한 이전 응답이 지금 화면을 덮어쓰지 않게 한다
  const reqRef = useRef(0)
  const jobRef = useRef(null) // 지금 열린 직업(hashchange 처리 함수가 최신 값을 읽게 ref 에 둔다)
  jobRef.current = job
  const loadJob = (jobCd) => {
    const id = ++reqRef.current
    setLoadingJob(true)
    setError('')
    fetch(`/data/jobs/${jobCd}.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then((j) => { if (id === reqRef.current) withTransition(() => setJob(j)) })
      .catch(() => { if (id === reqRef.current) setError('직업 정보를 불러오지 못했어요. 잠시 뒤 다시 골라 주세요.') })
      .finally(() => { if (id === reqRef.current) setLoadingJob(false) })
  }
  // 주소 끝(#/K000007487)에 직업 코드를 둔다. 휴대폰 '뒤로' 버튼이 사이트를 떠나지 않고 첫 화면으로 돌아오고,
  // 같은 직업 진단을 주소로 다시 열 수 있다. 코드만 들어가고 사용자가 적은 내용은 주소에 넣지 않는다.
  useEffect(() => {
    const sync = () => {
      const m = window.location.hash.match(/^#\/(K\d{9})$/)
      const doc = { '#/privacy': 'privacy', '#/method': 'method' }[window.location.hash]
      // 처리방침·검증 결과는 진단 화면을 지우지 않고 위에 띄운다(뒤로 가면 적던 내용·결과가 그대로 남게)
      if (doc) withTransition(() => setPage(doc))
      else if (m) { setPage('main'); if (jobRef.current?.jobCd !== m[1]) loadJob(m[1]) } // 처리방침에서 돌아올 때는 다시 받지 않는다
      else { reqRef.current++; setLoadingJob(false); withTransition(() => { setJob(null); setPage('main') }) }
    }
    sync()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])
  const chooseJob = (summary) => { window.location.hash = `/${summary.jobCd}` }
  const goHome = () => {
    reqRef.current++
    setLoadingJob(false)
    if (window.location.hash) window.location.hash = '' // hashchange 가 화면을 바꾼다
    else withTransition(() => setJob(null))
  }

  return (
    <div className="app">
      <a className="skip" href="#main">본문 바로가기</a>
      <header className="gnb">
        <div className="wrap gnb-in">
          <button className="brand" onClick={goHome} aria-label="내 일 AI 진단 처음 화면으로">
            <Logo /><span>내 일 AI 진단</span>
          </button>
        </div>
      </header>
      {loadingJob && <div className="loadbar" role="progressbar" aria-label="직업 정보를 불러오는 중" />}
      <main id="main" className="wrap">
        {error && <p className="alert" role="alert">{error}</p>}
        {page === 'privacy' && <Privacy appealUrl={APPEAL_URL} backLabel={job ? `${job.jobNm} 진단으로` : '홈'}
          onBack={() => { window.location.hash = job ? `/${job.jobCd}` : '' }} />}
        {page === 'method' && <Method appealUrl={APPEAL_URL} backLabel={job ? `${job.jobNm} 진단으로` : '홈'}
          onBack={() => { window.location.hash = job ? `/${job.jobCd}` : '' }} />}
        {page === 'main' && !job && <Home jobs={data?.jobs} meta={data?.meta} onPick={chooseJob} busy={loadingJob} />}
        {job && <div hidden={page !== 'main'}><Plan key={job.jobCd} job={job} allJobs={data?.jobs} onBack={goHome} onPickJob={chooseJob} /></div>}
      </main>
      {/* 꼬리말: 공공 누리집 관례대로 출처·고지·저작권만 짧게(음슴체). 서비스 설명은 첫 화면에 둔다 */}
      <footer className="foot">
        <div className="wrap">
          <p className="foot-name">내 일 AI 진단</p>
          <ul className="foot-list">
            <li>{SOURCE}</li>
            <li>과업 판정·근거·계획 초안은 생성형 AI가 썼어요. 직업의 미래를 예측하지 않아요.</li>
            <li>고용24 OpenAPI 활용 해커톤 출품작이고, 고용24·한국고용정보원의 공식 서비스가 아니에요.</li>
          </ul>
          {/* 작성지침: 처리방침은 다른 고지와 구별되게(굵게) 모든 화면에서 찾기 쉬운 곳에 둔다 */}
          <p className="foot-links"><a href="#/privacy"><b>개인정보 처리방침</b> 및 이용 안내</a><a href="#/method">진단 방법과 검증 결과</a></p>
          <p className="foot-copy">© 2026 내 일 AI 진단. All rights reserved.</p>
        </div>
      </footer>
    </div>
  )
}

// 로고: 하루 시간 막대(AI 중심·AI 보조·사람 중심)를 줄인 모양. 결과 화면의 막대와 같은 언어다
function Logo() {
  return (
    <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true" className="logo">
      <rect width="28" height="28" rx="6" fill="#0B50D0" />
      <rect x="6" y="8" width="16" height="3.5" rx="1.75" fill="#fff" />
      <rect x="6" y="14" width="10" height="3.5" rx="1.75" fill="#B1CEFB" />
      <rect x="6" y="20" width="6" height="3.5" rx="1.75" fill="#86AFF9" />
    </svg>
  )
}
const Icon = {
  search: <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" strokeWidth="2" /><path d="M15.5 15.5L21 21" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>,
  chevron: <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>,
  back: <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6l-6 6 6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>,
  info: <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M12 11v6M12 7.5v.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>,
  out: <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>,
  close: <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>,
}

// ───────────────────────── 첫 화면 ─────────────────────────
function Home({ jobs, meta, onPick, busy }) {
  const [q, setQ] = useState('')
  const [aiOpen, setAiOpen] = useState(false) // '하는 일로 찾기'(AI)를 펼쳤는지
  // 두 칸 배치(900px 이상)에서는 처음부터 펼친다. 접혀 있으면 오른쪽 상자 아래가 비어 어색했고(11/2 사용자 지적), 실시간 AI도 눈에 띈다
  const twoCol = useWide(900)
  const norm = (s) => s.replace(/\s/g, '').toUpperCase()
  const nq = norm(q)
  // 일상 표현(선생님·요리사·콜센터 등)은 고용24 직업명 표현으로도 함께 찾는다(aliases.js)
  const extra = useMemo(() => aliasTerms(q), [q])
  const matched = useMemo(() => {
    if (!jobs || !nq) return []
    const keys = [nq, ...extra.map(norm)]
    return jobs.filter((j) => keys.some((k) => norm(j.jobNm).includes(k) || norm(j.group).includes(k)))
  }, [jobs, nq, extra])
  const quick = useMemo(() => (jobs ? QUICK.map((n) => jobs.find((j) => j.jobNm === n)).filter(Boolean) : []), [jobs])
  return (
    <section className="home">
      <div className="hero">
        <h1>내 직업의 하루,<br />AI로 얼마나 달라질까요?</h1>
        <p className="lead">고용24 직업정보의 과업을 하나씩 생성형 AI가 진단해요. 어떤 일은 AI로 줄일 수 있고 어떤 일은 계속 사람 몫인지, 근거와 함께 1분 안에 보여 드려요. 로그인은 필요 없어요.</p>
      </div>

      <div className="card search-card">
        <label htmlFor="job-q" className="label">직업명으로 찾기</label>
        <div className="search-box">
          {Icon.search}
          <input id="job-q" type="search" placeholder="예: 회계, 간호, 사회복지" value={q} autoComplete="off" enterKeyHint="search"
            onChange={(e) => setQ(e.target.value)} />
        </div>
        {!nq && quick.length > 0 && (
          <>
            <p className="sub-label">많이 찾는 직업</p>
            <div className="chips" aria-label="많이 찾는 직업">
              {quick.map((j) => <button key={j.jobCd} className="chip" disabled={busy} onClick={() => onPick(j)}>{j.jobNm.replace(/\(.*\)$/, '')}</button>)}
            </div>
            {!aiOpen && !twoCol && <button className="link ai-open" onClick={() => setAiOpen(true)}>직업명을 모르겠어요, 하는 일로 찾기</button>}
          </>
        )}
        {nq && (
          <>
            <p className="hint" aria-live="polite">
              {matched.length ? `검색 결과 ${matched.length}개${matched.length > 40 ? ', 앞 40개만 보여요' : ''}` : '맞는 직업이 없어요. 이름의 일부만 적거나, 아래에서 하는 일로 찾아보세요.'}
              {matched.length > 0 && extra.length > 0 && <span className="alias-note">고용24 직업명으로 함께 찾은 말: {extra.slice(0, 4).map((t) => `‘${t}’`).join(', ')}</span>}
            </p>
            <ul className="results">
              {matched.slice(0, 40).map((j) => (
                <li key={j.jobCd}>
                  <button onClick={() => onPick(j)} disabled={busy}>
                    <span><span className="r-name">{j.jobNm}</span><span className="r-meta">{j.group}, 과업 {j.n}개</span></span>
                    {Icon.chevron}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {/* 검색이 0건이거나 직접 펼쳤을 때: 하는 일 설명으로 AI가 가까운 직업을 고른다 */}
        {((nq && jobs && matched.length === 0) || ((aiOpen || twoCol) && !nq)) && <AIFind jobs={jobs} onPick={onPick} busy={busy} />}
        {!jobs && <p className="hint">직업 목록을 불러오는 중이에요.</p>}
      </div>

      <section className="how" aria-labelledby="how-h">
        <h2 id="how-h">이렇게 진단해요</h2>
        <ol>
          <li><b>1</b><div><strong>직업 고르기</strong><span>고용24 직업정보 492개 직업 중에서 찾아요.</span></div></li>
          <li><b>2</b><div><strong>과업별 진단 보기</strong><span>과업마다 AI로 시간을 절반 넘게 줄일 수 있는지, 그 근거를 봐요.</span></div></li>
          <li><b>3</b><div><strong>내 상황으로 다시 진단</strong><span>일하는 곳을 한두 문장으로 적으면 AI가 내 상황에 맞춰 다시 판단해요.</span></div></li>
          <li><b>4</b><div><strong>다음 행동 찾기</strong><span>NCS 능력단위별로 내 역량을 겹쳐 보고, 고용24 훈련과정이나 인접 직업으로 이어 가요.</span></div></li>
        </ol>
      </section>

      <div className="notice" role="note">
        <span className="notice-ic">{Icon.info}</span>
        <div>
          <p className="notice-title">생성형 AI를 사용하는 서비스예요</p>
          <p>과업 판정과 근거는 생성형 AI가 썼어요. 판정 기준은 하나예요.</p>
          <p className="notice-q">{meta?.rubricQuestion || '같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?'}</p>
          <p>사람이 직접 판정한 {CHECK.n}개 과업과 비교하면 {CHECK.agree}%가 같았어요. 줄일 수 있다고 본 과업은 사람 {CHECK.human}%, AI {CHECK.ai}%로 AI가 더 높게 보는 편이에요.</p>
          <p>적어 주신 내용은 서버에 저장하지 않아요.</p>
          <p className="notice-link"><a href="#/method">진단 방법과 검증 결과 보기</a></p>
        </div>
      </div>
    </section>
  )
}

// 하는 일로 찾기를 기다리는 화면. 버튼만 도는 3~5초는 멈춘 것처럼 느껴졌다(10/31 S21 점검).
// 실제 직업 이름이 흘러가고 그 아래에 결과가 들어올 자리 3칸을 미리 잡아, 무엇을 하는 중인지와 곧 무엇이 나올지를 보여 준다.
// 흘러가는 이름은 결과가 아니라 비교 대상이고, 진행률은 지어내지 않는다(시간은 실제 경과 초만)
function FindWait({ text, jobs }) {
  const [s, setS] = useState(0)
  const boxRef = useRef(null)
  const names = useMemo(() => {
    const all = (jobs || []).map((j) => j.jobNm.replace(/\(.*\)$/, ''))
    const step = Math.max(1, Math.floor(all.length / 18)) // 목록이 분류 순이라 일정한 간격으로 뽑으면 여러 분야가 섞인다
    return all.filter((_, i) => i % step === 0).slice(0, 18)
  }, [jobs])
  useEffect(() => {
    const id = setInterval(() => setS((x) => x + 1), 1000)
    // 휴대폰에서는 입력 칸을 벗어나면 키보드가 내려가며 화면이 움직인다. 기다림 화면이 가운데 오게 맞춘다
    document.activeElement?.blur?.()
    boxRef.current?.scrollIntoView({ block: 'center', behavior: reduceMotion() ? 'auto' : 'smooth' })
    return () => clearInterval(id)
  }, [])
  return (
    <div className="find-wait" ref={boxRef}>
      <div className="wait-head">
        <div className="wait-art" aria-hidden="true"><i /><i /><i /></div>
        <div>
          <p className="wait-title" role="status">492개 직업과 비교하고 있어요</p>
          <p className="wait-time" aria-hidden="true">{s}초 지남 · 보통 3~7초</p>
        </div>
      </div>
      <p className="wait-quote"><span>내가 적은 일</span>{text}</p>
      <div className="fw-reel" aria-hidden="true">
        <ul>{[...names, ...names].map((n, i) => <li key={i}>{n}</li>)}</ul>
      </div>
      <p className="fw-next">가까운 직업 3개가 여기에 나와요</p>
      <ul className="fw-slots" aria-hidden="true">{[0, 1, 2].map((i) => <li key={i}><span /><span /></li>)}</ul>
    </div>
  )
}

// 하는 일로 직업 찾기(AI): 직업명을 몰라도 한두 문장으로 492개 중 가까운 직업 3개를 고른다(/api/findjob, 저장하지 않음)
function AIFind({ jobs, onPick, busy }) {
  const [text, setText] = useState('')
  const [st, setSt] = useState({ status: 'idle' })
  const resRef = useRef(null)
  const run = async () => {
    const t = text.trim()
    if (t.length < 5) return setSt({ status: 'error', error: '하는 일을 5자 이상 적어 주세요.' })
    setSt({ status: 'loading' })
    try {
      // 같은 문장을 다시 찾으면 캐시로 바로 끝난다. 기다림 화면이 번쩍이고 사라지지 않게 최소 0.6초는 보여 준다
      const [{ r, d }] = await Promise.all([
        callApi('/api/findjob', { text: t }, 45),
        new Promise((ok) => { setTimeout(ok, reduceMotion() ? 0 : 600) }),
      ])
      if (!r.ok || !d.ok || !Array.isArray(d.picks)) return setSt({ status: 'error', error: d.error || '찾지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setSt({ status: 'done', picks: d.picks })
    } catch (e) {
      setSt({ status: 'error', error: netError(e) })
    }
  }
  useEffect(() => {
    if (st.status === 'done') resRef.current?.scrollIntoView({ block: 'nearest', behavior: reduceMotion() ? 'auto' : 'smooth' })
  }, [st.status])
  if (st.status === 'loading') return <div className="aifind"><FindWait text={text.trim()} jobs={jobs} /></div>
  return (
    <div className="aifind">
      <label htmlFor="aifind-t" className="label">하는 일로 찾기 <span className="tag ai">AI</span></label>
      <p className="fine">직업명을 몰라도 돼요. 하는 일을 한두 문장으로 적으면 생성형 AI가 492개 직업 중 가까운 직업을 골라 드려요. 적은 내용은 저장하지 않아요.</p>
      <textarea id="aifind-t" rows="2" maxLength={200} value={text} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); run() } }}
        placeholder="예: 요양원에서 어르신 식사와 목욕을 도와드려요" />
      <div className="actions">
        <button className="btn secondary" onClick={run}>가까운 직업 찾기</button>
      </div>
      {st.status === 'error' && <p className="alert" role="alert">{st.error}</p>}
      {st.status === 'done' && (
        st.picks.length > 0
          ? (
            <div aria-live="polite" ref={resRef}>
              <ul className="results">
                {st.picks.map((p, i) => (
                  <li key={p.jobCd} className="pick-in" style={{ animationDelay: `${i * 90}ms` }}>
                    <button onClick={() => onPick({ jobCd: p.jobCd })} disabled={busy}>
                      <span><span className="r-name">{p.jobNm}</span><span className="r-meta">{p.why}</span></span>
                      {Icon.chevron}
                    </button>
                  </li>
                ))}
              </ul>
              <p className="fine">생성형 AI가 고른 후보예요 <span className="tag ai">AI 작성</span> 맞지 않으면 다르게 적어 보세요.</p>
            </div>
          )
          : <p className="desc" aria-live="polite">하는 일로 읽히지 않아요. “~를 해요”처럼 하는 일을 적어 주세요.</p>
      )}
    </div>
  )
}

// ───────────────────────── 직업 진단 화면 ─────────────────────────
const TABS = [['result', '진단 결과'], ['me', '내 상황'], ['info', '직업 정보'], ['next', '다음 단계']]

// 탭 4개로 한 화면에 하나의 일만 보인다. 탭 안의 내용은 처음 열 때 한 번 만들고 그 뒤엔 숨기기만 해서,
// 적던 글이나 만든 계획이 탭을 옮겨도 남는다.
function Plan({ job, allJobs, onBack, onPickJob }) {
  const base = useMemo(() => job.tasks.filter(isTask), [job])
  const notTasks = job.tasks.filter((t) => !isTask(t))
  const [tab, setTab] = useState('result')
  // 지금 보고 있는 탭(기다리는 동안 다른 탭으로 옮겼는지 알려고 ref 로도 둔다. ref 는 값이 바뀌어도 화면을 다시 그리지 않는 상자다)
  const tabNow = useRef('result')
  const [toast, setToast] = useState(null) // { text, action } 화면 아래에 잠깐 뜨는 알림
  const [nextFocus, setNextFocus] = useState(null) // 매트릭스에서 고른 능력단위 → 훈련과정 조회에 쓸 NCS 세분류
  const [visited, setVisited] = useState({ result: true })
  const [weights, setWeights] = useState({}) // 과업 id → 0~3 (기본 2)
  const [custom, setCustom] = useState([]) // 직접 더한 과업(서버에 저장하지 않음)
  const [ctx, setCtx] = useState({ status: 'idle' }) // 내 상황 반영 결과(done 일 때 입력한 문장 text 포함)
  const [draft, setDraft] = useState('') // 내 상황 입력 칸의 글. 결과 화면의 예시 버튼도 채우므로 여기에 둔다
  const [courses, setCourses] = useState([]) // 화면에 보이는 훈련과정(90일 계획에서 고르게 하려고 올려 둔다)
  const [view, setView] = useState('general') // general | mine
  const [reviews, setReviews] = useState({}) // 과업 id → 재심 결과(반영한 것만)
  const [hours, setHours] = useState(8)
  const [filter, setFilter] = useState('all') // all | ai | human
  const [sel, setSel] = useState(null)
  const [closing, setClosing] = useState(false)
  const tabsRef = useRef(null)
  const gridRef = useRef(null)
  const wide = useWide()

  // 상세 닫기: 시트가 내려가는 애니메이션(0.2초)을 보여 준 뒤 지운다
  const close = () => {
    if (reduceMotion()) return setSel(null)
    setClosing(true)
    setTimeout(() => { setSel(null); setClosing(false) }, 200)
  }
  // Esc 로 상세를 닫고, 휴대폰에서 시트가 열려 있는 동안 뒤 화면이 스크롤되지 않게 한다. 정리 함수는 반드시 함수를 돌려준다
  useEffect(() => {
    if (sel === null || wide) return undefined // 넓은 화면의 상세는 목록 옆에 늘 있어 닫을 시트가 없다
    const onKey = (e) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    const lock = window.matchMedia('(max-width: 1023px)').matches
    if (lock) document.body.style.overflow = 'hidden'
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = '' }
  }, [sel, wide])

  useEffect(() => {
    if (!toast) return undefined
    const id = setTimeout(() => setToast(null), 8000)
    return () => clearTimeout(id)
  }, [toast])

  const go = (t) => {
    setTab(t)
    tabNow.current = t
    setVisited((v) => ({ ...v, [t]: true }))
    // 탭 줄이 화면 위에 붙어 있으면 그 자리로, 아니면 그대로 둔다(제목을 다시 보지 않아도 되게)
    const top = tabsRef.current ? tabsRef.current.getBoundingClientRect().top + window.scrollY : 0
    if (window.scrollY > top) window.scrollTo({ top, behavior: reduceMotion() ? 'auto' : 'smooth' })
  }
  const wOf = (id) => weights[id] ?? 2
  // 화면에 쓰는 '지금 판정' = 재심 반영 > (내 상황 보기일 때) 내 상황 판정 > 일반 판정
  const tasks = useMemo(() => {
    const mine = view === 'mine' && ctx.status === 'done'
    let rev = 0
    return [...base, ...custom].map((t) => {
      const c = mine ? ctx.items[t.id] : null
      const r = reviews[t.id]
      let out = { ...t, notMine: false, changed: false, source: 'general' }
      if (c) {
        const next = { ...out, label: c.label, role: c.role, notMine: c.notMine }
        out = { ...next, reason: c.reason, changed: c.notMine || c.label !== t.label || kindOf(next) !== kindOf(out), source: 'context', before: t }
      }
      if (r) out = { ...out, label: r.label, role: r.role, reason: r.reason, changed: true, source: 'review', before: out.before || t }
      if (out.changed) out.rev = ++rev
      return out
    })
  }, [base, custom, ctx, view, reviews])

  const inPlan = tasks.filter((t) => wOf(t.id) > 0 && !t.notMine)
  const off = tasks.filter((t) => wOf(t.id) === 0 || t.notMine)
  const wSum = inPlan.reduce((a, t) => a + wOf(t.id), 0)
  const hOf = (t) => (wSum && wOf(t.id) > 0 && !t.notMine ? (hours * wOf(t.id)) / wSum : 0)
  const exposed = inPlan.filter(isExposed)
  const freed = inPlan.reduce((a, t) => a + hOf(t) * CUT[kindOf(t)], 0)
  // 넓은 화면은 오른쪽 칸이 언제나 목록과 이어지도록, 아직 고르지 않았으면 맨 위 과업을 보여 준다. 휴대폰은 시트라 고를 때만 연다
  const detailId = sel ?? (wide ? (inPlan.find(isExposed) || inPlan[0])?.id ?? null : null)
  const selected = tasks.find((t) => t.id === detailId)
  const changedCount = tasks.filter((t) => t.changed).length
  // 같은 시간 배분으로 재서 일반 진단과 내 상황 반영의 차이만 남긴다(CtxDiff 의 전후 숫자)
  const measure = (list) => {
    const on = list.filter((t) => wOf(t.id) > 0 && !t.notMine)
    const sum = on.reduce((a, t) => a + wOf(t.id), 0)
    const hr = (t) => (sum ? (hours * wOf(t.id)) / sum : 0)
    return {
      share: hours ? on.filter(isExposed).reduce((a, t) => a + hr(t), 0) / hours : 0,
      freed: on.reduce((a, t) => a + hr(t) * CUT[kindOf(t)], 0),
    }
  }
  const generalTasks = [...base, ...custom].map((t) => (reviews[t.id] ? { ...t, label: reviews[t.id].label, role: reviews[t.id].role } : t))

  // 내 상황으로 과업 전체를 다시 판정한다. 입력 칸과 결과 화면의 예시 버튼이 함께 쓴다
  const runCtx = async (context, example = false) => {
    if (context.length < 5) return setCtx({ status: 'error', error: '어떤 곳에서 어떻게 일하는지 5자 이상 적어 주세요.' })
    setCtx({ status: 'loading', text: context })
    const list = [...base, ...custom]
    try {
      const { r, d } = await callApi('/api/context', { job: job.jobNm, context, tasks: list.map((t) => ({ id: t.id, text: t.text, label: t.label, role: t.role })) }, 65)
      if (!r.ok || !d.ok || !Array.isArray(d.items)) return setCtx({ status: 'error', error: d.error || '다시 진단하지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setCtx({ status: 'done', text: context, example, read: d.read || [], items: Object.fromEntries(d.items.map((i) => [i.id, i])) })
      setView('mine')
      // 바뀐 과업 수(알림 문구용). tasks 의 '변경' 표시와 같은 기준이다
      const n = d.items.filter((i) => {
        const t = list.find((x) => x.id === i.id)
        return t && (i.notMine || i.label !== t.label || kindOf({ ...t, label: i.label, role: i.role }) !== kindOf(t))
      }).length
      // 기다리는 동안 다른 탭으로 옮겼으면 억지로 끌고 오지 않고 알림만 띄운다
      if (tabNow.current === 'me') go('result')
      else setToast({ text: `내 상황을 반영했어요. 바뀐 과업 ${n}개`, action: () => go('result') })
    } catch (e) {
      setCtx({ status: 'error', error: netError(e) })
    }
  }
  const tryExample = (text) => { setDraft(text); go('me'); runCtx(text, true) }
  // 비교 카드나 '바뀐 과업'에서 고른 과업을 보여 준다. 넓은 화면은 상세가 아래층에 있어 그 자리까지 내려간다
  const showTask = (id) => {
    setSel(id)
    if (tab !== 'result') go('result')
    if (wide) requestAnimationFrame(() => gridRef.current?.scrollIntoView({ block: 'start', behavior: reduceMotion() ? 'auto' : 'smooth' }))
  }

  return (
    <section className="job">
      <nav className="crumb" aria-label="현재 위치">
        <ol>
          <li><button onClick={onBack}>홈</button></li>
          <li>직업 진단</li>
          <li aria-current="page">{job.jobNm}</li>
        </ol>
      </nav>
      <div className="job-head">
        <div>
          <h1>{job.jobNm}</h1>
          <p className="job-meta">{job.group}, 과업 {base.length}개</p>
        </div>
        <button className="btn ghost sm" onClick={onBack}>다른 직업 찾기</button>
      </div>

      <div className="tabs-wrap" ref={tabsRef}>
        <div className="tabs" role="tablist" aria-label="진단 화면">
          {TABS.map(([k, label]) => (
            <button key={k} role="tab" id={`tab-${k}`} aria-controls={`panel-${k}`} aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => go(k)}>
              {label}{k === 'me' && changedCount > 0 && <span className="tab-count" aria-label={`변경 ${changedCount}개`}>{changedCount}</span>}
            </button>
          ))}
        </div>
      </div>

      <div className="panel" role="tabpanel" id="panel-result" aria-labelledby="tab-result" hidden={tab !== 'result'}>
        {/* 직업 한 줄 요약(19_task_coach.py). 내 상황을 반영해 보는 중에는 일반 진단 기준 문장이라 숨긴다 */}
        {job.summary && view === 'general' && <p className="job-sum">{job.summary} <span className="tag ai">AI 작성</span></p>}
        {ctx.status === 'done' && (
          <div className="seg-row">
            <div className="seg" role="group" aria-label="진단 기준">
              <button className={view === 'general' ? 'on' : ''} aria-pressed={view === 'general'} onClick={() => setView('general')}>일반 진단</button>
              <button className={view === 'mine' ? 'on' : ''} aria-pressed={view === 'mine'} onClick={() => setView('mine')}>내 상황 반영</button>
            </div>
            <button className="link" onClick={() => go('me')}>내 상황 고치기</button>
          </div>
        )}
        {/* 다시 진단한 직후 가장 궁금한 건 '무엇이 왜 바뀌었나'라서 요약보다 위에 둔다 */}
        {ctx.status === 'done' && view === 'mine' && <CtxDiff ctx={ctx} tasks={tasks} before={measure(generalTasks)} after={measure(tasks)} onPick={showTask} />}
        {/* 넓은 화면은 두 층이다. 위층: 요약과 492개 중 위치를 같은 높이로. 아래층: 과업 목록과 상세(목록-상세).
            예전에는 상세를 고르기 전에도 오른쪽에 분포 그래프가 붙어 있어, 왼쪽 목록과 무관한 상자가 따라다녔다(11/2 사용자 지적) */}
        <div className="result-top">
          <Summary hours={hours} setHours={setHours} inPlan={inPlan} hOf={hOf} freed={freed} touched={Object.keys(weights).length > 0} onTune={() => go('me')} />
          <div className="top-pos"><Position jobs={allJobs} job={job} compact mine={view === 'mine'} /></div>
        </div>
        {/* 시간 요약이 먼저 보여야 해서(11/4 사용자 요청) 예시 상황 입구는 요약과 과업별 진단 사이에 둔다. 먼저 위쪽에 두었을 때는 첫 화면에서 버튼이 바로 보였지만 요약이 아래로 밀렸다 */}
        {ctx.status !== 'done' && (
          <div className="callout">
            <p className="callout-title">일하는 곳에 따라 결과가 달라요</p>
            <p>지금은 전산화된 보통 직장 기준이에요. 예시를 누르면 AI가 과업 {base.length}개를 실제로 다시 판정해요. <button className="link inline" onClick={() => go('me')}>내 상황 직접 적기</button></p>
            <div className="ex-list" role="group" aria-label="예시 상황으로 다시 진단">
              {exampleCtx(base).map((e) => (
                <button key={e.label} className="ex-btn" disabled={ctx.status === 'loading'} onClick={() => tryExample(e.text)}>{e.label}</button>
              ))}
            </div>
          </div>
        )}
        <div className="result-grid" ref={gridRef}>
          <div className="result-main">
            {/* '먼저 내 예상 해보기'는 10/30 MVP 점검에서 뺐다(기획안에 없고 결과 화면에 모드를 하나 더 만들어서) */}
            <TaskList tasks={inPlan} off={off} hOf={hOf} sel={detailId} onPick={setSel} filter={filter} setFilter={setFilter}
              drawKey={`${view}-${ctx.status}-${Object.keys(reviews).length}`}
              onRestore={(id) => setWeights({ ...weights, [id]: 2 })} />
          </div>
          <aside className={`side${selected ? ' open' : ''}${closing ? ' closing' : ''}`} aria-label="과업 상세">
            {selected && <button className="scrim" aria-label="닫기" tabIndex={-1} onClick={close} />}
            <div className="sheet">
              {selected
                ? <RoomDetail key={selected.id} job={job} t={selected} w={wOf(selected.id)} h={hOf(selected)}
                    setW={(w) => setWeights({ ...weights, [selected.id]: w })}
                    review={reviews[selected.id]} onReview={(r) => setReviews({ ...reviews, [selected.id]: r })}
                    onUndo={() => { const n = { ...reviews }; delete n[selected.id]; setReviews(n) }}
                    onClose={close} />
                : <p className="side-empty">과업을 고르면 판정 근거와 다시 판단받기가 여기에 나와요.</p>}
            </div>
          </aside>
        </div>
        {/* 결과를 다 본 사람이 멈추지 않게 다음 행동으로 잇는다(기획안: 진단 → 역량 교차 → 훈련·이동 경로) */}
        <button className="next-cta" onClick={() => go('next')}>
          <span>
            <span className="next-cta-k">다음 단계</span>
            <span className="next-cta-t">능력단위별로 내 역량을 겹쳐 보고, 고용24 훈련과정과 인접 직업을 찾아요</span>
          </span>
          {Icon.chevron}
        </button>
        <p className="trust-line">사람 판정과 {CHECK.agree}% 일치(100개 과업 비교). AI가 사람보다 조금 높게 보는 편이에요. <button className="link" onClick={() => go('info')}>자세히</button></p>
      </div>

      {visited.me && (
        <div className="panel two-col" role="tabpanel" id="panel-me" aria-labelledby="tab-me" hidden={tab !== 'me'}>
          <div className="col-main">
          <ContextBox job={job} base={[...base, ...custom]} ctx={ctx} text={draft} setText={setDraft} onRun={runCtx} tips={waitTips(job)} onPeek={() => go('info')} />
          <details className="fold">
            <summary>내가 하는 과업 고르기 <span className="opt">선택</span></summary>
            <p className="desc">하지 않는 일은 ‘안 해요’, 시간이 많이 드는 일은 ‘많이’로 골라 주세요. 노출 비중과 줄일 수 있는 시간이 내 일 기준으로 바뀌어요. 고르지 않으면 모든 과업을 같은 시간으로 봐요.</p>
            <ul className="wlist">
              {tasks.map((t) => (
                <li key={t.id}>
                  <p className="wname">{nameOf(t)}{t.notMine && <em>, 내 상황상 내 일 아님</em>}</p>
                  {!t.notMine && (
                    <div className="seg sm" role="group" aria-label={`${nameOf(t)}에 쓰는 시간`}>
                      {WEIGHTS.map(([v, label]) => (
                        <button key={v} className={wOf(t.id) === v ? 'on' : ''} aria-pressed={wOf(t.id) === v}
                          onClick={() => setWeights({ ...weights, [t.id]: v })}>{label}</button>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </details>
          <CustomTask job={job} count={custom.length} onAdd={(t) => setCustom([...custom, t])} />
          </div>
          <aside className="col-side">
            {changedCount > 0
              ? (
                <section className="card side-card">
                  <h2 className="side-title">바뀐 과업 <span className="count">{changedCount}</span></h2>
                  <ul className="list">
                    {tasks.filter((t) => t.changed).map((t) => (
                      <li key={t.id}>
                        <button className="list-btn" onClick={() => showTask(t.id)}>
                          <span>
                            <span className="list-title">{nameOf(t)}</span>
                            <span className="list-meta">{t.notMine ? '내 일 아님으로 뺐어요' : `${KIND[kindOf(t.before)].name} → ${KIND[kindOf(t)].name}`}, {t.source === 'review' ? '다시 판단' : '내 상황'}</span>
                          </span>
                          {Icon.chevron}
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )
              : (
                <section className="card side-card">
                  <h2 className="side-title">이렇게 적으면 잘 맞아요</h2>
                  <ul className="tips">
                    <li><strong>일하는 곳</strong><span>업종과 규모. 예: 직원 6명 세무회계 사무소</span></li>
                    <li><strong>쓰는 도구</strong><span>전산화 정도. 예: 증빙은 아직 종이로 받아요</span></li>
                    <li><strong>맡지 않는 일</strong><span>예: 세금 신고는 세무사에게 맡겨요</span></li>
                  </ul>
                  <p className="fine">회사명·실명·연락처는 쓰지 마세요. 적은 내용은 AI 판정에만 쓰고 저장하지 않아요.</p>
                </section>
              )}
          </aside>
        </div>
      )}

      {visited.info && (
        // 넓은 화면: 왼쪽(전망·되는 길·직업 모습), 오른쪽(숫자 카드: 임금·492개 중 위치·믿을 만한가). 휴대폰은 숫자 카드가 먼저 보인다
        <div className="panel two-col info" role="tabpanel" id="panel-info" aria-labelledby="tab-info" hidden={tab !== 'info'}>
          <aside className="col-side">
            <Wage job={job} />
            <Position jobs={allJobs} job={job} />
            <section className="card trust">
              <h2 className="side-title">이 진단을 얼마나 믿을 수 있을까요</h2>
              <p className="trust-big"><strong>{CHECK.agree}%</strong> 사람 판정과 같았어요</p>
              <p>사람이 직접 판정한 {CHECK.n}개 과업과 비교했어요. 줄일 수 있다고 본 과업이 사람 판정은 {CHECK.human}%, AI 판정은 {CHECK.ai}%였어요. 그래서 줄일 수 있는 시간은 낙관적인 쪽일 수 있어요.</p>
              <p><a className="link" href="#/method">진단 방법과 검증 결과 전체 보기</a></p>
            </section>
          </aside>
          <div className="col-main">
            <Facts job={job} />
            <ProfileStrip job={job} />
            {notTasks.length > 0 && (
              <details className="fold">
                <summary>과업이 아닌 문장 {notTasks.length}개는 진단에서 뺐어요</summary>
                <ul>{notTasks.map((t) => <li key={t.id}>{t.text}</li>)}</ul>
              </details>
            )}
          </div>
        </div>
      )}

      {visited.next && (
        <div className="panel" role="tabpanel" id="panel-next" aria-labelledby="tab-next" hidden={tab !== 'next'}>
          <NextSteps job={job} freed={freed} exposedCount={exposed.length} onPickJob={onPickJob} onCourses={setCourses} courses={courses}
            tasks={inPlan} hOf={hOf} focus={nextFocus} setFocus={setNextFocus}
            aiShare={hours ? Math.round((exposed.reduce((a, t) => a + hOf(t), 0) / hours) * 100) : 0} freedText={fmtHours(freed)}
            plan={{ ctxText: ctx.status === 'done' && view === 'mine' ? ctx.text : '', ctxExample: !!ctx.example, changed: changedCount, exposed: exposed.map((t) => ({ name: nameOf(t), kind: kindOf(t) })), human: inPlan.filter((t) => !isExposed(t)).map(nameOf) }} />
        </div>
      )}
      {toast && (
        <div className="toast" role="status">
          <span>{toast.text}</span>
          {toast.action && <button className="toast-btn" onClick={() => { toast.action(); setToast(null) }}>결과 보기</button>}
          <button className="icon-btn sm" aria-label="알림 닫기" onClick={() => setToast(null)}>{Icon.close}</button>
        </div>
      )}
    </section>
  )
}

// 기다리는 동안 번갈아 보여 줄 이 직업의 사실(모두 고용24 직업정보 값이거나 이 서비스의 계산 방식). 지어낸 문장을 넣지 않는다
function waitTips(job) {
  const f = job.facts || {}
  const p = job.profile || {}
  const out = [{ label: '판정 기준', text: '같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가? 이 질문 하나로 과업마다 판정해요.' }]
  if (f.sal) out.push({ label: '고용24 직업정보', text: `${job.jobNm}의 중간 임금은 연 ${f.sal.mid.toLocaleString('ko-KR')}만원이에요(${f.sal.year}년 조사).` })
  if (f.outlook) out.push({ label: '고용24 직업정보', text: f.outlook })
  if (p.infoPct != null) out.push({ label: '고용24 직업정보', text: `${job.jobNm}${hasBatchim(job.jobNm) ? '은' : '는'} 정보를 다루는 활동의 중요도가 전체 직업 중 ${rankText(Math.max(1, 100 - p.infoPct))}예요.` })
  out.push({ label: '계산 방식', text: 'AI 중심 과업은 시간의 절반, AI 보조 과업은 4분의 1을 줄어드는 시간으로 계산해요(추정).' })
  if (f.certs?.length) out.push({ label: '고용24 직업정보', text: `관련 자격에는 ${f.certs.slice(0, 3).join(', ')} 등이 있어요.` })
  out.push({ label: '개인정보', text: '적어 주신 내 상황은 판정에만 쓰고 서버에 저장하지 않아요.' })
  return out
}

// 예시 상황: 입력 없이 한 번 눌러 실제 AI 재판정을 본다. 라이브 측정(11/1)에서 판정이 달라진 상황만 남겼다.
// 작은 회사·AI 도구 도입 예시는 3개 직업 모두 변경 0개라 뺐다. 'AI를 못 쓴다'는 말이 모호하면 사내 도구는 쓴다고 읽어 결과가 흔들려서 분명하게 적었다.
// 맡지 않는 일은 사람 중심 직업에서도 '내 일 아님'으로 결과가 달라진다.
const exampleCtx = (tasks) => {
  const ex = tasks.filter(isExposed)
  const names = (ex.length ? ex : tasks).slice(0, 2).map((t) => `‘${nameOf(t)}’`).join(', ')
  return [
    ...(ex.length ? [{ label: 'AI를 쓸 수 없는 곳이라면', text: '보안 규정상 업무에 생성형 AI를 전혀 쓸 수 없는 곳이에요. 회사 안에도 AI 도구가 없어요.' }] : []),
    { label: '일부를 다른 사람이 맡는다면', text: `${names} 같은 일은 다른 담당자가 맡아요.` },
  ]
}

// 내 상황 반영 결과: 입력 → AI가 읽은 내용 → 숫자 전후 → 바뀐 과업과 이유.
// 숫자만 조용히 바뀌면 AI가 무엇을 했는지 보이지 않는다(11/1 평가에서 찾은 가장 큰 약점).
function CtxDiff({ ctx, tasks, before, after, onPick }) {
  const MAX = 4
  const changed = tasks.filter((t) => t.changed)
  const pct = (v) => `${Math.round(v * 100)}%`
  const move = (a, b) => (a === b
    ? <dd><b>{b}</b> <span className="diff-same">그대로</span></dd>
    : <dd aria-label={`${a}에서 ${b}로`}><s>{a}</s><i aria-hidden="true">→</i><b>{b}</b></dd>)
  // 판정이 그대로여도 AI가 상황을 읽었다는 걸 보여 주려고, 상황을 언급한 근거 한 문장을 고른다
  const sample = changed.length ? null : tasks.find((t) => t.source === 'context' && t.reason && !/관계없|그대로/.test(t.reason))
  return (
    <section className="card diff" aria-labelledby="diff-h">
      <h2 id="diff-h">AI가 과업 {tasks.length}개를 다시 판정했어요 <span className="tag ai">AI 작성</span></h2>
      <p className="diff-quote"><span>{ctx.example ? '예시 상황' : '내가 적은 상황'}</span>{ctx.text}</p>
      {ctx.read.length > 0 && <div className="chips">{ctx.read.map((r) => <span key={r} className="chip sm static">{r}</span>)}</div>}
      <dl className="diff-nums">
        <div><dt>AI가 거드는 일</dt>{move(pct(before.share), pct(after.share))}</div>
        <div><dt>하루에 줄일 수 있는 시간</dt>{move(fmtHours(before.freed), fmtHours(after.freed))}</div>
        <div><dt>바뀐 과업</dt><dd><b>{changed.length}개</b></dd></div>
      </dl>
      {changed.length > 0
        ? (
          <ul className="diff-list">
            {changed.slice(0, MAX).map((t) => (
              <li key={t.id}>
                <button onClick={() => onPick(t.id)}>
                  <span className="diff-name">{nameOf(t)}</span>
                  <span className="diff-kind">{KIND[kindOf(t.before)].name} → {KIND[kindOf(t)].name}</span>
                  <span className="diff-why">{cleanReason(t.reason)}</span>
                </button>
              </li>
            ))}
          </ul>
        )
        : (
          <p className="desc">판정이 바뀐 과업은 없어요. 이 상황에서도 일반 진단과 같다고 봤어요.{sample && <> ‘{nameOf(sample)}’ 근거: {cleanReason(sample.reason)}</>}</p>
        )}
      {changed.length > MAX && <p className="fine">나머지 {changed.length - MAX}개는 아래 과업 목록에서 ‘변경’ 표시로 볼 수 있어요.</p>}
    </section>
  )
}

// 요약: 줄일 수 있는 시간 한 줄과, '지금'과 'AI 활용 시' 하루 시간 막대 두 개
function Summary({ hours, setHours, inPlan, hOf, freed, touched, onTune }) {
  const sum = (k) => inPlan.filter((t) => kindOf(t) === k).reduce((a, t) => a + hOf(t), 0)
  const cnt = (k) => inPlan.filter((t) => kindOf(t) === k).length
  const maj = sum('major')
  const asst = sum('assist')
  const hum = sum('human')
  const pct = (h) => `${hours ? (h / hours) * 100 : 0}%`
  const shown = useCountUp(freed)
  // 기획안의 주 지표 '노출 비중' = 시간 가중으로 AI 중심·보조 과업이 차지하는 몫. 줄어드는 시간(추정 비율 1/2·1/4)과 달리 판정만으로 나온다
  const aiPct = hours ? Math.round(((maj + asst) / hours) * 100) : 0
  if (!inPlan.length) return <div className="card summary"><p className="sum-big">남은 과업이 없어요. ‘내 상황’ 탭에서 과업 시간을 다시 골라 주세요.</p></div>
  return (
    <section className="card summary" aria-labelledby="sum-h">
      <div className="sum-top">
        <h2 id="sum-h">AI를 활용하면 하루에</h2>
        <div className="seg sm" role="group" aria-label="하루 근무 시간">
          {DAY_HOURS.map((h) => <button key={h} className={h === hours ? 'on' : ''} aria-pressed={h === hours} onClick={() => setHours(h)}>{h}시간</button>)}
        </div>
      </div>
      <p className="sum-big"><strong>약 {fmtHours(shown)}</strong> 줄일 수 있어요</p>
      {/* 기획안 지표 '노출 비중'. 본문 글처럼 묻혀서 휴대폰에서 눈에 띄지 않았다(10/30 사용자 확인) → 두 칸 숫자로 따로 세운다 */}
      <dl className="sum-share">
        <div className="ss-ai"><dt>AI가 거드는 일</dt><dd>{aiPct}%</dd></div>
        <div className="ss-hu"><dt>사람 중심 일</dt><dd>{100 - aiPct}%</dd></div>
      </dl>
      <div className="bars">
        <div className="bar-row">
          <span className="bar-name">지금</span>
          <div className="bar" role="img" aria-label={`지금: AI 중심 ${fmtHours(maj)}, AI 보조 ${fmtHours(asst)}, 사람 중심 ${fmtHours(hum)}`}>
            <i className="b-major" style={{ width: pct(maj) }} /><i className="b-assist" style={{ width: pct(asst) }} /><i className="b-human" style={{ width: pct(hum) }} />
          </div>
        </div>
        <div className="bar-row">
          <span className="bar-name">AI 활용 시</span>
          <div className="bar" role="img" aria-label={`AI 활용 시: AI 중심 ${fmtHours(maj * (1 - CUT.major))}, AI 보조 ${fmtHours(asst * (1 - CUT.assist))}, 사람 중심 ${fmtHours(hum)}, 줄어드는 시간 ${fmtHours(freed)}`}>
            <i className="b-major" style={{ width: pct(maj * (1 - CUT.major)) }} /><i className="b-assist" style={{ width: pct(asst * (1 - CUT.assist)) }} /><i className="b-human" style={{ width: pct(hum) }} /><i className="b-free" style={{ width: pct(freed) }} />
          </div>
        </div>
      </div>
      <ul className="legend">
        <li><i className="k-major" />AI 중심 {cnt('major')}개</li>
        <li><i className="k-assist" />AI 보조 {cnt('assist')}개</li>
        <li><i className="k-human" />사람 중심 {cnt('human')}개</li>
        <li><i className="k-free" />줄어드는 시간</li>
      </ul>
      <p className="sum-sub">비율은 하루 시간 기준이에요. AI 중심 과업은 시간의 절반, AI 보조 과업은 4분의 1을 줄어드는 시간으로 셌어요(추정).
        {!touched && <> 과업마다 시간이 같다고 봤어요. <button className="link inline" onClick={onTune}>내 과업 고르기</button></>}</p>
    </section>
  )
}

// 과업 목록: 종류 배지, 이름, 시간, 근거 한 줄. 누르면 상세(휴대폰은 아래에서 올라오는 시트, PC는 오른쪽)
function TaskList({ tasks, off, hOf, sel, onPick, filter, setFilter, drawKey, onRestore }) {
  const ai = tasks.filter(isExposed)
  const human = tasks.filter((t) => !isExposed(t))
  const shown = filter === 'ai' ? ai : filter === 'human' ? human : [...ai, ...human]
  return (
    <section className="tasks" aria-labelledby="tasks-h">
      <div className="tasks-head">
        <h2 id="tasks-h">과업별 진단</h2>
      </div>
      <div className="chips filter" role="group" aria-label="과업 거르기">
        {[['all', `전체 ${tasks.length}`], ['ai', `AI가 거드는 일 ${ai.length}`], ['human', `사람 중심 ${human.length}`]].map(([k, l]) => (
          <button key={k} className={`chip${filter === k ? ' on' : ''}`} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>
        ))}
      </div>
      <p className="fine">근거 문장은 생성형 AI가 썼어요 <span className="tag ai">AI 작성</span></p>
      <ul className="task-list">
        {shown.map((t, i) => {
          const k = kindOf(t)
          // '전체'에서는 AI가 거드는 일 → 사람 중심 일 순서라, 그 경계에 짧은 구분 제목을 둬 목록을 두 덩어리로 훑게 한다
          const sep = filter === 'all' && ai.length > 0 && i === ai.length
          return (
            <li key={`${drawKey}-${t.id}`} style={{ animationDelay: `${Math.min(i, 10) * 30}ms` }} className={`${t.changed ? 'changed' : ''}${sep ? ' sep' : ''}`}>
              {sep && <p className="task-sep">사람 중심 일 {human.length}</p>}
              <button className={`task-row t-${k}${sel === t.id ? ' sel' : ''}`} aria-expanded={sel === t.id} onClick={() => onPick(t.id)}>
                <span className="task-top">
                  <span className={`badge ${k}`}>{KIND[k].name}</span>
                  {t.split && <span className="badge line">판단 갈림</span>}
                  {t.changed && <span className="badge rev">변경</span>}
                  {t.custom && <span className="badge line">검증 전</span>}
                  <span className="task-h">{fmtHours(hOf(t))}</span>
                </span>
                <span className="task-name">{nameOf(t)}</span>
                <span className="task-why">{whyOf(t)}</span>
                <span className="task-go">{Icon.chevron}</span>
              </button>
            </li>
          )
        })}
      </ul>
      {off.length > 0 && filter === 'all' && (
        <details className="fold">
          <summary>하지 않는 일 {off.length}개</summary>
          <ul className="off-list">
            {off.map((t) => (
              <li key={t.id}>
                <span>{nameOf(t)}{t.notMine && <em>, 내 상황상 내 일 아님</em>}</span>
                {!t.notMine && <button className="link" onClick={() => onRestore(t.id)}>다시 넣기</button>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

// 일의 조건: 임금·만족도·전망(212D04), 되는 길·관련 학과·자격(212D01), 직업사전(212D50). 전망은 고용24 문단의 첫 문장을 말투만 바꿔 보인다(17_job_facts.py)
const won = (n) => `${n.toLocaleString('ko-KR')}만원`
// 전체 직업 안의 위치를 말로. '상위 83%'보다 '하위 17%'가 읽기 쉽다
const rankText = (top) => (top <= 50 ? `상위 ${top}%` : `하위 ${Math.max(1, 100 - top)}%`)

// 임금 카드: 중간값을 크게, 아래 25%~위 25% 범위를 막대 위 구간으로 보인다(212D04). 금액·만족도만으로는 높은지 알 수 없어 전체 직업 안의 위치를 붙인다
function Wage({ job }) {
  const f = job.facts || {}
  const s = f.sal
  if (!s) return null
  const max = Math.max(s.high * 1.15, 1)
  const at = (v) => `${(v / max) * 100}%`
  return (
    <section className="card wage">
      <h2 className="side-title">중간 임금(연)</h2>
      <p className="wage-big">{won(s.mid)}</p>
      {s.top != null && <p className="pos-sub wage-rank">전체 직업 중 {rankText(s.top)}</p>}
      <div className="range" role="img" aria-label={`아래 25% ${won(s.low)}, 중간 ${won(s.mid)}, 위 25% ${won(s.high)}`}>
        <span className="range-band" style={{ left: at(s.low), width: `calc(${at(s.high)} - ${at(s.low)})` }} />
        <span className="range-mid" style={{ left: at(s.mid) }} />
      </div>
      <div className="range-labels" aria-hidden="true">
        <span style={{ left: at(s.low) }}>{won(s.low)}</span>
        <span style={{ left: at(s.high) }}>{won(s.high)}</span>
      </div>
      <p className="fine">가운데 50%가 받는 범위(아래 25%~위 25%). {s.year}년 고용24 조사.</p>
      {f.satis != null && <p className="wage-satis"><b>직업 만족도 {f.satis}점</b><span>전체 직업 중 {rankText(f.satisTop)}</span></p>}
    </section>
  )
}

// 492개 직업 중 이 직업의 위치: 'AI로 줄일 수 있는 과업 비율'(일반 진단)의 분포를 10% 구간 막대로 그리고, 이 직업이 든 구간을 강조한다
function Position({ jobs, job, compact, mine: mineView }) {
  const list = (jobs || []).filter((j) => j.e != null)
  const me = job.exposure
  if (!list.length || me == null) return null
  const bins = Array.from({ length: 10 }, () => 0)
  const binOf = (e) => Math.min(9, Math.floor(e * 10))
  list.forEach((j) => { bins[binOf(j.e)] += 1 })
  const mine = binOf(me)
  const peak = Math.max(...bins)
  const higher = list.filter((j) => j.e > me).length
  const top = Math.max(1, Math.round(((higher + 1) / list.length) * 100))
  const W = 300
  const H = compact ? 170 : 120 // compact: 진단 결과 위층에서 옆 요약 카드와 높이를 맞춘다
  const bw = W / 10
  return (
    <section className={`card position${compact ? ' compact' : ''}`} aria-labelledby={`pos-h${compact ? '-c' : ''}`}>
      <h2 id={`pos-h${compact ? '-c' : ''}`} className="side-title">{list.length}개 직업 중 위치</h2>
      <p className="pos-big"><strong>{Math.round(me * 100)}%</strong> AI로 줄일 수 있는 과업 비율</p>
      {/* '높은 쪽 84%'는 낮은 직업인데 높아 보여 헷갈려서, 임금·만족도와 같은 상위/하위 표현으로 맞춘다(11/3 전수 점검) */}
      <p className="pos-sub">{list.length}개 직업 중 {rankText(top)}{me < 0.5 ? ', 사람 몫 과업이 더 많은 직업이에요' : ''}</p>
      {/* 내 상황 반영 보기에서 옆 요약(내 상황 기준)과 숫자가 달라 모순처럼 보였다. 직업끼리는 같은 기준으로 비교해야 해서 값은 두고 기준을 밝힌다(11/3 점검) */}
      {mineView && <p className="pos-sub pos-basis">다른 직업과 같은 일반 진단 기준이에요. 내 상황을 반영한 값은 <span className="nb">요약 카드에</span> 있어요.</p>}
      <svg className="hist" viewBox={`0 0 ${W} ${H + 20}`} role="img"
        aria-label={`${list.length}개 직업의 분포. ${job.jobNm}${hasBatchim(job.jobNm) ? '은' : '는'} ${mine * 10}~${mine * 10 + 10}% 구간이고, 이 구간에 ${bins[mine]}개 직업이 있어요.`}>
        {bins.map((n, i) => {
          const h = peak ? Math.max(2, (n / peak) * H) : 0
          return <rect key={i} x={i * bw + 2} y={H - h} width={bw - 4} height={h} rx="3" className={i === mine ? 'on' : ''} />
        })}
        <line x1="0" x2={W} y1={H + 0.5} y2={H + 0.5} className="axis" />
        <text x="0" y={H + 16} className="tick">0%</text>
        <text x={W / 2} y={H + 16} className="tick" textAnchor="middle">50%</text>
        <text x={W} y={H + 16} className="tick" textAnchor="end">100%</text>
      </svg>
      <p className="fine">막대 높이는 직업 수, 진한 막대가 이 직업이에요. 높다고 일자리가 사라진다는 뜻이 아니라, AI를 활용해 바뀌는 일이 많다는 뜻이에요.</p>
    </section>
  )
}

function Facts({ job }) {
  const f = job.facts || {}
  if (!f.outlook && !f.way && !f.majors?.length) return null
  return (
    <section className="block" aria-labelledby="facts-h">
      <h2 id="facts-h">일의 조건</h2>
      {f.outlook && (
        <div className="quote">
          <p>{f.outlook}</p>
          <p className="fine">고용24 직업정보의 전망을 말투만 바꿔 옮겼어요. 이 서비스의 예측이 아니고, 일의 변화는 과업별 진단과 함께 봐 주세요.</p>
        </div>
      )}
      {(f.way || f.dict || f.majors?.length > 0) && (
        <dl className="dl">
          {f.way && (<div><dt>이 일을 하려면</dt><dd>{f.way}</dd></div>)}
          {f.dict?.eduLevel && (<div><dt>일반적인 학력</dt><dd>{f.dict.eduLevel}</dd></div>)}
          {f.dict?.skillYear && (<div><dt>숙련 기간</dt><dd>{f.dict.skillYear}</dd></div>)}
          {f.majors?.length > 0 && (<div><dt>관련 학과</dt><dd>{f.majors.join(', ')}</dd></div>)}
          {(f.certs?.length > 0 || f.dict?.certLic) && (<div><dt>관련 자격</dt><dd>{f.dict?.certLic || f.certs.join(', ')}</dd></div>)}
          {f.dict?.connectJob && (<div><dt>이어지는 직업</dt><dd>{f.dict.connectJob}</dd></div>)}
        </dl>
      )}
    </section>
  )
}

const copula = (w) => (hasBatchim(w) ? '이에요' : '예요')

// 직업의 특징 탭: [키, 탭 이름, 점수 이름, 고르는 기준]. 한 번에 한 묶음만 보여 줘 긴 화면이 더 길어지지 않게 한다
const TRAITS = [
  ['abil', '능력', '중요도', '이 일을 잘하는 데 중요한 능력 순서예요.'],
  ['knwl', '지식', '중요도', '이 일에 중요한 지식 순서예요.'],
  ['env', '환경', '정도', '일하면서 자주 겪는 환경 순서예요.'],
]

// 고용24가 본 이 직업의 모습(212D05·212D07). 점수만 늘어놓으면 뜻을 알 수 없어(10/30 S21 점검) 막대는 이 직업 안의 점수(5점 만점),
// '상위 %'는 같은 항목을 전체 직업과 비교한 위치로 나눠 보이고, 항목마다 고용24 설명을 붙인다
function ProfileStrip({ job }) {
  const p = job.profile || {}
  const groups = TRAITS.filter(([k]) => p[k]?.length > 0)
  const [tab, setTab] = useState('abil')
  if (!groups.length && p.info == null) return null
  const cur = groups.find(([k]) => k === tab) || groups[0]
  const rows = cur ? p[cur[0]] : []
  const best = rows.reduce((a, r) => (!a || r.top < a.top ? r : a), null)
  return (
    <section className="block" aria-labelledby="prof-h">
      <h2 id="prof-h">고용24가 본 {job.jobNm}</h2>
      {p.info != null && (
        <>
          <p className="desc">{p.info >= p.phys + 15 ? '정보를 다루는 활동이 몸·대면 활동보다 훨씬 중요한 직업이에요.' : p.phys >= p.info + 15 ? '몸이나 현장, 대면으로 하는 활동이 정보 활동보다 더 중요한 직업이에요.' : '정보를 다루는 활동과 몸·대면 활동이 비슷하게 중요한 직업이에요.'}</p>
          <div className="meters">
            <div className="meter">
              <span className="meter-name">정보를 다루는 활동</span>
              <span className="meter-v">{rankText(Math.max(1, 100 - p.infoPct))}</span>
              <span className="meter-bar" aria-hidden="true"><i style={{ width: `${p.infoPct}%` }} /></span>
            </div>
            <div className="meter">
              <span className="meter-name">몸·현장·대면 활동</span>
              <span className="meter-v">{rankText(Math.max(1, 100 - p.physPct))}</span>
              <span className="meter-bar gray" aria-hidden="true"><i style={{ width: `${p.physPct}%` }} /></span>
            </div>
          </div>
          <p className="fine">전체 직업과 비교한 위치예요. 정보 활동이 큰 직업일수록 AI로 줄일 수 있는 과업이 많은 편이었어요(461개 직업 비교).</p>
        </>
      )}
      {cur && (
        <>
          <div className="courses-head traits-head">
            <h3>이 직업의 특징</h3>
            {groups.length > 1 && (
              <div className="seg sm" role="group" aria-label="특징 종류">
                {groups.map(([k, l]) => <button key={k} className={k === cur[0] ? 'on' : ''} aria-pressed={k === cur[0]} onClick={() => setTab(k)}>{l}</button>)}
              </div>
            )}
          </div>
          <p className="fine">{cur[3]}{best?.top <= 25 && <> 가장 두드러진 건 <b>{best.name}</b>{copula(best.name)}.</>} 막대는 이 직업 안의 점수(5점 만점), 상위 %는 같은 항목을 전체 직업과 비교한 위치예요.</p>
          <ul className="traits">
            {rows.map((r) => (
              <li key={r.name}>
                <span className="tr-name">{r.name}</span>
                <span className="tr-top">전체 직업 중 {rankText(r.top)}</span>
                <span className="meter-bar sm" aria-hidden="true"><i style={{ width: `${(r.s / 5) * 100}%` }} /></span>
                <span className="tr-score">{cur[2]} <b>{r.s}</b> / 5</span>
                <span className="tr-desc">{r.desc}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

// 90일 계획 초안(AI). 훈련과정은 화면에 보이는 목록에서만 고르게 한다
function PlanBuilder({ job, freed, courses, plan, competency, auto, onAuto, onDone, onSheet }) {
  const [st, setSt] = useState({ status: 'idle' })
  const boxRef = useRef(null)
  useEffect(() => { // 기다림 화면 머리가 탭 줄에 가리지 않게(내 상황과 같은 처리)
    if (st.status === 'loading') boxRef.current?.scrollIntoView({ block: 'start', behavior: reduceMotion() ? 'auto' : 'smooth' })
  }, [st.status])
  const build = async () => {
    setSt({ status: 'loading' })
    const list = (courses || []).slice(0, 6).map((c) => ({ id: `${c.trprId}-${c.trprDegr}`, title: c.title, org: c.subTitle, start: c.traStartDate }))
    try {
      // 줄어드는 시간은 화면(fmtHours)과 같은 5분 단위로 보낸다. 1분 단위로 보내 화면 '25분'과 계획 '24분'이 어긋났다(11/3 라이브 점검)
      const { r, d } = await callApi('/api/plan', { job: job.jobNm, context: plan.ctxText || undefined, freedMin: Math.round((freed * 60) / 5) * 5, exposed: plan.exposed.slice(0, 12), human: plan.human.slice(0, 12),
        courses: list, adjacent: (job.adjacent || []).map((a) => ({ name: a.jobNm, exposure: a.exposure })), competency: competency.length ? competency : undefined }, 65)
      if (!r.ok || !d.ok || !Array.isArray(d.phases)) return setSt({ status: 'error', error: d.error || '계획을 만들지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setSt({ status: 'done', res: d, list, first: competency[0]?.name })
      onDone(d)
    } catch (e) {
      setSt({ status: 'error', error: netError(e) })
    }
  }
  // 결론 카드에서 왔으면 훈련과정 조회가 끝난 뒤 바로 만든다. 같은 뜻의 버튼을 또 누르지 않게 한다
  useEffect(() => {
    if (auto) { onAuto(); build() }
  }, [auto])
  const titleOf = (id) => (st.list || []).find((c) => c.id === id)?.title
  const linkOf = (id) => (courses || []).find((c) => `${c.trprId}-${c.trprDegr}` === id)
  return (
    <section className="block ctx-box" ref={boxRef}>
      <h3>90일 계획 초안</h3>
      {st.status === 'loading' && (
        <WaitScreen title="AI가 90일 계획 초안을 쓰고 있어요" hint="보통 15~25초"
          items={[...competency.map((c) => c.name), ...plan.exposed.map((x) => x.name), ...(courses || []).slice(0, 3).map((c) => c.title)]} tips={waitTips(job)} />
      )}
      {(st.status === 'idle' || st.status === 'error') && (
        <div className="card">
          <p className="desc">줄어드는 시간과 과업 구성{plan.ctxText ? ', 적어 주신 내 상황' : ''}{competency.length ? ', 내 역량 결과' : ''}로 AI가 3단계 계획 초안을 써요. 위 훈련과정 중에서만 골라요.</p>
          <button className="btn secondary" onClick={build}>90일 계획 만들기</button>
          {st.status === 'error' && <p className="alert" role="alert">{st.error}</p>}
        </div>
      )}
      {st.status === 'done' && (
        <div className="plan90" aria-live="polite">
          {st.first && <p className="plan90-from">내 역량 결론을 반영해 <strong>{st.first}</strong>부터 시작하는 계획이에요.</p>}
          <p className="plan90-sum"><span className="tag ai">AI 작성</span> {st.res.summary}</p>
          <ol className="steps">
            {st.res.phases.map((ph, i) => (
              <li key={ph.label}>
                <span className="step-no">{i + 1}</span>
                <div>
                  <p className="step-head"><strong>{ph.label}</strong> {ph.goal}</p>
                  <ul>
                    {ph.steps.map((s, j) => {
                      const c = s.courseId && linkOf(s.courseId)
                      return <li key={j}>{s.text}{c && <>, <a href={c.titleLink} target="_blank" rel="noopener noreferrer">{(titleOf(s.courseId) || '훈련과정').slice(0, 28)}</a></>}</li>
                    })}
                  </ul>
                </div>
              </li>
            ))}
          </ol>
          {st.res.caution && <p className="fine">확인할 점: {st.res.caution}</p>}
          <p className="fine">초안이에요. 사람이 검토하지 않았고, 직업의 미래를 예측하지 않아요. 저장되지 않으니 필요하면 화면을 캡처해 두세요.</p>
          <div className="actions">
            <button className="link" onClick={onSheet}>상담에 가져갈 한 장 보기</button>
            <button className="link" onClick={() => { setSt({ status: 'idle' }); onDone(null) }}>다시 만들기</button>
          </div>
        </div>
      )}
    </section>
  )
}

// 과업 하나의 자세한 내용: 근거, 시간 고치기, 즉시 다시 판단(재심)과 공식 이의 신청
function RoomDetail({ job, t, w, h, setW, review, onReview, onUndo, onClose }) {
  const [text, setText] = useState('')
  const [st, setSt] = useState({ status: 'idle' })
  const k = kindOf(t)
  const ask = async () => {
    const objection = text.trim()
    if (objection.length < 5) return setSt({ status: 'error', error: '현장에서 어떻게 하는지 5자 이상 적어 주세요.' })
    setSt({ status: 'loading' })
    try {
      const { r, d } = await callApi('/api/review', { job: job.jobNm, task: t.text, label: t.label, role: t.role, reason: t.reason, objection }, 45)
      if (!r.ok || !d.ok || !['E0', 'E1', 'E2'].includes(d.label)) return setSt({ status: 'error', error: d.error || '다시 판단하지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setSt({ status: 'done', res: d })
    } catch (e) {
      setSt({ status: 'error', error: netError(e) })
    }
  }
  return (
    <section className="detail" aria-labelledby="detail-h">
      <div className="sheet-grip" aria-hidden="true" />
      <div className="detail-head">
        <span className={`badge ${k}`}>{KIND[k].name}</span>
        {t.split && <span className="badge line">3번 판정 중 갈림</span>}
        {t.custom && <span className="badge line">검증 전 판정</span>}
        <button className="icon-btn" onClick={onClose} aria-label="닫기">{Icon.close}</button>
      </div>
      <h2 id="detail-h" className="detail-name">{nameOf(t)}</h2>
      <p className="detail-task">{t.text}{!t.custom && <small>고용24 원문</small>}</p>
      <p className="desc">{KIND[k].explain}</p>
      <div className="reason">
        <p className="reason-label">판정 근거 <span className="tag ai">AI 작성</span></p>
        <p>{cleanReason(t.reason)}</p>
        {t.changed && t.before && <p className="was">원래 일반 진단: {KIND[kindOf(t.before)].name}. {cleanReason(t.before.reason)}</p>}
      </div>
      {/* 판정이 바뀐 과업에는 일반 진단 기준의 나눔이 맞지 않을 수 있어 보이지 않는다 */}
      {t.human && !t.changed && (
        <div className="share-out">
          <p className="reason-label">일 나누기 <span className="tag ai">AI 작성</span></p>
          {t.ai && <dl className="so-ai"><dt>AI에게 맡길 부분</dt><dd>{t.ai}</dd></dl>}
          <dl className="so-hu"><dt>내가 맡을 부분</dt><dd>{t.human}</dd></dl>
        </div>
      )}

      <div className="field">
        <p className="label">이 일에 쓰는 시간{w > 0 ? `, ${fmtHours(h)}` : ''}</p>
        <div className="seg sm" role="group" aria-label="이 일에 쓰는 시간">
          {WEIGHTS.map(([v, label]) => (
            <button key={v} className={w === v ? 'on' : ''} aria-pressed={w === v} onClick={() => setW(v)}>{label}</button>
          ))}
        </div>
      </div>

      {review ? (
        <div className="done-box">
          <p>다시 판단한 결과를 진단에 반영했어요.</p>
          <button className="link" onClick={onUndo}>반영 전으로 되돌리기</button>
        </div>
      ) : (
        <div className="field review">
          <label htmlFor={`obj-${t.id}`} className="label">이 판정이 내 현장과 다른가요?</label>
          <textarea id={`obj-${t.id}`} rows="3" maxLength={300} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="예: 종이 증빙이 많아서 거래처에 물어보고 분류할 때가 많아요" />
          <div className="actions">
            <button className="btn primary" onClick={ask} disabled={st.status === 'loading'} aria-busy={st.status === 'loading'}>
              {st.status === 'loading' ? <Waiting label="다시 보는 중" /> : 'AI에게 다시 판단받기'}
            </button>
            <a className="btn ghost" href={`${APPEAL_URL}${APPEAL_URL.includes('?') ? '&' : '?'}task=${encodeURIComponent(t.id)}`} target="_blank" rel="noopener noreferrer">공식 이의 신청 {Icon.out}</a>
          </div>
          {st.status === 'error' && <p className="alert" role="alert">{st.error}</p>}
          {st.status === 'done' && (
            <div className="answer" aria-live="polite">
              <p className="answer-head">{st.res.changed ? '판정이 바뀌었어요' : '판정을 유지했어요'} <span className="tag ai">AI 작성</span></p>
              {st.res.changed && <p className="delta"><s>{KIND[k].name}</s> → <strong>{KIND[kindOf(st.res)].name}</strong></p>}
              <p>{cleanReason(st.res.reason)}</p>
              {st.res.changed
                ? <button className="btn secondary" onClick={() => onReview(st.res)}>진단에 반영하기</button>
                : <p className="fine">동의하기 어렵다면 공식 이의 신청으로 남겨 주세요. 사람이 검토해요.</p>}
              <p className="fine">다시 판단한 결과는 이 화면에만 반영되고, 서비스의 원래 판정은 바뀌지 않아요.</p>
            </div>
          )}
        </div>
      )}
    </section>
  )
}

// 실제로 기다리는 시간만 보여 준다(가짜 진행률을 만들지 않는다)
function Waiting({ label }) {
  const [s, setS] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setS((x) => x + 1), 1000)
    return () => clearInterval(id)
  }, [])
  return <span className="waiting"><i aria-hidden="true" />{label}, {s}초</span>
}

// 10~25초 걸리는 AI 작업용 기다림 화면. 버튼 속 작은 회전 표시만 있으면 금방 '멈췄나?' 싶어진다.
// 그래서 (1) 로고와 같은 막대가 움직이고 (2) AI가 보고 있는 과업 이름이 차례로 밝아지며 (3) 이 직업의 사실이 5초마다 바뀐다.
// 진행률(%)은 지어내지 않는다: 과업 강조는 '살펴보는 대상'을 보여 줄 뿐 끝난 순서가 아니고, 시간은 실제 경과 초만 보인다.
function WaitScreen({ title, hint, items = [], tips = [], quote, action }) {
  const [s, setS] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setS((x) => x + 1), 1000)
    return () => clearInterval(id)
  }, [])
  const shownItems = items.slice(0, 8)
  const period = Math.max(2.4, shownItems.length * 0.45)
  const ti = tips.length ? Math.floor(s / 5) % tips.length : -1
  return (
    <div className="wait card">
      <div className="wait-head">
        <div className="wait-art" aria-hidden="true"><i /><i /><i /></div>
        <div>
          <p className="wait-title" role="status">{title}</p>
          <p className="wait-time" aria-hidden="true">{s}초 지남 · {hint}</p>
        </div>
      </div>
      {quote && <p className="wait-quote"><span>내가 적은 상황</span>{quote}</p>}
      {shownItems.length > 0 && (
        <ul className="wait-items" aria-hidden="true">
          {shownItems.map((x, i) => (
            <li key={i} style={{ animationDuration: `${period}s`, animationDelay: `${(i * period) / shownItems.length}s` }}>{x}</li>
          ))}
          {items.length > shownItems.length && <li className="more">외 {items.length - shownItems.length}개</li>}
        </ul>
      )}
      {ti >= 0 && (
        <div className="wait-tip" key={ti}>
          <span className="wait-tip-label">기다리는 동안 · {tips[ti].label}</span>
          <p>{tips[ti].text}</p>
        </div>
      )}
      {action && <div className="wait-action">{action}<span className="fine">다른 탭을 봐도 진단은 계속돼요.</span></div>}
    </div>
  )
}

// 내 상황 맞춤(이 서비스의 차별점): 한두 문장으로 과업 전체를 AI가 한 번에 다시 판정한다
function ContextBox({ job, base, ctx, text, setText, onRun, tips, onPeek }) {
  const boxRef = useRef(null)
  // 기다림 화면이 입력 칸 자리에 뜨면 스크롤 위치에 따라 윗부분이 탭 줄 밑에 가려졌다(WebKit 아이폰 시험에서 발견) → 시작할 때 카드 머리를 화면 위로 맞춘다
  useEffect(() => {
    if (ctx.status === 'loading') boxRef.current?.scrollIntoView({ block: 'start', behavior: reduceMotion() ? 'auto' : 'smooth' })
  }, [ctx.status])
  const add = (s) => setText((x) => (x ? `${x.trim()} ${s}` : s))
  return (
    <section className="block ctx-box" aria-labelledby="ctx-h" ref={boxRef}>
      <h2 id="ctx-h">내 상황으로 다시 진단해요</h2>
      <p className="desc">같은 {job.jobNm}{hasBatchim(job.jobNm) ? '이라도' : '라도'} 회사와 맡은 일에 따라 하루가 달라요. 한두 문장이면 AI가 과업 {base.length}개를 내 상황에 맞춰 다시 판정해요. 적은 내용은 저장하지 않아요.</p>
      {ctx.status === 'loading' && (
        <WaitScreen title={`과업 ${base.length}개를 내 상황에 맞춰 다시 보고 있어요`} hint="보통 10~20초" items={base.map(nameOf)} tips={tips}
          quote={ctx.text}
          action={<button className="btn ghost sm" onClick={onPeek}>기다리는 동안 직업 정보 보기</button>} />
      )}
      <div className="card" hidden={ctx.status === 'loading'}>
        <label htmlFor="ctx" className="label">어떤 곳에서 어떻게 일하세요?</label>
        <textarea id="ctx" rows="4" maxLength={300} value={text} onChange={(e) => setText(e.target.value)}
          placeholder="예: 직원 40명 제조회사 경리팀이에요. 전표와 월말 결산은 제가 하고, 세금 신고는 세무사에게 맡겨요." />
        <div className="hint-row">
          <span className="fine">넣으면 좋아요</span>
          <button className="chip sm" onClick={() => add('회사 규모는 ')}>+ 회사 규모</button>
          <button className="chip sm" onClick={() => add('주로 쓰는 프로그램은 ')}>+ 쓰는 프로그램</button>
          <button className="chip sm" onClick={() => add('맡지 않는 일은 ')}>+ 맡지 않는 일</button>
        </div>
        <button className="btn primary block-btn" onClick={() => onRun(text.trim())} disabled={ctx.status === 'loading'}>내 상황으로 다시 진단하기</button>
        {ctx.status === 'error' && <p className="alert" role="alert">{ctx.error}</p>}
        {ctx.status === 'done' && ctx.read.length > 0 && (
          <div className="read"><span className="fine">AI가 읽은 내용 <span className="tag ai">AI 작성</span></span><div className="chips">{ctx.read.map((r) => <span key={r} className="chip static">{r}</span>)}</div></div>
        )}
      </div>
    </section>
  )
}

// 목록에 없는 내 업무를 직접 적으면 AI가 실시간으로 판정한다(서버에 저장하지 않음, '검증 전 판정'으로 표시)
function CustomTask({ job, onAdd, count }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const MAX = 5
  const submit = async () => {
    const task = text.trim()
    setMsg('')
    if (task.length < 5) return setMsg('5자 이상 적어 주세요. 예: 월말 매출 자료를 정리해 보고서를 만든다')
    setBusy(true)
    try {
      const { r, d } = await callApi('/api/score', { job: job.jobNm, task }, 35)
      if (d.label === '과업아님') return setMsg('하는 일로 읽히지 않아요. “~를 한다”처럼 적어 주세요.')
      if (!r.ok || !d.ok || !['E0', 'E1', 'E2'].includes(d.label)) return setMsg(d.error || '판정하지 못했어요. 잠시 뒤 다시 해 주세요.')
      onAdd({ id: `custom-${Date.now()}`, custom: true, text: task, label: d.label, role: d.role, confidence: d.confidence, reason: d.reason, split: !!d.split })
      setText('')
    } catch (e) {
      setMsg(netError(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="fold">
      <summary>목록에 없는 내 일 더하기 {count > 0 && <span className="count">{count}</span>}</summary>
      <p className="desc">적으면 AI가 바로 판정해 과업 목록에 더해요. 사람이 검토하기 전이라 ‘검증 전’으로 표시해요. 회사명·실명·연락처는 쓰지 마세요.</p>
      <textarea rows="2" maxLength={150} value={text} onChange={(e) => setText(e.target.value)} aria-label="더할 일"
        placeholder="예: 월말 매출 자료를 정리해 보고서를 만든다" disabled={busy || count >= MAX} />
      <div className="actions">
        <button className="btn secondary" onClick={submit} disabled={busy || count >= MAX} aria-busy={busy}>{busy ? <Waiting label="판정하는 중" /> : '과업 더하기'}</button>
        <span className="fine">{text.length}/150, {count}/{MAX}</span>
      </div>
      {msg && <p className="alert" role="alert">{msg}</p>}
    </details>
  )
}

// 다음 단계: (1) 경로 3개 → (2) 내 역량과 겹쳐 보기(역량×노출 매트릭스, 기획안 기능 ⑥, 선택).
// 경로 카드를 누르면 그 경로만 한 화면으로 열린다. 기본값은 '남아서 적응'이고 추천하지 않은 경로도 함께 보여 준다(화면 규칙).
// 한 번 연 경로는 숨기기만 해서 만든 계획이 남는다.
// 경로 안내 규칙(기획안 2장): 기본은 '남아서 적응'. 시간 가중 노출 비중이 높고 재직자 설문의 감소 응답이 절반을 넘으면 '이동 검토'도 앞에 보여 준다.
// 임계값은 전수 채점 분포로 정했다: 노출 62.5%는 492개 직업의 상위 25% 경계(둘 다 넘는 직업 70개, 10/30 측정). 이동 권고가 아니라 선택지다.
const MOVE_RULE = { share: 62.5, decline: 50 }

function NextSteps({ job, freed, exposedCount, onPickJob, onCourses, courses, plan, tasks, hOf, focus, setFocus, aiShare, freedText }) {
  const [act, setAct] = useState(null) // null | stay | move | shift
  const [opened, setOpened] = useState({})
  const [rate, setRate] = useState({}) // 능력단위별 내 역량(good | mid | low). 매트릭스와 90일 계획이 함께 쓴다
  const [auto, setAuto] = useState(false) // 결론 카드에서 '계획 만들기'를 눌렀는지
  const [loadedFor, setLoadedFor] = useState(null) // 훈련과정 조회가 끝난 능력단위 분야(계획이 옛 목록으로 만들어지지 않게 확인한다)
  const [planDone, setPlanDone] = useState(null) // 만든 90일 계획(상담에 가져갈 한 장에도 담는다)
  const takeRef = useRef(null)
  const matrixRef = useRef(null)
  const mx = matrixOf(job, tasks, hOf)
  const order = rankUnits(mx.items, rate)
  const open = (k) => {
    setAct(k)
    setOpened((o) => ({ ...o, [k]: true }))
    window.scrollTo({ top: Math.min(window.scrollY, document.querySelector('.tabs-wrap')?.offsetTop || 0), behavior: reduceMotion() ? 'auto' : 'smooth' })
  }
  // 같은 탭 안의 다른 구역으로 내려간다. 숨겨진 구역이 다시 보인 뒤에 재야 해서 다음 화면을 기다린다
  const jump = (ref) => requestAnimationFrame(() => ref.current?.scrollIntoView({ block: 'start', behavior: reduceMotion() ? 'auto' : 'smooth' }))
  const adj = job.adjacent || []
  const decline = job.facts?.decline
  const moveFirst = decline != null && aiShare >= MOVE_RULE.share && decline > MOVE_RULE.decline
  const moveBadge = moveFirst ? <span className="badge rev">함께 검토</span> : <span className="badge line">추천하지 않음</span>
  const sub = (title, badge, children, k) => (
    <div className="sub" hidden={act !== k}>
      <button className="back-btn" onClick={() => setAct(null)}>{Icon.back}다음 단계 처음으로</button>
      <h2>{title} {badge}</h2>
      {opened[k] && children}
    </div>
  )
  return (
    <>
      <div className="paths" hidden={act !== null}>
        <section className="block">
          <h2>줄어드는 시간으로 무엇을 할까요</h2>
          {/* 기획안: 노출 비중과 전망을 나란히 보여 주고, 경로는 본인이 고른다 */}
          {decline != null && (
            <dl className="path-facts">
              <div><dt>AI가 거드는 일</dt><dd>{aiShare}%</dd></div>
              <div><dt>재직자 설문 감소 응답</dt><dd>{decline}%</dd></div>
            </dl>
          )}
          <p className="desc">{moveFirst
            ? '두 값이 모두 높아 이동 검토도 앞에 함께 보여 드려요. 옮기라는 권고가 아니에요. 기본은 남아서 적응이고, 고르는 건 본인이에요.'
            : '기본 추천은 ‘남아서 적응’이에요. 추천하지 않은 경로도 함께 보여 드려요. 고르는 건 본인이에요.'}</p>
          {decline != null && <p className="fine">감소 응답은 고용24 직업정보의 재직자 전망 설문(2025)에서 ‘감소’ 쪽으로 답한 비율이에요. 재직자의 생각이라 실제 고용 변화와 다를 수 있어요.</p>}
          <ul className="path-list">
            <li style={{ order: moveFirst ? 2 : 1 }}>
              <button className="path-card main" onClick={() => open('stay')}>
                <span className="badge major">기본 추천</span>
                <span className="pc-title">남아서 적응</span>
                <span className="pc-line">{job.aiFields?.length > 0
                  ? `${job.aiFields[0].tasks[0]} 같은 일에 맞는 AI 활용 과정을 찾아요`
                  : exposedCount > 0 ? `줄어드는 약 ${freedText}을 사람 중심 일로 옮겨요` : '하던 일을 이어 가며 AI 도구를 조금 더해요'}</span>
                <span className="pc-more">AI 활용 과정과 90일 계획 {Icon.chevron}</span>
              </button>
            </li>
            <li style={{ order: moveFirst ? 1 : 2 }}>
              <button className="path-card" onClick={() => open('move')}>
                {moveBadge}
                <span className="pc-title">이동 검토</span>
                <span className="pc-line">{adj.map((a) => a.jobNm).join(', ') || '비슷한 직업'}</span>
                <span className="pc-more">직업 {adj.length}개와 잡케어 연계 {Icon.chevron}</span>
              </button>
            </li>
            <li style={{ order: 3 }}>
              <button className="path-card" onClick={() => open('shift')}>
                <span className="badge line">추천하지 않음</span>
                <span className="pc-title">새 분야로 전환</span>
                <span className="pc-line">관심사에서 시작해 다른 분야를 찾아요</span>
                <span className="pc-more">고용24 잡케어 안내 {Icon.chevron}</span>
              </button>
            </li>
          </ul>
        </section>
        {/* 경로를 먼저, 역량 매트릭스는 그 아래 '선택'으로(10/30 점검: 휴대폰에서 경로 카드가 2.6화면 아래에 있었다) */}
        <CompetencyMatrix boxRef={matrixRef} mx={mx} order={order} rate={rate} setRate={setRate} taskCount={tasks.length}
          onTrain={(u) => { setFocus(u); open('stay') }} onMove={() => open('move')}
          onPlan={() => { setFocus(mx.byUnit ? { code8: order[0].code8, name: order[0].name } : null); setAuto(true); open('stay') }} />
        <TakeAway job={job} tasks={tasks} hOf={hOf} aiShare={aiShare} freedText={freedText} order={order} courses={courses} planDone={planDone}
          ctx={{ text: plan.ctxText, example: plan.ctxExample, changed: plan.changed }} boxRef={takeRef}
          onOpenStay={() => open('stay')} onOpenMatrix={() => jump(matrixRef)} />
      </div>

      {sub('남아서 적응', <span className="badge major">기본 추천</span>, (
        <>
          <Courses keyword={job.courseKeyword} ncs={job.ncs || []} aiFields={job.aiFields || []} prefer={focus?.code8}
            onLoaded={(list, p) => { onCourses(list); setLoadedFor(p || '') }}>
            <p className="desc">{exposedCount > 0 ? `AI 중심·보조 과업에 AI 도구를 써 보고, 줄어드는 약 ${fmtHours(freed)}을 사람 중심 과업 쪽으로 옮기는 방향이에요.` : '지금 진단은 대부분 사람 중심 과업이에요. 하던 일을 이어 가며 기록·문서 일부에 AI 도구를 더해 볼 수 있어요.'}</p>
            {focus && (
              <p className="focus-note">능력단위 <strong>{focus.name}</strong>에 맞는 과정을 먼저 보여 드려요. <button className="link inline" onClick={() => setFocus(null)}>직업 전체로 보기</button></p>
            )}
          </Courses>
          <PlanBuilder job={job} freed={freed} courses={courses} plan={plan}
            competency={order.slice(0, 12).map(({ name, quad, share }) => ({ name, quad, share }))}
            auto={auto && loadedFor === (focus?.code8 || '')} onAuto={() => setAuto(false)}
            onDone={setPlanDone} onSheet={() => { setAct(null); jump(takeRef) }} />
        </>
      ), 'stay')}

      {sub('이동 검토', moveBadge, (
        <>
          <p className="desc">고용24 직업정보의 관련 직업과 능력·지식·업무환경이 비슷한 직업 중에서, AI로 줄일 수 있는 과업 비율이 더 낮은 직업을 먼저 고른 {adj.length}개예요. 비율이 낮다고 더 좋은 직업이라는 뜻은 아니에요.</p>
          <AdjCompare job={job} onPickJob={onPickJob} />
          <section className="block">
            <h3>이어서 해 볼 일</h3>
            <ol className="todo">
              <li><strong>과업 비교</strong><span>위 직업을 눌러 같은 방식으로 과업별 진단을 봐요. 지금 하는 일과 겹치는 과업이 많을수록 옮기기 쉬워요.</span></li>
              <li><strong>채용정보 확인</strong><span>고용24 › 채용정보에서 직업명으로 검색해 실제 모집 조건을 봐요.</span></li>
              <li><strong>경력 설계</strong><span>고용24 › 취업준비 › 잡케어에서 내 경력으로 직업 추천과 필요한 훈련을 받아 봐요(로그인 필요).</span></li>
            </ol>
            <a className="btn secondary" href="https://www.work24.go.kr/" target="_blank" rel="noopener noreferrer">고용24 열기 {Icon.out}</a>
          </section>
        </>
      ), 'move')}

      {sub('새 분야로 전환', <span className="badge line">추천하지 않음</span>, (
        <>
          <p className="desc">다른 분야가 궁금하면 고용24 잡케어에서 관심사를 문장으로 적어 직업 추천을 받아 볼 수 있어요(로그인 필요). 이 서비스는 지금 직업의 과업 진단에 집중해요.</p>
          <a className="btn secondary" href="https://www.work24.go.kr/" target="_blank" rel="noopener noreferrer">고용24 열기 {Icon.out}</a>
        </>
      ), 'shift')}
    </>
  )
}

// 역량 × AI 노출 매트릭스(기획안 기능 ⑥). 노출 축: 능력단위에 이어진 과업의 시간 중 AI로 줄일 수 있는 일의 비중(내 상황·시간 반영).
// 역량 축: 잡케어 능력단위 자가진단 결과(우수·보통·미흡)를 사용자가 직접 고른다. 잡케어 연동은 탑재 단계 과제라 MVP는 직접 선택이다.
// 과업–능력단위 연결이 모두 '느슨함(low)'이면 기획안대로 '판단 보류'를 붙인다. 칸에는 넣되(빼면 매트릭스가 거의 비는 직업이 많았다)
// 참고로만 보라고 알린다.
const LEVELS = [['good', '우수'], ['mid', '보통'], ['low', '미흡']]
const QUAD = {
  keep: { name: '강점 유지', act: '사람 몫이 큰 강점이에요. 심화 훈련으로 더 키워요.' },
  adapt: { name: '적응', act: '잘하는 일이에요. AI 도구를 더하면 시간이 줄어요.' },
  base: { name: '기반 보강', act: '사람 몫으로 남는 일이에요. 능력단위 훈련으로 기반을 다져요.' },
  check: { name: '우선 점검', act: 'AI로 바뀌는 일인데 기반이 약해요. 적응 훈련과 인접 직업을 함께 봐요.' },
}
// 능력단위별 시간과 노출 비중. 매트릭스 화면과 90일 계획이 같은 값을 쓰게 화면 밖으로 뺐다
function matrixOf(job, tasks, hOf) {
  const units = job.units || []
  const byUnit = units.length > 0
  const groups = byUnit
    ? units.map((u) => ({ key: u.code, name: u.name, def: u.def, code8: u.code.slice(0, 8), ts: tasks.filter((t) => t.unit === u.code) }))
    : tasks.map((t) => ({ key: t.id, name: nameOf(t), ts: [t] }))
  const items = groups.filter((g) => g.ts.length).map((g) => {
    const h = g.ts.reduce((a, t) => a + hOf(t), 0)
    const ex = g.ts.filter(isExposed).reduce((a, t) => a + hOf(t), 0)
    return { ...g, h, share: h ? ex / h : 0, weak: byUnit && g.ts.every((t) => t.fit === 'low') }
  }).sort((a, b) => b.share - a.share)
  return { byUnit, items, loose: byUnit ? tasks.filter((t) => !units.some((u) => u.code === t.unit)) : [] }
}
const quadOf = (it, rate) => {
  const r = rate[it.key]
  if (!r) return null
  const strong = r !== 'low'
  return it.share >= 0.5 ? (strong ? 'adapt' : 'check') : (strong ? 'keep' : 'base')
}
// 먼저 볼 순서: 우선 점검 → 기반 보강 → 적응 → 강점 유지. 같은 칸에서는 연결이 확실한 것, 시간을 많이 쓰는 것이 앞이다
const QUAD_ORDER = ['check', 'base', 'adapt', 'keep']
const rankUnits = (items, rate) => items.filter((it) => rate[it.key]).map((it) => ({ ...it, quad: quadOf(it, rate) }))
  .sort((a, b) => QUAD_ORDER.indexOf(a.quad) - QUAD_ORDER.indexOf(b.quad) || a.weak - b.weak || b.h - a.h)
const QUAD_WHY = {
  check: (h, p) => `이 일에 하루 약 ${h}을 쓰고, 그 시간의 ${p}%가 AI가 거드는 일이에요. 일하는 방식이 바뀌는데 기반이 약한 곳이라 가장 먼저 봐요.`,
  base: (h) => `이 일에 하루 약 ${h}을 써요. 사람 몫으로 남는 일인데 역량 보강이 필요해서 먼저 봐요.`,
  adapt: (h, p) => `이 일에 하루 약 ${h}을 쓰고, 그 시간의 ${p}%가 AI가 거드는 일이에요. 역량을 갖춘 일이라 AI 도구를 더해 바로 시간을 줄여 볼 수 있어요.`,
  keep: (h) => `이 일에 하루 약 ${h}을 쓰고 사람 몫이 커요. 지금 고른 범위에서는 보강이 급한 곳이 없어 강점을 키우는 쪽부터 봐요.`,
}

function CompetencyMatrix({ boxRef, mx, order, rate, setRate, taskCount, onTrain, onMove, onPlan }) {
  const { byUnit, items, loose } = mx
  const rated = order.length
  const top = order[0]
  const cell = (k) => {
    const list = order.filter((it) => it.quad === k)
    return (
      <div className={`q-cell q-${k}${list.length ? ' has' : ''}`}>
        <p className="q-name">{QUAD[k].name} {list.length > 0 && <span className="q-n">{list.length}</span>}</p>
        <p className="q-act">{QUAD[k].act}</p>
        {list.length > 0 && (
          <div className="q-items">
            {list.map((it) => (byUnit && k !== 'keep'
              ? <button key={it.key} className="chip sm" onClick={() => onTrain({ code8: it.code8, name: it.name })}>{it.name}{it.weak && <span className="nb"> (판단 보류)</span>} <span className="q-go">과정 보기</span></button>
              : <span key={it.key} className="chip sm static">{it.name}{it.weak && <span className="nb"> (판단 보류)</span>}</span>))}
          </div>
        )}
        {k === 'check' && list.length > 0 && <button className="link" onClick={onMove}>인접 직업도 비교하기</button>}
      </div>
    )
  }
  if (!items.length) return null
  return (
    <section className="block matrix" aria-labelledby="mx-h" ref={boxRef}>
      <h2 id="mx-h">{byUnit ? '내 역량과 겹쳐 보기' : '과업별로 내 역량 점검하기'} <span className="opt">선택</span></h2>
      <p className="desc">
        {byUnit
          ? <>AI가 과업 문장과 NCS 능력단위 정의를 비교해 과업 {taskCount - loose.length}개를 능력단위 {items.length}개에 이었어요 <span className="tag ai">AI 작성</span> 막대는 그 능력단위에 쓰는 시간 중 AI로 줄일 수 있는 일의 비중이에요.</>
          : '이 직업은 NCS 능력단위 연결을 찾지 못해 과업 단위로 보여 드려요. 막대는 AI로 줄일 수 있는 일인지를 보여 줘요.'}
      </p>
      {/* 넓은 화면: 왼쪽 능력단위 목록 + 오른쪽 매트릭스(고르는 대로 옆 칸에 놓이는 걸 바로 보게). 휴대폰은 위아래 */}
      <div className="mx-grid">
      <div className="mx-units">
      <ul className="unit-list">
        {items.map((it, i) => (
          <li key={it.key} className="unit-row" style={{ animationDelay: `${Math.min(i, 10) * 30}ms` }}>
            <div className="unit-info">
              <p className="unit-name">{it.name} {it.weak && <span className="badge line">판단 보류</span>}</p>
              {byUnit && <p className="unit-tasks">{it.ts.map(nameOf).join(' · ')}</p>}
            </div>
            {/* 막대는 이름 줄 아래 한 줄을 다 쓴다(휴대폰에서 이름 옆에 역량 버튼을 붙여 행 높이를 줄이려고) */}
            <div className="unit-meter">
              <span className="meter-bar" aria-hidden="true"><i style={{ width: `${Math.round(it.share * 100)}%` }} /></span>
              <span className="unit-pct">{Math.round(it.share * 100)}%</span>
            </div>
            <div className="seg sm unit-seg" role="group" aria-label={`${it.name} 내 역량`}>
              {LEVELS.map(([v, l]) => (
                <button key={v} className={rate[it.key] === v ? 'on' : ''} aria-pressed={rate[it.key] === v}
                  onClick={() => setRate((r) => ({ ...r, [it.key]: r[it.key] === v ? undefined : v }))}>{l}</button>
              ))}
            </div>
          </li>
        ))}
      </ul>
      {items.some((it) => it.weak) && <p className="fine">판단 보류: AI가 과업과 능력단위의 연결이 느슨하다고 본 경우예요. 참고로만 봐 주세요.</p>}
      {loose.length > 0 && <p className="fine">능력단위와 잇지 못한 과업 {loose.length}개({loose.slice(0, 3).map(nameOf).join(', ')}{loose.length > 3 ? ' 등' : ''})는 매트릭스에서 뺐어요.</p>}

      </div>
      <div className="mx-quad">
      <h3 className="q-title">역량 × AI 노출</h3>
      <p className="fine">잡케어 능력단위 자가진단 결과가 있으면 같은 결과를, 없으면 내 생각대로 골라 주세요. 우수·보통은 ‘갖춤’, 미흡은 ‘보강 필요’로 봐요. 고른 내용은 저장하지 않아요.</p>
      <div className="quad" aria-live="polite">
        <span className="q-corner" aria-hidden="true" />
        <span className="q-col">AI로 줄일 수 있는 비중<br /><b>50% 미만</b></span>
        <span className="q-col">AI로 줄일 수 있는 비중<br /><b>50% 이상</b></span>
        <span className="q-row">역량 <br /><b>갖춤</b></span>
        {cell('keep')}
        {cell('adapt')}
        <span className="q-row">역량 <br /><b>보강 필요</b></span>
        {cell('base')}
        {cell('check')}
      </div>
      <p className="fine q-left">{rated === 0 ? '능력단위마다 역량을 고르면 해당 칸에 놓이고, 먼저 볼 순서가 나와요.' : `${items.length}개 중 ${rated}개를 골랐어요.`}</p>
      </div>
      </div>
      {/* 칸에 놓이는 데서 끝나지 않게 결론과 다음 행동을 낸다. 순서는 위 규칙(QUAD_ORDER)이고, 이 순서로 AI가 90일 계획을 쓴다 */}
      {top && (
        <div className="mx-verdict" aria-live="polite">
          <p className="mxv-k">내 역량으로 본 결론{rated < items.length && `, ${items.length}개 중 ${rated}개 기준`}</p>
          <p className="mxv-h">가장 먼저 볼 일은 <strong>{top.name}</strong>{copula(top.name)}</p>
          <p className="mxv-why">{QUAD_WHY[top.quad](fmtHours(top.h), Math.round(top.share * 100))}{top.weak && ' 다만 과업과 능력단위의 연결이 느슨해서 참고로만 봐 주세요.'}</p>
          {order.length > 1 && (
            <ol className="mxv-order" aria-label="먼저 볼 순서">
              {order.slice(0, 4).map((it, i) => (
                <li key={it.key}><i aria-hidden="true">{i + 1}</i><span>{it.name}</span><em>{QUAD[it.quad].name}</em></li>
              ))}
            </ol>
          )}
          <div className="actions">
            <button className="btn primary" onClick={onPlan}>이 순서로 90일 계획 만들기</button>
            {byUnit && <button className="btn ghost" onClick={() => onTrain({ code8: top.code8, name: top.name })}>맞는 훈련과정 보기</button>}
          </div>
        </div>
      )}
    </section>
  )
}

// 인접 직업 비교: 한 줄에 한 직업. 가운데 점이 'AI로 줄일 수 있는 과업 비율', 세로 점선은 지금 직업 위치, 오른쪽은 중간 임금(212D04)
function AdjCompare({ job, onPickJob }) {
  const me = job.exposure
  const rows = [{ jobCd: job.jobCd, jobNm: job.jobNm, exposure: me, sal: job.facts?.sal?.mid, me: true }, ...(job.adjacent || [])]
  const pc = (v) => `${Math.round((v || 0) * 100)}%`
  return (
    <div className="cmp">
      {/* 휴대폰에서는 제목 줄이 숨는다. 점과 세로선의 뜻은 여기서, 임금은 값 앞에 이름을 붙여 알린다 */}
      <p className="cmp-cap">점은 AI로 줄일 수 있는 과업 비율이고, 세로선은 지금 직업의 위치예요.</p>
      <div className="cmp-head" aria-hidden="true"><span>직업</span><span>AI로 줄일 수 있는 과업 비율</span><span>중간 임금(연)</span></div>
      <ul>
        {rows.map((r) => {
          const body = (
            <>
              <span className="cmp-name">{r.jobNm}{r.me && <span className="badge line">지금 직업</span>}</span>
              <span className="cmp-track" role="img" aria-label={`AI로 줄일 수 있는 과업 비율 ${pc(r.exposure)}`}>
                {me != null && <i className="cmp-ref" style={{ left: pc(me) }} />}
                <i className={`cmp-dot${r.me ? ' me' : ''}`} style={{ left: pc(r.exposure) }} />
              </span>
              <span className="cmp-v">{pc(r.exposure)}</span>
              <span className="cmp-sal"><span className="cmp-l">중간 임금(연) </span>{r.sal ? won(r.sal) : '자료 없음'}</span>
              {(r.same || r.gap) && (
                <span className="cmp-why">
                  {r.same && <span><b>겹치는 일</b>{r.same}</span>}
                  {r.gap && <span><b>새로 익힐 일</b>{r.gap}</span>}
                </span>
              )}
            </>
          )
          return (
            <li key={r.jobCd} className={r.me ? 'me' : ''}>
              {r.me ? <div className="cmp-row">{body}</div>
                : <button className="cmp-row" onClick={() => onPickJob({ jobCd: r.jobCd })} aria-label={`${r.jobNm} 진단 보기${r.same ? `, 겹치는 일 ${r.same}` : ''}${r.gap ? `, 새로 익힐 일 ${r.gap}` : ''}`}>{body}{Icon.chevron}</button>}
            </li>
          )
        })}
      </ul>
      <p className="fine">직업 단위 일반 진단 기준. 임금은 고용24 직업정보 조사값이에요. 겹치는 일과 새로 익힐 일은 두 직업의 과업을 비교해 AI가 썼어요 <span className="tag ai">AI 작성</span> 직업을 누르면 그 직업의 과업별 진단으로 가요.</p>
    </div>
  )
}

// 훈련과정은 서버 함수(/api/courses)를 거쳐 조회한다. 인증키는 서버에만 있고 브라우저로 내려오지 않는다.
// 종류: 내일배움카드(310L01, 내가 신청) / 사업주훈련(311L01, 회사가 지원하는 재직자 과정)
function Courses({ keyword, ncs: jobNcs, aiFields, prefer, onLoaded, children }) {
  const [state, setState] = useState({ loading: true })
  const [kind, setKind] = useState('card')
  // 조회 분야 = 노출 과업을 이은 AI 활용 분야(기획안 3.3)를 앞에, 직업 자기 분야를 뒤에. 겹치면 AI 활용 분야로 본다.
  // 세분류가 없으면 직업명 키워드로 조회한다. 매트릭스에서 능력단위를 골라 왔으면(prefer) 그 세분류를 먼저 고른다.
  const ncs = [...aiFields.map((f) => ({ ...f, ai: true })), ...jobNcs.filter((n) => !aiFields.some((f) => f.code === n.code))]
  const [picked, setPicked] = useState(null) // 사용자가 직접 누른 분야. 없으면 prefer 를 따른다
  useEffect(() => { setPicked(null) }, [prefer])
  const sel = picked ?? Math.max(0, prefer ? ncs.findIndex((n) => n.code === prefer) : 0)
  const cur = ncs[sel]
  const q = `kind=${kind}&${cur ? `ncs=${cur.code}` : `keyword=${encodeURIComponent(keyword)}`}`
  useEffect(() => {
    let alive = true
    setState({ loading: true })
    callApi(`/api/courses?${q}&size=4`, undefined, 20)
      // 응답이 JSON 이 아니면(플랫폼 오류 화면) d 가 빈 객체라 '조회 안 됨'으로 본다
      .then(({ d }) => { if (alive) { setState({ loading: false, ok: false, ...d }); onLoaded?.(d.courses || [], prefer) } })
      .catch(() => { if (alive) { setState({ loading: false, ok: false, courses: [] }); onLoaded?.([], prefer) } })
    return () => { alive = false }
  }, [q, prefer])
  const list = state.courses || []
  const aiCount = state.loading ? '찾는 중'
    : state.ok === false ? '조회 안 됨' // 조회 실패를 0개로 보이면 과정이 없다는 뜻이 된다
      : `${(state.aiTotal ?? list.filter(isAiCourse).length).toLocaleString('ko-KR')}개`
  return (
    <>
      {/* 이 서비스의 핵심 연결: 노출 과업 → NCS → 실제 AI 활용 과정. 직업 이름으로는 찾기 어려운 과정이 여기서 나온다.
          경로 제목 바로 아래에 둔다(10/30 S21 점검: 목록 안에 글자 상자로 있어 안내문처럼 지나쳤다) */}
      {cur?.ai && (
        <figure className="flow">
          <figcaption>직업 이름이 아니라 과업에서 찾았어요</figcaption>
          <ol aria-label="훈련과정을 찾은 경로">
            <li><i aria-hidden="true">1</i><span>AI가 거드는 과업</span><b>{cur.tasks[0]}{cur.tasks.length > 1 ? ` 외 ${cur.tasks.length - 1}개` : ''}</b></li>
            <li><i aria-hidden="true">2</i><span>NCS 세분류</span><b>{cur.name}</b></li>
            <li><i aria-hidden="true">3</i><span>{kind === 'card' ? '내일배움카드' : '사업주훈련'} AI 활용 과정</span><b>{aiCount}</b></li>
          </ol>
        </figure>
      )}
      {children}
      <section className="block">
        <div className="courses-head">
          <h3>AI 활용 훈련과정</h3>
          <div className="seg sm" role="group" aria-label="훈련 종류">
            {[['card', '내일배움카드'], ['employer', '사업주훈련']].map(([k, l]) => (
              <button key={k} className={kind === k ? 'on' : ''} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>
            ))}
          </div>
        </div>
        <p className="fine">{kind === 'card' ? '내가 신청하는 국민내일배움카드 과정' : '회사가 지원하는 재직자 사업주훈련 과정'}, {cur ? `NCS ${cur.name}` : `‘${keyword}’ 검색`}, 90일 안에 개강</p>
        {ncs.length > 1 && (
          <div className="chips" role="group" aria-label="훈련 분야">
            {ncs.map((n, i) => <button key={n.code} className={`chip sm${i === sel ? ' on' : ''}`} aria-pressed={i === sel} onClick={() => setPicked(i)}>{n.ai ? `AI 활용 · ${n.name}` : n.name}</button>)}
          </div>
        )}
        {state.loading && <ul className="list skeleton" aria-label="훈련과정을 불러오는 중">{[0, 1, 2].map((i) => <li key={i}><span /></li>)}</ul>}
        {!state.loading && list.length === 0 && (
          <p className="desc">{state.ok === false ? '지금은 훈련과정을 불러올 수 없어요. 고용24에서 직접 찾아보세요.' : '조건에 맞는 과정이 없어요.'}</p>
        )}
        {state.source === 'snapshot' && <p className="fine">실시간 조회가 안 돼서 {state.snapshotAt} 저장본을 보여 드려요.</p>}
        {!state.loading && list.length > 0 && (
          <ul className="list">
            {list.map((c) => (
              <li key={`${c.trprId}-${c.trprDegr}`}>
                <a className="list-btn" href={c.titleLink} target="_blank" rel="noopener noreferrer">
                  <span>
                    <span className="list-title">{isAiCourse(c) && <span className="badge assist">AI 활용</span>} {c.title}</span>
                    <span className="list-meta">{c.subTitle}, {fmtDate(c.traStartDate)} 개강{Number(c.courseMan) > 0 ? `, 수강비 ${Number(c.courseMan).toLocaleString('ko-KR')}원` : ''}</span>
                  </span>
                  {Icon.out}
                </a>
              </li>
            ))}
          </ul>
        )}
        {state.total > 0 && <p className="fine">{state.aiTotal > 0 ? `전체 ${state.total.toLocaleString()}개 중 AI 활용 과정 ${state.aiTotal.toLocaleString()}개를 먼저, 가까운 개강 순으로 보여 드려요. ` : `전체 ${state.total.toLocaleString()}개 중 가까운 개강 순이에요. `}
          과정을 누르면 고용24에서 {kind === 'card' ? '내일배움카드로 신청' : '회사를 통해 신청'}할 수 있어요. {cur?.ai && <>과업과 분야의 연결은 AI가 골랐어요 <span className="tag ai">AI 작성</span></>}</p>}
      </section>
    </>
  )
}

// 'AI 활용' 표시: 과정명에 AI 가 들어간 과정. 글자 일치라 내용까지 보장하지는 않는다(기획안 3.3)
const isAiCourse = (c) => /AI|인공지능|생성형|챗GPT|ChatGPT/i.test(c.title || '')

// 상담에 가져갈 한 장(기획안: 본인이 동의한 요약만 넘긴다). 서버로 보내지 않고, 복사해서 어디에 줄지는 본인이 정한다.
// 예전에는 쉼표로 이은 글이 접혀 있어 무엇을 넘기는지 보이지 않았다(11/2 사용자 지적). 지금은 복사될 내용을 칸으로 펼쳐 두고,
// 진단을 진행할수록 칸이 채워진다. 빈 칸은 복사할 때 빠진다.
// 내 상황 문장은 회사 사정이 담길 수 있어 기본으로 빼고, 본인이 고를 때만 넣는다.
function TakeAway({ job, tasks, hOf, aiShare, freedText, order, courses, planDone, ctx, onOpenStay, onOpenMatrix, boxRef }) {
  const [done, setDone] = useState(false)
  const [withCtx, setWithCtx] = useState(false)
  const date = new Date().toLocaleDateString('ko-KR')
  const units = (job.units || []).filter((u) => tasks.some((t) => t.unit === u.code))
  const adj = (job.adjacent || []).map((a) => a.jobNm)
  const list = (arr) => { // 시간을 많이 쓰는 과업부터 8개까지. 받는 사람이 훑을 수 있는 길이로 자른다
    const names = [...arr].sort((a, b) => hOf(b) - hOf(a)).map(nameOf)
    return names.length > 8 ? `${names.slice(0, 8).join(', ')} 외 ${names.length - 8}개` : names.join(', ') || '없음'
  }
  const exposedText = list(tasks.filter(isExposed))
  const humanText = list(tasks.filter((t) => !isExposed(t)))
  const basis = ctx.text ? `${ctx.example ? '예시 상황' : '내 상황'} 반영, 일반 진단과 달라진 과업 ${ctx.changed}개` : '일반 진단(전산화된 보통 직장 기준)'
  const unitsText = units.map((u) => `${u.name}(${u.code})`).join(', ')
  const orderText = order.slice(0, 4).map((u) => `${u.name}(${QUAD[u.quad].name})`)
  const picks = [...new Map((courses || []).map((c) => [c.title, c])).values()].slice(0, 3) // 같은 과정의 다른 회차는 하나로
  // 상담 때 물어볼 점: AI를 부르지 않고 진단 결과에서 규칙으로 뽑는다. 답을 단정하지 않고 묻는 문장으로만 쓴다
  const top = order[0]
  const split = tasks.find((t) => t.split)
  const asks = [
    top && (top.quad === 'keep' ? `‘${top.name}’ 강점을 더 키우려면 무엇을 하면 좋을까요?` : `‘${top.name}’ 보강에 맞는 훈련은 무엇일까요?`),
    split && `‘${nameOf(split)}’ 판정이 갈렸어요. 내 현장에서는 어떻게 봐야 할까요?`,
    aiShare > 0 && `줄어드는 약 ${freedText}을 어떤 일에 쓰면 좋을까요?`,
    adj.length > 0 && `남아서 적응하면서 ${adj.slice(0, 2).map((n) => `‘${n}’`).join(', ')} 같은 인접 직업도 알아볼 만할까요?`,
  ].filter(Boolean)
  const SRC = '출처: 고용24 OpenAPI(한국고용정보원). 생성형 AI 판정이고 직업의 미래를 예측하지 않아요.'
  // 화면 칸과 같은 순서로 글을 만든다. 보이는 내용과 복사되는 내용이 어긋나지 않게 한곳에서 정한다
  const block = (title, lines) => (lines.length ? [`[${title}]`, ...lines, ''] : [])
  const text = [
    `[내 일 AI 진단 요약] ${job.jobNm} (${date})`, '',
    ...block('내 진단', [
      `AI가 거드는 일 ${aiShare}%, 사람 중심 일 ${100 - aiShare}%, 줄일 수 있는 시간 하루 약 ${freedText}(추정)`,
      `기준: ${basis}`,
      ...(withCtx && ctx.text ? [`${ctx.example ? '예시 상황' : '내가 적은 상황'}: ${ctx.text}`] : []),
      `AI가 거드는 과업: ${exposedText}`,
      `사람 중심 과업: ${humanText}`,
    ]),
    ...block('먼저 볼 역량', [...orderText.map((u, i) => `${i + 1}. ${u}`), ...(units.length ? [`NCS 능력단위: ${unitsText}`] : [])]),
    ...block('훈련과정', picks.map((c) => `- ${c.title}, ${c.subTitle}, ${fmtDate(c.traStartDate)} 개강`)),
    ...block('90일 계획 초안, AI 작성', planDone ? [planDone.summary, ...planDone.phases.map((ph) => `${ph.label}: ${ph.goal}`)] : []),
    ...block('상담 때 물어볼 점', asks.map((q, i) => `${i + 1}. ${q}`)),
    SRC,
  ].join('\n')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
    } catch { // 권한이 없는 브라우저에서는 옛 방식으로 복사한다
      const el = document.createElement('textarea')
      el.value = text
      document.body.appendChild(el)
      el.select()
      document.execCommand('copy')
      el.remove()
    }
    setDone(true)
    setTimeout(() => setDone(false), 2500)
  }
  const empty = (what, label, onClick) => (
    <p className="take-empty">{what} 복사할 때는 빠져요. <button className="link inline" onClick={onClick}>{label}</button></p>
  )
  return (
    <section className="block take-wrap" aria-labelledby="ta-h" ref={boxRef}>
      <h2 id="ta-h">상담에 가져갈 한 장 <span className="opt">선택</span></h2>
      <p className="desc">아래 내용 그대로 복사돼요. 진단을 진행할수록 칸이 채워져요. 서버로 보내지 않고, 누구에게 줄지는 본인이 정해요. 회사에 공유하는 기능은 없어요.</p>
      <article className="take">
        <header className="take-head">
          <h3>{job.jobNm} 진단 요약</h3>
          <span>{date}</span>
        </header>
        <div className="take-row">
          <h4>내 진단</h4>
          <div className="take-body">
            <dl className="take-nums">
              <div><dt>AI가 거드는 일</dt><dd>{aiShare}%</dd></div>
              <div><dt>사람 중심 일</dt><dd>{100 - aiShare}%</dd></div>
              <div><dt>줄일 수 있는 시간</dt><dd>하루 약 {freedText}</dd></div>
            </dl>
            <p className="fine">기준: {basis}</p>
            {ctx.text && (
              <label className="take-opt">
                <input type="checkbox" checked={withCtx} onChange={(e) => setWithCtx(e.target.checked)} />
                <span>{ctx.example ? '예시 상황' : '내가 적은 상황'} 문장도 넣기</span>
              </label>
            )}
            {withCtx && ctx.text && <p className="take-quote">{ctx.text}</p>}
            <p><b>AI가 거드는 과업</b> {exposedText}</p>
            <p><b>사람 중심 과업</b> {humanText}</p>
          </div>
        </div>
        <div className="take-row">
          <h4>먼저 볼 역량</h4>
          <div className="take-body">
            {orderText.length > 0
              ? <ol className="take-list">{orderText.map((u) => <li key={u}>{u}</li>)}</ol>
              : empty('아직 고르지 않았어요.', '내 역량 고르기', onOpenMatrix)}
            {units.length > 0 && <p className="fine">NCS 능력단위: {unitsText}</p>}
          </div>
        </div>
        <div className="take-row">
          <h4>훈련과정</h4>
          <div className="take-body">
            {picks.length > 0
              ? (
                <ul className="take-courses">
                  {picks.map((c) => <li key={c.title}><a href={c.titleLink} target="_blank" rel="noopener noreferrer">{c.title}</a> <span>{c.subTitle}, {fmtDate(c.traStartDate)} 개강</span></li>)}
                </ul>
              )
              : empty('아직 찾지 않았어요.', '훈련과정 찾기', onOpenStay)}
          </div>
        </div>
        <div className="take-row">
          <h4>90일 계획 초안</h4>
          <div className="take-body">
            {planDone
              ? (
                <>
                  <p><span className="tag ai">AI 작성</span> {planDone.summary}</p>
                  <ul className="take-phases">
                    {planDone.phases.map((ph) => <li key={ph.label}><b>{ph.label}</b><span>{ph.goal}</span></li>)}
                  </ul>
                </>
              )
              : empty('아직 만들지 않았어요.', '90일 계획 만들기', onOpenStay)}
          </div>
        </div>
        <div className="take-row">
          <h4>상담 때 물어볼 점</h4>
          <div className="take-body">
            <ol className="take-list">{asks.map((q) => <li key={q}>{q}</li>)}</ol>
          </div>
        </div>
        <p className="take-src">{SRC}</p>
      </article>
      <div className="actions">
        <button className="btn secondary" onClick={copy}>{done ? '복사했어요' : '요약 복사하기'}</button>
        <span role="status" className="fine">{done ? '붙여 넣을 곳에서 붙여 넣기 하면 돼요.' : ''}</span>
      </div>
    </section>
  )
}

const fmtDate = (s) => (s && s.length === 8 ? `${s.slice(4, 6)}.${s.slice(6)}` : (s || '').replace(/^\d{4}-(\d{2})-(\d{2})$/, '$1.$2'))
