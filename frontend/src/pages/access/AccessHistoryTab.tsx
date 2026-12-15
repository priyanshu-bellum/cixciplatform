import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Skeleton from '@mui/material/Skeleton'
import api from '../../lib/apiClient'
import { nameList } from './accessModel'

interface HistoryRow { at: string; by: string; kind: string; user: string | null; added: string[]; removed: string[] }

const WHAT: Record<string, string> = {
  capabilities_reset: 'Reset to the defaults',
  capabilities_set: 'Changed company access',
  capability_assigned: 'Switched on',
  capability_removed: 'Switched off',
}

/** Who changed this company's or its users' permissions, when and what (BR-TEN-006). */
export default function AccessHistoryTab({ companyId }: { companyId: string }) {
  const history = useQuery<HistoryRow[]>({
    queryKey: ['company-access-history', companyId],
    queryFn: () => api.get(`/tenant/companies/${companyId}/access_history/`).then(r => r.data),
  })
  if (history.isLoading) return <Skeleton variant="rounded" height={160} />
  const rows = history.data || []
  if (!rows.length) return <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>No permission changes recorded yet.</Typography>
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column' }}>
      {rows.map((row, index) => (
        <Box key={index} sx={{ display: 'flex', gap: 2, py: 1.25, borderTop: index ? 1 : 0, borderColor: 'divider' }}>
          <Typography sx={{ fontSize: 12, color: 'text.secondary', width: 150, flexShrink: 0 }}>{new Date(row.at).toLocaleString()}</Typography>
          <Box sx={{ minWidth: 0 }}>
            <Typography sx={{ fontSize: 13.5, fontWeight: 600 }}>
              {row.user ? `Changed ${row.user}'s own permissions` : WHAT[row.kind] || 'Changed permissions'}
              <Box component="span" sx={{ fontWeight: 400, color: 'text.secondary' }}> · by {row.by}</Box>
            </Typography>
            {row.added.length > 0 && <Typography sx={{ fontSize: 12.5, color: 'success.main' }}>On: {nameList(row.added, 8)}</Typography>}
            {row.removed.length > 0 && <Typography sx={{ fontSize: 12.5, color: 'error.main' }}>Off: {nameList(row.removed, 8)}</Typography>}
          </Box>
        </Box>
      ))}
    </Box>
  )
}
