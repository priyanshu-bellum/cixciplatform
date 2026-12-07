import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import MenuItem from '@mui/material/MenuItem'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'

import SearchBar from '../../components/forms/SearchBar'
import MultiSelect from '../../components/forms/MultiSelect'
import {
  DATE_PRESETS, EMPTY_ORDER_FILTERS, hasOrderFilters,
  type DatePreset, type OrderFilterOptions, type OrderFilters,
} from './orderFilters'

const ATTENTION_LABELS: Record<string, string> = {
  vendor_refused: 'Vendor refused (correct & resend)',
  vendor_issue: 'Not sent yet (CIXCI resolving)',
  any: 'Any vendor problem',
}


type Props = {
  filters: OrderFilters
  onChange: (next: OrderFilters) => void
  options?: OrderFilterOptions
  isVendor: boolean
  total: number
}

export default function OrderFilterBar({ filters, onChange, options, isVendor, total }: Props) {
  const set = (patch: Partial<OrderFilters>) => onChange({ ...filters, ...patch })
  const vendors = options?.vendors ?? []
  const buyers = options?.buyers ?? []
  const rangeInvalid = filters.datePreset === 'custom' && !!filters.from && !!filters.to && filters.from > filters.to

  return (
    <Box sx={{ mb: 1.5 }} data-testid="order-filters">
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.25, alignItems: 'flex-start' }}>
        <SearchBar
          value={filters.search}
          onSearch={search => set({ search })}
          placeholder={isVendor ? 'Search order ID, PO # or customer' : 'Search order ID, order #, PO # or customer'}
          sx={{ flex: '1 1 260px', minWidth: 220 }}
        />
        <MultiSelect
          label="Status"
          options={options?.statuses ?? []}
          value={filters.statuses}
          onChange={statuses => set({ statuses })}
          sx={{ flex: '1 1 200px', minWidth: 180, maxWidth: 360 }}
        />
        <TextField
          select size="small" label="Placed" value={filters.datePreset}
          onChange={e => set({ datePreset: e.target.value as DatePreset })}
          sx={{ flex: '0 1 160px', minWidth: 150 }}
        >
          {DATE_PRESETS.map(p => <MenuItem key={p.value} value={p.value}>{p.label}</MenuItem>)}
        </TextField>
        {filters.datePreset === 'custom' && (
          <>
            <TextField
              type="date" size="small" label="From" value={filters.from}
              onChange={e => set({ from: e.target.value })}
              slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '0 1 160px', minWidth: 150 }}
            />
            <TextField
              type="date" size="small" label="To" value={filters.to}
              onChange={e => set({ to: e.target.value })}
              error={rangeInvalid} helperText={rangeInvalid ? 'Must be on or after From' : undefined}
              slotProps={{ inputLabel: { shrink: true } }} sx={{ flex: '0 1 160px', minWidth: 150 }}
            />
          </>
        )}
        {options?.attention && (
          <TextField
            select size="small" label="Vendor answer" value={filters.attention}
            onChange={e => set({ attention: e.target.value })}
            sx={{ flex: '0 1 240px', minWidth: 200 }}
          >
            <MenuItem value="">All orders</MenuItem>
            {Object.entries(ATTENTION_LABELS).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
          </TextField>
        )}
        {vendors.length > 1 && (
          <TextField
            select size="small" label="Vendor" value={filters.vendor}
            onChange={e => set({ vendor: e.target.value })}
            sx={{ flex: '0 1 200px', minWidth: 170 }}
          >
            <MenuItem value="">All vendors</MenuItem>
            {vendors.map(v => <MenuItem key={v.id} value={v.id}>{v.name}</MenuItem>)}
          </TextField>
        )}
        {buyers.length > 1 && (
          <TextField
            select size="small" label="Buyer" value={filters.buyer}
            onChange={e => set({ buyer: e.target.value })}
            sx={{ flex: '0 1 200px', minWidth: 170 }}
          >
            <MenuItem value="">All buyers</MenuItem>
            {buyers.map(b => <MenuItem key={b.id} value={b.id}>{b.name}</MenuItem>)}
          </TextField>
        )}
      </Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mt: 0.75, minHeight: 28 }}>
        <Typography variant="caption" color="text.secondary">
          {total} {total === 1 ? 'order' : 'orders'}{hasOrderFilters(filters) ? ' match these filters' : ''}
        </Typography>
        {hasOrderFilters(filters) && (
          <Button size="small" onClick={() => onChange(EMPTY_ORDER_FILTERS)} sx={{ fontSize: 12, py: 0 }}>
            Clear filters
          </Button>
        )}
      </Box>
    </Box>
  )
}
