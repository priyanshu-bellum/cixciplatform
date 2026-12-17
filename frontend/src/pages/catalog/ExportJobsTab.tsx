import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Table from '@mui/material/Table'
import TableHead from '@mui/material/TableHead'
import TableBody from '@mui/material/TableBody'
import TableRow from '@mui/material/TableRow'
import TableCell from '@mui/material/TableCell'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Skeleton from '@mui/material/Skeleton'
import TextField from '@mui/material/TextField'
import InputAdornment from '@mui/material/InputAdornment'
import SearchIcon from '@mui/icons-material/Search'
import RefreshIcon from '@mui/icons-material/Refresh'
import DescriptionIcon from '@mui/icons-material/Description'
import api from '../../lib/apiClient'
import { useDebouncedValue } from '../../hooks/useDebouncedValue'
import { Pagination, usePagination } from '../../components/Pagination'
import ExportJobDetailDialog from './dialogs/ExportJobDetailDialog'

interface ExportJobsTabProps {
  user: any
}

const STATUS_CHIP_COLOR: Record<string, 'success' | 'warning' | 'error' | 'default' | 'info'> = {
  completed: 'success',
  processing: 'warning',
  pending: 'info',
  failed: 'error',
  cancelled: 'default',
}

export default function ExportJobsTab({ user }: ExportJobsTabProps) {
  const [selectedJob, setSelectedJob] = useState<any>(null)
  // A SKU finds every job that added it, not only the latest 20.
  const [search, setSearch] = useState('')
  const sku = useDebouncedValue(search.trim(), 350)

  const { data: exportJobs, refetch: refreshJobs, isRefetching, isLoading } = useQuery({
    queryKey: ['export-jobs', sku],
    queryFn: () => api.get('/catalog/export-jobs/list_jobs/', { params: { paginate: 'false', search: sku || undefined } }).then(r => r.data).catch(() => []),
  })

  const jobs = Array.isArray(exportJobs) ? exportJobs : (exportJobs?.results ?? [])

  const {
    currentPage,
    setCurrentPage,
    totalPages,
    totalItems,
    paginatedItems: paginatedJobs,
  } = usePagination(jobs, 50)

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1, mb: 2 }}>
        <Typography variant="h6">Added Products</Typography>
        <TextField
          size="small" placeholder="Search by SKU" value={search} onChange={event => setSearch(event.target.value)}
          sx={{ ml: 'auto', mr: 1, width: { xs: '100%', sm: 260 }, order: { xs: 3, sm: 0 } }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }}
        />
        <Button
          size="small"
          variant="outlined"
          startIcon={<RefreshIcon />}
          onClick={() => refreshJobs()}
          disabled={isRefetching}
        >
          {isRefetching ? 'Refreshing…' : 'Refresh'}
        </Button>
      </Box>

      {isLoading ? (
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Job ID</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Format</TableCell>
                <TableCell align="center">Products</TableCell>
                <TableCell>Created</TableCell>
                <TableCell>Completed</TableCell>
                <TableCell align="center">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {Array.from({ length: 5 }).map((_, i) => (
                <TableRow key={i}>
                  <TableCell><Skeleton variant="text" width={70} /></TableCell>
                  <TableCell><Skeleton variant="rounded" width={70} height={22} sx={{ borderRadius: '10px' }} /></TableCell>
                  <TableCell><Skeleton variant="text" width={40} /></TableCell>
                  <TableCell align="center"><Skeleton variant="text" width={30} sx={{ mx: 'auto' }} /></TableCell>
                  <TableCell><Skeleton variant="text" width={130} /></TableCell>
                  <TableCell><Skeleton variant="text" width={130} /></TableCell>
                  <TableCell align="center"><Skeleton variant="text" width={80} sx={{ mx: 'auto' }} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      ) : jobs.length === 0 ? (
        <Box sx={{ textAlign: 'center', py: 8 }}>
          <DescriptionIcon sx={{ fontSize: 48, color: 'text.disabled', mb: 2 }} />
          <Typography variant="h6" color="text.secondary">{sku ? `No job added a SKU matching "${sku}"` : 'No added products yet'}</Typography>
          <Typography variant="body2" color="text.secondary">
            {sku ? 'Check the SKU and try again.' : 'Select products from the My Compatibility tab and click Add Products to get started.'}
          </Typography>
        </Box>
      ) : (
        <Box sx={{ overflowX: 'auto' }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Job ID</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Format</TableCell>
                <TableCell align="center">Products</TableCell>
                {sku && <TableCell>Matching SKU</TableCell>}
                <TableCell>Created</TableCell>
                <TableCell>Completed</TableCell>
                <TableCell align="center">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {paginatedJobs.map((job: any) => (
                <TableRow key={job.id} hover>
                  <TableCell>
                    <Typography variant="caption" sx={{ fontFamily: 'monospace' }}>
                      {job.id?.substring(0, 8)}…
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <Chip
                      label={job.status}
                      size="small"
                      color={STATUS_CHIP_COLOR[job.status] ?? 'default'}
                      variant="outlined"
                    />
                  </TableCell>
                  <TableCell>{(job.format || 'csv').toUpperCase()}</TableCell>
                  <TableCell align="center">
                    {job.products_snapshot?.length ?? '—'}
                  </TableCell>
                  {sku && (
                    <TableCell>
                      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.5 }}>
                        {(job.matched_skus || []).map((value: string) => (
                          <Chip key={value} label={value} size="small" sx={{ fontFamily: 'monospace' }} />
                        ))}
                      </Box>
                    </TableCell>
                  )}
                  <TableCell>
                    {job.created_at ? new Date(job.created_at).toLocaleString() : '—'}
                  </TableCell>
                  <TableCell>
                    {job.completed_at ? new Date(job.completed_at).toLocaleString() : '—'}
                  </TableCell>
                  <TableCell align="center">
                    <Button
                      size="small"
                      variant="text"
                      onClick={() => setSelectedJob(job)}
                    >
                      View Details
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      )}

      {totalItems > 0 && (
        <Pagination
          currentPage={currentPage}
          totalPages={totalPages}
          totalItems={totalItems}
          pageSize={50}
          onPageChange={setCurrentPage}
          itemName="jobs"
        />
      )}

      <ExportJobDetailDialog
        key={selectedJob?.id || 'none'}
        open={!!selectedJob}
        onClose={() => setSelectedJob(null)}
        job={selectedJob}
        initialSearch={sku}
      />
    </Box>
  )
}
