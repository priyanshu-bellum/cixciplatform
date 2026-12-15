import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import Alert from '@mui/material/Alert'
import IconButton from '@mui/material/IconButton'
import Tooltip from '@mui/material/Tooltip'
import Skeleton from '@mui/material/Skeleton'
import FingerprintIcon from '@mui/icons-material/Fingerprint'
import DeleteOutlineIcon from '@mui/icons-material/DeleteOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { addPasskey, passkeyError, passkeysSupported } from './passkeys'
import ConfirmDialog from '../feedback/ConfirmDialog'
import { useConfirmDialog } from '../../hooks/useConfirmDialog'

interface PasskeyRow { id: string; name: string; created_at: string; last_used_at: string | null }

const when = (value: string | null) => (value ? new Date(value).toLocaleString() : 'Never')

/**
 * Passkeys of a user (BR-TEN-005). Your own: add and remove them. A CIXCI admin passes `userId`
 * to see and remove another user's passkeys (a lost device); adding is only ever for yourself.
 */
export default function PasskeysCard({ userId, title = 'Passkeys' }: { userId?: string; title?: string }) {
  const queryClient = useQueryClient()
  const own = !userId
  const [name, setName] = useState('')
  const [message, setMessage] = useState<{ tone: 'success' | 'error'; text: string } | null>(null)
  const [supported] = useState(passkeysSupported)
  const { dialogProps, confirm } = useConfirmDialog()
  const list = useQuery<PasskeyRow[]>({
    queryKey: ['passkeys', userId || 'me'],
    queryFn: () => api.get('/auth/passkeys/', { params: { user: userId } }).then(r => r.data),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: ['passkeys'] })
  const add = useMutation({
    mutationFn: () => addPasskey(name.trim() || 'Passkey'),
    onSuccess: () => { setName(''); setMessage({ tone: 'success', text: 'Passkey added. You can now sign in with it.' }); refresh() },
    onError: err => setMessage({ tone: 'error', text: passkeyError(err, 'The passkey could not be added.') }),
  })
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/auth/passkeys/${id}/`),
    onSuccess: () => { setMessage({ tone: 'success', text: 'Passkey removed.' }); refresh() },
    onError: err => setMessage({ tone: 'error', text: errorText(err, 'The passkey could not be removed.') }),
  })
  const rows = list.data || []

  return (
    <div className="card">
      <div className="section-header">
        <span className="section-title">{title}</span>
      </div>
      {own && (
        <Typography sx={{ color: 'var(--text-muted)', fontSize: 13, mb: 1.5 }}>
          Sign in with your fingerprint, face or device PIN instead of a password. A passkey stays on your device;
          CIXCI keeps only its public key. One passkey works on every CIXCI site.
        </Typography>
      )}
      {message && <Alert severity={message.tone} onClose={() => setMessage(null)} sx={{ mb: 1.5 }}>{message.text}</Alert>}
      {list.isLoading ? (
        <Skeleton variant="rounded" height={40} />
      ) : !rows.length ? (
        <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: own ? 1.5 : 0 }}>No passkeys yet.</Typography>
      ) : (
        <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1, mb: own ? 2 : 0 }}>
          {rows.map(row => (
            <Box key={row.id} sx={{ display: 'flex', alignItems: 'center', gap: 1.5, p: 1.25, border: 1, borderColor: 'divider', borderRadius: 1.5 }}>
              <FingerprintIcon sx={{ color: 'primary.main' }} />
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography sx={{ fontWeight: 600, fontSize: 14 }} noWrap>{row.name}</Typography>
                <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                  Added {when(row.created_at)} · Last used {when(row.last_used_at)}
                </Typography>
              </Box>
              <Tooltip title="Remove passkey">
                <span>
                  <IconButton size="small" aria-label={`Remove ${row.name}`} disabled={remove.isPending}
                    onClick={async () => {
                      if (await confirm({ title: 'Remove passkey?', message: `"${row.name}" can no longer be used to sign in.`,
                        confirmLabel: 'Remove', confirmColor: 'error' })) remove.mutate(row.id)
                    }}>
                    <DeleteOutlineIcon fontSize="small" />
                  </IconButton>
                </span>
              </Tooltip>
            </Box>
          ))}
        </Box>
      )}
      {own && (supported ? (
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
          <TextField size="small" label="Name (e.g. Work laptop)" value={name} onChange={e => setName(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 100 } }} sx={{ flex: '1 1 200px' }} />
          <Button variant="contained" startIcon={<FingerprintIcon />} disabled={add.isPending} onClick={() => add.mutate()}
            sx={{ textTransform: 'none', fontWeight: 600 }}>
            {add.isPending ? 'Waiting for your device…' : 'Add a passkey'}
          </Button>
        </Box>
      ) : (
        <Alert severity="info">This browser does not support passkeys.</Alert>
      ))}
      <ConfirmDialog {...dialogProps} />
    </div>
  )
}
