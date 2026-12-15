import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import ButtonBase from '@mui/material/ButtonBase'
import CircularProgress from '@mui/material/CircularProgress'
import Dialog from '@mui/material/Dialog'
import IconButton from '@mui/material/IconButton'
import InputBase from '@mui/material/InputBase'
import Typography from '@mui/material/Typography'
import SearchIcon from '@mui/icons-material/Search'
import HistoryIcon from '@mui/icons-material/History'
import NorthEastIcon from '@mui/icons-material/NorthEast'
import ShoppingBagIcon from '@mui/icons-material/ShoppingBagOutlined'
import InventoryIcon from '@mui/icons-material/Inventory2Outlined'
import LocalShippingIcon from '@mui/icons-material/LocalShippingOutlined'
import SmartphoneIcon from '@mui/icons-material/SmartphoneOutlined'
import ShoppingCartIcon from '@mui/icons-material/ShoppingCartOutlined'
import ReceiptIcon from '@mui/icons-material/ReceiptLongOutlined'
import BusinessIcon from '@mui/icons-material/BusinessOutlined'
import PersonIcon from '@mui/icons-material/PersonOutlined'
import SubdirectoryArrowLeftIcon from '@mui/icons-material/SubdirectoryArrowLeft'
import api from '../lib/apiClient'
import { useAuthStore } from '../stores/authStore'
import { useDebouncedValue } from '../hooks/useDebouncedValue'
import { visibleNav } from './navigation/navItems'

// Global search (TASK-082): header box and Ctrl/Cmd+K. One request to /search/ returns the
// best matches per group, already limited to what the user's own pages show.

interface SearchItem { id: string; title: string; subtitle?: string; order_id?: string | null; email?: string }
interface SearchGroup { type: string; label: string; items: SearchItem[]; count: number; more: boolean }
interface Row { key: string; group: string; title: string; subtitle?: string; icon: React.ReactNode; go: () => void }

const ICONS: Record<string, React.ReactNode> = {
  products: <ShoppingBagIcon fontSize="small" />, orders: <InventoryIcon fontSize="small" />,
  shipments: <LocalShippingIcon fontSize="small" />, devices: <SmartphoneIcon fontSize="small" />,
  purchase_orders: <ShoppingCartIcon fontSize="small" />, invoices: <ReceiptIcon fontSize="small" />,
  companies: <BusinessIcon fontSize="small" />, users: <PersonIcon fontSize="small" />,
}
const RECENT_KEY = 'cixci.globalSearch.recent'
const isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)

function readRecent(): string[] {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY) || '[]').slice(0, 5) } catch { return [] }
}
function saveRecent(query: string) {
  try {
    const next = [query, ...readRecent().filter(q => q.toLowerCase() !== query.toLowerCase())].slice(0, 5)
    localStorage.setItem(RECENT_KEY, JSON.stringify(next))
  } catch { /* storage unavailable: recent searches are a convenience */ }
}

// Where a result opens: the record itself where the page supports a link to it.
function target(type: string, item: SearchItem, query: string): { to: string; state?: unknown } {
  switch (type) {
    case 'products': return { to: `/catalog/products/${item.id}` }
    case 'orders': return { to: `/orders?order=${item.id}` }
    case 'shipments': return item.order_id ? { to: `/orders?order=${item.order_id}` } : { to: '/fulfillment' }
    case 'devices': return { to: `/devices?device=${item.id}` }
    case 'purchase_orders': return { to: '/procurement' }
    case 'invoices': return { to: `/invoicing?q=${encodeURIComponent(item.title.replace(/^Invoice #/, ''))}` }
    case 'companies': return { to: '/settings', state: { tab: 'companies' } }
    case 'users': return { to: `/users?q=${encodeURIComponent(item.email || query)}` }
    default: return { to: '/' }
  }
}
// "See all" opens the list page with the same search where the page reads it from the URL.
const SEE_ALL: Record<string, (q: string) => string> = {
  products: q => `/catalog?all_search=${encodeURIComponent(q)}`,
  users: q => `/users?q=${encodeURIComponent(q)}`,
}

function Highlight({ text, query }: { text: string; query: string }) {
  const words = query.trim().split(/\s+/).filter(w => w.length > 0).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!words.length) return <>{text}</>
  const parts = text.split(new RegExp(`(${words.join('|')})`, 'ig'))
  return <>{parts.map((part, i) => i % 2 ? <Box key={i} component="mark" sx={{ bgcolor: 'transparent', color: 'primary.main', fontWeight: 700 }}>{part}</Box> : <Fragment key={i}>{part}</Fragment>)}</>
}

export default function GlobalSearch() {
  const navigate = useNavigate()
  const user = useAuthStore(state => state.user)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const [recent, setRecent] = useState<string[]>([])
  const listRef = useRef<HTMLDivElement>(null)
  const term = query.trim()
  const debounced = useDebouncedValue(term, 200)

  const show = useCallback(() => { setRecent(readRecent()); setOpen(true) }, [])
  const close = useCallback(() => { setOpen(false); setQuery(''); setActive(0) }, [])

  // Ctrl+K / Cmd+K anywhere opens (or closes) the search.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (open) close(); else show()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, show, close])

  const { data, isFetching } = useQuery<{ groups: SearchGroup[] }>({
    queryKey: ['global-search', debounced],
    // The signal cancels a request whose text the user has already changed.
    queryFn: ({ signal }) => api.get('/search/', { params: { q: debounced }, signal }).then(r => r.data),
    enabled: open && debounced.length >= 2,
    staleTime: 30_000,
    placeholderData: previous => previous,
  })

  const goTo = useCallback((to: string, state?: unknown) => {
    if (term.length >= 2) saveRecent(term)
    close()
    navigate(to, state ? { state } : undefined)
  }, [term, close, navigate])

  const pages = useMemo(() => {
    const items = visibleNav(user).flatMap(section => section.items.map(item => ({ to: item.to, label: item.label, icon: item.icon })))
    items.push({ to: '/users', label: 'Users', icon: <PersonIcon fontSize="small" /> }, { to: '/settings', label: 'Settings', icon: <BusinessIcon fontSize="small" /> })
    if (user?.is_cixci_admin) items.push({ to: '/access', label: 'Access & Permissions', icon: <BusinessIcon fontSize="small" /> })
    return items
  }, [user])

  // One flat list drives both the rendering and the arrow-key selection.
  const sections = useMemo(() => {
    const out: { label: string; rows: Row[]; more?: { count: number; to?: string } }[] = []
    if (!term) {
      if (recent.length) out.push({ label: 'Recent searches', rows: recent.map(q => ({ key: `recent:${q}`, group: 'recent', title: q, icon: <HistoryIcon fontSize="small" />, go: () => { setQuery(q); setActive(0) } })) })
      out.push({ label: 'Pages', rows: pages.map(p => ({ key: `page:${p.to}`, group: 'pages', title: p.label, icon: p.icon, go: () => goTo(p.to) })) })
      return out
    }
    const lower = term.toLowerCase()
    const pageRows = pages.filter(p => p.label.toLowerCase().includes(lower))
    if (pageRows.length) out.push({ label: 'Pages', rows: pageRows.map(p => ({ key: `page:${p.to}`, group: 'pages', title: p.label, icon: p.icon, go: () => goTo(p.to) })) })
    if (debounced.length >= 2) {
      for (const group of data?.groups ?? []) {
        out.push({
          label: group.label,
          more: group.count > group.items.length ? { count: group.count, to: SEE_ALL[group.type]?.(term) } : undefined,
          rows: group.items.map(item => ({
            key: `${group.type}:${item.id}`, group: group.type, title: item.title, subtitle: item.subtitle, icon: ICONS[group.type],
            go: () => { const t = target(group.type, item, term); goTo(t.to, t.state) },
          })),
        })
      }
    }
    return out
  }, [term, debounced, data, pages, recent, goTo])

  const rows = useMemo(() => sections.flatMap(s => s.rows), [sections])
  useEffect(() => {
    listRef.current?.querySelector(`[data-row="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive(i => Math.min(i + 1, rows.length - 1)) }
    else if (event.key === 'ArrowUp') { event.preventDefault(); setActive(i => Math.max(i - 1, 0)) }
    else if (event.key === 'Enter') { event.preventDefault(); rows[active]?.go() }
  }

  const searching = debounced.length >= 2 && isFetching
  const noResults = term.length >= 2 && debounced === term && !isFetching && rows.length === 0
  let index = -1

  return (
    <>
      {/* Header trigger: a search box on wider screens, an icon on phones. */}
      <ButtonBase onClick={show} aria-label="Search" aria-keyshortcuts="Control+K Meta+K"
        sx={{ display: { xs: 'none', sm: 'flex' }, alignItems: 'center', gap: 1, width: 260, height: 34, px: 1.25,
          border: 1, borderColor: 'divider', borderRadius: '10px', color: 'text.secondary', bgcolor: 'var(--bg-elevated)',
          justifyContent: 'flex-start', '&:hover': { borderColor: 'text.secondary' } }}>
        <SearchIcon fontSize="small" sx={{ color: 'text.disabled' }} />
        <Typography sx={{ fontSize: 13, flex: 1, textAlign: 'left' }}>Search…</Typography>
        <Box component="kbd" sx={{ fontSize: 11, fontFamily: 'inherit', px: 0.75, py: 0.125, border: 1, borderColor: 'divider', borderRadius: 1 }}>
          {isMac ? '⌘K' : 'Ctrl K'}
        </Box>
      </ButtonBase>
      <IconButton onClick={show} aria-label="Search" size="small" sx={{ display: { xs: 'inline-flex', sm: 'none' } }}>
        <SearchIcon fontSize="small" />
      </IconButton>

      <Dialog open={open} onClose={close} fullWidth maxWidth="sm"
        slotProps={{ paper: { sx: { alignSelf: 'flex-start', mt: { xs: 1, sm: '10vh' }, borderRadius: '16px', overflow: 'hidden' } } }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, py: 1.25, borderBottom: 1, borderColor: 'divider' }}>
          {searching ? <CircularProgress size={18} /> : <SearchIcon sx={{ color: 'text.disabled' }} />}
          <InputBase autoFocus fullWidth value={query} onChange={e => { setQuery(e.target.value); setActive(0) }} onKeyDown={onKeyDown}
            placeholder="Search products, SKU, UPC, orders, tracking, devices…"
            inputProps={{ 'aria-label': 'Search', role: 'combobox', 'aria-expanded': true, 'aria-controls': 'global-search-results',
              'aria-activedescendant': rows.length ? `global-search-row-${active}` : undefined }}
            sx={{ fontSize: 15 }} />
          <Box component="kbd" onClick={close} sx={{ cursor: 'pointer', fontSize: 11, fontFamily: 'inherit', px: 0.75, border: 1, borderColor: 'divider', borderRadius: 1, color: 'text.secondary' }}>Esc</Box>
        </Box>

        <Box ref={listRef} id="global-search-results" role="listbox" sx={{ maxHeight: { xs: 'calc(100vh - 140px)', sm: '60vh' }, overflowY: 'auto', py: 0.5 }}>
          {term.length === 1 && <Typography sx={{ px: 2, py: 2, fontSize: 13, color: 'text.secondary' }}>Type at least 2 characters.</Typography>}
          {noResults && <Typography sx={{ px: 2, py: 3, fontSize: 13, color: 'text.secondary', textAlign: 'center' }}>No results for “{term}”.</Typography>}
          {sections.map(section => (
            <Box key={section.label} sx={{ py: 0.5 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', px: 2, py: 0.5 }}>
                <Typography sx={{ fontSize: 11, fontWeight: 700, letterSpacing: 0.6, textTransform: 'uppercase', color: 'text.secondary', flex: 1 }}>
                  {section.label}
                </Typography>
                {section.more && (
                  section.more.to
                    ? <ButtonBase onClick={() => goTo(section.more!.to!)} sx={{ fontSize: 11, color: 'primary.main', borderRadius: 1, px: 0.5 }}>
                        See all {section.more.count >= 50 ? '50+' : section.more.count} <NorthEastIcon sx={{ fontSize: 12, ml: 0.25 }} />
                      </ButtonBase>
                    : <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>{section.more.count >= 50 ? '50+' : section.more.count} matches</Typography>
                )}
              </Box>
              {section.rows.map(row => {
                index += 1
                const i = index
                const selected = i === active
                return (
                  <ButtonBase key={row.key} id={`global-search-row-${i}`} data-row={i} role="option" aria-selected={selected}
                    onClick={row.go} onMouseMove={() => { if (!selected) setActive(i) }}
                    sx={{ width: '100%', display: 'flex', alignItems: 'center', gap: 1.5, px: 2, py: 1, textAlign: 'left',
                      bgcolor: selected ? 'action.selected' : 'transparent' }}>
                    <Box sx={{ color: 'text.secondary', display: 'flex' }}>{row.icon}</Box>
                    <Box sx={{ flex: 1, minWidth: 0 }}>
                      <Typography noWrap sx={{ fontSize: 14 }}><Highlight text={row.title} query={row.group === 'recent' ? '' : term} /></Typography>
                      {row.subtitle && <Typography noWrap sx={{ fontSize: 12, color: 'text.secondary' }}><Highlight text={row.subtitle} query={term} /></Typography>}
                    </Box>
                    {selected && <SubdirectoryArrowLeftIcon sx={{ fontSize: 16, color: 'text.disabled' }} />}
                  </ButtonBase>
                )
              })}
            </Box>
          ))}
        </Box>

        <Box sx={{ display: { xs: 'none', sm: 'flex' }, gap: 2, px: 2, py: 1, borderTop: 1, borderColor: 'divider', fontSize: 11, color: 'text.secondary' }}>
          <span>↑ ↓ to move</span><span>Enter to open</span><span>Esc to close</span>
          <Box component="span" sx={{ ml: 'auto' }}>{isMac ? '⌘K' : 'Ctrl K'} anywhere</Box>
        </Box>
      </Dialog>
    </>
  )
}
