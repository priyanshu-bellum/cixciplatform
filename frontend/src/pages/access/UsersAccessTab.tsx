import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import Box from '@mui/material/Box'
import Typography from '@mui/material/Typography'
import Chip from '@mui/material/Chip'
import Button from '@mui/material/Button'
import Dialog from '@mui/material/Dialog'
import DialogTitle from '@mui/material/DialogTitle'
import DialogContent from '@mui/material/DialogContent'
import DialogActions from '@mui/material/DialogActions'
import Switch from '@mui/material/Switch'
import Alert from '@mui/material/Alert'
import api from '../../lib/apiClient'
import { errorText } from '../../lib/apiErrors'
import { type AccessUser, type Area, type Cap, type Level, LEVEL_LABEL, levelOf, switchOn, switchOff, sameSet, nameList } from './accessModel'

const LEVEL_COLOR: Record<Level, 'default' | 'info' | 'success' | 'warning'> = { none: 'default', view: 'info', full: 'success', custom: 'warning' }

/** Each user and what they can do in each area (company access plus the user's own grants). */
export default function UsersAccessTab({ users, areas, companyGranted, allowedCodes, onSaved }: {
  users: AccessUser[]; areas: Area[]; companyGranted: Set<string>; allowedCodes: Set<string>; onSaved: () => void
}) {
  const [cell, setCell] = useState<{ user: AccessUser; area: Area } | null>(null)
  const [explain, setExplain] = useState<AccessUser | null>(null)
  if (!users.length) return <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>This company has no users yet.</Typography>
  const effective = (user: AccessUser) => user.is_company_admin ? new Set(allowedCodes) : new Set([...companyGranted, ...user.assigned])

  return (
    <Box>
      <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1.5 }}>
        Each area shows what the user can do there. <strong>+n</strong> means permissions given to that user only.
        Click an area to give or take away the user&apos;s own permissions.
      </Typography>
      {/* One card per user; the area levels wrap, so nothing is cut off however narrow the panel. */}
      <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        {users.map(user => {
          const have = effective(user)
          const editable = !user.is_company_admin && !!user.membership_id
          return (
            <Box key={user.user_id} sx={{ border: 1, borderColor: 'divider', borderRadius: '14px', p: 1.5 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap', mb: 1 }}>
                <Typography sx={{ fontWeight: 700, fontSize: 14, minWidth: 0, overflowWrap: 'anywhere' }}>{user.name}</Typography>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary', minWidth: 0, overflowWrap: 'anywhere' }}>{user.email}</Typography>
                {user.is_company_admin && <Chip size="small" label="Company Admin" color="secondary" sx={{ height: 20, fontSize: 11 }} />}
                {!user.is_active && <Chip size="small" label="Inactive" sx={{ height: 20, fontSize: 11 }} />}
                <Button size="small" sx={{ textTransform: 'none', ml: 'auto' }} onClick={() => setExplain(user)}>What can they do?</Button>
              </Box>
              {!user.membership_id && !user.is_company_admin && (
                <Typography sx={{ fontSize: 12, color: 'text.secondary', mb: 0.75 }}>
                  No company membership yet: only the company&apos;s access applies.
                </Typography>
              )}
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 0.75 }}>
                {areas.map(area => {
                  const level = levelOf(area, have)
                  const extra = user.is_company_admin ? 0 : area.codes.filter(code => user.assigned.includes(code) && !companyGranted.has(code)).length
                  return (
                    <Chip key={area.group} size="small" color={LEVEL_COLOR[level]} variant={level === 'none' ? 'outlined' : 'filled'}
                      clickable={editable} onClick={editable ? () => setCell({ user, area }) : undefined}
                      title={editable ? `Change ${user.name}'s own permissions in ${area.group}` : undefined}
                      label={<><Box component="span" sx={{ fontWeight: 600 }}>{area.group}:</Box> {LEVEL_LABEL[level]}{extra ? ` +${extra}` : ''}</>}
                      sx={{ maxWidth: '100%', '& .MuiChip-label': { whiteSpace: 'normal' }, height: 'auto', py: 0.25 }} />
                  )
                })}
              </Box>
            </Box>
          )
        })}
      </Box>
      {cell && <UserAreaDialog key={`${cell.user.user_id}-${cell.area.group}`} user={cell.user} area={cell.area} companyGranted={companyGranted}
        allowedCodes={allowedCodes} onClose={() => setCell(null)} onSaved={() => { setCell(null); onSaved() }} />}
      <Dialog open={!!explain} onClose={() => setExplain(null)} maxWidth="sm" fullWidth>
        {explain && (() => {
          const have = effective(explain)
          return (
            <>
              <DialogTitle>What can {explain.name} do?</DialogTitle>
              <DialogContent dividers>
                {explain.is_company_admin && <Alert severity="info" sx={{ mb: 1.5 }}>Company Admin: everything this company may have, and managing its team.</Alert>}
                {areas.map(area => {
                  const on = area.caps.filter(cap => have.has(cap.code))
                  return (
                    <Box key={area.group} sx={{ mb: 1.5 }}>
                      <Typography sx={{ fontWeight: 700, fontSize: 13.5 }}>{area.group}</Typography>
                      {on.length ? on.map(cap => (
                        <Typography key={cap.code} sx={{ fontSize: 13, color: 'text.secondary' }}>
                          • {cap.name}{!explain.is_company_admin && !companyGranted.has(cap.code) ? ' (given to this user)' : ''}
                        </Typography>
                      )) : <Typography sx={{ fontSize: 13, color: 'text.disabled' }}>Nothing in this area.</Typography>}
                    </Box>
                  )
                })}
              </DialogContent>
              <DialogActions><Button onClick={() => setExplain(null)}>Close</Button></DialogActions>
            </>
          )
        })()}
      </Dialog>
    </Box>
  )
}

function UserAreaDialog({ user, area, companyGranted, allowedCodes, onClose, onSaved }: {
  user: AccessUser; area: Area; companyGranted: Set<string>; allowedCodes: Set<string>; onClose: () => void; onSaved: () => void
}) {
  const start = new Set(user.assigned)
  const [mine, setMine] = useState<Set<string>>(start)
  const [note, setNote] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(`/tenant/memberships/${user.membership_id}/set-capabilities/`, { codes: [...mine] }),
    onSuccess: onSaved,
    onError: err => setNote(errorText(err, 'The permissions could not be saved.')),
  })
  const toggle = (cap: Cap, on: boolean) => {
    if (on) { setMine(switchOn(mine, cap, allowedCodes, companyGranted)); return }
    const { next, alsoOff } = switchOff(mine, cap, area.caps.filter(other => !companyGranted.has(other.code)))
    if (alsoOff.length) setNote(`Also switched off: ${nameList(alsoOff.map(other => other.name))}.`)
    setMine(next)
  }
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle sx={{ pb: 0.5 }}>{area.group} for {user.name}</DialogTitle>
      <DialogContent>
        <Typography sx={{ fontSize: 13, color: 'text.secondary', mb: 1 }}>
          Permissions marked <strong>From company</strong> come from the company&apos;s access. Switch on others for this user only.
        </Typography>
        {note && <Alert severity="info" sx={{ mb: 1 }} onClose={() => setNote('')}>{note}</Alert>}
        {area.caps.map(cap => {
          const fromCompany = companyGranted.has(cap.code)
          return (
            <Box key={cap.code} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, py: 0.75, borderTop: 1, borderColor: 'divider' }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography sx={{ fontWeight: 600, fontSize: 13.5 }}>{cap.name}</Typography>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{cap.description}</Typography>
                {fromCompany && <Typography sx={{ fontSize: 12, color: 'primary.main' }}>From company</Typography>}
              </Box>
              <Switch checked={fromCompany || mine.has(cap.code)} disabled={fromCompany || save.isPending}
                onChange={(_, on) => toggle(cap, on)} slotProps={{ input: { 'aria-label': cap.name } }} />
            </Box>
          )
        })}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose} disabled={save.isPending}>Cancel</Button>
        <Button variant="contained" disabled={sameSet(mine, start) || save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
