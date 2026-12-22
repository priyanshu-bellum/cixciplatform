import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Chip from '@mui/material/Chip'
import SmartphoneIcon from '@mui/icons-material/Smartphone'
import TabletIcon from '@mui/icons-material/TabletMac'
import WatchIcon from '@mui/icons-material/Watch'
import { getImageUrl } from '../../../lib/formatters'
import type { SelectionDevice, SelectionProduct } from './buyerSelection'

interface Planned { row?: SelectionProduct; devices: string[] }

function TypeIcon({ type }: { type: string }) {
  const sx = { fontSize: 20, color: 'text.secondary' }
  if (type === 'tablet') return <TabletIcon sx={sx} />
  if (type === 'smartwatch' || type === 'watch') return <WatchIcon sx={sx} />
  return <SmartphoneIcon sx={sx} />
}

/**
 * The selection by device: for each device, what is going to it, and the categories chosen for other devices
 * in this selection but not for this one, so a device's set is not left incomplete by mistake.
 */
export default function SelectionByDevice({ planned }: { planned: Planned[] }) {
  const byDevice = new Map<string, { device: SelectionDevice; products: SelectionProduct[] }>()
  for (const entry of planned) {
    if (!entry.row) continue
    for (const id of entry.devices) {
      const device = entry.row.devices.find(item => item.device_id === id)
      if (!device) continue
      const slot = byDevice.get(id) || { device, products: [] }
      slot.products.push(entry.row)
      byDevice.set(id, slot)
    }
  }
  const everyCategory = [...new Set([...byDevice.values()].flatMap(slot => slot.products.map(product => product.category)).filter(Boolean))]
  const slots = [...byDevice.values()].sort((a, b) => a.device.name.localeCompare(b.device.name))

  if (!slots.length) {
    return <Typography sx={{ fontSize: 13, color: 'text.secondary', p: 2 }}>No product has a device chosen yet.</Typography>
  }
  return (
    <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' }, gap: 1.25, p: 0.5 }}>
      {slots.map(({ device, products }) => {
        const have = new Set(products.map(product => product.category))
        const missing = everyCategory.filter(category => !have.has(category))
        return (
          <Box key={device.device_id} sx={{ border: 1, borderColor: 'divider', borderRadius: '14px', p: 1.5, minWidth: 0 }}>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
              <TypeIcon type={device.device_type} />
              <Box sx={{ minWidth: 0, flex: 1 }}>
                <Typography sx={{ fontWeight: 650, fontSize: 14 }} noWrap>{device.name}</Typography>
                <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                  {products.length} product{products.length === 1 ? '' : 's'}{device.launch_date ? ` · launched ${device.launch_date.slice(0, 4)}` : ''}
                </Typography>
              </Box>
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
              {products.map(product => (
                <Chip key={product.product_id} size="small" variant="outlined" label={product.category || product.name}
                  title={product.name}
                  avatar={product.image_url ? <Box component="img" src={getImageUrl(product.image_url, 200)} alt="" sx={{ objectFit: 'contain' }} /> : undefined} />
              ))}
            </Box>
            {missing.length > 0 && (
              <Typography sx={{ fontSize: 12, color: 'warning.main', mt: 1 }}>
                Not chosen for this device yet: {missing.join(', ')}
              </Typography>
            )}
          </Box>
        )
      })}
    </Box>
  )
}
