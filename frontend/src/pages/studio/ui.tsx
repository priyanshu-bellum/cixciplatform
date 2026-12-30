// Small building blocks of the studio. The studio has its own look, so it does not use the
// app's themed components.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { getImageUrl } from '../../lib/formatters'
import type { PostStatus, StudioAsset } from './api'
import { STATUS_LABEL, clock, loadStudioFile } from './api'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'primary' | 'plain' | 'quiet' | 'danger'; small?: boolean; busy?: boolean }

export function Button({ tone = 'plain', small, busy, className = '', children, disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} disabled={disabled || busy}
      className={`st-btn is-${tone}${small ? ' is-sm' : ''}${busy ? ' is-busy' : ''} ${className}`}>
      {children}
    </button>
  )
}

/** A button for something that cannot be taken back: the first click asks, the second does it. */
export function ConfirmButton({ children, confirm, onConfirm, ...rest }: ButtonProps & { confirm: string; onConfirm: () => void }) {
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    if (!armed) return
    const timer = window.setTimeout(() => setArmed(false), 4000)
    return () => window.clearTimeout(timer)
  }, [armed])
  return (
    <Button {...rest} tone="danger" onBlur={() => setArmed(false)} onClick={() => { if (armed) { setArmed(false); onConfirm() } else setArmed(true) }}>
      {armed ? confirm : children}
    </Button>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="st-field">
      <span className="st-field-label">{label}</span>
      {children}
      {hint && <span className="st-field-hint">{hint}</span>}
    </label>
  )
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (value: T) => void; label: string
}) {
  return (
    <div className="st-seg" role="radiogroup" aria-label={label}>
      {options.map(option => (
        <button key={option.value} type="button" role="radio" aria-checked={option.value === value}
          className={option.value === value ? 'is-on' : ''} onClick={() => onChange(option.value)}>
          {option.label}
        </button>
      ))}
    </div>
  )
}

const STATUS_TONE: Record<PostStatus, string> = {
  draft: 'quiet', review_required: 'warn', approved: 'good', scheduled: 'info', processing: 'info',
  published: 'good', partially_published: 'warn', failed: 'bad', cancelled: 'quiet', status_unknown: 'warn',
}

export function StatusTag({ status }: { status: PostStatus }) {
  return <span className={`st-tag is-${STATUS_TONE[status]}`}>{STATUS_LABEL[status]}</span>
}

/** Marks a still picture as a video, with its length. The parent positions it. */
export function PlayMark({ asset }: { asset: StudioAsset }) {
  return asset.is_video ? <i className="st-play">Video {clock(asset.duration_ms)}</i> : null
}

/** A saved video, played from the studio's own storage. */
export function VideoPlayer({ asset, className = '' }: { asset: StudioAsset; className?: string }) {
  const [source, setSource] = useState<{ id: string; url: string } | null>(null)
  useEffect(() => {
    let live = true
    void loadStudioFile(asset.media_asset).then(url => { if (live) setSource({ id: asset.media_asset, url }) }).catch(() => undefined)
    return () => { live = false }
  }, [asset.media_asset])
  return (
    <video className={className} src={source?.id === asset.media_asset ? source.url : undefined} poster={getImageUrl(asset.url, 800)}
      controls loop muted playsInline style={{ aspectRatio: `${asset.width || 9} / ${asset.height || 16}` }} />
  )
}

export function Modal({ title, onClose, children, actions, wide }: {
  title: string; onClose: () => void; children: ReactNode; actions?: ReactNode; wide?: boolean
}) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    box.current?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  // Placed at the top of the studio, so it covers the top bar and the dock as well as the page.
  return createPortal(
    <div className="st-modal-veil" onMouseDown={event => { if (event.target === event.currentTarget) onClose() }}>
      <div className={`st-modal${wide ? ' is-wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={box}>
        <header><h2>{title}</h2><button type="button" className="st-x" onClick={onClose} aria-label="Close">×</button></header>
        <div className="st-modal-body">{children}</div>
        {actions && <footer>{actions}</footer>}
      </div>
    </div>,
    document.querySelector('.st-root') ?? document.body,
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="st-empty">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

// ── Toasts ───────────────────────────────────────────────────────────────────

type Toast = { id: number; text: string; tone: 'info' | 'good' | 'bad' }
const ToastContext = createContext<(text: string, tone?: Toast['tone']) => void>(() => undefined)
// eslint-disable-next-line react-refresh/only-export-components
export const useToast = () => useContext(ToastContext)

export function ToastHost({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const next = useRef(1)
  const show = useCallback((text: string, tone: Toast['tone'] = 'info') => {
    const id = next.current++
    setToasts(current => [...current.slice(-2), { id, text, tone }])
    window.setTimeout(() => setToasts(current => current.filter(toast => toast.id !== id)), tone === 'bad' ? 7000 : 4000)
  }, [])
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="st-toasts" role="status" aria-live="polite">
        {toasts.map(toast => <div key={toast.id} className={`st-toast is-${toast.tone}`}>{toast.text}</div>)}
      </div>
    </ToastContext.Provider>
  )
}

// eslint-disable-next-line react-refresh/only-export-components
export const when = (iso: string | null | undefined, timeZone?: string) => {
  if (!iso) return ''
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short', ...(timeZone ? { timeZone } : {}) }).format(new Date(iso))
  } catch {
    return new Date(iso).toLocaleString()
  }
}
