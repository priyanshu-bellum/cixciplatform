import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Portal from '@mui/material/Portal'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import IconButton from '@mui/material/IconButton'
import Chip from '@mui/material/Chip'
import Collapse from '@mui/material/Collapse'
import Alert from '@mui/material/Alert'
import Skeleton from '@mui/material/Skeleton'
import CircularProgress from '@mui/material/CircularProgress'
import Tooltip from '@mui/material/Tooltip'
import ExpandLessIcon from '@mui/icons-material/ExpandLess'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import CloseIcon from '@mui/icons-material/Close'
import CheckIcon from '@mui/icons-material/Check'
import ShoppingBasketIcon from '@mui/icons-material/ShoppingBasketOutlined'
import api from '../../../lib/apiClient'
import { errorText } from '../../../lib/apiErrors'
import { getImageUrl } from '../../../lib/formatters'
import { DRAWER_WIDTH } from '../../../components/Sidebar'
import { addedLabel } from '../buyerDevices'
import { plan, useBuyerSelection, type SelectionProduct, type SelectionState } from './buyerSelection'

const NOTE: Partial<Record<SelectionState, { text: string; color: string }>> = {
  unavailable: { text: 'No longer in your catalog; remove it.', color: 'text.secondary' },
  fits_none: { text: 'Fits none of your devices; remove it.', color: 'text.secondary' },
  all_added: { text: 'Already added for every device it fits.', color: 'success.main' },
  choose: { text: 'Choose the devices to add it for.', color: 'warning.main' },
}

/**
 * The buyer's selection (client, 2026-12-22): a card floating at the bottom of the screen while the buyer
 * browses the catalog and product pages. Closed it shows what is chosen and what still needs a device; open,
 * each product with the devices it will be added for. A product that fits one device is added for it; a
 * Universal product lists the devices it fits as chips to pick. Devices it is already added for are shown
 * with the date. Adding sends one add job per set of devices through the unchanged create_job.
 */
export default function BuyerSelectionDrawer() {
  const selection = useBuyerSelection()
  const queryClient = useQueryClient()
  const [adding, setAdding] = useState(false)
  const [result, setResult] = useState<{ severity: 'success' | 'warning' | 'error'; text: string } | null>(null)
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
  const stuck = planned.filter(entry => ['unavailable', 'fits_none', 'all_added'].includes(entry.state))

  // A product just chosen that needs its devices picked opens the card, so the buyer sees why.
  // Products already waiting when the page opens do not open it again on every page.
  const seen = useRef<Set<string> | null>(null)
  const waiting = choose.map(entry => entry.item.id).join(',')
  const loaded = !!details.data
  const { setExpanded } = selection
  useEffect(() => {
    if (!loaded) return
    const ids = waiting.split(',').filter(Boolean)
    if (!seen.current) { seen.current = new Set(ids); return }
    const fresh = ids.filter(id => !seen.current?.has(id))
    ids.forEach(id => seen.current?.add(id))
    if (fresh.length) setExpanded(true)
  }, [waiting, loaded, setExpanded])

  if (!selection.enabled || (!ids.length && !result)) return null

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
    let failure = ''
    for (const group of groups.values()) {
      try {
        const { data } = await api.post('/catalog/export-jobs/create_job/', {
          product_ids: group.products, device_ids: group.devices, include_incompatible: false,
        })
        done.push(...group.products)
        skipped.push(...(data?.already_added || []), ...(data?.not_for_devices || []))
      } catch (error) {
        if ((error as { response?: { status?: number } })?.response?.status === 409) {
          done.push(...group.products)                       // already added: nothing left to do
          continue
        }
        failure = errorText(error, 'Some products could not be added.')
        break
      }
    }
    selection.remove([...done, ...stuck.filter(entry => entry.state === 'all_added').map(entry => entry.item.id)])
    for (const name of ['products', 'product', 'product-related', 'buyer-added-products', 'buyer-product-devices', 'buyer-selection-devices', 'export-jobs']) {
      void queryClient.invalidateQueries({ queryKey: [name] })
    }
    const added = done.length - skipped.length
    setResult(failure
      ? { severity: 'error', text: `${added ? `${added} added. ` : ''}${failure} The rest stay in your selection.` }
      : skipped.length
        ? { severity: 'warning', text: `${added} product${added === 1 ? '' : 's'} being added; ${skipped.length} were already added or not for the chosen devices.` }
        : { severity: 'success', text: `${added} product${added === 1 ? '' : 's'} being added. Find the job under Added Products.` })
    setAdding(false)
  }

  const open = selection.expanded && ids.length > 0
  const thumbs = planned.map(entry => entry.row?.image_url).filter(Boolean).slice(0, 4) as string[]
  const status = [ready.length && `${ready.length} ready`, choose.length && `${choose.length} need${choose.length === 1 ? 's' : ''} a device`,
    stuck.length && `${stuck.length} can't be added`].filter(Boolean).join(' · ')

  return (
    <>
      {/* Room at the page end, so the last cards are never under the card. */}
      <Box aria-hidden sx={{ height: 120 }} />
      <Portal>
        <Paper elevation={12} role="region" aria-label="Your selection" sx={{
          position: 'fixed', zIndex: theme => theme.zIndex.appBar + 1,
          left: { xs: 8, md: `${DRAWER_WIDTH + 24}px` }, right: { xs: 8, md: 24 }, bottom: { xs: 8, md: 20 },
          mx: 'auto', maxWidth: 1120, borderRadius: '18px', overflow: 'hidden',
          border: 1, borderColor: 'divider', mb: 'env(safe-area-inset-bottom, 0px)',
        }}>
          <Collapse in={open}>
            <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', px: { xs: 2, md: 2.5 }, pt: 2, pb: 1 }}>
              <Box>
                <Typography sx={{ fontWeight: 700, fontSize: 16 }}>Your selection</Typography>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                  Shared with your team on every device. Each product is added only for the devices shown with it.
                </Typography>
              </Box>
              <Button size="small" color="inherit" disabled={adding} onClick={selection.clear} sx={{ textTransform: 'none' }}>Clear all</Button>
            </Box>
            <Box sx={{ maxHeight: { xs: '55vh', md: '60vh' }, overflowY: 'auto', px: { xs: 1, md: 1.5 }, pb: 1 }}>
              {planned.map(entry => (
                <SelectionRow key={entry.item.id} row={entry.row} addedBy={entry.item.addedBy} state={entry.state} devices={entry.devices} disabled={adding}
                  onChoose={next => selection.setChosen(entry.item.id, next)} onRemove={() => selection.remove([entry.item.id])} />
              ))}
            </Box>
          </Collapse>

          {result && (
            <Alert severity={result.severity} onClose={() => setResult(null)} sx={{ borderRadius: 0 }}>{result.text}</Alert>
          )}

          {ids.length > 0 && (
            <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1.25, md: 2 }, flexWrap: 'wrap', px: { xs: 2, md: 2.5 }, py: 1.5,
              borderTop: open ? 1 : 0, borderColor: 'divider', bgcolor: 'background.paper' }}>
              <Box sx={{ display: 'flex', alignItems: 'center', cursor: 'pointer' }} onClick={() => selection.setExpanded(!open)}>
                {thumbs.length ? thumbs.map((url, index) => (
                  <Box key={url + index} component="img" src={getImageUrl(url, 200)} alt="" sx={{
                    width: 44, height: 44, objectFit: 'contain', borderRadius: '12px', bgcolor: 'background.default',
                    border: 2, borderColor: 'background.paper', ml: index ? -1.25 : 0, boxShadow: 1,
                  }} />
                )) : <ShoppingBasketIcon color="primary" />}
              </Box>
              <Box sx={{ minWidth: 0, flex: '1 1 200px', cursor: 'pointer' }} onClick={() => selection.setExpanded(!open)}>
                <Typography sx={{ fontWeight: 700, fontSize: 15 }}>
                  {ids.length} product{ids.length === 1 ? '' : 's'} selected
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

function SelectionRow({ row, addedBy, state, devices, disabled, onChoose, onRemove }: {
  row?: SelectionProduct; addedBy?: string; state: SelectionState; devices: string[]; disabled: boolean
  onChoose: (deviceIds: string[]) => void; onRemove: () => void
}) {
  const fits = row?.devices || []
  const open = fits.filter(device => !device.added)
  const single = open.length === 1
  const toggle = (id: string) => onChoose(devices.includes(id) ? devices.filter(value => value !== id) : [...devices, id])
  const note = NOTE[state]
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: '64px minmax(0, 1fr) auto', gap: 1.75, alignItems: 'start', p: 1.25,
      borderRadius: '12px', '&:hover': { bgcolor: 'action.hover' },
      ...(state === 'choose' ? { outline: 1, outlineColor: 'warning.light', outlineOffset: -1 } : {}) }}>
      {row?.image_url
        ? <Box component="img" src={getImageUrl(row.image_url, 200)} alt="" sx={{ width: 64, height: 64, objectFit: 'contain', borderRadius: '12px', bgcolor: 'background.default' }} />
        : <Skeleton variant="rounded" width={64} height={64} animation={state === 'loading' ? 'pulse' : false} sx={{ borderRadius: '12px' }} />}
      <Box sx={{ minWidth: 0 }}>
        {state === 'loading' ? <Skeleton width="55%" /> : (
          <Typography sx={{ fontSize: 14.5, fontWeight: 600, lineHeight: 1.35 }}>{row?.name || 'Product'}</Typography>
        )}
        {row?.sku && (
          <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.25 }}>
            <Box component="span" sx={{ fontFamily: 'monospace' }}>{row.sku}</Box>{addedBy ? ` · chosen by ${addedBy}` : ''}
          </Typography>
        )}
        {note && <Typography sx={{ fontSize: 12.5, color: note.color, mt: 0.75, fontWeight: state === 'choose' ? 600 : 400 }}>{note.text}</Typography>}
        {state === 'loading' && <Skeleton variant="rounded" width={180} height={26} sx={{ mt: 0.75, borderRadius: '999px' }} />}
        {fits.length > 0 && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75, mt: 0.75 }}>
            {!single && open.length > 1 && (
              <Typography sx={{ fontSize: 12, color: 'text.secondary', mr: 0.25 }}>Add for:</Typography>
            )}
            {open.map(device => {
              const picked = devices.includes(device.device_id)
              return single
                ? <Chip key={device.device_id} size="small" color="primary" icon={<CheckIcon />} label={`For ${device.name}`} />
                : <Chip key={device.device_id} size="small" clickable disabled={disabled} onClick={() => toggle(device.device_id)}
                    color={picked ? 'primary' : 'default'} variant={picked ? 'filled' : 'outlined'}
                    icon={picked ? <CheckIcon /> : undefined} label={device.name} />
            })}
            {open.length > 3 && (
              <Button size="small" disabled={disabled} sx={{ textTransform: 'none', minWidth: 0 }}
                onClick={() => onChoose(devices.length === open.length ? [] : open.map(device => device.device_id))}>
                {devices.length === open.length ? 'Clear' : 'All devices'}
              </Button>
            )}
            {fits.filter(device => device.added).map(device => (
              <Tooltip key={device.device_id} title="Already added for this device">
                <Chip size="small" variant="outlined" color="success" label={`${device.name} · ${addedLabel(device)}`} sx={{ opacity: 0.75 }} />
              </Tooltip>
            ))}
          </Box>
        )}
      </Box>
      <Tooltip title="Remove from selection">
        <span>
          <IconButton size="small" aria-label="Remove from selection" disabled={disabled} onClick={onRemove}><CloseIcon fontSize="small" /></IconButton>
        </span>
      </Tooltip>
    </Box>
  )
}
