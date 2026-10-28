// 앱의 시작점: index.html 의 <div id="root"> 안에 App 화면을 그린다.
import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'
import 'wanted-sans/fonts/webfonts/variable/split/WantedSansVariable.css'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
