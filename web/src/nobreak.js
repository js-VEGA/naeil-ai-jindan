// 한국어 줄바꿈 보정. word-break: keep-all 은 한글 낱말 안에서 끊지 않지만, 닫는 기호 바로 뒤는 끊을 수 있어서
// '38% / 로', '(로그) / 에' 처럼 조사가 다음 줄 첫머리로 떨어진다. 고정 문구뿐 아니라 AI가 쓴 글과 고용24 문장에서도 생겨
// 문구마다 고칠 수 없다. 그래서 화면의 글자 조각에 '줄을 끊지 말라'는 보이지 않는 문자(U+2060)를 넣는다.
// React 는 글자 조각을 값으로 기억해 두고 바뀐 것만 다시 쓰므로, 다시 쓰이면 감시자가 또 넣는다.
const JOIN = '⁠'
const AFTER_CLOSE = /([)\]%’”》」])(?=[가-힣])/g // 닫는 기호 + 조사
const BEFORE_DOT = /([가-힣])(?=·)/g // '개발 / ·운영' 처럼 가운뎃점이 줄 첫머리로 오는 것
const SKIP = 'TEXTAREA,INPUT,SCRIPT,STYLE'

function fixText(node) {
  if (node.parentElement?.closest(SKIP)) return
  const before = node.nodeValue
  const after = before.replace(AFTER_CLOSE, `$1${JOIN}`).replace(BEFORE_DOT, `$1${JOIN}`)
  if (after !== before) node.nodeValue = after
}

function fixAll(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) fixText(n)
}

export function watchLineBreaks(root) {
  fixAll(root)
  new MutationObserver((records) => records.forEach((r) => {
    if (r.type === 'characterData') fixText(r.target)
    else r.addedNodes.forEach((n) => (n.nodeType === Node.TEXT_NODE ? fixText(n) : n.nodeType === Node.ELEMENT_NODE && fixAll(n)))
  })).observe(root, { subtree: true, childList: true, characterData: true })
}
