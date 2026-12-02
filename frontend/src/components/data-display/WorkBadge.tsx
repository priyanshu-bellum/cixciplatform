import { Box, GlobalStyles, Tooltip } from '@mui/material'

/** Count of open work, shown next to a tab name; renders nothing at 0. */
export default function WorkBadge({ count, title }: { count: number; title: string }) {
  if (!count) return null
  const text = count > 999 ? '999+' : String(count)
  return <Tooltip title={title} arrow>
    <Box component="span" role="status" aria-label={title} data-testid="work-badge"
      sx={{ ml: .75, px: .75, minWidth: 18, height: 18, borderRadius: '999px', display: 'inline-grid', placeItems: 'center',
        bgcolor: 'warning.main', color: 'warning.contrastText', fontSize: 10.5, fontWeight: 800, lineHeight: 1, fontVariantNumeric: 'tabular-nums' }}>
      {text}
    </Box>
  </Tooltip>
}

// The gradient's angle is a registered custom property so it can be animated: the highlight
// then travels along the pill-shaped tab border instead of rotating (and distorting) the tab.
export function WorkTabStyles() {
  return <GlobalStyles styles={{
    '@property --work-angle': { syntax: "'<angle>'", inherits: 'false', initialValue: '0deg' },
    '@keyframes work-orbit': { to: { '--work-angle': '360deg' } },
  }} />
}
