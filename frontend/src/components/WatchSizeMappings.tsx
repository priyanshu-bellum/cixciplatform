import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Alert, Box, Button, Checkbox, Chip, MenuItem, TextField, Typography } from '@mui/material'
import api from '../lib/apiClient'
import { apiError, useCompatibilityOptions } from '../hooks/useCompatibilityOptions'

interface SizeMapping { id: string; size_text: string; sizes: string[]; suggested_sizes: string[]; status: string; product_count: number }

// Watch case sizes written in vendor product names ("38/40/41/42mm") and the approved sizes they stand for.
export default function WatchSizeMappings({ vendorId }: { vendorId: string }) {
  const queryClient = useQueryClient()
  const { data: options } = useCompatibilityOptions()
  const approved: string[] = ((options?.fields?.compatible_watch_case_size || []) as { value: string }[])
    .map(option => option.value).filter(value => value !== 'Not Compatible')
  const mappings = useQuery({ queryKey: ['vendor-size-mappings', vendorId], queryFn: async () => {
    const data = (await api.get('/catalog/vendor-size-mappings/', { params: { vendor_company_reference: vendorId, paginate: 'false' } })).data
    return (data?.results ?? data ?? []) as SizeMapping[]
  } })
  const [drafts, setDrafts] = useState<Record<string, string[]>>({})
  const [busyId, setBusyId] = useState('')
  const [message, setMessage] = useState<{ severity: 'success' | 'error'; text: string } | null>(null)
  const rows = mappings.data || []
  const pending = rows.filter(row => row.status !== 'active').length
  const save = async (row: SizeMapping) => {
    const sizes = drafts[row.id] ?? (row.sizes.length ? row.sizes : row.suggested_sizes)
    setBusyId(row.id); setMessage(null)
    try {
      const response = await api.patch(`/catalog/vendor-size-mappings/${row.id}/`, { sizes, status: 'active' })
      setMessage({ severity: 'success', text: `"${row.size_text}" → ${sizes.join(', ')}. ${response.data.products_updated} product(s) updated; later syncs use this mapping.` })
      await mappings.refetch()
      void queryClient.invalidateQueries({ queryKey: ['vendor-audit'] })
    } catch (error) { setMessage({ severity: 'error', text: apiError(error) }) } finally { setBusyId('') }
  }
  return <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }} data-testid="watch-size-mappings">
    <Typography>
      Watch bands name the case sizes they fit, for example "38/40/41/42mm". Approve which CIXCI watch case sizes each text stands for;
      matching products then map only to watches of those sizes, now and in later syncs. Only products in a category that uses Watch Case Size are changed.
    </Typography>
    {!!pending && <Alert severity="warning">{pending} size text{pending === 1 ? '' : 's'} found in product names wait for approval.</Alert>}
    {message && <Alert severity={message.severity} onClose={() => setMessage(null)}>{message.text}</Alert>}
    {mappings.error && <Alert severity="error">{apiError(mappings.error)}</Alert>}
    {!mappings.isLoading && !rows.length && <Typography color="text.secondary">No watch size texts found yet. They appear after a sync imports watch bands.</Typography>}
    {rows.map(row => {
      const value = drafts[row.id] ?? (row.sizes.length ? row.sizes : row.suggested_sizes)
      return <Box key={row.id} data-size-text={row.size_text} sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap', p: 1.25, border: 1,
        borderColor: row.status === 'active' ? 'divider' : 'warning.main', borderRadius: 1 }}>
        <Box sx={{ minWidth: 180, flex: 1 }}>
          <Typography sx={{ fontWeight: 600 }}>{row.size_text}</Typography>
          <Typography variant="caption" color="text.secondary">{row.product_count} product(s) · {row.status === 'active' ? 'Approved' : 'Waiting for approval'}</Typography>
        </Box>
        <TextField select size="small" label="Watch case sizes" value={value} sx={{ minWidth: 260 }} disabled={busyId === row.id}
          slotProps={{ select: { multiple: true, renderValue: selected => (selected as string[]).join(', ') || 'Choose sizes' } }}
          onChange={event => { const next = event.target.value as unknown; setDrafts(current => ({ ...current, [row.id]: typeof next === 'string' ? next.split(',') : next as string[] })) }}>
          {approved.map(size => <MenuItem key={size} value={size}><Checkbox size="small" checked={value.includes(size)} sx={{ p: .25, mr: 1 }} />{size}</MenuItem>)}
        </TextField>
        {row.status !== 'active' && !!row.suggested_sizes.length && <Chip size="small" variant="outlined" label={`Suggested from the text: ${row.suggested_sizes.join(', ')}`} />}
        <Button variant={row.status === 'active' ? 'outlined' : 'contained'} disabled={busyId === row.id || !value.length} onClick={() => void save(row)}>
          {row.status === 'active' ? 'Save sizes' : 'Approve'}</Button>
      </Box>
    })}
  </Box>
}
