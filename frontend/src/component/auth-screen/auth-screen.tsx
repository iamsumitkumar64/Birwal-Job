'use client';

import { useState } from 'react';
import { Alert, Button, Paper, TextField, Typography } from '@mui/material';
import { useSnackbar } from 'notistack';
import { api, setToken, User } from '@/service/api.service';
import styles from './auth-screen.module.css';

export function AuthScreen({ onSuccess }: { onSuccess: (user: User) => void }) {
  const { enqueueSnackbar } = useSnackbar();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res =
        mode === 'login'
          ? await api.login(email, password)
          : await api.register(email, password, fullName || undefined);
      setToken(res.access_token);
      enqueueSnackbar(mode === 'login' ? 'Signed in.' : 'Account created.', { variant: 'success' });
      onSuccess(res.user);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Authentication failed';
      setError(msg);
      enqueueSnackbar(msg, { variant: 'error' });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className={styles.page}>
      <Paper className={styles.card}>
        <div className={styles.brand}>TJob · outreach</div>
        <Typography variant="h6" className={styles.heading}>
          {mode === 'login' ? 'Sign in to your workspace' : 'Create your account'}
        </Typography>
        <Typography variant="body2" color="text.secondary" className={styles.subtitle}>
          Verified HR email discovery and direct outreach.
        </Typography>

        <form onSubmit={handleSubmit} className={styles.form}>
          {mode === 'register' && (
            <TextField
              label="Full name"
              size="small"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              fullWidth
            />
          )}
          <TextField
            label="Email"
            type="email"
            size="small"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            fullWidth
          />
          <TextField
            label="Password"
            type="password"
            size="small"
            required
            slotProps={{ htmlInput: { minLength: 6 } }}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            fullWidth
          />

          {error && <Alert severity="error">{error}</Alert>}

          <Button type="submit" variant="contained" disabled={loading} fullWidth>
            {loading ? 'Please wait...' : mode === 'login' ? 'Sign in' : 'Create account'}
          </Button>
        </form>

        <div className={styles.footer}>
          <Typography variant="caption" color="text.secondary">
            {mode === 'login' ? 'New here? ' : 'Already have an account? '}
          </Typography>
          <Button
            size="small"
            variant="text"
            onClick={() => setMode(mode === 'login' ? 'register' : 'login')}
          >
            {mode === 'login' ? 'Create an account' : 'Sign in'}
          </Button>
        </div>
      </Paper>
    </div>
  );
}
