// 화면 흐름: 시작(AI 사용 안내) → 직업 선택 → 과업 체크 → 판정 결과
// React 개념 메모
// - useState: 화면이 기억하는 값(지금 단계, 고른 직업 등). 값이 바뀌면 화면이 다시 그려진다.
// - useEffect: 화면이 그려진 '뒤에' 할 일(데이터 불러오기 등).
// - 컴포넌트: 화면 조각을 만드는 함수. <JobPicker ... /> 처럼 태그로 쓴다.
import { useEffect, useMemo, useState } from 'react'

const SOURCE = '출처: 고용24 OpenAPI(한국고용정보원)'
// 이의 신청 받을 주소(구글 폼 등). Vercel 환경변수 VITE_APPEAL_URL 로 넣는다. 키가 아니라 공개 주소다.
const APPEAL_URL = import.meta.env.VITE_APPEAL_URL || 'https://forms.gle/7PjkdKsEPyV4f6zJ8'

const isExposed = (t) => t.label === 'E1' || t.label === 'E2'
const isTask = (t) => t.label !== '과업아님'
// AI 근거 문장에 가끔 섞이는 내부 라벨(E0/E1/E2)은 사용자에게 의미가 없어 풀어서 보여 준다
const cleanReason = (s) => (s || '').replace(/\bE0\b/g, '사람 몫').replace(/\bE1\b/g, 'AI 단독').replace(/\bE2\b/g, 'AI+도구')
// 시간 비중: 많이 3, 보통 2, 적게 1 (사용자가 고른다). 노출 비중을 과업 수와 시간 비중 두 가지로 보여 준다
const WEIGHTS = { 3: '많이', 2: '보통', 1: '적게' }

export default function App() {
  const [data, setData] = useState(null) // 직업 목록(가벼운 index)과 채점 메타
  const [error, setError] = useState('')
  const [loadingJob, setLoadingJob] = useState(false)
  const [step, setStep] = useState('intro') // intro → job → tasks → result
  const [job, setJob] = useState(null)
  const [checked, setChecked] = useState({}) // 과업 id → 체크 여부
  const [weights, setWeights] = useState({}) // 과업 id → 시간 비중(1~3, 기본 2)
  const [custom, setCustom] = useState([]) // 직접 입력한 과업(서버에 저장하지 않고 이 화면에만 있다)

  // 직업 목록(정적 JSON, 약 55KB)을 한 번 불러온다. 서버에 아무것도 보내지 않는다.
  useEffect(() => {
    fetch('/data/jobs/index.json')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status))))
      .then(setData)
      .catch(() => setError('데이터를 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.'))
  }, [])

  // 화면이 바뀔 때 맨 위로 (휴대폰에서 긴 목록 아래에 머무르지 않도록)
  // 키보드·스크린리더 사용자가 화면이 바뀐 것을 알도록 새 화면의 제목으로 포커스를 옮긴다
  useEffect(() => {
    window.scrollTo(0, 0)
    const h = document.querySelector('main h1, main h2')
    if (h) { h.setAttribute('tabindex', '-1'); h.focus({ preventScroll: true }) }
  }, [step])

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
        setWeights({})
        setCustom([])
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

      {step !== 'intro' && <Steps step={step} />}
      <main>
        {error && <p className="notice warn">{error}</p>}
        {step === 'intro' && <Intro onStart={() => setStep('job')} meta={data?.meta} />}
        {step === 'job' && data && <JobPicker jobs={data.jobs} onPick={chooseJob} busy={loadingJob} />}
        {step === 'tasks' && job && (
          <TaskCheck job={job} checked={checked} setChecked={setChecked} weights={weights} setWeights={setWeights}
            custom={custom} setCustom={setCustom}
            onBack={() => setStep('job')} onNext={() => setStep('result')} />
        )}
        {step === 'result' && job && (
          <Result job={job} checked={checked} weights={weights} custom={custom} meta={data.meta}
            onBack={() => setStep('tasks')} onRestart={() => setStep('job')} onPickJob={chooseJob} />
        )}
      </main>

      <footer className="foot">
        <p>{SOURCE}</p>
        <p>과업 판정은 생성형 AI(LLM)가 했습니다. 직업의 미래를 예측하는 것이 아니라, 과업별 잠재 노출을 보여 줍니다.</p>
      </footer>
    </div>
  )
}

// 지금 어디까지 왔는지 보여 준다(처음 쓰는 사람이 '언제 끝나는지' 알 수 있어야 중간에 나가지 않는다)
function Steps({ step }) {
  const items = [['job', '직업 고르기'], ['tasks', '과업 체크'], ['result', '결과']]
  const cur = items.findIndex(([k]) => k === step)
  return (
    <ol className="steps" aria-label="진행 단계">
      {items.map(([k, label], i) => (
        <li key={k} className={i === cur ? 'now' : i < cur ? 'done' : ''} aria-current={i === cur ? 'step' : undefined}>
          <span className="n">{i + 1}</span>{label}
        </li>
      ))}
    </ol>
  )
}

function Intro({ onStart, meta }) {
  return (
    <section className="card intro">
      <h1>내 일에서 AI가 바꿀 부분과<br />사람이 맡을 부분을 나눠 봅니다</h1>
      <p className="lead">직업을 고르고, 실제로 하는 과업을 체크하면 과업마다 판정과 근거를 보여 드립니다. 로그인은 필요 없고 약 3분 걸립니다.</p>
      <ol className="howto">
        <li><b>직업 고르기</b><span>492개 직업 중 내 일과 가까운 것</span></li>
        <li><b>과업 체크</b><span>실제로 하는 일만 남기고 시간 비중 고르기</span></li>
        <li><b>결과 보기</b><span>AI 노출 비중, 사람 몫, 다음 행동</span></li>
      </ol>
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
  // 처음 화면이 낯선 직업 60개로 시작하지 않도록, 흔히 찾는 직업을 위에 둔다(목록에 있는 것만)
  const QUICK = ['회계사무원', '사회복지사', '간호사', '경리사무원', '보험모집인', '영양사', '약사', '경찰관', '웹 개발자']
  const quick = useMemo(() => QUICK.map((n) => jobs.find((j) => j.jobNm === n)).filter(Boolean), [jobs])
  const LIMIT = 60 // 한 번에 너무 많이 그리면 휴대폰에서 느려진다
  const shown = matched.slice(0, LIMIT)
  return (
    <section>
      <h2>직업을 골라 주세요</h2>
      <input className="search" placeholder="직업 검색 (예: 간호, 회계)" value={q}
        onChange={(e) => setQ(e.target.value)} aria-label="직업 검색" />
      {!nq && quick.length > 0 && (
        <div className="quick">
          <span className="muted small">자주 찾는 직업</span>
          {quick.map((j) => <button key={j.jobCd} className="chip" disabled={busy} onClick={() => onPick(j)}>{j.jobNm}</button>)}
        </div>
      )}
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

export function TaskCheck({ job, checked, setChecked, weights, setWeights, custom, setCustom, onBack, onNext }) {
  const tasks = job.tasks.filter(isTask)
  const notTasks = job.tasks.filter((t) => !isTask(t))
  const all = [...tasks, ...custom]
  const n = all.filter((t) => checked[t.id]).length
  const toggle = (id) => setChecked({ ...checked, [id]: !checked[id] })
  return (
    <section>
      <button className="link" onClick={onBack}>← 직업 다시 고르기</button>
      <h2>{job.jobNm}: 실제로 하는 과업을 체크해 주세요</h2>
      <p className="muted">고용24 직업정보의 ‘하는 일’에서 나눈 과업입니다. 하지 않는 과업은 체크를 풀고, 하는 과업은 시간을 얼마나 쓰는지 골라 주세요.</p>
      <ul className="tasklist">
        {all.map((t) => (
          <li key={t.id}>
            <label>
              <input type="checkbox" checked={!!checked[t.id]} onChange={() => toggle(t.id)} />
              <span>{t.text}{t.custom && <em className="tag split"> 내가 추가</em>}</span>
            </label>
            {checked[t.id] && (
              <div className="weight" role="group" aria-label="시간 비중">
                <span className="muted small">시간 비중</span>
                {[3, 2, 1].map((w) => (
                  <button key={w} type="button" className={(weights[t.id] ?? 2) === w ? 'chip on' : 'chip'}
                    aria-pressed={(weights[t.id] ?? 2) === w} onClick={() => setWeights({ ...weights, [t.id]: w })}>{WEIGHTS[w]}</button>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
      {notTasks.length > 0 && (
        <details className="excluded">
          <summary>과업이 아닌 문장 {notTasks.length}개는 판정에서 뺐습니다</summary>
          <ul>{notTasks.map((t) => <li key={t.id}>{t.text}</li>)}</ul>
        </details>
      )}
      <CustomTask job={job} onAdd={(t) => { setCustom([...custom, t]); setChecked({ ...checked, [t.id]: true }) }} count={custom.length} />
      <div className="stickybar">
        <span className="muted small">{n}개 과업 선택</span>
        <button className="primary" disabled={n === 0} onClick={onNext}>결과 보기</button>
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
      const r = await fetch('/api/score', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ job: job.jobNm, task }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok || !d.ok) return setMsg(d.error || '판정을 불러오지 못했습니다. 잠시 뒤 다시 시도해 주세요.')
      if (d.label === '과업아님') return setMsg('업무 행위가 아닌 문장으로 보입니다. “~를 한다”처럼 하는 일을 적어 주세요.')
      onAdd({ id: `custom-${Date.now()}`, custom: true, text: task, label: d.label, role: d.role, confidence: d.confidence, reason: d.reason, runs: d.runs || [d.label], split: !!d.split, uncertain: d.confidence === 'low' })
      setText('')
    } catch {
      setMsg('네트워크 문제로 판정하지 못했습니다. 잠시 뒤 다시 시도해 주세요.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="custom card">
      <h3>목록에 없는 내 업무가 있나요?</h3>
      <p className="muted small">직접 적으면 AI가 바로 판정합니다(10초 안팎). 회사명·실명·연락처는 쓰지 마세요. 적은 내용은 저장되지 않고 판정에만 쓰입니다.</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={150} rows={2} disabled={busy || count >= MAX}
        placeholder="예: 월말 매출 자료를 정리해 보고서를 만든다" aria-label="내 업무 직접 입력" />
      <div className="actions">
        <button onClick={submit} disabled={busy || count >= MAX || !text.trim()}>{busy ? 'AI가 판정하는 중…' : '추가하고 판정 받기'}</button>
        <span className="muted small">{text.length}/150 · 추가 {count}/{MAX}</span>
      </div>
      {msg && <p className="notice warn" role="alert">{msg}</p>}
    </div>
  )
}

export function Result({ job, checked, weights, custom, meta, onBack, onRestart, onPickJob }) {
  const mine = [...job.tasks, ...custom].filter((t) => isTask(t) && checked[t.id])
  const exposed = mine.filter(isExposed)
  const human = mine.filter((t) => !isExposed(t))
  const ratio = mine.length ? exposed.length / mine.length : 0
  const wOf = (t) => weights[t.id] ?? 2
  const wTotal = mine.reduce((a, t) => a + wOf(t), 0)
  const wExposed = exposed.reduce((a, t) => a + wOf(t), 0)
  const wRatio = wTotal ? wExposed / wTotal : 0
  const nSplit = mine.filter((t) => t.split).length

  return (
    <section>
      <button className="link" onClick={onBack}>← 과업 다시 체크하기</button>
      <h2>{job.jobNm} 진단 결과</h2>

      {/* 핵심 숫자는 '노출 과업 비율' 하나. 반드시 사람 몫 과업과 함께 보여 준다(화면 규칙) */}
      <div className="summary hero">
        <div className="big">
          <span className="big-num">{Math.round(wRatio * 100)}<small>%</small></span>
          <span className="big-cap">내 업무 시간 중 AI로 크게 줄일 수 있는 과업에 쓰는 비중</span>
        </div>
        <div className="split-bar" role="img" aria-label={`AI 노출 과업 ${exposed.length}개, 사람 몫 과업 ${human.length}개`}>
          <div className="bar-exposed" style={{ flexGrow: wExposed }} />
          <div className="bar-human" style={{ flexGrow: wTotal - wExposed }} />
        </div>
        <div className="tiles">
          <div className="tile exp"><b>{exposed.length}개</b><span>AI로 시간을 크게 줄일 수 있는 과업</span></div>
          <div className="tile hum"><b>{human.length}개</b><span>사람 몫으로 남는 과업</span></div>
        </div>
        <p className="muted small">시간 비중을 반영한 값이며, 과업 수 기준 노출 비율은 {Math.round(ratio * 100)}%입니다.
          {nSplit > 0 && ` 이 중 ${nSplit}개는 판단이 갈리는 과업입니다.`}
          {' '}LLM 판정이라 기획안 예시(사람 판정)와 다를 수 있으며, 직업이 사라진다는 뜻이 아닙니다.</p>
      </div>

      <p className="readme">{wRatio >= 0.7
        ? '내가 쓰는 시간의 상당 부분이 AI 도구로 줄어들 수 있는 과업입니다. 줄어든 시간을 판단·대면·책임이 필요한 사람 몫 과업에 쓰는 방법을 먼저 살펴보세요.'
        : wRatio >= 0.3
          ? 'AI 도구로 줄일 수 있는 과업과 사람이 맡을 과업이 섞여 있습니다. 줄일 수 있는 과업부터 도구를 써 보고, 사람 몫 과업의 비중을 키워 가는 방향이 어울립니다.'
          : '체크한 과업은 대부분 사람이 맡을 몫으로 판정됐습니다. 지금 하는 일을 이어 가면서 기록·문서 같은 일부 과업에 AI 도구를 더해 볼 수 있습니다.'}</p>

      <Paths job={job} exposedCount={exposed.length} onPickJob={onPickJob} />

      <h3>과업별 판정과 근거</h3>
      <details className="fold" open>
        <summary>사람 몫으로 남는 과업 ({human.length})</summary>
        <TaskVerdicts tasks={human} />
      </details>
      <details className="fold">
        <summary>AI로 시간을 크게 줄일 수 있는 과업 ({exposed.length})</summary>
        <TaskVerdicts tasks={exposed} />
      </details>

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
            {t.custom && <span className="tag split" title="사용자가 직접 입력한 과업이라 사람 검토 전의 판정입니다">검증 전 판정</span>}
            {t.split && !t.custom && <span className="tag split" title="같은 과업을 3번 채점했을 때 결과가 서로 달랐습니다">판단이 갈리는 과업</span>}
          </div>
          <p className="reason"><span className="tag ai">AI 작성</span> {cleanReason(t.reason)}
            {(t.uncertain || t.confidence === 'low') && !t.split && <span className="muted small"> (AI도 확신이 낮은 판정입니다)</span>}</p>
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
function Paths({ job, exposedCount, onPickJob }) {
  return (
    <section className="paths">
      <h3>다음 행동</h3>
      <div className="path recommended">
        <div className="path-head"><b>남아서 적응</b><span className="tag rec">기본 추천</span></div>
        <p>{exposedCount > 0
          ? `AI로 줄일 수 있는 과업 ${exposedCount}개에 AI 도구를 써 보고, 줄어든 시간을 사람 몫 과업에 쓰는 방향입니다.`
          : '체크한 과업은 대부분 사람 몫입니다. 지금 하는 일을 이어 가며 기록·문서 업무에 AI 도구를 더해 볼 수 있습니다.'}</p>
        <Courses keyword={job.courseKeyword} ncs={job.ncs || []} />
      </div>
      <div className="path">
        <div className="path-head"><b>인접 직업으로 이동</b><span className="tag">추천하지 않음</span></div>
        <p className="muted small">고용24 직업정보의 관련 직업과 능력·지식·업무환경 유사도로 고른 직업입니다. 노출 비율이 낮다고 더 좋은 직업이라는 뜻은 아닙니다.</p>
        <ul className="adj">
          {(job.adjacent || []).map((a) => (
            <li key={a.jobCd}>
              <div><b>{a.jobNm}</b> <span className="tag">{a.source === 'official' ? '고용24 관련 직업' : '능력 유사'}</span></div>
              <div className="adj-bar" aria-hidden="true"><i style={{ width: `${Math.round(a.exposure * 100)}%` }} /></div>
              <span className="muted small">AI 노출 과업 비율 {Math.round(a.exposure * 100)}%</span>
              <button className="chip" onClick={() => onPickJob({ jobCd: a.jobCd })}>이 직업도 진단</button>
            </li>
          ))}
        </ul>
      </div>
      <div className="path">
        <div className="path-head"><b>새 분야로 전환</b><span className="tag">추천하지 않음</span></div>
        <p className="muted small">다른 분야가 궁금하면 고용24 잡케어에서 관심사를 문장으로 적어 직업 추천을 받아 볼 수 있습니다(로그인 필요).</p>
        <a className="extlink" href="https://www.work24.go.kr/" target="_blank" rel="noopener noreferrer">고용24 열기 ↗</a>
      </div>
    </section>
  )
}

// 훈련과정은 서버 함수(/api/courses)를 거쳐 조회한다. 인증키는 서버에만 있고 브라우저로 내려오지 않는다.
function Courses({ keyword, ncs }) {
  const [state, setState] = useState({ loading: true })
  // 고른 NCS 세분류가 있으면 그 코드로, 없으면 직업명 키워드로 조회한다. 칩으로 세분류를 바꿔 볼 수 있다.
  const [sel, setSel] = useState(0)
  useEffect(() => { setSel(0) }, [keyword])
  const cur = ncs[sel]
  const q = cur ? `ncs=${cur.code}` : `keyword=${encodeURIComponent(keyword)}`
  useEffect(() => {
    let alive = true
    setState({ loading: true })
    fetch(`/api/courses?${q}&size=5`)
      .then((r) => r.json())
      .then((d) => alive && setState({ loading: false, ...d }))
      .catch(() => alive && setState({ loading: false, ok: false, courses: [] }))
    return () => { alive = false }
  }, [q])

  const list = useMemo(() => state.courses || [], [state])
  return (
    <div className="courses">
      <p className="small"><b>국민내일배움카드 훈련과정</b> <span className="muted">({cur ? 'NCS 세분류 기준' : `직업명 ‘${keyword}’ 검색`}, 앞으로 90일 안에 개강)</span></p>
      {ncs.length > 1 && (
        <div className="weight">
          {ncs.map((n, i) => <button key={n.code} className={`chip${i === sel ? ' on' : ''}`} onClick={() => setSel(i)}>{n.name}</button>)}
        </div>
      )}
      {ncs.length === 1 && <p className="muted small">분야: {ncs[0].name}</p>}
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
