// Marketing Studio: its own full-screen place, outside the app layout. Buyers come in from the
// sidebar, through the splash, and leave with "Back to CIXCI".
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import { NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { useAuthStore } from '../../stores/authStore'
import { useStudioStatus } from './api'
import type { StudioStatus } from './api'
import Splash from './Splash'
import { Button, ToastHost } from './ui'
import './studio.css'

const CreateView = lazy(() => import('./views/CreateView'))
const EditorView = lazy(() => import('./views/EditorView'))
const ComposeView = lazy(() => import('./views/ComposeView'))
const PostsView = lazy(() => import('./views/PostsView'))
const LibraryView = lazy(() => import('./views/LibraryView'))
const BrandView = lazy(() => import('./views/BrandView'))
const AccountsView = lazy(() => import('./views/AccountsView'))

const DOCK = [
  { to: '/studio', label: 'Create', end: true },
  { to: '/studio/library', label: 'Images' },
  { to: '/studio/posts', label: 'Posts' },
  { to: '/studio/brand', label: 'Brand' },
  { to: '/studio/accounts', label: 'Accounts' },
]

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
  const endSplash = useCallback(() => setSplash(false), [])

  // The studio owns the page while it is open: its own backdrop, no app scrollbars behind it.
  useEffect(() => {
    document.documentElement.classList.add('st-open')
    return () => document.documentElement.classList.remove('st-open')
  }, [])

  // A soft light follows the pointer across the room.
  const room = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const node = room.current
    if (!node || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches || !window.matchMedia?.('(pointer: fine)').matches) return
    let frame = 0
    const move = (event: PointerEvent) => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        node.style.setProperty('--mx', `${event.clientX}px`)
        node.style.setProperty('--my', `${event.clientY}px`)
      })
    }
    window.addEventListener('pointermove', move, { passive: true })
    return () => { window.removeEventListener('pointermove', move); cancelAnimationFrame(frame) }
  }, [])

  const leave = useCallback(() => {
    setLeaving(true)
    window.setTimeout(() => navigate('/'), 260)
  }, [navigate])

  if (initialized && !user) return <Navigate to="/login" replace />

  const ready = !!status && !isLoading
  return (
    <ToastHost>
      <div ref={room} className={`st-root${leaving ? ' is-leaving' : ''}${splash ? '' : ' is-in'}`}>
        <div className="st-glow" aria-hidden="true" />
        {splash && <Splash company={status?.company_name ?? user?.company_name ?? ''} onDone={endSplash} />}
        {ready && !status.available && <Closed status={status} onLeave={leave} />}
        {ready && status.available && (
          <>
            <header className="st-top">
              <NavLink to="/studio" className="st-wordmark" end>Studio<span>by CIXCI</span></NavLink>
              <div className="st-top-right">
                <span className="st-top-company">{status.company_name}</span>
                <Button tone="quiet" small onClick={leave}>Back to CIXCI</Button>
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
                <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? 'is-on' : '')}>{item.label}</NavLink>
              ))}
            </nav>
          </>
        )}
      </div>
    </ToastHost>
  )
}
