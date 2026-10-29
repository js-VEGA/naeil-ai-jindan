// 앱의 시작점: index.html 의 <div id="root"> 안에 App 화면을 그린다.
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
// 글꼴: Pretendard GOV(대한민국 정부 디자인 시스템 KRDS 권장 서체, OFL). 쓰는 글자만 나눠 받는 동적 서브셋
import 'pretendard-gov/dist/web/variable/pretendardvariable-gov-dynamic-subset.css'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
