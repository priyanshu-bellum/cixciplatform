// Small building blocks of the studio. The studio has its own look, so it does not use the
// app's themed components.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { getImageUrl } from '../../lib/formatters'
import type { PostStatus, StudioAsset } from './api'
import { STATUS_LABEL, clock, loadStudioFile } from './api'

// The studio's own line icons: one weight, one corner, drawn on a 24 grid.
const ICONS = {
  create: 'M12 3v4M12 17v4M3 12h4M17 12h4M6.5 6.5l2.5 2.5M15 15l2.5 2.5M17.5 6.5 15 9M9 15l-2.5 2.5',
  library: 'M4 5h7v7H4zM13 5h7v4h-7zM13 11h7v8h-7zM4 14h7v5H4z',
  posts: 'M4 12 20 4l-5 16-3.5-6.5zM11.5 13.500 20 4',
  brand: 'M12 3a9 9 0 1 0 0 18c1.4 0 2-1 2-2 0-1.600-1.300-1.800-1.300-3 0-1 .800-1.700 2-1.700H17a4 4 0 0 0 4-4c0-4-4-7.300-9-7.300zM7.500 12h.010M9.500 8h.010M14.500 7.500h.010',
  accounts: 'M9.500 14.500 14.500 9.500M10.500 6.500l1-1a4.200 4.200 0 0 1 6 6l-1 1M13.500 17.500l-1 1a4.200 4.200 0 0 1-6-6l1-1',
  back: 'M10 6 4 12l6 6M4 12h16',
  image: 'M4 5h16v14H4zM4 16l4.500-4.500 3.500 3.500 3-3 5 5M9 9.500h.010',
  text: 'M5 6V4h14v2M12 4v16M9 20h6',
  shape: 'M4 13h8v8H4zM16 12a4.500 4.500 0 1 0 0-9 4.500 4.500 0 0 0 0 9z',
  look: 'M12 3 3 8l9 5 9-5zM3 12.500l9 5 9-5M3 17l9 5 9-5',
  upload: 'M12 16V4M7 9l5-5 5 5M4 17v3h16v-3',
  undo: 'M9 7 4 12l5 5M4 12h10a6 6 0 0 1 0 12h-2',
  redo: 'm15 7 5 5-5 5M20 12H10a6 6 0 0 0 0 12h2',
  download: 'M12 4v12M7 11l5 5 5-5M4 20h16',
  sizes: 'M4 4h10v10H4zM14 10h6v10H10v-6',
  video: 'M4 6h11v12H4zM15 10l5-3v10l-5-3',
  save: 'M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6',
  send: 'M4 12 20 4l-5 16-3.500-6.500zM11.500 13.500 20 4',
  eye: 'M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12zM12 14.500a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5z',
  eyeOff: 'M4 4l16 16M9.500 6A8.800 8.800 0 0 1 12 5.500c6 0 9.500 6.500 9.500 6.500a15 15 0 0 1-2.800 3.500M6.200 7.800A15 15 0 0 0 2.500 12S6 18.500 12 18.500c1.200 0 2.300-.200 3.300-.600',
  lock: 'M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3',
  unlock: 'M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 6.700-1.400',
  trash: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13M10.500 11v5M13.500 11v5',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  forward: 'M12 20V5M6 11l6-6 6 6',
  backward: 'M12 4v15M6 13l6 6 6-6',
  cut: 'M4 4l16 16M20 4 4 20M12 12h.010',
  check: 'M5 12.500 10 17.500 19 7',
  plus: 'M12 5v14M5 12h14',
  search: 'M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13zM15.500 15.500 20 20',
  spark: 'M11 3l1.800 5.200L18 10l-5.200 1.800L11 17l-1.800-5.200L4 10l5.200-1.800zM18.500 15l.700 1.800 1.800.700-1.800.700-.700 1.800-.700-1.800-1.800-.700 1.800-.700z',
} as const
export type IconName = keyof typeof ICONS

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg className="st-icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={ICONS[name]} /></svg>
  )
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'primary' | 'plain' | 'quiet' | 'danger'; small?: boolean; busy?: boolean; icon?: IconName }

export function Button({ tone = 'plain', small, busy, icon, className = '', children, disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} disabled={disabled || busy}
      className={`st-btn is-${tone}${small ? ' is-sm' : ''}${busy ? ' is-busy' : ''} ${className}`}>
      {icon && <Icon name={icon} size={small ? 16 : 18} />}{children}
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
      {/* Both wordings take up room, so the button keeps its size and place: the second click
          lands on it, not on whatever moved in when the label grew. */}
      <span className="st-confirm">
        <span aria-hidden={armed} className={armed ? 'is-away' : ''}>{children}</span>
        <span aria-hidden={!armed} className={armed ? '' : 'is-away'}>{confirm}</span>
      </span>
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
