// Marketing Studio: its own full-screen place, outside the app layout. Buyers come in from the
// sidebar, through the splash, and leave with "Back to CIXCI".
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties } from 'react'
import { useQuery } from '@tanstack/react-query'
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { useAuthStore } from '../../stores/authStore'
import { loadStudioImage, studioApi, useStudioStatus } from './api'
import type { StudioStatus } from './api'
import Splash from './Splash'
import { Button, Icon, ToastHost } from './ui'
import type { IconName } from './ui'
import './studio.css'

const CreateView = lazy(() => import('./views/CreateView'))
const EditorView = lazy(() => import('./views/EditorView'))
const ComposeView = lazy(() => import('./views/ComposeView'))
const PostsView = lazy(() => import('./views/PostsView'))
const LibraryView = lazy(() => import('./views/LibraryView'))
const BrandView = lazy(() => import('./views/BrandView'))
const AccountsView = lazy(() => import('./views/AccountsView'))

const DOCK: { to: string; label: string; icon: IconName; end?: boolean }[] = [
  { to: '/studio', label: 'Create', icon: 'create', end: true },
  { to: '/studio/library', label: 'Library', icon: 'library' },
  { to: '/studio/posts', label: 'Posts', icon: 'posts' },
  { to: '/studio/brand', label: 'Brand', icon: 'brand' },
  { to: '/studio/accounts', label: 'Accounts', icon: 'accounts' },
]

// Making a post is three rooms in a row; the top bar says which one this is.
const STEPS = [
  { label: 'Pick a product', here: (path: string) => path === '/studio' || path === '/studio/' },
  { label: 'Design it', here: (path: string) => path.startsWith('/studio/editor') },
  { label: 'Write and send', here: (path: string) => path.startsWith('/studio/compose') },
]

function Steps() {
  const { pathname } = useLocation()
  const at = STEPS.findIndex(step => step.here(pathname))
  if (at < 0) return null
  return (
    <ol className="st-steps" aria-label="Making a post">
      {STEPS.map((step, index) => (
        <li key={step.label} className={index === at ? 'is-on' : index < at ? 'is-done' : ''} aria-current={index === at ? 'step' : undefined}>
          <i>{index + 1}</i>{step.label}
        </li>
      ))}
    </ol>
  )
}

// The whole splash plays on the first visit of a day; after that the short one.
const WELCOME_KEY = 'studio:welcomed'
const firstVisitToday = () => {
  try { return localStorage.getItem(WELCOME_KEY) !== new Date().toDateString() } catch { return true }
}
const reducedMotion = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

function Closed({ status, onLeave }: { status: StudioStatus | undefined; onLeave: () => void }) {
  return (
    <div className="st-closed">
      <h1>The studio is closed</h1>
      <p>{status?.reason || 'Marketing Studio is not available for this account.'}</p>
      <p className="st-muted">CIXCI switches Marketing Studio on for each company. Ask your CIXCI contact to open it for you.</p>
      <Button tone="primary" onClick={onLeave}>Back to CIXCI</Button>
    </div>
  )
}

export default function StudioApp() {
  const { user, initialized } = useAuthStore()
  const navigate = useNavigate()
  const { data: status, isLoading } = useStudioStatus(!!user)
  const [splash, setSplash] = useState(true)
  const [leaving, setLeaving] = useState(false)
  const [fullSplash] = useState(firstVisitToday)
  useEffect(() => { try { localStorage.setItem(WELCOME_KEY, new Date().toDateString()) } catch { /* plays in full next time */ } }, [])

  // While the splash plays, the first room is fetched behind it: the products, and the image of
  // the first one, which steps into the light on the splash and is on the stage when it opens.
  const { data: firstProducts, isLoading: productsLoading } = useQuery({
    queryKey: ['studio', 'products', '', 1], queryFn: () => studioApi.products({ page: 1 }), enabled: !!status?.available, staleTime: 30_000,
  })
  const heroId = firstProducts?.results.find(product => product.images.length > 0)?.images[0].asset_id
  const [hero, setHero] = useState<{ id: string; image: HTMLImageElement | null } | null>(null)
  useEffect(() => {
    if (!heroId) return
    let live = true
    loadStudioImage(heroId).then(image => { if (live) setHero({ id: heroId, image }) }).catch(() => { if (live) setHero({ id: heroId, image: null }) })
    return () => { live = false }
  }, [heroId])
  const roomReady = !!status && !isLoading && (!status.available || (!productsLoading && (!heroId || hero?.id === heroId)))

  // The splash lamp stays on after the splash: it swings over to the stage and hands over to the
  // stage's own light there.
  const [lamp, setLamp] = useState<'on' | 'swing' | 'off'>('on')
  const [aim, setAim] = useState<CSSProperties>()
  const [opening, setOpening] = useState(false)
  const swung = useRef(false)
  const swingLamp = useCallback(() => {
    if (swung.current) return
    swung.current = true
    const stage = document.querySelector('.st-reel-frame, .st-hero')?.getBoundingClientRect()
    if (stage && stage.width > 0 && !reducedMotion()) {
      const scale = (stage.height * 1.25) / (window.innerHeight * 1.12)
      setAim({ transform: `translate(${stage.left + stage.width / 2 - window.innerWidth / 2}px, ${stage.top - stage.height * 0.12 + window.innerHeight * 0.06}px) scale(${scale})`, opacity: 0 })
    } else {
      setAim({ transform: 'translateY(-34vh) scale(0.8)', opacity: 0 })
    }
    setLamp('swing')
    setOpening(true)
    window.setTimeout(() => setLamp('off'), 1500)
  }, [])
  const endSplash = useCallback(() => { swingLamp(); setSplash(false) }, [swingLamp])

  // The studio owns the page while it is open: its own backdrop, no app scrollbars behind it.
  useEffect(() => {
    document.documentElement.classList.add('st-open')
    return () => document.documentElement.classList.remove('st-open')
  }, [])

  // A soft light follows the pointer across the room.
  const glow = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const node = glow.current
    if (!node || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || !window.matchMedia?.('(pointer: fine)').matches) return
    let frame = 0
    const move = (event: PointerEvent) => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        node.style.transform = `translate3d(${event.clientX - 520}px, ${event.clientY - 520}px, 0)`
      })
    }
    window.addEventListener('pointermove', move, { passive: true })
    return () => { window.removeEventListener('pointermove', move); cancelAnimationFrame(frame) }
  }, [])

  // Leaving closes the room the way it opened.
  const leave = useCallback(() => {
    setLeaving(true)
    window.setTimeout(() => navigate('/'), reducedMotion() ? 240 : 660)
  }, [navigate])

  if (initialized && !user) return <Navigate to="/login" replace />

  const ready = !!status && !isLoading
  return (
    <ToastHost>
      <div className={`st-root${splash ? '' : ' is-in'}`}>
        <div className="st-glow" ref={glow} aria-hidden="true" />
        {/* Back to front: the dark wall, the lamp, then the name and the product standing in its light. */}
        {splash && <div className={`st-splash-wall${fullSplash ? '' : ' is-short'}${opening ? ' is-leaving' : ''}`} aria-hidden="true" />}
        {lamp !== 'off' && <div className={`st-lamp${fullSplash ? '' : ' is-short'}${lamp === 'swing' ? ' is-swinging' : ''}`} style={lamp === 'swing' ? aim : undefined} aria-hidden="true"><i /></div>}
        {splash && (
          <Splash company={status?.company_name ?? user?.company_name ?? ''} full={fullSplash} ready={fullSplash ? roomReady : !!status && !isLoading}
            hero={hero && hero.id === heroId ? hero.image : null} onLeaving={swingLamp} onDone={endSplash} />
        )}
        {leaving && <div className="st-exit" aria-hidden="true" />}
        {ready && !status.available && <Closed status={status} onLeave={leave} />}
        {ready && status.available && (
          <>
            <header className="st-top">
              <NavLink to="/studio" className="st-wordmark" end>Studio<span>by CIXCI</span></NavLink>
              <Steps />
              <div className="st-top-right">
                <span className="st-top-company">{status.company_name}</span>
                <Button tone="quiet" small icon="back" onClick={leave}>Back to CIXCI</Button>
              </div>
            </header>
            <main className="st-main">
              <Suspense fallback={<div className="st-loading" aria-label="Loading" />}>
                <Routes>
                  <Route index element={<CreateView status={status} />} />
                  <Route path="editor" element={<EditorView status={status} />} />
                  <Route path="compose" element={<ComposeView status={status} />} />
                  <Route path="compose/:postId" element={<ComposeView status={status} />} />
                  <Route path="posts" element={<PostsView status={status} />} />
                  <Route path="library" element={<LibraryView status={status} />} />
                  <Route path="brand" element={<BrandView status={status} />} />
                  <Route path="accounts" element={<AccountsView status={status} />} />
                  <Route path="*" element={<Navigate to="/studio" replace />} />
                </Routes>
              </Suspense>
            </main>
            <nav className="st-dock" aria-label="Studio">
              {DOCK.map(item => (
                <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? 'is-on' : '')}>
                  <Icon name={item.icon} size={20} /><span>{item.label}</span>
                </NavLink>
              ))}
            </nav>
          </>
        )}
      </div>
    </ToastHost>
  )
}
