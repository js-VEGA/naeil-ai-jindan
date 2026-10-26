// 화면 흐름: 시작(AI 사용 안내) → 직업 선택 → 과업 체크 → 판정 결과
// React 개념 메모
// - useState: 화면이 기억하는 값(지금 단계, 고른 직업 등). 값이 바뀌면 화면이 다시 그려진다.
// - useEffect: 화면이 그려진 '뒤에' 할 일(데이터 불러오기 등).
// - 컴포넌트: 화면 조각을 만드는 함수. <JobPicker ... /> 처럼 태그로 쓴다.
import { useEffect, useMemo, useState } from 'react'

const SOURCE = '출처: 고용24 OpenAPI(한국고용정보원)'
// 이의 신청 받을 주소(구글 폼 등). Vercel 환경변수 VITE_APPEAL_URL 로 넣는다. 키가 아니라 공개 주소다.
const APPEAL_URL = import.meta.env.VITE_APPEAL_URL || ''

const isExposed = (t) => t.label === 'E1' || t.label === 'E2'
const isTask = (t) => t.label !== '과업아님'

export default function App() {
  const [data, setData] = useState(null) // 직업 목록(가벼운 index)과 채점 메타
  const [error, setError] = useState('')
  const [loadingJob, setLoadingJob] = useState(false)
  const [step, setStep] = useState('intro') // intro → job → tasks → result
  const [job, setJob] = useState(null)
  const [checked, setChecked] = useState({}) // 과업 id → 체크 여부

  // 직업 목록(정적 JSON, 약 55KB)을 한 번 불러온다. 서버에 아무것도 보내지 않는다.
  useEffect(() => {
    fetch('/data/jobs/index.json')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then(setData)
      .catch(() => setError('데이터를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.'))
  }, [])

  // 화면이 바뀔 때 맨 위로 (휴대폰에서 긴 목록 아래에 머무르지 않도록)
  useEffect(() => window.scrollTo(0, 0), [step])

  // 고른 직업의 과업·판정 파일만 따로 불러온다(전 직업을 한 번에 받으면 느리다)
  const chooseJob = (summary) => {
    setLoadingJob(true)
    setError('')
    fetch(`/data/jobs/${summary.jobCd}.json`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then((j) => {
        setJob(j)
        // 기본값: 모든 과업을 '한다'로 체크해 두고, 하지 않는 것만 빼게 한다(5분 안에 끝내기 위해)
        setChecked(Object.fromEntries(j.tasks.filter(isTask).map((t) => [t.id, true])))
        setStep('tasks')
      })
      .catch(() => setError('직업 정보를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.'))
      .finally(() => setLoadingJob(false))
  }

  return (
    <div className="page">
      <header className="top">
        <button className="brand" onClick={() => setStep('intro')}>내 일 AI 진단</button>
        <span className="pill">{data ? `${data.meta.nJobs}개 직업` : ""}</span>
      </header>

      <main>
        {error && <p className="notice warn">{error}</p>}
        {step === 'intro' && <Intro onStart={() => setStep('job')} meta={data?.meta} />}
        {step === 'job' && data && <JobPicker jobs={data.jobs} onPick={chooseJob} busy={loadingJob} />}
        {step === 'tasks' && job && (
          <TaskCheck job={job} checked={checked} setChecked={setChecked}
            onBack={() => setStep('job')} onNext={() => setStep('result')} />
        )}
        {step === 'result' && job && (
          <Result job={job} checked={checked} meta={data.meta}
            onBack={() => setStep('tasks')} onRestart={() => setStep('job')} />
        )}
      </main>

      <footer className="foot">
        <p>{SOURCE}</p>
        <p>과업 판정은 생성형 AI(LLM)가 했습니다. 직업의 미래를 예측하는 것이 아니라, 과업별 잠재 노출을 보여 줍니다.</p>
      </footer>
    </div>
  )
}

function Intro({ onStart, meta }) {
  return (
    <section className="card intro">
      <h1>내 일에서 AI가 바꿀 부분과<br />사람이 맡을 부분을 나눠 봅니다</h1>
      <p className="lead">직업을 고르고, 실제로 하는 과업을 체크하면 과업마다 판정과 근거를 보여 드립니다. 로그인은 필요 없고 약 3분 걸립니다.</p>
      <div className="notice ai">
        <strong>생성형 AI 사용 안내</strong>
        <p>이 진단의 과업 판정과 한 문장 근거는 생성형 AI(LLM)가 작성했습니다. AI가 쓴 설명에는 <span className="tag ai">AI 작성</span> 표시를 붙였습니다.
          판정 기준은 “{meta?.rubricQuestion || '같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?'}” 하나입니다.</p>
        <p>입력하신 내용은 서버에 저장하지 않습니다.</p>
      </div>
      <button className="primary" onClick={onStart}>진단 시작</button>
    </section>
  )
}

export function JobPicker({ jobs, onPick, busy }) {
  const [q, setQ] = useState('')
  const norm = (s) => s.replace(/\s/g, '')
  const nq = norm(q)
  // 직업 이름 또는 직업 분류 이름에 검색어가 들어 있으면 보여 준다
  const matched = useMemo(
    () => (nq ? jobs.filter((j) => norm(j.jobNm).includes(nq) || norm(j.group).includes(nq)) : jobs),
    [jobs, nq],
  )
  const LIMIT = 60 // 한 번에 너무 많이 그리면 휴대폰에서 느려진다
  const shown = matched.slice(0, LIMIT)
  return (
    <section>
      <h2>직업을 골라 주세요</h2>
      <input className="search" placeholder="직업 이름이나 분야 검색 (예: 사회복지사, 간호, 회계)" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="직업 검색" />
      <p className="muted small" aria-live="polite">
        {nq ? `검색 결과 ${matched.length}개` : `전체 ${jobs.length}개 직업`}
        {matched.length > LIMIT ? ` 중 앞 ${LIMIT}개만 보입니다. 검색어를 더 구체적으로 적어 보세요.` : ''}
        {busy ? ' · 불러오는 중…' : ''}
      </p>
      <ul className="joblist">
        {shown.map((j) => (
          <li key={j.jobCd}>
            <button onClick={() => onPick(j)} disabled={busy}>
              <span>{j.jobNm}<small className="group">{j.group}</small></span>
              <small>과업 {j.n}개</small>
            </button>
          </li>
        ))}
        {shown.length === 0 && <li className="muted">검색 결과가 없습니다. 직업 이름의 일부만 적어 보세요.</li>}
      </ul>
    </section>
  )
}

export function TaskCheck({ job, checked, setChecked, onBack, onNext }) {
  const tasks = job.tasks.filter(isTask)
  const notTasks = job.tasks.filter((t) => !isTask(t))
  const n = tasks.filter((t) => checked[t.id]).length
  const toggle = (id) => setChecked({ ...checked, [id]: !checked[id] })
  return (
    <section>
      <button className="link" onClick={onBack}>← 직업 다시 고르기</button>
      <h2>{job.jobNm}: 실제로 하는 과업을 체크해 주세요</h2>
      <p className="muted">고용24 직업정보의 ‘하는 일’에서 나눈 과업입니다. 하지 않는 과업은 체크를 풀어 주세요.</p>
      <ul className="tasklist">
        {tasks.map((t) => (
          <li key={t.id}>
            <label>
              <input type="checkbox" checked={!!checked[t.id]} onChange={() => toggle(t.id)} />
              <span>{t.text}</span>
            </label>
          </li>
        ))}
      </ul>
      {notTasks.length > 0 && (
        <details className="excluded">
          <summary>과업이 아닌 문장 {notTasks.length}개는 판정에서 뺐습니다</summary>
          <ul>{notTasks.map((t) => <li key={t.id}>{t.text}</li>)}</ul>
        </details>
      )}
      <div className="actions">
        <button className="primary" disabled={n === 0} onClick={onNext}>결과 보기 ({n}개 과업)</button>
      </div>
    </section>
  )
}

export function Result({ job, checked, meta, onBack, onRestart }) {
  const mine = job.tasks.filter((t) => isTask(t) && checked[t.id])
  const exposed = mine.filter(isExposed)
  const human = mine.filter((t) => !isExposed(t))
  const ratio = mine.length ? exposed.length / mine.length : 0
  const nSplit = mine.filter((t) => t.split).length

  return (
    <section>
      <button className="link" onClick={onBack}>← 과업 다시 체크하기</button>
      <h2>{job.jobNm} 진단 결과</h2>

      {/* 핵심 숫자는 '노출 과업 비율' 하나. 반드시 사람 몫 과업과 함께 보여 준다(화면 규칙) */}
      <div className="summary">
        <div className="split-bar" role="img" aria-label={`AI 노출 과업 ${exposed.length}개, 사람 몫 과업 ${human.length}개`}>
          <div className="bar-exposed" style={{ flexGrow: exposed.length }} />
          <div className="bar-human" style={{ flexGrow: human.length }} />
        </div>
        <div className="summary-nums">
          <div><b>{exposed.length}</b>개 <span className="muted">AI로 시간을 크게 줄일 수 있는 과업</span></div>
          <div><b>{human.length}</b>개 <span className="muted">사람 몫으로 남는 과업</span></div>
        </div>
        <p className="muted small">체크한 과업 {mine.length}개 중 노출 과업 비율 {Math.round(ratio * 100)}%.
          {nSplit > 0 && ` 이 중 ${nSplit}개는 판단이 갈리는 과업입니다.`}
          {' '}이 수치는 LLM 판정이라 기획안 예시(사람 판정)와 다를 수 있습니다.</p>
      </div>

      <h3>사람 몫으로 남는 과업 ({human.length})</h3>
      <TaskVerdicts tasks={human} />

      <h3>AI로 시간을 크게 줄일 수 있는 과업 ({exposed.length})</h3>
      <TaskVerdicts tasks={exposed} />

      <Paths job={job} exposedCount={exposed.length} />

      <p className="muted small">판정: {meta.scorer}</p>
      <div className="actions">
        <button onClick={onRestart}>다른 직업 진단하기</button>
      </div>
    </section>
  )
}

function TaskVerdicts({ tasks }) {
  if (tasks.length === 0) return <p className="muted">해당 과업이 없습니다.</p>
  return (
    <ul className="verdicts">
      {tasks.map((t) => (
        <li key={t.id} className={isExposed(t) ? 'v exposed' : 'v human'}>
          <p className="task">{t.text}</p>
          <div className="tags">
            {t.label === 'E0' && <span className="tag human">사람 몫</span>}
            {t.label === 'E1' && <span className="tag exp">AI 단독으로 가능</span>}
            {t.label === 'E2' && <span className="tag exp">AI + 업무 도구로 가능</span>}
            {t.role === '대체형' && <span className="tag">AI가 대부분 수행, 사람은 검수</span>}
            {t.role === '보조형' && <span className="tag">사람 주도, AI가 보조</span>}
            {t.uncertain && !t.split && <span className="tag split" title="3회 중 2회 이상 확신이 낮았습니다">확신 낮음</span>}
            {t.split && <span className="tag split" title={`3회 판정: ${t.runs.join(', ')}`}>판단이 갈리는 과업</span>}
          </div>
          <p className="reason"><span className="tag ai">AI 작성</span> {t.reason}</p>
          <AppealButton task={t} />
        </li>
      ))}
    </ul>
  )
}

function AppealButton({ task }) {
  const onClick = () => {
    if (APPEAL_URL) {
      // 과업 id 만 넘긴다(사용자 입력 문장은 보내지 않음)
      window.open(`${APPEAL_URL}${APPEAL_URL.includes('?') ? '&' : '?'}task=${encodeURIComponent(task.id)}`, '_blank', 'noopener')
    } else {
      alert(`이의 신청 창구를 준비하고 있습니다.\n과업 번호: ${task.id}`)
    }
  }
  return <button className="appeal" onClick={onClick}>이의 신청</button>
}

// 경로: 기본값은 '남아서 적응'. 추천하지 않은 경로도 함께 보여 준다(화면 규칙)
function Paths({ job, exposedCount }) {
  return (
    <section className="paths">
      <h3>다음 행동</h3>
      <div className="path recommended">
        <div className="path-head"><b>남아서 적응</b><span className="tag rec">기본 추천</span></div>
        <p>{exposedCount > 0
          ? `AI로 줄일 수 있는 과업 ${exposedCount}개에 AI 도구를 써 보고, 줄어든 시간을 사람 몫 과업에 쓰는 방향입니다.`
          : '체크한 과업은 대부분 사람 몫입니다. 지금 하는 일을 이어 가며 기록·문서 업무에 AI 도구를 더해 볼 수 있습니다.'}</p>
        <Courses keyword={job.courseKeyword} />
      </div>
      <div className="path">
        <div className="path-head"><b>인접 직업으로 이동</b><span className="tag">추천하지 않음</span></div>
        <p className="muted">관련 직업 정보(고용24 직업정보)를 수집한 뒤 제공합니다.</p>
      </div>
      <div className="path">
        <div className="path-head"><b>새 분야로 전환</b><span className="tag">추천하지 않음</span></div>
        <p className="muted">준비 중입니다.</p>
      </div>
    </section>
  )
}

// 훈련과정은 서버 함수(/api/courses)를 거쳐 조회한다. 인증키는 서버에만 있고 브라우저로 내려오지 않는다.
function Courses({ keyword }) {
  const [state, setState] = useState({ loading: true })
  useEffect(() => {
    let alive = true
    setState({ loading: true })
    fetch(`/api/courses?keyword=${encodeURIComponent(keyword)}&size=5`)
      .then((r) => r.json())
      .then((d) => alive && setState({ loading: false, ...d }))
      .catch(() => alive && setState({ loading: false, ok: false, courses: [] }))
    return () => { alive = false }
  }, [keyword])

  const list = useMemo(() => state.courses || [], [state])
  return (
    <div className="courses">
      <p className="small"><b>국민내일배움카드 훈련과정</b> <span className="muted">(임시 키워드 ‘{keyword}’ 검색, 앞으로 90일 안에 개강)</span></p>
      {state.loading && <p className="muted small">불러오는 중…</p>}
      {!state.loading && list.length === 0 && (
        <p className="muted small">{state.ok === false ? '지금은 훈련과정을 불러올 수 없습니다.' : '조건에 맞는 과정이 없습니다.'}</p>
      )}
      {state.source === 'snapshot' && <p className="muted small">실시간 조회에 실패해 저장본({state.snapshotAt})을 보여 드립니다.</p>}
      <ul>
        {list.map((c) => (
          <li key={`${c.trprId}-${c.trprDegr}`}>
            <a href={c.titleLink} target="_blank" rel="noopener noreferrer">{c.title}</a>
            <span className="muted small"> · {c.subTitle} · {fmtDate(c.traStartDate)} 개강</span>
          </li>
        ))}
      </ul>
      {state.total > 0 && <p className="muted small">전체 {state.total.toLocaleString()}건 중 일부</p>}
    </div>
  )
}

const fmtDate = (s) => (s && s.length === 8 ? `${s.slice(0, 4)}.${s.slice(4, 6)}.${s.slice(6)}` : s || '')
