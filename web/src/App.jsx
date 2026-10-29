// 화면 흐름: 첫 화면(직업 고르기 + AI 사용 안내) → 내 일 평면도(방을 눌러 고치기, 내 상황 반영, 재심, 다음 행동)
// 디자인 규칙은 docs/DESIGN.md. 평면도가 결과 그림이자 입력 도구다(예전의 체크 목록 화면을 대신한다).
// React 개념 메모
// - useState: 화면이 기억하는 값. 바뀌면 화면이 다시 그려진다.
// - useEffect: 화면이 그려진 '뒤에' 할 일(데이터 불러오기 등). 정리 함수 말고는 아무것도 돌려주지 않는다.
// - useMemo: 계산 결과를 기억해 두고, 재료가 바뀔 때만 다시 계산한다.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'

const SOURCE = '출처: 고용24 OpenAPI(한국고용정보원)'
// 이의 신청 받을 주소(구글 폼). Vercel 환경변수 VITE_APPEAL_URL 로 바꿀 수 있다. 키가 아니라 공개 주소다.
const APPEAL_URL = import.meta.env.VITE_APPEAL_URL || 'https://forms.gle/7PjkdKsEPyV4f6zJ8'
const QUICK = ['회계사무원', '사회복지사', '간호사', '경리사무원', '보험모집인', '영양사', '약사', '경찰관', '웹 개발자']
// 시간 비중: 많이 3, 보통 2, 적게 1, 안 해요 0(평면도에서 빠진다)
const WEIGHTS = [[3, '많이'], [2, '보통'], [1, '적게'], [0, '안 해요']]
const DAY_HOURS = [6, 8, 10]
// 새 표본 100과업 검증(eval/new100_report.md): 사람과 AI의 노출 판정 비교. 화면에 숨기지 않는다.
const CHECK = { n: 100, agree: 78, human: 28, ai: 38 }

const isTask = (t) => t.label !== '과업아님'
const isExposed = (t) => t.label === 'E1' || t.label === 'E2'
// AI 근거 문장에 가끔 섞이는 내부 라벨(E0/E1/E2)은 사용자에게 의미가 없어 풀어서 보여 준다
// 'LLM'은 일반 사용자에게 낯선 말이라 '생성형 AI'로 바꿔 보인다(조사도 함께 맞춤: LLM이 → 생성형 AI가)
const JOSA = { 이: '가', 은: '는', 을: '를', 과: '와', 가: '가', 는: '는', 를: '를', 와: '와' }
const cleanReason = (s) => (s || '').replace(/\bE0\b/g, '사람 몫').replace(/\bE1\b/g, 'AI 단독').replace(/\bE2\b/g, 'AI+도구')
  .replace(/LLM([이은을과가는를와])?/g, (_, j) => `생성형 AI${j ? JOSA[j] : ''}`)
// 방 이름: 과업 문장의 첫 마디(쉼표·'하고' 앞)만. 전체 문장은 방을 누르면 보인다
const shortName = (s) => {
  const t = (s || '').replace(/^\[[^\]]*\]\s*/, '').split(/[,，]|하고 |하며 |하여 /)[0].replace(/[.。]$/, '').trim()
  return t.length > 22 ? `${t.slice(0, 21)}…` : t
}
const kindOf = (t) => (t.notMine ? 'away' : !isExposed(t) ? 'human' : t.role === '보조형' ? 'assist' : 'major')
const KIND_TEXT = { major: 'AI 중심, AI가 대부분 하고 사람은 검수', assist: 'AI 보조, 사람이 하고 AI가 거듦', human: '사람 몫', away: '내 일 아님' }
// 방 안에 짧게 쓰는 이름과, 방을 눌렀을 때 보이는 한 줄 설명(두 종류가 헷갈린다는 사용자 피드백으로 추가)
const KIND_SHORT = { major: 'AI 중심', assist: 'AI 보조', human: '사람 몫', away: '' }
const KIND_EXPLAIN = {
  major: '빗금이 방 전체를 덮어요. AI가 초안이나 처리를 대부분 하고, 사람은 확인하고 책임지는 일이에요.',
  assist: '빗금이 방 아래쪽에만 있어요. 일은 사람이 주도하고, AI는 검색·계산·초안으로 거들어요.',
  human: '빗금이 없어요. 현장 판단, 대면, 몸으로 하는 일처럼 AI로 시간을 절반 넘게 줄이기 어려운 일이에요.',
  away: '내 상황에서는 내가 하지 않는 일이라 시간 계산에서 뺐어요.',
}
const fmtHours = (h) => {
  const m = Math.round((h * 60) / 5) * 5
  return m >= 60 ? `${Math.floor(m / 60)}시간${m % 60 ? ` ${m % 60}분` : ''}` : `${m}분`
}

export default function App() {
  const [data, setData] = useState(null) // 직업 목록(가벼운 index)과 채점 메타
  const [error, setError] = useState('')
  const [loadingJob, setLoadingJob] = useState(false)
  const [job, setJob] = useState(null)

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
  }, [job])

  // 고른 직업의 과업·판정 파일만 따로 불러온다(전 직업을 한 번에 받으면 느리다)
  // 요청 번호: 직업을 빠르게 바꾸거나 첫 화면으로 돌아갔을 때, 늦게 도착한 이전 응답이 지금 화면을 덮어쓰지 않게 한다
  const reqRef = useRef(0)
  const loadJob = (jobCd) => {
    const id = ++reqRef.current
    setLoadingJob(true)
    setError('')
    fetch(`/data/jobs/${jobCd}.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then((j) => { if (id === reqRef.current) setJob(j) })
      .catch(() => { if (id === reqRef.current) setError('직업 정보를 불러오지 못했어요. 잠시 뒤 다시 골라 주세요.') })
      .finally(() => { if (id === reqRef.current) setLoadingJob(false) })
  }
  // 주소 끝(#/K000007487)에 직업 코드를 둔다. 휴대폰 '뒤로' 버튼이 사이트를 떠나지 않고 첫 화면으로 돌아오고,
  // 같은 직업 평면도를 주소로 다시 열 수 있다. 코드만 들어가고 사용자가 적은 내용은 주소에 넣지 않는다.
  useEffect(() => {
    const sync = () => {
      const m = window.location.hash.match(/^#\/(K\d{9})$/)
      if (m) loadJob(m[1])
      else { reqRef.current++; setLoadingJob(false); setJob(null) }
    }
    sync()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])
  const chooseJob = (summary) => { window.location.hash = `/${summary.jobCd}` }
  const goHome = () => { reqRef.current++; if (window.location.hash) window.location.hash = ''; setLoadingJob(false); setJob(null) }

  return (
    <div className={`page${job ? ' wide' : ''}`}>
      <header className="top">
        <button className="wordmark" onClick={goHome} aria-label="처음 화면으로">
          <PlanGlyph />내 일 평면도
        </button>
        <span className="top-note">AI 진단, 로그인 없음</span>
      </header>
      <main>
        {error && <p className="alert" role="alert">{error}</p>}
        {!job && <Home jobs={data?.jobs} meta={data?.meta} onPick={chooseJob} busy={loadingJob} />}
        {job && <Plan key={job.jobCd} job={job} meta={data?.meta} onBack={goHome} onPickJob={chooseJob} />}
      </main>
      <footer className="foot">
        <p>{SOURCE}</p>
        <p>과업 판정은 생성형 AI(LLM)가 했어요. 직업의 미래를 예측하지 않고, 과업마다 AI로 시간을 줄일 수 있는지를 보여 줘요.</p>
      </footer>
    </div>
  )
}

function PlanGlyph() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" className="glyph">
      <rect x="1" y="1" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" />
      <path d="M1 9h9M10 1v16" stroke="currentColor" strokeWidth="2" />
      <path d="M11 11l5 5M11 15l3 3M13 9.5l4 4" stroke="var(--hatch)" strokeWidth="1.4" />
    </svg>
  )
}

// ───────────────────────── 첫 화면 ─────────────────────────
function Home({ jobs, meta, onPick, busy }) {
  const [q, setQ] = useState('')
  const norm = (s) => s.replace(/\s/g, '')
  const nq = norm(q)
  const matched = useMemo(
    () => (jobs && nq ? jobs.filter((j) => norm(j.jobNm).includes(nq) || norm(j.group).includes(nq)) : []),
    [jobs, nq],
  )
  const quick = useMemo(() => (jobs ? QUICK.map((n) => jobs.find((j) => j.jobNm === n)).filter(Boolean) : []), [jobs])
  return (
    <section className="home">
      <div className="home-head">
        <h1>하루 일을 평면도로 그리면,<br />AI가 비워 줄 방이 보여요</h1>
        <p className="lead">직업을 고르면 하루 일이 방으로 나뉘어요. AI 도구로 시간을 절반 넘게 줄일 수 있는 방엔 빗금이 쳐져요.</p>
      </div>

      <div className="finder">
        <label htmlFor="job-q" className="label">내 직업 찾기</label>
        <input id="job-q" className="search" placeholder="예: 회계, 간호, 사회복지" value={q} autoComplete="off"
          onChange={(e) => setQ(e.target.value)} />
        {!nq && quick.length > 0 && (
          <div className="quick" aria-label="자주 찾는 직업">
            {quick.map((j) => <button key={j.jobCd} className="chip" disabled={busy} onClick={() => onPick(j)}>{j.jobNm}</button>)}
          </div>
        )}
        {nq && (
          <>
            <p className="hint" aria-live="polite">
              {matched.length ? `${matched.length}개 직업${matched.length > 40 ? ' 중 앞 40개' : ''}` : '맞는 직업이 없어요. 이름의 일부만 적어 보세요.'}
              {busy ? ', 불러오는 중' : ''}
            </p>
            <ul className="results">
              {matched.slice(0, 40).map((j) => (
                <li key={j.jobCd}>
                  <button onClick={() => onPick(j)} disabled={busy}>
                    <span className="r-name">{j.jobNm}</span>
                    <span className="r-meta">{j.group}, 과업 {j.n}개</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
        {!jobs && <p className="hint">직업 목록을 불러오는 중이에요.</p>}
      </div>

      <SamplePlan />

      <details className="ainote">
        <summary>이 진단은 생성형 AI를 써요 <span className="tag ai">AI 작성</span></summary>
        <p>과업 판정과 한 문장 근거는 생성형 AI(LLM)가 썼어요. 판정 기준은 하나예요.
          “{meta?.rubricQuestion || '같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?'}”</p>
        <p>사람이 직접 판정한 {CHECK.n}개 과업과 비교하면 {CHECK.agree}%가 같았고, AI가 노출을 더 높게 보는 편이었어요
          (사람 {CHECK.human}%, AI {CHECK.ai}%). 적어 주신 내용은 서버에 저장하지 않아요.</p>
      </details>
    </section>
  )
}

// 첫 화면에서 '이런 그림이 나온다'를 바로 보여 주는 작은 예시(장식, 화면 읽기 프로그램은 건너뛴다)
function SamplePlan() {
  return (
    <div className="sample" aria-hidden="true">
      <div className="sp sp-a room major"><span>분개·전표</span></div>
      <div className="sp sp-b room human"><span>고객 상담</span></div>
      <div className="sp sp-c room major"><span>결산서</span></div>
      <div className="sp sp-d room assist"><span>재무 분석</span></div>
      <div className="sp sp-e room away"><span>세무 위탁</span></div>
      <span className="sample-cap">이런 그림이 나와요. 예시, 회계사무원</span>
    </div>
  )
}

// ───────────────────────── 평면도 화면 ─────────────────────────
const TABS = [['result', '결과'], ['day', '내 하루'], ['me', '내 상황'], ['info', '직업 정보'], ['next', '다음 행동']]

// 평면도 화면: 한 화면에 하나의 일만 보이도록 탭 4개로 나눴다(결과, 내 상황, 직업 정보, 다음 행동).
// 탭 안의 내용은 처음 열 때 한 번 만들고 그 뒤엔 숨기기만 해서, 적던 글이나 만든 계획이 탭을 옮겨도 남는다.
function Plan({ job, meta, onBack, onPickJob }) {
  const base = useMemo(() => job.tasks.filter(isTask), [job])
  const notTasks = job.tasks.filter((t) => !isTask(t))
  const [tab, setTab] = useState('result')
  const [visited, setVisited] = useState({ result: true })
  const [weights, setWeights] = useState({}) // 과업 id → 0~3 (기본 2)
  const [custom, setCustom] = useState([]) // 직접 더한 과업(서버에 저장하지 않음)
  const [ctx, setCtx] = useState({ status: 'idle' }) // 내 상황 반영 결과(done 일 때 입력한 문장 text 포함)
  const [layout, setLayout] = useState('plan') // plan(평면도) | flow(하루 순서)
  const [guess, setGuess] = useState({ phase: 'off', answers: {} }) // 기능 B: off | guessing | revealed
  const [courses, setCourses] = useState([]) // 화면에 보이는 훈련과정(90일 계획에서 고르게 하려고 올려 둔다)
  const [view, setView] = useState('general') // general | mine
  const [reviews, setReviews] = useState({}) // 과업 id → 재심 결과(반영한 것만)
  const [hours, setHours] = useState(8)
  const [after, setAfter] = useState(false) // false: 지금의 하루 / true: AI 도구를 쓴 뒤(빗금 방이 줄고 빈 방이 생긴다)
  const [sel, setSel] = useState(null)

  // Esc 로 방 상세를 닫는다(키보드 사용자). 정리 함수는 반드시 함수를 돌려준다(예전 흰 화면 버그 방지)
  useEffect(() => {
    if (sel === null) return undefined
    const onKey = (e) => { if (e.key === 'Escape') setSel(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [sel])

  const go = (t) => {
    setTab(t)
    setVisited((v) => ({ ...v, [t]: true }))
    window.scrollTo(0, 0)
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
  const hOf = (t) => (wSum ? (hours * wOf(t.id)) / wSum : 0)
  const exposed = inPlan.filter(isExposed)
  const freed = exposed.reduce((a, t) => a + hOf(t) / 2, 0) // 판정 기준이 '절반 이상 단축'이라 절반만 센다
  const selected = tasks.find((t) => t.id === sel)
  const touched = hours !== 8 || Object.keys(weights).length > 0 // 사용자가 하루 시간을 직접 맞췄는지
  const changedCount = tasks.filter((t) => t.changed).length

  return (
    <section className="plan-page">
      <button className="back" onClick={onBack}>다른 직업 고르기</button>
      <h1 className="job-title">{job.jobNm}</h1>
      <p className="job-meta">{job.group} 직업, 과업 {base.length}개</p>

      <nav className="tabs" aria-label="화면 구분">
        {TABS.map(([k, label]) => (
          <button key={k} className={tab === k ? 'on' : ''} aria-current={tab === k ? 'page' : undefined} onClick={() => go(k)}>
            {label}{k === 'me' && changedCount > 0 ? ` ${changedCount}` : ''}
          </button>
        ))}
      </nav>

      <div className="panel" hidden={tab !== 'result'}>
        <div className="hero">
          {inPlan.length === 0
            ? <p className="big-claim">남은 방이 없어요. ‘내 하루’ 탭에서 일을 다시 넣어 주세요.</p>
            : <p className="big-claim">하루 {hours}시간 중 <mark>약 {fmtHours(freed)}</mark>이 비워질 수 있어요</p>}
          <p className="sub-claim">빗금 방 {exposed.length}개는 AI 도구로 시간을 절반 넘게 줄일 수 있어요. 그 절반을 비는 시간으로 셌어요.</p>
          <div className="seg after-seg" role="group" aria-label="하루 보기">
            <button className={!after ? 'on' : ''} aria-pressed={!after} onClick={() => setAfter(false)}>지금의 하루</button>
            <button className={after ? 'on' : ''} aria-pressed={after} onClick={() => setAfter(true)}>AI 도구를 쓴 뒤</button>
          </div>
          {!touched && <p className="assume">방 크기는 모든 일을 같은 시간으로 가정한 거예요. <button className="linklike" onClick={() => go('day')}>내 하루에 맞추기</button></p>}
        </div>
        <div className="result-grid">
          <div className="plan-col">
            {ctx.status === 'done' && (
              <div className="seg" role="group" aria-label="평면도 기준">
                <button className={view === 'general' ? 'on' : ''} aria-pressed={view === 'general'} onClick={() => setView('general')}>일반 판정</button>
                <button className={view === 'mine' ? 'on' : ''} aria-pressed={view === 'mine'} onClick={() => setView('mine')}>내 상황 반영</button>
              </div>
            )}
            {guess.phase === 'guessing'
              ? <GuessList rooms={inPlan} answers={guess.answers}
                  onAnswer={(id, v) => setGuess((g) => ({ ...g, answers: { ...g.answers, [id]: v } }))}
                  onReveal={() => setGuess({ ...guess, phase: 'revealed' })} onCancel={() => setGuess({ phase: 'off', answers: {} })} />
              : (
                <>
                  <div className="layout-bar">
                    <div className="seg" role="group" aria-label="보기 방식">
                      <button className={layout === 'plan' ? 'on' : ''} aria-pressed={layout === 'plan'} onClick={() => setLayout('plan')}>평면도</button>
                      <button className={layout === 'flow' ? 'on' : ''} aria-pressed={layout === 'flow'} onClick={() => setLayout('flow')}>하루 순서</button>
                    </div>
                    {guess.phase === 'off' && <button className="linklike" onClick={() => setGuess({ phase: 'guessing', answers: {} })}>먼저 내 예상 해보기</button>}
                  </div>
                  {guess.phase === 'revealed' && <GuessSummary rooms={inPlan} answers={guess.answers} onRetry={() => setGuess({ phase: 'guessing', answers: {} })} />}
                  {layout === 'plan'
                    ? <FloorPlan rooms={inPlan} hOf={hOf} sel={sel} onPick={setSel} drawKey={`${view}-${ctx.status}-${guess.phase}-${after}`} guess={guess}
                        after={after} freed={freed} onFree={() => go('next')} />
                    : <DayFlow rooms={inPlan} hOf={hOf} hours={hours} sel={sel} onPick={setSel} guess={guess} />}
                  <Legend showGuess={guess.phase === 'revealed'} after={after && layout === 'plan'} />
                  {ctx.status !== 'done' && (
                    <div className="ctx-nudge">
                      <p>이 시간은 전산화된 보통 직장을 가정한 값이에요. 종이 서류나 전화 응대가 많은 현장이면 더 줄어들 수 있어요.</p>
                      <button className="secondary" onClick={() => go('me')}>내 상황 적어서 다시 그리기</button>
                    </div>
                  )}
                  {!selected && <p className="tip">방을 눌러 보세요. 판정 근거를 보고, 시간을 고치고, 다르다고 생각하면 바로 다시 판단받을 수 있어요.</p>}
                </>
              )}
          </div>
          <div className={`side-col${selected ? ' open' : ''}`}>
            {selected && <button className="scrim" aria-label="닫기" onClick={() => setSel(null)} />}
            <div className="side-body">
              {selected
                ? <RoomDetail key={selected.id} job={job} t={selected} w={wOf(selected.id)} h={hOf(selected)} guessed={guess.phase === 'revealed' ? guess.answers[selected.id] : undefined}
                    setW={(w) => setWeights({ ...weights, [selected.id]: w })}
                    review={reviews[selected.id]} onReview={(r) => setReviews({ ...reviews, [selected.id]: r })}
                    onUndo={() => { const n = { ...reviews }; delete n[selected.id]; setReviews(n) }}
                    onClose={() => setSel(null)} />
                : <p className="desk-only side-empty">왼쪽에서 방을 누르면 판정 근거와 시간 조절이 여기에 나와요.</p>}
            </div>
          </div>
        </div>
      </div>

      {visited.day && (
        <div className="panel" hidden={tab !== 'day'}>
          <section className="dayset">
            <h2>내 하루에 맞춰요</h2>
            <p className="lead-s">같은 직업이어도 하루를 쓰는 모습은 달라요. 시간을 맞추면 평면도의 방 크기가 바뀌어요.</p>
            <div className="hours" role="group" aria-label="하루 근무 시간">
              <span>하루 근무</span>
              {DAY_HOURS.map((h) => (
                <button key={h} className={`chip${h === hours ? ' on' : ''}`} aria-pressed={h === hours} onClick={() => setHours(h)}>{h}시간</button>
              ))}
            </div>
            <ul className="wlist">
              {tasks.map((t) => (
                <li key={t.id}>
                  <p className="wname">{t.short || shortName(t.text)}{t.notMine && <em>, 내 상황상 내 일 아님</em>}</p>
                  {t.notMine
                    ? <p className="fine">내 상황 탭에서 뺐어요</p>
                    : (
                      <div className="wchips" role="group" aria-label={`${t.short || shortName(t.text)}에 쓰는 시간`}>
                        {WEIGHTS.map(([v, label]) => (
                          <button key={v} className={`chip${wOf(t.id) === v ? ' on' : ''}`} aria-pressed={wOf(t.id) === v}
                            onClick={() => setWeights({ ...weights, [t.id]: v })}>{label}</button>
                        ))}
                      </div>
                    )}
                </li>
              ))}
            </ul>
            <button className="primary" onClick={() => go('result')}>평면도로 돌아가기</button>
          </section>
          <CustomTask job={job} count={custom.length} onAdd={(t) => setCustom([...custom, t])} />
        </div>
      )}

      {visited.me && (
        <div className="panel" hidden={tab !== 'me'}>
          <ContextBox job={job} base={[...base, ...custom]} ctx={ctx} setCtx={setCtx} onDone={() => { setView('mine'); go('result') }} />
          {changedCount > 0 && (
            <section className="revs">
              <h2>개정 이력</h2>
              <ol>
                {tasks.filter((t) => t.changed).map((t) => (
                  <li key={t.id}>
                    <span className="rev">△{t.rev}</span>
                    <div>
                      <button className="linklike" onClick={() => { setSel(t.id); go('result') }}>{t.short || shortName(t.text)}</button>
                      <p>{t.notMine ? '내 일 아님으로 뺐어요.' : `${KIND_TEXT[kindOf(t.before)]} → ${KIND_TEXT[kindOf(t)]}`}
                        <span className="by">{t.source === 'review' ? ', 재심' : ', 내 상황'}</span></p>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}

      {visited.info && (
        <div className="panel" hidden={tab !== 'info'}>
          <Facts job={job} />
          <ProfileStrip job={job} />
          <section className="trust">
            <h2>이 판정을 얼마나 믿을 수 있을까요</h2>
            <p className="trust-big"><b>{CHECK.agree}%</b> 사람 판정과 같았어요</p>
            <p>사람이 직접 판정한 {CHECK.n}개 과업과 비교했어요. AI가 노출을 더 높게 보는 편이에요(사람 {CHECK.human}%, AI {CHECK.ai}%). 그래서 이 화면의 시간은 낙관적인 쪽일 수 있어요.</p>
            <p className="fine">판정 {meta?.scorer || '생성형 AI'}</p>
          </section>
          {notTasks.length > 0 && (
            <details className="fine-d">
              <summary>과업이 아닌 문장 {notTasks.length}개는 평면도에서 뺐어요</summary>
              <ul>{notTasks.map((t) => <li key={t.id}>{t.text}</li>)}</ul>
            </details>
          )}
        </div>
      )}

      {visited.next && (
        <div className="panel" hidden={tab !== 'next'}>
          <NextSteps job={job} freed={freed} exposedCount={exposed.length} onPickJob={onPickJob} onCourses={setCourses} courses={courses}
            plan={{ ctxText: ctx.status === 'done' && view === 'mine' ? ctx.text : '', exposed: exposed.map((t) => ({ name: t.short || shortName(t.text), kind: kindOf(t) })), human: inPlan.filter((t) => !isExposed(t)).map((t) => t.short || shortName(t.text)) }} />
        </div>
      )}
    </section>
  )
}

// 방 배치: 시간이 큰 방부터 정사각형에 가깝게 나눈다(squarified treemap). 결과는 0~1 비율 좌표.
function squarify(items) {
  const out = []
  let r = { x: 0, y: 0, w: 1, h: 1 }
  const total = items.reduce((a, i) => a + i.v, 0) || 1
  const rest = items.map((i) => ({ ...i, a: i.v / total })).sort((p, q) => q.a - p.a)
  const worst = (row, side) => {
    const s = row.reduce((a, i) => a + i.a, 0)
    const mx = Math.max(...row.map((i) => i.a))
    const mn = Math.min(...row.map((i) => i.a))
    return Math.max((side * side * mx) / (s * s), (s * s) / (side * side * mn))
  }
  const place = (row) => {
    const s = row.reduce((a, i) => a + i.a, 0)
    if (r.w >= r.h) {
      const cw = s / r.h
      let y = r.y
      row.forEach((i) => { const ih = i.a / cw; out.push({ ...i, x: r.x, y, w: cw, h: ih }); y += ih })
      r = { x: r.x + cw, y: r.y, w: r.w - cw, h: r.h }
    } else {
      const rh = s / r.w
      let x = r.x
      row.forEach((i) => { const iw = i.a / rh; out.push({ ...i, x, y: r.y, w: iw, h: rh }); x += iw })
      r = { x: r.x, y: r.y + rh, w: r.w, h: r.h - rh }
    }
  }
  let row = []
  while (rest.length) {
    const side = Math.min(r.w, r.h)
    const next = rest[0]
    if (!row.length || worst([...row, next], side) <= worst(row, side)) { row.push(next); rest.shift() } else { place(row); row = [] }
  }
  if (row.length) place(row)
  return out
}

function FloorPlan({ rooms, hOf, sel, onPick, drawKey, guess, after, freed, onFree }) {
  const box = useRef(null)
  const [W, setW] = useState(340)
  // 평면도 폭을 화면 폭에 맞춘다(휴대폰·PC 모두). ResizeObserver: 요소 크기가 바뀌면 알려 주는 브라우저 기능
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return undefined
    setW(Math.round(el.getBoundingClientRect().width))
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])
  const H = Math.max(360, Math.round(W * (W > 700 ? 0.78 : rooms.length <= 3 ? 0.8 : 1.15)))
  // 'AI 도구를 쓴 뒤': 노출된 방은 절반으로 줄고, 줄어든 만큼 '비는 시간' 방이 생긴다(하루 전체 면적은 그대로).
  const vOf = (t) => (after && isExposed(t) ? hOf(t) / 2 : hOf(t))
  const items = rooms.map((t) => ({ id: t.id, v: vOf(t) || 0.0001, t }))
  if (after && freed > 0) items.push({ id: '__free', v: freed, free: true })
  const rects = squarify(items)
  if (!rooms.length) return <div className="floor empty" ref={box} />
  return (
    <div className="floor" ref={box} style={{ height: H }} role="group" aria-label="내 일 평면도. 방을 누르면 자세히 볼 수 있어요">
      {rects.map((r, i) => {
        const pw = r.w * W
        const ph = r.h * H
        const tiny = pw < 88 || ph < 56
        if (r.free) {
          return (
            <button key={`${drawKey}-free`} className="room free"
              style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%`, animationDelay: `${i * 45}ms` }}
              aria-label={`비는 시간 ${fmtHours(freed)}. 이 시간으로 무엇을 할지 보러 가요`} onClick={onFree}>
              <span className="free-h">{fmtHours(freed)}</span>
              {!tiny && <span className="free-say">비는 시간</span>}
              {!tiny && <span className="free-go">무엇을 할까요</span>}
            </button>
          )
        }
        const t = r.t
        const k = kindOf(t)
        const miss = isMiss(t, guess)
        return (
          <button key={`${drawKey}-${t.id}`} className={`room ${k}${sel === t.id ? ' sel' : ''}${t.split ? ' split' : ''}${miss ? ' miss' : ''}`}
            style={{ left: `${r.x * 100}%`, top: `${r.y * 100}%`, width: `${r.w * 100}%`, height: `${r.h * 100}%`, animationDelay: `${i * 45}ms` }}
            aria-label={`${t.text}, ${KIND_TEXT[k]}, ${fmtHours(vOf(t))}${t.changed ? ', 개정됨' : ''}`}
            aria-pressed={sel === t.id} onClick={() => onPick(t.id)}>
            {!tiny && <span className="room-name">{(t.short || shortName(t.text))}</span>}
            <span className="room-h">{fmtHours(vOf(t))}{!tiny && KIND_SHORT[k] ? `, ${KIND_SHORT[k]}` : ''}{!tiny && t.split ? ', 판단 갈림' : ''}{!tiny && t.custom ? ', 검증 전' : ''}</span>
            {t.changed && <span className="rev">△{t.rev}</span>}
            {miss && <span className="miss-mark" aria-hidden="true">◇</span>}
          </button>
        )
      })}
    </div>
  )
}

const isMiss = (t, guess) => !!guess && guess.phase === 'revealed' && guess.answers[t.id] && (guess.answers[t.id] === 'yes') !== isExposed(t)


// 일의 조건: 임금·만족도·전망(212D04), 되는 길·관련 학과·자격(212D01), 직업사전(212D50). 전망은 고용24 문장 그대로만 보인다
function Facts({ job }) {
  const f = job.facts || {}
  const won = (n) => `${n.toLocaleString('ko-KR')}만원`
  if (!f.sal && !f.outlook && !f.way) return null
  return (
    <section className="facts-sec" aria-label="일의 조건">
      <h2>일의 조건</h2>
      {f.sal && (
        <div className="wage">
          <p className="wage-big">중간 임금 <b>{won(f.sal.mid)}</b></p>
          <p className="fine">아래 25% {won(f.sal.low)}, 위 25% {won(f.sal.high)}. {f.sal.year}년 고용24 조사(연 기준).{f.satis != null ? ` 직업 만족도 ${f.satis}점.` : ''}</p>
        </div>
      )}
      {f.outlook && (
        <blockquote className="outlook">
          <p>{f.outlook}</p>
          <p className="fine">고용24 직업정보의 문장이에요. 이 서비스의 예측이 아니고, 일의 변화는 과업별 평면도와 함께 봐 주세요.</p>
        </blockquote>
      )}
      {(f.way || f.dict) && (
        <dl className="facts">
          {f.way && (<><dt>이 일을 하려면</dt><dd>{f.way}</dd></>)}
          {f.dict?.eduLevel && (<><dt>일반적인 학력</dt><dd>{f.dict.eduLevel}</dd></>)}
          {f.dict?.skillYear && (<><dt>숙련하는 데</dt><dd>{f.dict.skillYear}</dd></>)}
          {f.majors?.length > 0 && (<><dt>관련 학과</dt><dd>{f.majors.join(', ')}</dd></>)}
          {(f.certs?.length > 0 || f.dict?.certLic) && (<><dt>관련 자격</dt><dd>{f.dict?.certLic || f.certs.join(', ')}</dd></>)}
          {f.dict?.connectJob && (<><dt>이어지는 직업</dt><dd>{f.dict.connectJob}</dd></>)}
        </dl>
      )}
    </section>
  )
}

// 고용24가 본 이 직업의 모습(212D05·212D07, 직업 간 비교 0~100). '직업 정보' 탭의 본문이다.
function ProfileStrip({ job }) {
  const p = job.profile || {}
  const top = (n) => Math.max(1, 100 - n)
  const list = (a) => (a || []).map((x) => `${x.name} ${x.v}`).join(', ')
  if (!p.abil?.length && p.info == null) return <p className="lead-s">이 직업의 고용24 상세 정보가 없어요.</p>
  return (
    <section className="profile" aria-label="고용24가 본 이 직업">
      <h2>고용24가 본 {job.jobNm}</h2>
      {p.info != null && (
        <>
          <p className="profile-say">{p.info >= p.phys + 15 ? '정보를 다루는 활동이 몸·대면 활동보다 훨씬 중요한 직업이에요.' : p.phys >= p.info + 15 ? '몸이나 현장, 대면으로 하는 활동이 정보 활동보다 더 중요한 직업이에요.' : '정보를 다루는 활동과 몸·대면 활동이 비슷하게 중요한 직업이에요.'}</p>
          <div className="bars">
            <div className="bar-row">
              <span>정보를 다루는 활동</span>
              <span className="bar" aria-hidden="true"><i className="info" style={{ width: `${p.info}%` }} /></span>
              <span className="bar-v">{p.info}<em>, 상위 {top(p.infoPct)}%</em></span>
            </div>
            <div className="bar-row">
              <span>몸·현장·대면 활동</span>
              <span className="bar" aria-hidden="true"><i className="phys" style={{ width: `${p.phys}%` }} /></span>
              <span className="bar-v">{p.phys}<em>, 상위 {top(p.physPct)}%</em></span>
            </div>
          </div>
        </>
      )}
      <dl className="facts">
        {p.abil?.length > 0 && (<><dt>가장 중요한 능력</dt><dd>{list(p.abil)}</dd></>)}
        {p.knwl?.length > 0 && (<><dt>중요한 지식</dt><dd>{list(p.knwl)}</dd></>)}
        {p.env?.length > 0 && (<><dt>일하는 환경</dt><dd>{list(p.env)}</dd></>)}
      </dl>
      <p className="fine">고용24 직업정보(직업 간 비교 0~100). 활동 점수는 AI 노출 비율과 같은 방향이었어요(461개 직업, 상관 0.67).</p>
    </section>
  )
}

// 하루 순서: 직업사전의 과업 번호 순서대로 시간을 쌓아 하루 시간표처럼 본다(실제 업무 순서와 다를 수 있다)
function DayFlow({ rooms, hOf, hours, sel, onPick, guess }) {
  let t0 = 9 * 60
  const total = rooms.reduce((a, t) => a + hOf(t), 0) || 1
  const clock = (m) => {
    const r = Math.round(m / 5) * 5
    return `${String(Math.floor(r / 60) % 24).padStart(2, '0')}:${String(r % 60).padStart(2, '0')}`
  }
  return (
    <div className="flow" role="group" aria-label="하루 순서. 과업 번호 순서대로 시간을 쌓았어요">
      {rooms.map((t) => {
        const k = kindOf(t)
        const h = hOf(t)
        const miss = isMiss(t, guess)
        const start = t0
        t0 += h * 60
        return (
          <div className="flow-row" key={t.id} style={{ minHeight: Math.max(52, (h / total) * 560) }}>
            <span className="flow-time">{clock(start)}</span>
            <button className={`room ${k}${sel === t.id ? ' sel' : ''}${miss ? ' miss' : ''}`} aria-pressed={sel === t.id} onClick={() => onPick(t.id)}
              aria-label={`${t.text}, ${KIND_TEXT[k]}, ${fmtHours(h)}`}>
              <span className="room-name">{t.short || shortName(t.text)}</span>
              <span className="room-h">{fmtHours(h)}{KIND_SHORT[k] ? `, ${KIND_SHORT[k]}` : ''}{t.split ? ', 판단 갈림' : ''}</span>
              {t.changed && <span className="rev">△{t.rev}</span>}
              {miss && <span className="miss-mark" aria-hidden="true">◇</span>}
            </button>
          </div>
        )
      })}
      <p className="fine flow-note">직업사전의 과업 번호 순서예요. 실제 하루 순서와 다를 수 있어요. 시작 시각은 9시로 놓고 {hours}시간을 쌓았어요.</p>
    </div>
  )
}

// 기능 B: 먼저 내 예상을 답하고 AI 판정을 공개한다
function GuessList({ rooms, answers, onAnswer, onReveal, onCancel }) {
  const n = Object.keys(answers).length
  return (
    <section className="guess">
      <h2>먼저 내 생각을 골라 보세요</h2>
      <p className="fine">같은 품질을 유지하면서 이 일의 시간을 절반 넘게 줄일 수 있을까요? 답하면 AI 판정과 비교해 보여 드려요.</p>
      <ol>
        {rooms.map((t) => (
          <li key={t.id}>
            <p>{t.short || shortName(t.text)}</p>
            <div role="group" aria-label={`${t.short || shortName(t.text)} 예상`}>
              <button className={`chip${answers[t.id] === 'yes' ? ' on' : ''}`} aria-pressed={answers[t.id] === 'yes'} onClick={() => onAnswer(t.id, 'yes')}>줄일 수 있어요</button>
              <button className={`chip${answers[t.id] === 'no' ? ' on' : ''}`} aria-pressed={answers[t.id] === 'no'} onClick={() => onAnswer(t.id, 'no')}>어려워요</button>
            </div>
          </li>
        ))}
      </ol>
      <div className="review-actions">
        <button className="primary" disabled={n === 0} onClick={onReveal}>AI 판정 공개하기 ({n}/{rooms.length})</button>
        <button className="linklike" onClick={onCancel}>그냥 결과 보기</button>
      </div>
    </section>
  )
}

function GuessSummary({ rooms, answers, onRetry }) {
  const answered = rooms.filter((t) => answers[t.id])
  const same = answered.filter((t) => (answers[t.id] === 'yes') === isExposed(t)).length
  const aiHigher = answered.filter((t) => isExposed(t) && answers[t.id] === 'no').length
  const meHigher = answered.filter((t) => !isExposed(t) && answers[t.id] === 'yes').length
  return (
    <p className="guess-sum" role="status">
      내 예상과 AI 판정이 같은 방 <b>{same}/{answered.length}</b>개예요.
      {answered.length - same > 0 && ` 달랐던 ${answered.length - same}개는 ◇로 표시했어요(AI가 더 높게 본 방 ${aiHigher}개, 내가 더 높게 본 방 ${meHigher}개).`}
      {' '}<button className="linklike" onClick={onRetry}>다시 예상해 보기</button>
    </p>
  )
}

// 기능 E: 90일 계획 초안(AI). 훈련과정은 화면에 보이는 목록에서만 고르게 한다
function PlanBuilder({ job, freed, courses, plan }) {
  const [st, setSt] = useState({ status: 'idle' })
  const build = async () => {
    setSt({ status: 'loading' })
    const list = (courses || []).slice(0, 6).map((c) => ({ id: `${c.trprId}-${c.trprDegr}`, title: c.title, org: c.subTitle, start: c.traStartDate }))
    try {
      const r = await fetch('/api/plan', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job: job.jobNm, context: plan.ctxText || undefined, freedMin: Math.round(freed * 60), exposed: plan.exposed.slice(0, 12), human: plan.human.slice(0, 12),
          courses: list, adjacent: (job.adjacent || []).map((a) => ({ name: a.jobNm, exposure: a.exposure })) }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok || !d.ok || !Array.isArray(d.phases)) return setSt({ status: 'error', error: d.error || '계획을 만들지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setSt({ status: 'done', res: d, list })
    } catch {
      setSt({ status: 'error', error: '인터넷 연결을 확인하고 다시 해 주세요.' })
    }
  }
  const titleOf = (id) => (st.list || []).find((c) => c.id === id)?.title
  const linkOf = (id) => (courses || []).find((c) => `${c.trprId}-${c.trprDegr}` === id)
  return (
    <div className="plan90">
      <h3>90일 계획 초안</h3>
      {st.status !== 'done' && (
        <>
          <p className="fine">비워지는 시간과 방 구성{plan.ctxText ? ', 적어 주신 내 상황' : ''}으로 AI가 3단계 계획 초안을 써요. 위 훈련과정 중에서만 골라요.</p>
          <button className="secondary" onClick={build} disabled={st.status === 'loading'}>
            {st.status === 'loading' ? <Waiting label="계획을 쓰는 중" /> : '90일 계획 만들기'}
          </button>
          {st.status === 'loading' && <p className="fine">보통 15~25초 걸려요.</p>}
          {st.status === 'error' && <p className="alert" role="alert">{st.error}</p>}
        </>
      )}
      {st.status === 'done' && (
        <div className="plan90-body" aria-live="polite">
          <p className="plan90-sum"><span className="tag ai">AI 작성</span> {st.res.summary}</p>
          <ol>
            {st.res.phases.map((ph) => (
              <li key={ph.label}>
                <p className="ph-head"><b>{ph.label}</b> {ph.goal}</p>
                <ul>
                  {ph.steps.map((s, i) => {
                    const c = s.courseId && linkOf(s.courseId)
                    return <li key={i}>{s.text}{c && <>, <a href={c.titleLink} target="_blank" rel="noopener noreferrer">{(titleOf(s.courseId) || '훈련과정').slice(0, 28)}</a></>}</li>
                  })}
                </ul>
              </li>
            ))}
          </ol>
          {st.res.caution && <p className="fine">확인할 점: {st.res.caution}</p>}
          <p className="fine">초안이에요. 사람이 검토하지 않았고, 직업의 미래를 예측하지 않아요. 저장되지 않으니 필요하면 화면을 캡처해 두세요.</p>
          <button className="linklike" onClick={() => setSt({ status: 'idle' })}>다시 만들기</button>
        </div>
      )}
    </div>
  )
}

function Legend({ showGuess, after }) {
  return (
    <ul className="legend">
      {after && <li><i className="sw free" />비는 시간(줄어든 만큼)</li>}
      <li><i className="sw major" />AI 중심: 방 전체에 빗금</li>
      <li><i className="sw assist" />AI 보조: 아래쪽만 빗금</li>
      <li><i className="sw human" />사람 몫</li>
      <li><span className="rev">△</span>내 상황·재심으로 바뀜</li>
      {showGuess && <li><span className="miss-mark in">◇</span>내 예상과 달랐던 방</li>}
    </ul>
  )
}

// 방 하나의 자세한 내용: 근거, 시간 고치기, 즉시 재심(기능 C)
function RoomDetail({ job, t, w, h, guessed, setW, review, onReview, onUndo, onClose }) {
  const [text, setText] = useState('')
  const [st, setSt] = useState({ status: 'idle' })
  const k = kindOf(t)
  const ask = async () => {
    const objection = text.trim()
    if (objection.length < 5) return setSt({ status: 'error', error: '현장에서 어떻게 하는지 5자 이상 적어 주세요.' })
    setSt({ status: 'loading' })
    try {
      const r = await fetch('/api/review', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job: job.jobNm, task: t.text, label: t.label, role: t.role, reason: t.reason, objection }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok || !d.ok || !['E0', 'E1', 'E2'].includes(d.label)) return setSt({ status: 'error', error: d.error || '다시 판단하지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setSt({ status: 'done', res: d })
    } catch {
      setSt({ status: 'error', error: '인터넷 연결을 확인하고 다시 해 주세요.' })
    }
  }
  return (
    <section className="detail" aria-label="선택한 방">
      <div className="detail-head">
        <span className={`sw ${k}`} aria-hidden="true" />
        <p className="detail-kind">{KIND_TEXT[k]}{t.split && ', 3번 판정 중 갈림'}{t.custom && ', 검증 전 판정'}</p>
        <button className="x" onClick={onClose}>닫기</button>
      </div>
      <p className="role-explain">{KIND_EXPLAIN[k]}</p>
      {guessed && <p className="guess-note">내 예상: {guessed === 'yes' ? '절반 넘게 줄일 수 있어요' : '줄이기 어려워요'}, AI 판정: {isExposed(t) ? '줄일 수 있음' : '줄이기 어려움'}{(guessed === 'yes') === isExposed(t) ? ' (같아요)' : ' (달랐어요)'}</p>}
      <p className="detail-task">{t.text}</p>
      <p className="reason"><span className="tag ai">AI 작성</span> {cleanReason(t.reason)}</p>
      {t.changed && t.before && (
        <p className="was">원래 일반 판정: {KIND_TEXT[kindOf(t.before)]}. {cleanReason(t.before.reason)}</p>
      )}

      <div className="row-ctrl" role="group" aria-label="이 일에 쓰는 시간">
        <span>시간{w > 0 ? `, ${fmtHours(h)}` : ''}</span>
        {WEIGHTS.map(([v, label]) => (
          <button key={v} className={`chip${w === v ? ' on' : ''}`} aria-pressed={w === v} onClick={() => setW(v)}>{label}</button>
        ))}
      </div>

      {review ? (
        <div className="review-done">
          <p>재심 결과를 평면도에 반영했어요.</p>
          <button className="linklike" onClick={onUndo}>재심 전으로 되돌리기</button>
        </div>
      ) : (
        <div className="review">
          <label htmlFor={`obj-${t.id}`} className="label">이 판정이 내 현장과 다른가요?</label>
          <textarea id={`obj-${t.id}`} rows="3" maxLength={300} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="예: 종이 증빙이 많아서 거래처에 물어보고 분류할 때가 많아요" />
          <div className="review-actions">
            <button className="primary" onClick={ask} disabled={st.status === 'loading'}>
              {st.status === 'loading' ? <Waiting label="다시 보는 중" /> : 'AI에게 다시 판단받기'}
            </button>
            <a className="quiet" href={`${APPEAL_URL}${APPEAL_URL.includes('?') ? '&' : '?'}task=${encodeURIComponent(t.id)}`} target="_blank" rel="noopener noreferrer">공식 이의 신청</a>
          </div>
          {st.status === 'error' && <p className="alert" role="alert">{st.error}</p>}
          {st.status === 'done' && (
            <div className="answer" aria-live="polite">
              <p className="answer-head">{st.res.changed ? '판정이 바뀌었어요' : '판정을 유지했어요'} <span className="tag ai">AI 작성</span></p>
              {st.res.changed && <p className="delta"><s>{KIND_TEXT[k]}</s> → <b>{KIND_TEXT[kindOf(st.res)]}</b></p>}
              <p>{cleanReason(st.res.reason)}</p>
              {st.res.changed
                ? <button className="secondary" onClick={() => onReview(st.res)}>평면도에 반영하기</button>
                : <p className="fine">동의하기 어렵다면 공식 이의 신청으로 남겨 주세요. 사람이 검토해요.</p>}
              <p className="fine">재심 결과는 이 화면에만 반영되고, 서비스의 원래 판정은 바뀌지 않아요.</p>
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

// 내 상황 말하기(기능 A): 한두 문장으로 과업 전체를 다시 판정한다
function ContextBox({ job, base, ctx, setCtx, onDone }) {
  const [text, setText] = useState('')
  const add = (s) => setText((x) => (x ? `${x.trim()} ${s}` : s))
  const run = async () => {
    const context = text.trim()
    if (context.length < 5) return setCtx({ status: 'error', error: '어떤 곳에서 어떻게 일하는지 5자 이상 적어 주세요.' })
    setCtx({ status: 'loading' })
    try {
      const r = await fetch('/api/context', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job: job.jobNm, context, tasks: base.map((t) => ({ id: t.id, text: t.text, label: t.label })) }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok || !d.ok || !Array.isArray(d.items)) return setCtx({ status: 'error', error: d.error || '다시 그리지 못했어요. 잠시 뒤 다시 해 주세요.' })
      setCtx({ status: 'done', text: context, read: d.read || [], items: Object.fromEntries(d.items.map((i) => [i.id, i])) })
      onDone()
    } catch {
      setCtx({ status: 'error', error: '인터넷 연결을 확인하고 다시 해 주세요.' })
    }
  }
  return (
    <section className="context">
      <h2>내 상황을 알려 주면 다시 그려요</h2>
      <p>같은 {job.jobNm}이라도 회사와 맡은 일에 따라 하루가 달라요. 한두 문장이면 AI가 과업 {base.length}개를 내 상황에 맞춰 다시 판정해요.
        적은 내용은 저장하지 않아요.</p>
      <label htmlFor="ctx" className="label">어떤 곳에서 어떻게 일하세요?</label>
      <textarea id="ctx" rows="3" maxLength={300} value={text} onChange={(e) => setText(e.target.value)}
        placeholder="예: 직원 40명 제조회사 경리팀이에요. 전표와 월말 결산은 제가 하고, 세금 신고는 세무사에게 맡겨요." />
      <div className="add-hints">
        <span>넣으면 좋아요</span>
        <button className="linklike" onClick={() => add('회사 규모는 ')}>회사 규모</button>
        <button className="linklike" onClick={() => add('주로 쓰는 프로그램은 ')}>쓰는 프로그램</button>
        <button className="linklike" onClick={() => add('맡지 않는 일은 ')}>맡지 않는 일</button>
      </div>
      <button className="primary wide" onClick={run} disabled={ctx.status === 'loading'}>
        {ctx.status === 'loading' ? <Waiting label={`과업 ${base.length}개를 다시 보는 중`} /> : '내 상황으로 다시 그리기'}
      </button>
      {ctx.status === 'loading' && <p className="fine">보통 10~20초 걸려요. 과업 전체를 한 번에 다시 봐요.</p>}
      {ctx.status === 'error' && <p className="alert" role="alert">{ctx.error}</p>}
      {ctx.status === 'done' && ctx.read.length > 0 && (
        <p className="read"><span className="tag ai">AI 작성</span> 읽은 것: {ctx.read.map((r) => <b key={r}>{r}</b>)}</p>
      )}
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
      const r = await fetch('/api/score', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ job: job.jobNm, task }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok || !d.ok || !['E0', 'E1', 'E2'].includes(d.label)) return setMsg(d.error || '판정하지 못했어요. 잠시 뒤 다시 해 주세요.')
      if (d.label === '과업아님') return setMsg('하는 일로 읽히지 않아요. “~를 한다”처럼 적어 주세요.')
      onAdd({ id: `custom-${Date.now()}`, custom: true, text: task, label: d.label, role: d.role, confidence: d.confidence, reason: d.reason, split: !!d.split })
      setText('')
    } catch {
      setMsg('인터넷 연결을 확인하고 다시 해 주세요.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <details className="custom">
      <summary>목록에 없는 내 일 더하기 {count > 0 && <span className="count">{count}</span>}</summary>
      <p>적으면 AI가 바로 판정해 방을 하나 더 그려요. 사람이 검토하기 전이라 ‘검증 전’으로 표시해요. 회사명·실명·연락처는 쓰지 마세요.</p>
      <textarea rows="2" maxLength={150} value={text} onChange={(e) => setText(e.target.value)} aria-label="더할 일"
        placeholder="예: 월말 매출 자료를 정리해 보고서를 만든다" disabled={busy || count >= MAX} />
      <div className="review-actions">
        <button className="secondary" onClick={submit} disabled={busy || count >= MAX}>{busy ? <Waiting label="판정하는 중" /> : '방 더하기'}</button>
        <span className="fine">{text.length}/150, {count}/{MAX}</span>
      </div>
      {msg && <p className="alert" role="alert">{msg}</p>}
    </details>
  )
}

// 다음 행동: 경로 3개를 큰 카드로 보이고, 누르면 그 경로만 한 화면으로 열린다(잡케어처럼 한 번에 하나).
// 기본값은 '남아서 적응'이고 추천하지 않은 경로도 함께 보여 준다(화면 규칙). 한 번 연 경로는 숨기기만 해서 만든 계획이 남는다.
function NextSteps({ job, freed, exposedCount, onPickJob, onCourses, courses, plan }) {
  const [act, setAct] = useState(null) // null | stay | move | shift
  const [opened, setOpened] = useState({})
  const open = (k) => { setAct(k); setOpened((o) => ({ ...o, [k]: true })); window.scrollTo(0, 0) }
  const adj = job.adjacent || []
  const sub = (title, rec, children, k) => (
    <div className="sub" hidden={act !== k}>
      <button className="back" onClick={() => setAct(null)}>다른 경로 보기</button>
      <h2>{title} {rec ? <span className="tag rec">기본 추천</span> : <span className="tag">추천하지 않음</span>}</h2>
      {opened[k] && children}
    </div>
  )
  return (
    <>
      <div className="paths" hidden={act !== null}>
        <h2>비워지는 시간으로 무엇을 할까요</h2>
        <button className="path-card main" onClick={() => open('stay')}>
          <span className="pc-tag">기본 추천</span>
          <span className="pc-title">남아서 적응</span>
          <span className="pc-line">{exposedCount > 0 ? `비워지는 약 ${fmtHours(freed)}을 사람 몫 일로 옮겨요` : '하던 일을 이어 가며 AI 도구를 조금 더해요'}</span>
          <span className="pc-more">훈련과정과 90일 계획 보기</span>
        </button>
        <button className="path-card" onClick={() => open('move')}>
          <span className="pc-tag">추천하지 않음</span>
          <span className="pc-title">인접 직업으로 이동</span>
          <span className="pc-line">{adj.map((a) => a.jobNm).join(', ') || '비슷한 직업'}</span>
          <span className="pc-more">직업 {adj.length}개의 평면도 보기</span>
        </button>
        <button className="path-card" onClick={() => open('shift')}>
          <span className="pc-tag">추천하지 않음</span>
          <span className="pc-title">새 분야로 전환</span>
          <span className="pc-line">관심사에서 시작해 다른 분야를 찾아요</span>
          <span className="pc-more">고용24 잡케어 안내 보기</span>
        </button>
      </div>

      {sub('남아서 적응', true, (
        <>
          <p className="lead-s">{exposedCount > 0 ? `빗금 방에 AI 도구를 써 보고, 비워지는 약 ${fmtHours(freed)}을 흰 방(사람 몫) 쪽으로 옮기는 방향이에요.` : '지금 평면도는 대부분 흰 방이에요. 하던 일을 이어 가며 기록·문서 일부에 AI 도구를 더해 볼 수 있어요.'}</p>
          <Courses keyword={job.courseKeyword} ncs={job.ncs || []} onLoaded={onCourses} />
          <PlanBuilder job={job} freed={freed} courses={courses} plan={plan} />
        </>
      ), 'stay')}

      {sub('인접 직업으로 이동', false, (
        <>
          <p className="lead-s">고용24 직업정보의 관련 직업과 능력·지식·업무환경 유사도로 골랐어요. 빗금 비율이 낮다고 더 좋은 직업이라는 뜻은 아니에요.</p>
          <ul className="adj">
            {adj.map((a) => (
              <li key={a.jobCd}>
                <button className="adj-btn" onClick={() => onPickJob({ jobCd: a.jobCd })}>
                  <span className="adj-name">{a.jobNm}</span>
                  <span className="adj-bar" aria-hidden="true"><i style={{ width: `${Math.round(a.exposure * 100)}%` }} /></span>
                  <span className="adj-meta">빗금 과업 {Math.round(a.exposure * 100)}%, {a.source === 'official' ? '고용24 관련 직업' : '능력 유사'}. 눌러서 평면도 보기</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      ), 'move')}

      {sub('새 분야로 전환', false, (
        <>
          <p className="lead-s">다른 분야가 궁금하면 고용24 잡케어에서 관심사를 문장으로 적어 직업 추천을 받아 볼 수 있어요(로그인 필요). 이 서비스는 지금 직업의 평면도에 집중해요.</p>
          <a className="secondary linkbtn" href="https://www.work24.go.kr/" target="_blank" rel="noopener noreferrer">고용24 열기</a>
        </>
      ), 'shift')}
    </>
  )
}

// 훈련과정은 서버 함수(/api/courses)를 거쳐 조회한다. 인증키는 서버에만 있고 브라우저로 내려오지 않는다.
function Courses({ keyword, ncs, onLoaded }) {
  const [state, setState] = useState({ loading: true })
  // 고른 NCS 세분류가 있으면 그 코드로, 없으면 직업명 키워드로 조회한다. 버튼으로 세분류를 바꿔 볼 수 있다.
  const [sel, setSel] = useState(0)
  useEffect(() => { setSel(0) }, [keyword])
  const cur = ncs[sel]
  const q = cur ? `ncs=${cur.code}` : `keyword=${encodeURIComponent(keyword)}`
  useEffect(() => {
    let alive = true
    setState({ loading: true })
    fetch(`/api/courses?${q}&size=4`)
      .then((r) => r.json())
      .then((d) => { if (alive) { setState({ loading: false, ...d }); onLoaded?.(d.courses || []) } })
      .catch(() => { if (alive) { setState({ loading: false, ok: false, courses: [] }); onLoaded?.([]) } })
    return () => { alive = false }
  }, [q])
  const list = state.courses || []
  return (
    <div className="courses">
      <p className="courses-head">국민내일배움카드 훈련과정 <span>{cur ? `NCS ${cur.name}` : `‘${keyword}’ 검색`}, 90일 안에 개강</span></p>
      {ncs.length > 1 && (
        <div className="quick" role="group" aria-label="훈련 분야">
          {ncs.map((n, i) => <button key={n.code} className={`chip${i === sel ? ' on' : ''}`} aria-pressed={i === sel} onClick={() => setSel(i)}>{n.name}</button>)}
        </div>
      )}
      {state.loading && <p className="fine">훈련과정을 불러오는 중이에요.</p>}
      {!state.loading && list.length === 0 && (
        <p className="fine">{state.ok === false ? '지금은 훈련과정을 불러올 수 없어요. 고용24에서 직접 찾아보세요.' : '조건에 맞는 과정이 없어요.'}</p>
      )}
      {state.source === 'snapshot' && <p className="fine">실시간 조회가 안 돼서 {state.snapshotAt} 저장본을 보여 드려요.</p>}
      <ul>
        {list.map((c) => (
          <li key={`${c.trprId}-${c.trprDegr}`}>
            <a href={c.titleLink} target="_blank" rel="noopener noreferrer">{c.title}</a>
            <span>{c.subTitle}, {fmtDate(c.traStartDate)} 개강</span>
          </li>
        ))}
      </ul>
      {state.total > 0 && <p className="fine">전체 {state.total.toLocaleString()}개 중 가까운 개강 순</p>}
    </div>
  )
}

const fmtDate = (s) => (s && s.length === 8 ? `${s.slice(4, 6)}.${s.slice(6)}` : (s || '').replace(/^\d{4}-(\d{2})-(\d{2})$/, '$1.$2'))
