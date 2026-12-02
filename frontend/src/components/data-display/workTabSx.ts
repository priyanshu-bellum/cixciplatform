import type { Theme } from '@mui/material/styles'

// Used with <WorkTabStyles /> (WorkBadge.tsx), which registers --work-angle and work-orbit.
/** sx for a Tab with open work: an animated gradient border running around the whole tab. */
export const workTabSx = (theme: Theme) => ({
  position: 'relative',
  borderColor: 'transparent !important',
  '&::before': {
    content: '""', position: 'absolute', inset: 0, borderRadius: 'inherit', padding: '2px', pointerEvents: 'none',
    background: `conic-gradient(from var(--work-angle), ${theme.palette.warning.main}, ${theme.palette.error.main} 18%,
      transparent 32%, transparent 68%, ${theme.palette.error.main} 82%, ${theme.palette.warning.main})`,
    WebkitMask: 'linear-gradient(#000 0 0) content-box, linear-gradient(#000 0 0)',
    WebkitMaskComposite: 'xor', maskComposite: 'exclude',
    animation: 'work-orbit 2.4s linear infinite',
  },
  // Without motion the whole border shows the colours instead of a travelling highlight.
  '@media (prefers-reduced-motion: reduce)': {
    '&::before': { animation: 'none', background: `linear-gradient(90deg, ${theme.palette.warning.main}, ${theme.palette.error.main})` },
  },
})
