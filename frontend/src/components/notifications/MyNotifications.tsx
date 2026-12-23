import { useState } from 'react'
import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import Skeleton from '@mui/material/Skeleton'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import ArrowForwardIcon from '@mui/icons-material/ArrowForward'
import NotificationsOutlinedIcon from '@mui/icons-material/NotificationsOutlined'
import api from '../../lib/apiClient'
import { formatETDate } from '../../lib/formatters'
import { notificationTarget } from '../../lib/notificationLinks'

interface Notification {
  id: string; title: string; body: string; event_type: string; link: string; is_read: boolean
  source_module: string; created_at: string
}
type Page = { results: Notification[]; next: string | null }

/** The signed-in user's notifications; each opens what it is about (user, 2026-12-23). */
export default function MyNotifications() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [show, setShow] = useState<'all' | 'unread'>('all')
  const list = useInfiniteQuery<Page>({
    queryKey: ['notifications-inbox'],
    initialPageParam: '/notifications/in-app/?ordering=-created_at&page_size=50',
    queryFn: ({ pageParam }) => api.get(String(pageParam)).then(r => (Array.isArray(r.data) ? { results: r.data, next: null } : r.data)),
    getNextPageParam: last => last.next || undefined,
  })
  const refresh = () => {
    for (const key of ['notifications-inbox', 'notifications-unread-count', 'notifications-recent']) void queryClient.invalidateQueries({ queryKey: [key] })
  }
  const markRead = useMutation({ mutationFn: (id: string) => api.post(`/notifications/in-app/${id}/mark-read/`), onSettled: refresh })
  const markAll = useMutation({ mutationFn: () => api.post('/notifications/in-app/mark-all-read/'), onSettled: refresh })

  const rows = (list.data?.pages || []).flatMap(page => page.results)
  const shown = show === 'unread' ? rows.filter(row => !row.is_read) : rows
  const open = (n: Notification) => {
    if (!n.is_read) markRead.mutate(n.id)
    const target = notificationTarget(n)
    if (target) navigate(target)
  }

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap', mb: 2 }}>
        <ToggleButtonGroup size="small" exclusive value={show} onChange={(_, next) => next && setShow(next)}>
          <ToggleButton value="all" sx={{ textTransform: 'none', px: 2 }}>All</ToggleButton>
          <ToggleButton value="unread" sx={{ textTransform: 'none', px: 2 }}>Unread</ToggleButton>
        </ToggleButtonGroup>
        <Box sx={{ flex: 1 }} />
        <Button size="small" disabled={markAll.isPending || !rows.some(row => !row.is_read)} onClick={() => markAll.mutate()}
          sx={{ textTransform: 'none' }}>Mark all as read</Button>
      </Box>

      {list.isLoading ? (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
          {Array.from({ length: 6 }).map((_, index) => <Skeleton key={index} variant="rounded" height={72} />)}
        </Box>
      ) : !shown.length ? (
        <Box sx={{ textAlign: 'center', py: 8, color: 'text.secondary' }}>
          <NotificationsOutlinedIcon sx={{ fontSize: 48, mb: 1, color: 'text.disabled' }} />
          <Typography>{show === 'unread' ? 'No unread notifications.' : 'No notifications yet.'}</Typography>
        </Box>
      ) : (
        <Paper variant="outlined" sx={{ borderRadius: '14px', overflow: 'hidden' }}>
          {shown.map(n => {
            const target = notificationTarget(n)
            return (
              <Box key={n.id} role={target ? 'button' : undefined} tabIndex={0} onClick={() => open(n)}
                onKeyDown={event => { if (event.key === 'Enter') open(n) }}
                sx={{
                  display: 'flex', gap: 1.5, alignItems: 'flex-start', px: 2, py: 1.5, cursor: target ? 'pointer' : 'default',
                  borderBottom: 1, borderColor: 'divider', '&:last-of-type': { borderBottom: 0 },
                  bgcolor: n.is_read ? 'transparent' : 'action.hover', borderLeft: 3,
                  borderLeftColor: n.is_read ? 'transparent' : 'primary.main', '&:hover': { bgcolor: 'action.selected' },
                }}>
                <Box sx={{ minWidth: 0, flex: 1 }}>
                  <Typography sx={{ fontSize: 14, fontWeight: n.is_read ? 500 : 700 }}>{n.title}</Typography>
                  <Typography sx={{ fontSize: 13, color: 'text.secondary', mt: 0.25 }}>{n.body}</Typography>
                  <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mt: 0.75 }}>
                    <Chip label={n.source_module || 'system'} size="small" variant="outlined" sx={{ height: 20, fontSize: 11 }} />
                    <Typography sx={{ fontSize: 12, color: 'text.disabled' }}>{formatETDate(n.created_at)}</Typography>
                  </Box>
                </Box>
                {target && <ArrowForwardIcon sx={{ fontSize: 18, color: 'text.secondary', mt: 0.5 }} />}
              </Box>
            )
          })}
        </Paper>
      )}
      {list.hasNextPage && (
        <Box sx={{ textAlign: 'center', mt: 2 }}>
          <Button onClick={() => void list.fetchNextPage()} disabled={list.isFetchingNextPage} sx={{ textTransform: 'none' }}>
            {list.isFetchingNextPage ? 'Loading…' : 'Load more'}
          </Button>
        </Box>
      )}
    </Box>
  )
}
