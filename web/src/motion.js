// 선택 표시가 이전 칸에서 새 칸으로 미끄러지게 한다(세그먼트의 흰 판, 탭의 밑줄).
// 왜 부품마다 만들지 않고 화면 전체에 하나만 두나: 세그먼트가 과업·능력단위마다 수십 개라, 부품별로 위치를 재면 그릴 때마다 비용이 든다.
// 여기서는 실제로 누른 순간에 한 번만 재므로, 누르지 않는 동안에는 비용이 없다.
// Web Animations API: 자바스크립트로 시작하는 애니메이션. 끝나면 사라져서 CSS로 정한 화면 상태를 건드리지 않는다.
const GROUPS = [['.seg', '::before'], ['.tabs', '::after']]
const OPTIONS = { duration: 240, easing: 'cubic-bezier(.2, .8, .2, 1)' }
const running = new WeakMap() // 묶음별 진행 중인 애니메이션(빠르게 연달아 눌러도 겹치지 않게 앞의 것을 지운다)

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function slide(group, from, rect, pseudoElement) {
  const to = group.querySelector('button.on')
  if (!to || to === from) return
  running.get(group)?.cancel()
  const end = to.getBoundingClientRect()
  // 이전 칸이 없으면(처음 고를 때) 그 자리에서 나타나기만 한다
  const frames = rect
    ? [{ transform: `translateX(${rect.left - end.left}px) scaleX(${rect.width / end.width})` }, { transform: 'none' }]
    : [{ opacity: 0, transform: 'scale(.94)' }, { opacity: 1, transform: 'none' }]
  running.set(group, to.animate(frames, { ...OPTIONS, pseudoElement }))
}

export function watchSelection(root) {
  // 아이폰 사파리는 터치 감지가 하나도 없으면 누르는 동안의 모양(:active)을 켜지 않는다
  document.addEventListener('touchstart', () => {}, { passive: true })
  // capture: React가 값을 바꾸기 전에 이전 칸의 자리를 먼저 잰다. 클릭은 키보드로 눌러도 일어난다
  root.addEventListener('click', (e) => {
    const btn = e.target.closest?.('button')
    if (!btn || reduced() || !Element.prototype.animate) return
    for (const [selector, pseudo] of GROUPS) {
      const group = btn.closest(selector)
      if (!group) continue
      const from = group.querySelector('button.on')
      const rect = from?.getBoundingClientRect()
      requestAnimationFrame(() => slide(group, from, rect, pseudo)) // 화면을 그리기 직전, React가 새 칸을 표시한 뒤
    }
  }, true)
}
