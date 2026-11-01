// 앱의 시작점: index.html 의 <div id="root"> 안에 App 화면을 그린다.
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import { watchLineBreaks } from './nobreak.js'
import { watchSelection } from './motion.js'
// 글꼴: Pretendard GOV(대한민국 정부 디자인 시스템 KRDS 권장 서체, OFL). 쓰는 글자만 나눠 받는 동적 서브셋
import 'pretendard-gov/dist/web/variable/pretendardvariable-gov-dynamic-subset.css'
import './styles.css'

// 화면을 그리다 예상 못 한 오류가 나면 React 는 화면 전체를 지운다. 흰 화면 대신 안내와 새로고침 버튼을 보여 준다.
// 오류 경계(Error Boundary)는 아직 클래스로만 만들 수 있다.
class ErrorBoundary extends React.Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <main className="wrap crash" role="alert">
        <h1>화면을 불러오다 문제가 생겼어요</h1>
        <p className="desc">적어 주신 내용은 저장되지 않아요. 새로고침하면 대부분 다시 볼 수 있어요.</p>
        <button className="btn primary" onClick={() => { window.location.hash = ''; window.location.reload() }}>첫 화면으로 돌아가기</button>
      </main>
    )
  }
}

const root = document.getElementById('root')
watchLineBreaks(root)
watchSelection(root)
createRoot(root).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>,
)
