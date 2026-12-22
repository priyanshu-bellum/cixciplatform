/**
 * The product flies from what was clicked into the selection card at the bottom of the screen, so the buyer
 * sees where it went (client drawer, 2026-12-22). The card's target carries data-selection-target.
 */
export function flyToSelection(origin: Element | null) {
  if (typeof window === 'undefined' || !origin || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return
  const target = document.querySelector('[data-selection-target]')
  const from = origin.getBoundingClientRect()
  const card = origin.closest('.pc-card, [data-product-page]')
  const image = card?.querySelector('img')?.getAttribute('src')
  const size = 56
  const startX = from.left + from.width / 2 - size / 2
  const startY = from.top + from.height / 2 - size / 2
  const to = target?.getBoundingClientRect()
  const endX = to ? to.left + to.width / 2 - size / 2 : window.innerWidth / 2 - size / 2
  const endY = to ? to.top + to.height / 2 - size / 2 : window.innerHeight - size - 24
  const flyer = document.createElement(image ? 'img' : 'div')
  if (image && flyer instanceof HTMLImageElement) flyer.src = image
  Object.assign(flyer.style, {
    position: 'fixed', left: '0px', top: '0px', width: `${size}px`, height: `${size}px`, zIndex: '2000', pointerEvents: 'none',
    borderRadius: '14px', objectFit: 'contain', background: image ? '#fff' : 'var(--mui-palette-primary-main, #2563eb)',
    boxShadow: '0 10px 30px rgba(0,0,0,.25)',
  })
  document.body.appendChild(flyer)
  const animation = flyer.animate([
    { transform: `translate(${startX}px, ${startY}px) scale(1)`, opacity: 1 },
    { transform: `translate(${(startX + endX) / 2}px, ${Math.min(startY, endY) - 80}px) scale(.9)`, opacity: 1, offset: 0.45 },
    { transform: `translate(${endX}px, ${endY}px) scale(.35)`, opacity: 0.2 },
  ], { duration: 650, easing: 'cubic-bezier(.4,.0,.2,1)' })
  animation.onfinish = () => flyer.remove()
  animation.oncancel = () => flyer.remove()
}
