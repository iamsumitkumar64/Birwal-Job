'use client';

import { createTheme } from '@mui/material/styles';

export const tJobTheme = createTheme({
  palette: {
    mode: 'light',
    background: {
      default: '#fafafa',
      paper: '#ffffff',
    },
    text: {
      primary: '#0a0a0a',
      secondary: '#525252',
    },
    primary: {
      main: '#0a0a0a',
      contrastText: '#ffffff',
    },
    divider: '#e5e5e5',
  },
  shape: {
    borderRadius: 8,
  },
  typography: {
    fontFamily: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
    button: {
      textTransform: 'none',
      fontWeight: 500,
    },
  },
  components: {
    MuiAppBar: {
      defaultProps: {
        elevation: 0,
        color: 'inherit',
      },
      styleOverrides: {
        root: {
          backgroundColor: '#ffffff',
          color: '#0a0a0a',
          borderBottom: '1px solid #e5e5e5',
        },
      },
    },
    MuiPaper: {
      defaultProps: {
        elevation: 0,
      },
      styleOverrides: {
        root: {
          border: '1px solid #e5e5e5',
          borderRadius: 12,
          boxShadow: '0 1px 2px rgba(10, 10, 10, 0.03)',
        },
      },
    },
    MuiTableCell: {
      styleOverrides: {
        root: {
          borderBottom: '1px solid #f2f2f2',
          paddingTop: 12,
          paddingBottom: 12,
        },
        head: {
          fontSize: 11,
          fontWeight: 600,
          textTransform: 'uppercase',
          letterSpacing: '0.04em',
          color: '#737373',
          backgroundColor: '#fafafa',
          borderBottom: '1px solid #e5e5e5',
        },
      },
    },
    MuiButton: {
      defaultProps: {
        disableElevation: true,
      },
    },
  },
});
