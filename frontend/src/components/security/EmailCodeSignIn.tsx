import { useState } from 'react'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import Alert from '@mui/material/Alert'
import Link from '@mui/material/Link'
import Box from '@mui/material/Box'
import LoadingButton from '@mui/lab/LoadingButton'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { useAuthStore } from '../../stores/authStore'

/** Sign in with a six-digit code sent by email (BR-TEN-005). */
export default function EmailCodeSignIn({ initialEmail, onSignedIn, onBack }: {
  initialEmail: string
  onSignedIn: () => void
  onBack: () => void
}) {
  const signInWithTokens = useAuthStore(state => state.signInWithTokens)
  const [email, setEmail] = useState(initialEmail)
  const [sentTo, setSentTo] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const send = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!email.trim()) return
    setBusy(true)
    setError('')
    try {
      await api.post('/auth/email-code/request/', { email: email.trim() })
      setSentTo(email.trim())
      setCode('')
    } catch (err) {
      setError(errorText(err, 'The code could not be sent. Try again in a few minutes.'))
    } finally {
      setBusy(false)
    }
  }

  const verify = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const { data } = await api.post('/auth/email-code/verify/', { email: sentTo, code })
      await signInWithTokens(data)
      onSignedIn()
    } catch (err) {
      setError(errorText(err, 'The code is wrong or has expired.'))
    } finally {
      setBusy(false)
    }
  }

  const buttonSx = { borderRadius: 1.5, textTransform: 'none', fontWeight: 600, py: 1.3 }
  return (
    <Box>
      {error && <Alert severity="error" sx={{ mb: 2.5, borderRadius: 1.5 }}>{error}</Alert>}
      {!sentTo ? (
        <form onSubmit={send}>
          <Typography variant="body2" color="text.secondary" sx={{ fontWeight: 500, mb: 0.5 }}>Email address</Typography>
          <TextField type="email" required fullWidth autoFocus value={email} onChange={e => setEmail(e.target.value)}
            placeholder="you@company.com" helperText="We'll email you a 6-digit code. It works once, for 10 minutes." sx={{ mb: 3 }} />
          <LoadingButton type="submit" fullWidth variant="contained" size="large" loading={busy} sx={buttonSx}>
            Email me a code
          </LoadingButton>
        </form>
      ) : (
        <form onSubmit={verify}>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2, lineHeight: 1.6 }}>
            If an active account exists for <strong>{sentTo}</strong>, a 6-digit code is on its way.
          </Typography>
          <TextField required fullWidth autoFocus value={code} placeholder="123456"
            onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            slotProps={{ htmlInput: { inputMode: 'numeric', autoComplete: 'one-time-code', 'aria-label': 'Sign-in code',
              style: { fontSize: '1.4rem', letterSpacing: '0.5em', textAlign: 'center' } } }}
            sx={{ mb: 3 }} />
          <LoadingButton type="submit" fullWidth variant="contained" size="large" loading={busy} disabled={code.length !== 6} sx={buttonSx}>
            Sign in
          </LoadingButton>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', mt: 2 }}>
            <Link component="button" type="button" variant="body2" underline="hover" onClick={() => { setSentTo(''); setError('') }}>
              Use another email
            </Link>
            <Link component="button" type="button" variant="body2" underline="hover" onClick={() => send()} disabled={busy}>
              Send a new code
            </Link>
          </Box>
        </form>
      )}
      <Box sx={{ textAlign: 'center', mt: 2.5 }}>
        <Link component="button" type="button" variant="body2" underline="hover" onClick={onBack} sx={{ fontWeight: 500 }}>
          Sign in with password
        </Link>
      </Box>
    </Box>
  )
}
