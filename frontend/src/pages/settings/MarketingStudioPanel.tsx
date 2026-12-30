import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert, Box, Button, Chip, CircularProgress, MenuItem, Paper, Stack, Switch, Table, TableBody, TableCell, TableContainer, TableHead,
  TableRow, TextField, Typography,
} from '@mui/material'
import CampaignOutlinedIcon from '@mui/icons-material/CampaignOutlined'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { formatETDate } from '../../lib/formatters'
import { useSnackbar } from '../../components/feedback/SnackbarProvider'

type Buyer = { company_id: string; name: string; status: string; enabled: boolean; changed_at: string | null }
type AdminState = {
  platform_enabled: boolean
  buyers: Buyer[]
  ai: {
    available: boolean; provider: string; model: string; saved_provider: string; saved_model: string
    has_saved_key: boolean; key_hint: string; environment_key: boolean; providers: { value: string; default_model: string }[]
  }
  publishing: { provider: string; configured: boolean; has_saved_key: boolean; key_hint: string; environment_key: boolean; profiles: number }
}
type TestResult = { ok: boolean; message: string }

const PROVIDER_LABEL: Record<string, string> = { groq: 'Groq', openai: 'OpenAI', anthropic: 'Anthropic (Claude)' }
const keyState = (saved: boolean, hint: string, environment: boolean) =>
  saved ? `A key is saved here${hint ? `, ending in ${hint}` : ''}.`
    : environment ? 'No key saved here. The server environment supplies one.' : 'No key set.'

const KEY = ['marketing-studio-admin']

/** CIXCI admin: switch Marketing Studio on for the platform and for each buyer company (BR-MKT-001). */
export default function MarketingStudioPanel() {
  const client = useQueryClient()
  const { showSnackbar } = useSnackbar()
  const [search, setSearch] = useState('')
  const state = useQuery({ queryKey: KEY, queryFn: async () => (await api.get<AdminState>('/marketing/admin/')).data })
  const change = useMutation({
    mutationFn: async (body: { enabled: boolean; company_id?: string; label: string }) =>
      (await api.post<AdminState>('/marketing/admin/', { enabled: body.enabled, company_id: body.company_id })).data,
    onSuccess: (data, body) => {
      client.setQueryData(KEY, data)
      showSnackbar(`Marketing Studio switched ${body.enabled ? 'on' : 'off'} for ${body.label}.`, 'success')
    },
    meta: { silent: true },
  })

  // Provider keys: typed here, stored encrypted on the server and never shown again.
  const [provider, setProvider] = useState<string | null>(null)
  const [model, setModel] = useState<string | null>(null)
  const [llmKey, setLlmKey] = useState('')
  const [publishKey, setPublishKey] = useState('')
  const [tests, setTests] = useState<{ ai?: TestResult; publishing?: TestResult }>({})
  const saveKeys = useMutation({
    mutationFn: async (body: Record<string, unknown>) => (await api.put<AdminState>('/marketing/admin/', body)).data,
    onSuccess: data => {
      client.setQueryData(KEY, data)
      client.invalidateQueries({ queryKey: ['studio', 'status'] })
      setProvider(null); setModel(null); setLlmKey(''); setPublishKey(''); setTests({})
      showSnackbar('Marketing Studio connections saved.', 'success')
    },
    meta: { silent: true },
  })
  const test = useMutation({
    mutationFn: async (target: 'ai' | 'publishing') => ({ target, result: (await api.patch<TestResult>('/marketing/admin/', { target })).data }),
    onSuccess: ({ target, result }) => setTests(current => ({ ...current, [target]: result })),
    meta: { silent: true },
  })

  if (state.isLoading) return <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress size={28} /></Box>
  if (state.error || !state.data) return <Alert severity="error">{errorText(state.error)}</Alert>
  const data = state.data
  const busy = change.isPending
  const term = search.trim().toLowerCase()
  const buyers = data.buyers.filter(buyer => !term || buyer.name.toLowerCase().includes(term))
  const onCount = data.buyers.filter(buyer => buyer.enabled).length
  const shownProvider = provider ?? (data.ai.saved_provider || data.ai.provider || 'groq')
  const defaultModel = data.ai.providers.find(item => item.value === shownProvider)?.default_model ?? ''
  const shownModel = model ?? data.ai.saved_model
  const saving = saveKeys.isPending
  const aiChanged = provider !== null || model !== null || llmKey.trim() !== ''

  return <Stack spacing={2} data-testid="marketing-studio-panel">
    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Stack direction="row" spacing={1} sx={{ alignItems: 'center', mb: .5, flexWrap: 'wrap', rowGap: 1 }}>
        <CampaignOutlinedIcon color="action" />
        <Typography variant="h6" sx={{ fontSize: 16, fontWeight: 700 }}>Marketing Studio</Typography>
        <Chip size="small" color={data.platform_enabled ? 'success' : 'default'} label={data.platform_enabled ? 'On' : 'Off'} />
        <Box sx={{ flex: 1 }} />
        <Switch checked={data.platform_enabled} disabled={busy}
          onChange={event => change.mutate({ enabled: event.target.checked, label: 'the platform' })}
          slotProps={{ input: { 'aria-label': 'Marketing Studio for the platform' } }} />
      </Stack>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Buyers make social posts from the products they have added. A buyer company can open the studio only when this switch
        and its own switch below are both on. Switching off closes the studio and stops scheduled posts; nothing is deleted.
        This is separate from device sales access.
      </Typography>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1 }}>
        <Chip size="small" variant="outlined" color={data.ai.available ? 'success' : 'default'}
          label={data.ai.available ? `AI captions: ${data.ai.provider} (${data.ai.model})` : 'AI captions: no key set, fact-based drafts only'} />
        <Chip size="small" variant="outlined" color={data.publishing.configured ? 'success' : 'default'}
          label={data.publishing.configured ? `Publishing: ${data.publishing.provider} connected` : 'Publishing: not set up, buyers download and post by hand'} />
      </Stack>
      {change.error && <Alert severity="error" sx={{ mt: 2 }}>{errorText(change.error)}</Alert>}
    </Paper>

    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Typography sx={{ fontWeight: 600, mb: .5 }}>AI captions</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        The language model that drafts captions for buyers who switched AI assistance on. Without a key, drafts are built from the
        product record. The provider can be changed at any time; nothing else needs to change.
      </Typography>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={1.5} sx={{ mb: 1.5 }}>
        <TextField select size="small" label="Provider" value={shownProvider} disabled={saving} sx={{ minWidth: 200 }}
          onChange={event => { setProvider(event.target.value); setModel('') }}>
          {data.ai.providers.map(item => <MenuItem key={item.value} value={item.value}>{PROVIDER_LABEL[item.value] ?? item.value}</MenuItem>)}
        </TextField>
        <TextField size="small" label="Model (optional)" value={shownModel} disabled={saving} sx={{ minWidth: 240 }}
          onChange={event => setModel(event.target.value)} placeholder={defaultModel} helperText={`Empty uses ${defaultModel}`} />
        <TextField size="small" type="password" label={data.ai.has_saved_key ? 'Replace the API key' : 'API key'} value={llmKey} disabled={saving} fullWidth
          onChange={event => setLlmKey(event.target.value)} autoComplete="new-password"
          helperText={keyState(data.ai.has_saved_key, data.ai.key_hint, data.ai.environment_key)} />
      </Stack>
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
        <Button variant="contained" size="small" disabled={saving || !aiChanged}
          onClick={() => saveKeys.mutate({ llm_provider: shownProvider, llm_model: shownModel, ...(llmKey.trim() ? { llm_api_key: llmKey.trim() } : {}) })}>Save</Button>
        <Button size="small" disabled={saving || test.isPending || aiChanged || !data.ai.available} onClick={() => test.mutate('ai')}>Test the connection</Button>
        {data.ai.has_saved_key && <Button size="small" color="error" disabled={saving} onClick={() => saveKeys.mutate({ clear_llm_api_key: true })}>Remove the saved key</Button>}
      </Stack>
      {tests.ai && <Alert severity={tests.ai.ok ? 'success' : 'error'} sx={{ mt: 1.5 }}>{tests.ai.message}</Alert>}
    </Paper>

    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Typography sx={{ fontWeight: 600, mb: .5 }}>Publishing (Ayrshare)</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        The primary API key of the CIXCI Ayrshare account. With it, buyers can connect their social accounts and send approved posts.
        Without it, buyers still make and approve posts and download them to post by hand.
      </Typography>
      {data.publishing.profiles > 0 && <Alert severity="warning" sx={{ mb: 2 }}>
        {data.publishing.profiles} buyer {data.publishing.profiles === 1 ? 'profile exists' : 'profiles exist'} under the current Ayrshare account.
        A key of a different Ayrshare account cannot use them; those buyers would have to connect their accounts again.
      </Alert>}
      <TextField size="small" type="password" label={data.publishing.has_saved_key ? 'Replace the API key' : 'API key'} value={publishKey} disabled={saving}
        fullWidth sx={{ mb: 1.5 }} onChange={event => setPublishKey(event.target.value)} autoComplete="new-password"
        helperText={keyState(data.publishing.has_saved_key, data.publishing.key_hint, data.publishing.environment_key)} />
      <Stack direction="row" spacing={1} sx={{ flexWrap: 'wrap', rowGap: 1, alignItems: 'center' }}>
        <Button variant="contained" size="small" disabled={saving || !publishKey.trim()} onClick={() => saveKeys.mutate({ ayrshare_api_key: publishKey.trim() })}>Save</Button>
        <Button size="small" disabled={saving || test.isPending || !!publishKey.trim() || !data.publishing.configured} onClick={() => test.mutate('publishing')}>Test the connection</Button>
        {data.publishing.has_saved_key && <Button size="small" color="error" disabled={saving} onClick={() => saveKeys.mutate({ clear_ayrshare_api_key: true })}>Remove the saved key</Button>}
      </Stack>
      {tests.publishing && <Alert severity={tests.publishing.ok ? 'success' : 'error'} sx={{ mt: 1.5 }}>{tests.publishing.message}</Alert>}
      {(saveKeys.error || test.error) && <Alert severity="error" sx={{ mt: 1.5 }}>{errorText(saveKeys.error || test.error)}</Alert>}
    </Paper>

    <Paper variant="outlined" sx={{ p: 2.5, borderRadius: 2 }}>
      <Stack direction={{ xs: 'column', sm: 'row' }} spacing={1.5} sx={{ alignItems: { sm: 'center' }, mb: 1.5 }}>
        <Typography sx={{ fontWeight: 600, flex: 1 }}>Buyer companies ({onCount} of {data.buyers.length} on)</Typography>
        <TextField size="small" label="Search companies" value={search} onChange={event => setSearch(event.target.value)} sx={{ width: { sm: 260 } }} />
      </Stack>
      <TableContainer>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Company</TableCell>
              <TableCell>Company status</TableCell>
              <TableCell>Last changed</TableCell>
              <TableCell align="right">Marketing Studio</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {buyers.map(buyer => <TableRow key={buyer.company_id}>
              <TableCell sx={{ fontWeight: 600 }}>{buyer.name}</TableCell>
              <TableCell sx={{ textTransform: 'capitalize' }}>{buyer.status.replace(/_/g, ' ')}</TableCell>
              <TableCell>{buyer.changed_at ? formatETDate(buyer.changed_at) : 'Never'}</TableCell>
              <TableCell align="right">
                <Switch size="small" checked={buyer.enabled} disabled={busy}
                  onChange={event => change.mutate({ enabled: event.target.checked, company_id: buyer.company_id, label: buyer.name })}
                  slotProps={{ input: { 'aria-label': `Marketing Studio for ${buyer.name}` } }} />
              </TableCell>
            </TableRow>)}
            {buyers.length === 0 && <TableRow><TableCell colSpan={4}>
              <Typography variant="body2" color="text.secondary">{term ? 'No buyer company matches.' : 'There are no buyer companies yet.'}</Typography>
            </TableCell></TableRow>}
          </TableBody>
        </Table>
      </TableContainer>
    </Paper>
  </Stack>
}
