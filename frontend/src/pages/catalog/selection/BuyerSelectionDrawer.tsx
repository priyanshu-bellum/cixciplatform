import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Portal from '@mui/material/Portal'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Collapse from '@mui/material/Collapse'
import Alert from '@mui/material/Alert'
import CircularProgress from '@mui/material/CircularProgress'
import Tooltip from '@mui/material/Tooltip'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import CheckIcon from '@mui/icons-material/Check'
import ShoppingBasketIcon from '@mui/icons-material/ShoppingBasketOutlined'
import GroupsIcon from '@mui/icons-material/GroupsOutlined'
import api from '../../../lib/apiClient'
import { errorText } from '../../../lib/apiErrors'
import { getImageUrl } from '../../../lib/formatters'
import { DRAWER_WIDTH } from '../../../components/Sidebar'
import { useAuthStore } from '../../../stores/authStore'
import { ago, newFromTeammate, plan, useBuyerSelection, type SelectionItem, type SelectionProduct } from './buyerSelection'
import SelectionRow from './SelectionRow'
import SelectionByDevice from './SelectionByDevice'
import { useAddJobs } from './useAddJobs'

const DONE = ['completed', 'failed', 'cancelled']
const tipKey = (userId: string) => `cixci.selection.tip.${userId}`

/**
 * The buyer team's selection (client, 2026-12-22): a card floating at the bottom of the screen while the buyer
 * browses the catalog and product pages. Closed it shows what is chosen and what still needs a device; open, each
 * product with the devices it will be added for (or, by device, what each device gets and what it still lacks),
 * stock and price warnings, and teammates' additions. Adding sends one add job per set of devices through the
 * unchanged create_job and follows the jobs here until they finish.
 */
export default function BuyerSelectionDrawer() {
  const selection = useBuyerSelection()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { user } = useAuthStore()
  const userId = String(user?.id || '')
  const [adding, setAdding] = useState(false)
  const [view, setView] = useState<'products' | 'devices'>('products')
  const [result, setResult] = useState<{ severity: 'success' | 'warning' | 'error'; text: string } | null>(null)
  const [undo, setUndo] = useState<{ items: SelectionItem[]; label: string } | null>(null)
  const [tipSeen, setTipSeen] = useState(() => { try { return !!localStorage.getItem(tipKey(userId)) } catch { return true } })
  const { jobs, track, dismiss } = useAddJobs()
  const ids = selection.items.map(item => item.id)
  const key = [...ids].sort().join(',')
  const details = useQuery<{ products: SelectionProduct[] }>({
    queryKey: ['buyer-selection-devices', key],
    queryFn: () => api.post('/catalog/export-jobs/selection_devices/', { product_ids: ids }).then(r => r.data),
    enabled: selection.enabled && ids.length > 0,
    placeholderData: previous => previous,
  })

  const rows = new Map((details.data?.products || []).map(row => [row.product_id, row]))
  const planned = selection.items.map(item => ({ item, row: rows.get(item.id), ...plan(item, rows.get(item.id)) }))
  const ready = planned.filter(entry => entry.state === 'ready')
  const choose = planned.filter(entry => entry.state === 'choose')
  const stuck = planned.filter(entry => ['unavailable', 'out_of_stock', 'fits_none', 'all_added'].includes(entry.state))
  const universal = planned.filter(entry => (entry.row?.devices || []).filter(device => !device.added).length > 1)

  // A product just chosen that needs its devices picked opens the card, so the buyer sees why; products already
  // waiting when the page opens do not open it again on every page.
  const seen = useRef<Set<string> | null>(null)
  const waiting = choose.map(entry => entry.item.id).join(',')
  const loaded = !!details.data
  const { setExpanded } = selection
  useEffect(() => {
    if (!loaded) return
    const list = waiting.split(',').filter(Boolean)
    if (!seen.current) { seen.current = new Set(list); return }
    const fresh = list.filter(id => !seen.current?.has(id))
    list.forEach(id => seen.current?.add(id))
    if (fresh.length) setExpanded(true)
  }, [waiting, loaded, setExpanded])

  // Undo stays offered for a few seconds.
  useEffect(() => {
    if (!undo) return
    const timer = window.setTimeout(() => setUndo(null), 7000)
    return () => window.clearTimeout(timer)
  }, [undo])

  const touchY = useRef<number | null>(null)

  if (!selection.enabled || (!ids.length && !result && !jobs.length && !undo)) return null

  const remove = (items: SelectionItem[], label: string) => {
    selection.remove(items.map(item => item.id))
    setUndo({ items, label })
  }

  const applyToAll = (sourceId: string, deviceIds: string[]) => {
    for (const entry of universal) {
      if (entry.item.id === sourceId) continue
      const open = (entry.row?.devices || []).filter(device => !device.added).map(device => device.device_id)
      const next = deviceIds.filter(id => open.includes(id))
      if (next.length) selection.setChosen(entry.item.id, next)
    }
  }

  const addAll = async () => {
    setAdding(true)
    setResult(null)
    // Products going to the same devices go in one add job; the export logic itself is unchanged.
    const groups = new Map<string, { devices: string[]; products: string[] }>()
    for (const entry of ready) {
      const groupKey = [...entry.devices].sort().join(',')
      const group = groups.get(groupKey) || { devices: entry.devices, products: [] }
      group.products.push(entry.item.id)
      groups.set(groupKey, group)
    }
    const done: string[] = []
    const skipped: string[] = []
    const started: { id: string; products: number; status: string }[] = []
    let failure = ''
    for (const group of groups.values()) {
      try {
        const { data } = await api.post('/catalog/export-jobs/create_job/', {
          product_ids: group.products, device_ids: group.devices, include_incompatible: false,
        })
        done.push(...group.products)
        skipped.push(...(data?.already_added || []), ...(data?.not_for_devices || []))
        if (data?.id) started.push({ id: String(data.id), products: group.products.length, status: String(data.status || 'pending') })
      } catch (error) {
        if ((error as { response?: { status?: number } })?.response?.status === 409) {
          done.push(...group.products)                       // already added: nothing left to do
          continue
        }
        failure = errorText(error, 'Some products could not be added.')
        break
      }
    }
    track(started)
    selection.remove([...done, ...stuck.filter(entry => entry.state === 'all_added').map(entry => entry.item.id)])
    for (const name of ['products', 'product', 'product-related', 'buyer-added-products', 'buyer-product-devices', 'buyer-selection-devices', 'export-jobs']) {
      void queryClient.invalidateQueries({ queryKey: [name] })
    }
    const added = done.length - skipped.length
    setResult(failure
      ? { severity: 'error', text: `${added ? `${added} added. ` : ''}${failure} The rest stay in your selection.` }
      : skipped.length
        ? { severity: 'warning', text: `${added} product${added === 1 ? '' : 's'} being added; ${skipped.length} were already added or not for the chosen devices.` }
        : null)
    setAdding(false)
  }

  const closeTip = () => {
    setTipSeen(true)
    try { localStorage.setItem(tipKey(userId), '1') } catch { /* storage unavailable */ }
  }

  const open = selection.expanded && ids.length > 0
  const thumbs = planned.map(entry => entry.row?.image_url).filter(Boolean).slice(0, 4) as string[]
  const status = [ready.length && `${ready.length} ready`, choose.length && `${choose.length} need${choose.length === 1 ? 's' : ''} a device`,
    stuck.length && `${stuck.length} can't be added`].filter(Boolean).join(' · ')
  // Teammates' additions in the last day, newest first.
  const teamNews = new Map<string, { count: number; at: string }>()
  for (const item of selection.items.filter(entry => newFromTeammate(entry, userId))) {
    const name = item.addedBy || 'A teammate'
    const known = teamNews.get(name)
    teamNews.set(name, { count: (known?.count || 0) + 1, at: !known || (item.createdAt || '') > known.at ? item.createdAt || '' : known.at })
  }
  const runningJobs = jobs.filter(job => !DONE.includes(job.status))

  return (
    <>
      {/* Room at the page end, so the last cards are never under the card. */}
      <Box aria-hidden sx={{ height: 132 }} />
      <Portal>
        <Paper elevation={12} role="region" aria-label="Your selection"
          onTouchStart={event => { touchY.current = event.touches[0]?.clientY ?? null }}
          onTouchEnd={event => {
            // Swipe up to open, down to close (phones).
            const start = touchY.current
            touchY.current = null
            const end = event.changedTouches[0]?.clientY
            if (start === null || end === undefined || !ids.length) return
            if (end - start < -40) selection.setExpanded(true)
            if (end - start > 40) selection.setExpanded(false)
          }}
          sx={{
            position: 'fixed', zIndex: theme => theme.zIndex.appBar + 1,
            left: { xs: 8, md: `${DRAWER_WIDTH + 24}px` }, right: { xs: 8, md: 24 }, bottom: { xs: 8, md: 20 },
            mx: 'auto', maxWidth: 1120, borderRadius: '18px', overflow: 'hidden',
            border: 1, borderColor: 'divider', mb: 'env(safe-area-inset-bottom, 0px)',
            '@keyframes selection-bump': { '0%': { transform: 'scale(1)' }, '40%': { transform: 'scale(1.18)' }, '100%': { transform: 'scale(1)' } },
          }}>
          {/* Drag handle on phones. */}
          <Box sx={{ display: { xs: 'flex', md: 'none' }, justifyContent: 'center', pt: 0.75 }} onClick={() => ids.length && selection.setExpanded(!open)}>
            <Box sx={{ width: 40, height: 4, borderRadius: 2, bgcolor: 'divider' }} />
          </Box>

          <Collapse in={open}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1, px: { xs: 2, md: 2.5 }, pt: 2, pb: 1 }}>
              <Box sx={{ minWidth: 0 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 16 }}>Your selection</Typography>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                  Shared with your team on every device. Each product is added only for the devices shown with it.
                </Typography>
              </Box>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                <ToggleButtonGroup size="small" exclusive value={view} onChange={(_, next) => next && setView(next)}>
                  <ToggleButton value="products" sx={{ textTransform: 'none', px: 1.5 }}>Products</ToggleButton>
                  <ToggleButton value="devices" sx={{ textTransform: 'none', px: 1.5 }}>Devices</ToggleButton>
                </ToggleButtonGroup>
                <Button size="small" color="inherit" disabled={adding} onClick={() => remove(selection.items, `Cleared ${ids.length} product${ids.length === 1 ? '' : 's'}`)}
                  sx={{ textTransform: 'none' }}>Clear all</Button>
              </Box>
            </Box>
            {teamNews.size > 0 && (
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', px: { xs: 2, md: 2.5 }, pb: 1 }}>
                <GroupsIcon sx={{ fontSize: 18, color: 'secondary.main' }} />
                {[...teamNews].map(([name, news]) => (
                  <Typography key={name} sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                    <strong>{name}</strong> added {news.count} product{news.count === 1 ? '' : 's'} · {ago(news.at)}
                  </Typography>
                ))}
              </Box>
            )}
            <Box sx={{ maxHeight: { xs: '55vh', md: '58vh' }, overflowY: 'auto', px: { xs: 1, md: 1.5 }, pb: 1 }}>
              {view === 'devices' ? <SelectionByDevice planned={planned} /> : planned.map(entry => (
                <SelectionRow key={entry.item.id} item={entry.item} row={entry.row} state={entry.state} devices={entry.devices} disabled={adding}
                  fresh={newFromTeammate(entry.item, userId)}
                  onChoose={next => selection.setChosen(entry.item.id, next)}
                  onRemove={() => remove([entry.item], `Removed ${entry.row?.name || 'a product'}`)}
                  onApplyToAll={universal.length > 1 && entry.devices.length > 0 && universal.some(other => other.item.id === entry.item.id)
                    ? () => applyToAll(entry.item.id, entry.devices) : undefined} />
              ))}
            </Box>
          </Collapse>

          {!tipSeen && ids.length > 0 && (
            <Alert severity="info" icon={false} onClose={closeTip} sx={{ borderRadius: 0, py: 0.25, fontSize: 13 }}>
              <strong>Tip:</strong> chosen products wait here while you browse. Check the devices each one is for, then add them all at once.
            </Alert>
          )}
          {undo && (
            <Alert severity="info" sx={{ borderRadius: 0, py: 0.25 }}
              action={<Button size="small" color="inherit" onClick={() => { selection.restore(undo.items); setUndo(null) }} sx={{ fontWeight: 700 }}>Undo</Button>}>
              {undo.label}
            </Alert>
          )}
          {result && <Alert severity={result.severity} onClose={() => setResult(null)} sx={{ borderRadius: 0 }}>{result.text}</Alert>}
          {jobs.length > 0 && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, flexWrap: 'wrap', px: { xs: 2, md: 2.5 }, py: 1, bgcolor: 'action.hover' }}>
              <Typography sx={{ fontSize: 13, fontWeight: 600 }}>Adding:</Typography>
              {jobs.map(job => (
                <Chip key={job.id} size="small" variant="outlined"
                  color={job.status === 'completed' ? 'success' : job.status === 'failed' ? 'error' : 'default'}
                  icon={DONE.includes(job.status) ? (job.status === 'completed' ? <CheckIcon /> : undefined) : <CircularProgress size={12} />}
                  label={`${job.products} product${job.products === 1 ? '' : 's'} · ${job.status === 'completed' ? 'Added' : job.status === 'failed' ? 'Failed' : job.status === 'processing' || job.status === 'running' ? 'Processing' : 'Queued'}`} />
              ))}
              <Box sx={{ flex: 1 }} />
              <Button size="small" onClick={() => navigate('/catalog?tab=export_jobs')} sx={{ textTransform: 'none' }}>View in Added Products</Button>
              {!runningJobs.length && <Button size="small" color="inherit" onClick={dismiss} sx={{ textTransform: 'none' }}>Dismiss</Button>}
            </Box>
          )}

          {ids.length > 0 && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1.25, md: 2 }, flexWrap: 'wrap', px: { xs: 2, md: 2.5 }, py: 1.5,
              borderTop: open ? 1 : 0, borderColor: 'divider', bgcolor: 'background.paper' }}>
              <Box data-selection-target sx={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }} onClick={() => selection.setExpanded(!open)}>
                {thumbs.length ? thumbs.map((url, index) => (
                  <Box key={url + index} component="img" src={getImageUrl(url, 200)} alt="" sx={{
                    width: 44, height: 44, objectFit: 'contain', borderRadius: '12px', bgcolor: 'background.default',
                    border: 2, borderColor: 'background.paper', ml: index ? -1.25 : 0, boxShadow: 1,
                  }} />
                )) : <ShoppingBasketIcon color="primary" />}
              </Box>
              <Box sx={{ minWidth: 0, flex: '1 1 200px', cursor: 'pointer' }} onClick={() => selection.setExpanded(!open)}>
                <Typography sx={{ fontWeight: 700, fontSize: 15 }}>
                  {/* Re-keyed on every change, so the count bumps when a product arrives. */}
                  <Box component="span" key={ids.length} sx={{ display: 'inline-block', animation: 'selection-bump .35s ease-out',
                    '@media (prefers-reduced-motion: reduce)': { animation: 'none' } }}>{ids.length}</Box>
                  {` product${ids.length === 1 ? '' : 's'} selected`}
                </Typography>
                <Typography sx={{ fontSize: 13, color: choose.length ? 'warning.main' : 'text.secondary' }}>
                  {details.isLoading ? 'Checking devices…' : status}
                </Typography>
              </Box>
              <Button variant="outlined" onClick={() => selection.setExpanded(!open)}
                endIcon={open ? <ExpandMoreIcon /> : <ExpandLessIcon />}
                sx={{ borderRadius: '999px', textTransform: 'none', fontWeight: 600 }}>
                {open ? 'Hide' : choose.length ? 'Choose devices' : 'Review'}
              </Button>
              <Tooltip title={choose.length ? 'Products that still need a device stay in your selection.' : ''}>
                <span>
                  <Button variant="contained" size="large" disabled={adding || !ready.length} onClick={() => void addAll()}
                    startIcon={adding ? <CircularProgress size={16} color="inherit" /> : <CheckIcon />}
                    sx={{ borderRadius: '999px', textTransform: 'none', fontWeight: 700, px: 3 }}>
                    {adding ? 'Adding…' : `Add ${ready.length} product${ready.length === 1 ? '' : 's'}`}
                  </Button>
                </span>
              </Tooltip>
            </Box>
          )}
        </Paper>
      </Portal>
    </>
  )
}
