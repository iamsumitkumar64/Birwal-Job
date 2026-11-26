'use client';

import { CssBaseline, ThemeProvider } from '@mui/material';
import { SnackbarProvider } from 'notistack';
import { tJobTheme } from '@/theme/muiTheme';
import { AppProvider, AppShell } from '@/components/AppShell';

export function Providers({ children }: { children: React.ReactNode }) {
  return (
    <ThemeProvider theme={tJobTheme}>
      <CssBaseline />
      <SnackbarProvider
        maxSnack={4}
        autoHideDuration={4500}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <AppProvider>
          <AppShell>
            {children}
          </AppShell>
        </AppProvider>
      </SnackbarProvider>
    </ThemeProvider>
  );
}
