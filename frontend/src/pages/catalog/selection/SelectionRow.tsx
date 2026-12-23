import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import IconButton from '@mui/material/IconButton'
import Chip from '@mui/material/Chip'
import Skeleton from '@mui/material/Skeleton'
import Tooltip from '@mui/material/Tooltip'
import CloseIcon from '@mui/icons-material/Close'
import CheckIcon from '@mui/icons-material/Check'
import SmartphoneIcon from '@mui/icons-material/Smartphone'
import TabletIcon from '@mui/icons-material/TabletMac'
import WatchIcon from '@mui/icons-material/Watch'
import WarningIcon from '@mui/icons-material/WarningAmberRounded'
import TrendingIcon from '@mui/icons-material/TrendingUp'
import ContentCopyIcon from '@mui/icons-material/ContentCopy'
import { getImageUrl } from '../../../lib/formatters'
import { addedLabel } from '../buyerDevices'
import { money, priceChange, type SelectionDevice, type SelectionItem, type SelectionProduct, type SelectionState } from './buyerSelection'

const NOTE: Partial<Record<SelectionState, { text: string; color: string }>> = {
  unavailable: { text: 'No longer in your catalog; remove it.', color: 'text.secondary' },
  out_of_stock: { text: 'Out of stock at the vendor; it can be added once back in stock.', color: 'error.main' },
  fits_none: { text: 'No longer fits any of your devices; remove it.', color: 'error.main' },
  all_added: { text: 'Already added for every device it fits.', color: 'success.main' },
  choose: { text: 'Choose the devices to add it for.', color: 'warning.main' },
}

function DeviceIcon({ type }: { type: string }) {
  const sx = { fontSize: 15 }
  if (type === 'tablet') return <TabletIcon sx={sx} />
  if (type === 'smartwatch' || type === 'watch') return <WatchIcon sx={sx} />
  return <SmartphoneIcon sx={sx} />
}

/** "iPhone 18 Pro · 2026": the device's name and launch year. */
const deviceLabel = (device: SelectionDevice) => (device.launch_date ? `${device.name} · ${device.launch_date.slice(0, 4)}` : device.name)

/** One chosen product in the selection card, with the devices it will be added for and anything to look at first. */
export default function SelectionRow({ item, row, state, devices, defaultDevices, disabled, fresh, onChoose, onRemove, onApplyToAll }: {
  item: SelectionItem; row?: SelectionProduct; state: SelectionState; devices: string[]
  /** The devices it starts with (the device it was chosen from, or its only fitting one); Reset returns to them. */
  defaultDevices: string[]
  disabled: boolean
  /** Chosen by a teammate in the last day. */
  fresh: boolean
  onChoose: (deviceIds: string[]) => void; onRemove: () => void
  /** Offered on a Universal product with devices picked: the same devices for the other Universal products. */
  onApplyToAll?: () => void
}) {
  const fits = row?.devices || []
  const open = fits.filter(device => !device.added)
  const single = open.length === 1
  const toggle = (id: string) => onChoose(devices.includes(id) ? devices.filter(value => value !== id) : [...devices, id])
  const note = NOTE[state]
  const moved = priceChange(item, row)
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: '64px minmax(0, 1fr) auto', gap: 1.75, alignItems: 'start', p: 1.25,
      borderRadius: '12px', transition: 'background-color .2s', '&:hover': { bgcolor: 'action.hover' },
      ...(state === 'choose' ? { outline: 1, outlineColor: 'warning.light', outlineOffset: -1 } : {}),
      ...(fresh ? { bgcolor: 'action.selected' } : {}) }}>
      {row?.image_url
        ? <Box component="img" src={getImageUrl(row.image_url, 200)} alt="" sx={{ width: 64, height: 64, objectFit: 'contain', borderRadius: '12px', bgcolor: 'background.default' }} />
        : <Skeleton variant="rounded" width={64} height={64} animation={state === 'loading' ? 'pulse' : false} sx={{ borderRadius: '12px' }} />}
      <Box sx={{ minWidth: 0 }}>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75 }}>
          {state === 'loading' ? <Skeleton width="55%" /> : (
            <Typography sx={{ fontSize: 14.5, fontWeight: 600, lineHeight: 1.35 }}>{row?.name || 'Product'}</Typography>
          )}
          {fresh && <Chip size="small" color="secondary" label={`New · ${item.addedBy || 'teammate'}`} sx={{ height: 20, fontSize: 11 }} />}
        </Box>
        <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.25 }}>
          {row?.sku && <Box component="span" sx={{ fontFamily: 'monospace' }}>{row.sku}</Box>}
          {row?.category ? ` · ${row.category}` : ''}
          {row?.price ? ` · ${money(Number(row.price))}` : ''}
          {item.addedBy && !fresh ? ` · chosen by ${item.addedBy}` : ''}
        </Typography>

        {/* What to look at before adding: stock and price. */}
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75, mt: (row?.stock === 'low' || moved) ? 0.75 : 0 }}>
          {row?.stock === 'low' && (
            <Chip size="small" color="warning" variant="outlined" icon={<WarningIcon />}
              label={`Low stock${row.inventory_level !== null ? ` · ${row.inventory_level} left` : ''}`} />
          )}
          {moved && (
            <Tooltip title="The price changed since this product was chosen.">
              <Chip size="small" color="info" variant="outlined" icon={<TrendingIcon />} label={`Price ${money(moved[0])} → ${money(moved[1])}`} />
            </Tooltip>
          )}
        </Box>

        {note && <Typography sx={{ fontSize: 12.5, color: note.color, mt: 0.75, fontWeight: ['choose', 'out_of_stock', 'fits_none'].includes(state) ? 600 : 400 }}>{note.text}</Typography>}
        {state === 'loading' && <Skeleton variant="rounded" width={180} height={26} sx={{ mt: 0.75, borderRadius: '999px' }} />}
        {fits.length > 0 && state !== 'out_of_stock' && (
          <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 0.75, mt: 0.75 }}>
            {!single && open.length > 1 && <Typography sx={{ fontSize: 12, color: 'text.secondary', mr: 0.25 }}>Add for:</Typography>}
            {open.map(device => {
              const picked = devices.includes(device.device_id)
              return single
                ? <Chip key={device.device_id} size="small" color="primary" icon={<CheckIcon />} label={`For ${deviceLabel(device)}`} />
                : <Chip key={device.device_id} size="small" clickable disabled={disabled} onClick={() => toggle(device.device_id)}
                    color={picked ? 'primary' : 'default'} variant={picked ? 'filled' : 'outlined'}
                    icon={picked ? <CheckIcon /> : <DeviceIcon type={device.device_type} />} label={deviceLabel(device)} />
            })}
            {open.length > 3 && devices.length < open.length && (
              <Button size="small" disabled={disabled} sx={{ textTransform: 'none', minWidth: 0 }}
                onClick={() => onChoose(open.map(device => device.device_id))}>All devices</Button>
            )}
            {!single && [...devices].sort().join(',') !== [...defaultDevices].sort().join(',') && (
              <Tooltip title={defaultDevices.length ? 'Back to the devices it started with' : 'Untick every device'}>
                <Button size="small" disabled={disabled} sx={{ textTransform: 'none', minWidth: 0 }} onClick={() => onChoose(defaultDevices)}>Reset</Button>
              </Tooltip>
            )}
            {onApplyToAll && (
              <Tooltip title="Pick the same devices for the other Universal products in your selection (where they fit).">
                <Button size="small" disabled={disabled} startIcon={<ContentCopyIcon sx={{ fontSize: 14 }} />} onClick={onApplyToAll}
                  sx={{ textTransform: 'none', minWidth: 0 }}>Use for all Universal</Button>
              </Tooltip>
            )}
            {fits.filter(device => device.added).map(device => (
              <Tooltip key={device.device_id} title="Already added for this device">
                <Chip size="small" variant="outlined" color="success" icon={<DeviceIcon type={device.device_type} />}
                  label={`${device.name} · ${addedLabel(device)}`} sx={{ opacity: 0.75 }} />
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
