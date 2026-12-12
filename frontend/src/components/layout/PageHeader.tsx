import type { ReactNode } from 'react';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';

interface PageHeaderProps {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}

export default function PageHeader({ title: _title, subtitle, actions }: PageHeaderProps) {
  // Title is rendered in the AppBar (AppLayout.tsx) — only render subtitle + actions here
  return (
    // Phones: subtitle on top, actions below and wrapping; wider screens keep one row.
    <Box sx={{ display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, justifyContent: 'space-between',
      alignItems: { xs: 'stretch', sm: 'center' }, gap: { xs: 1.25, sm: 2 }, mb: 2 }}>
      <Box sx={{ minWidth: 0 }}>
        {subtitle && (
          <Typography variant="body2" color="text.secondary">
            {subtitle}
          </Typography>
        )}
      </Box>
      {actions && <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, flexShrink: 0 }}>{actions}</Box>}
    </Box>
  );
}
