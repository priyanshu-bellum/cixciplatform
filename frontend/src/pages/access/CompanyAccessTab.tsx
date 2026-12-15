import { useState } from 'react'
import Box from '@mui/material/Box'
import Paper from '@mui/material/Paper'
import Typography from '@mui/material/Typography'
import ToggleButton from '@mui/material/ToggleButton'
import ToggleButtonGroup from '@mui/material/ToggleButtonGroup'
import Chip from '@mui/material/Chip'
import Switch from '@mui/material/Switch'
import Button from '@mui/material/Button'
import Collapse from '@mui/material/Collapse'
import Alert from '@mui/material/Alert'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import { type Area, type Cap, type Level, LEVEL_LABEL, AUDIENCE_LABEL, levelOf, withLevel, switchOn, switchOff, nameList } from './accessModel'

/**
 * One card per area with a level (No access / View only / Full access); "Customize" opens the single
 * permissions. Changes go to the draft only; the page saves them after a review.
 */
export default function CompanyAccessTab({ areas, draft, defaults, allowed, filter, kindLabel, misplaced, onChange, onNotice }: {
  areas: Area[]
  draft: Set<string>
  defaults: Set<string>
  allowed: Set<string>
  filter: string
  kindLabel: string
  misplaced: Cap[]
  onChange: (next: Set<string>) => void
  onNotice: (text: string) => void
}) {
  const term = filter.trim().toLowerCase()
  const matches = (cap: Cap) => !term || `${cap.name} ${cap.description} ${cap.code}`.toLowerCase().includes(term)
  const shown = areas.filter(area => !term || area.group.toLowerCase().includes(term) || area.caps.some(matches))

  return (
    <Box>
      <Alert severity="info" sx={{ mb: 2 }}>
        These permissions apply to <strong>every user</strong> of this company. Pick a level per area, or customize
        single permissions. Nothing is saved until you review and save.
      </Alert>
      {misplaced.length > 0 && (
        <Alert severity="warning" sx={{ mb: 2 }} action={
          <Button color="inherit" size="small" onClick={() => onChange(new Set([...draft].filter(code => allowed.has(code))))}>Switch off</Button>}>
          Not meant for {kindLabel.toLowerCase()}s: {nameList(misplaced.map(cap => `${cap.name} (${AUDIENCE_LABEL[cap.audience]})`), 6)}
        </Alert>
      )}
      {!shown.length && <Typography sx={{ fontSize: 13, color: 'text.secondary' }}>No permissions match.</Typography>}
      <Box sx={{ display: 'grid', gap: 1.5 }}>
        {shown.map(area => (
          <AreaCard key={area.group} area={area} draft={draft} defaults={defaults} allowed={allowed}
            forceOpen={!!term} matches={matches} onChange={onChange} onNotice={onNotice} />
        ))}
      </Box>
    </Box>
  )
}

function AreaCard({ area, draft, defaults, allowed, forceOpen, matches, onChange, onNotice }: {
  area: Area; draft: Set<string>; defaults: Set<string>; allowed: Set<string>; forceOpen: boolean
  matches: (cap: Cap) => boolean; onChange: (next: Set<string>) => void; onNotice: (text: string) => void
}) {
  const [open, setOpen] = useState(false)
  const level = levelOf(area, draft)
  const defaultLevel = levelOf(area, defaults)
  const on = area.caps.filter(cap => draft.has(cap.code))
  const viewSameAsFull = area.viewCodes.length === area.codes.length
  const changedHere = area.codes.filter(code => draft.has(code) !== defaults.has(code)).length
  const pick = (value: Level | null) => { if (value && value !== 'custom') onChange(withLevel(draft, area, value)) }

  return (
    <Paper variant="outlined" sx={{ borderRadius: '14px', p: 1.75 }}>
      <Box sx={{ display: 'flex', gap: 1.5, alignItems: { xs: 'flex-start', md: 'center' }, flexDirection: { xs: 'column', md: 'row' } }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
            <Typography sx={{ fontWeight: 700, fontSize: 14.5 }}>{area.group}</Typography>
            {level === 'custom' && <Chip size="small" label="Custom" color="warning" variant="outlined" sx={{ height: 20, fontSize: 11 }} />}
            {changedHere > 0 && <Chip size="small" label={`${changedHere} changed from default`} sx={{ height: 20, fontSize: 11 }} />}
          </Box>
          <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mt: 0.25 }}>
            {on.length ? `Can: ${nameList(on.map(cap => cap.name))}` : 'No access to this area.'}
          </Typography>
          <Typography sx={{ fontSize: 11.5, color: 'text.disabled' }}>Default: {LEVEL_LABEL[defaultLevel]}</Typography>
        </Box>
        <ToggleButtonGroup size="small" exclusive value={level === 'custom' ? null : level} onChange={(_, value) => pick(value)}
          aria-label={`${area.group} access level`} sx={{ flexShrink: 0 }}>
          <ToggleButton value="none">No access</ToggleButton>
          {!viewSameAsFull && <ToggleButton value="view" disabled={!area.viewCodes.length}>View only</ToggleButton>}
          <ToggleButton value="full">{viewSameAsFull ? 'View' : 'Full access'}</ToggleButton>
        </ToggleButtonGroup>
      </Box>
      <Button size="small" onClick={() => setOpen(value => !value)} endIcon={<ExpandMoreIcon sx={{ transform: open || forceOpen ? 'rotate(180deg)' : 'none', transition: '.2s' }} />}
        sx={{ mt: 0.75, textTransform: 'none', px: 0.5 }}>
        {open || forceOpen ? 'Hide single permissions' : `Customize (${on.length} of ${area.caps.length} on)`}
      </Button>
      <Collapse in={open || forceOpen} unmountOnExit>
        <Box sx={{ mt: 0.5 }}>
          {area.caps.filter(matches).map(cap => (
            <Box key={cap.code} sx={{ display: 'flex', alignItems: 'flex-start', gap: 1, py: 0.75, px: 0.5, borderTop: 1, borderColor: 'divider' }}>
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75, flexWrap: 'wrap' }}>
                  <Typography sx={{ fontWeight: 600, fontSize: 13.5 }}>{cap.name}</Typography>
                  <Chip size="small" label={cap.kind === 'view' ? 'View' : 'Change'} variant="outlined" sx={{ height: 20, fontSize: 11 }} />
                  {defaults.has(cap.code) && <Chip size="small" label="Default" color="success" variant="outlined" sx={{ height: 20, fontSize: 11 }} />}
                </Box>
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>{cap.description}</Typography>
                <Typography sx={{ fontSize: 11, color: 'text.disabled', fontFamily: 'monospace' }}>{cap.code}</Typography>
              </Box>
              <Switch checked={draft.has(cap.code)} slotProps={{ input: { 'aria-label': cap.name } }}
                onChange={(_, checked) => {
                  if (checked) {
                    const next = switchOn(draft, cap, allowed)
                    const added = cap.requires.filter(code => !draft.has(code) && next.has(code))
                    if (added.length) onNotice(`Also switched on what "${cap.name}" needs to work.`)
                    onChange(next)
                  } else {
                    const { next, alsoOff } = switchOff(draft, cap, area.caps)
                    if (alsoOff.length) onNotice(`Also switched off: ${nameList(alsoOff.map(other => other.name))} (they need "${cap.name}").`)
                    onChange(next)
                  }
                }} />
            </Box>
          ))}
        </Box>
      </Collapse>
    </Paper>
  )
}
