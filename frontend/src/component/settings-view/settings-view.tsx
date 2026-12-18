'use client';

import { useEffect, useState } from 'react';
import { Button, Chip, CircularProgress, IconButton, InputAdornment, LinearProgress, Paper, TextField, Typography } from '@mui/material';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import VisibilityOutlinedIcon from '@mui/icons-material/VisibilityOutlined';
import VisibilityOffOutlinedIcon from '@mui/icons-material/VisibilityOffOutlined';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import { useSnackbar } from 'notistack';
import { api, getToken } from '@/service/api.service';
import { useAppContext } from '@/component/app-shell';
import { ChipInput } from '@/component/chip-input';
import styles from './settings-view.module.css';

function parsePortals(val?: string | null): string[] {
  const raw = val ?? 'getclera.com, wellfound.com, naukri.com';
  return raw.split(',').map((s) => s.trim()).filter(Boolean);
}

function isValidHttpUrl(v: string): boolean {
  if (!v.trim()) return true;
  return /^https?:\/\/.+/i.test(v.trim());
}

function isValidEmail(v: string): boolean {
  if (!v.trim()) return true;
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim());
}

export function SettingsView() {
  const { user, setUser, refreshOutreachStatus } = useAppContext();
  const { enqueueSnackbar } = useSnackbar();
  const [fullName, setFullName] = useState(user?.full_name || '');
  const [phone, setPhone] = useState(user?.phone || '');
  const [portfolioUrl, setPortfolioUrl] = useState(user?.portfolio_url || '');
  const [githubUrl, setGithubUrl] = useState(user?.github_url || '');
  const [linkedinUrl, setLinkedinUrl] = useState(user?.linkedin_url || '');
  const [smtpEmail, setSmtpEmail] = useState(user?.smtp_email || '');
  const [smtpPassword, setSmtpPassword] = useState('');
  const [showSmtpPassword, setShowSmtpPassword] = useState(false);
  const [jobPortals, setJobPortals] = useState<string[]>(() => parsePortals(user?.job_portals));
  const [saving, setSaving] = useState(false);
  const [resumeState, setResumeState] = useState<'idle' | 'uploading' | 'completed' | 'failed'>('idle');
  const [resumeError, setResumeError] = useState<string | null>(null);
  const [downloadingResume, setDownloadingResume] = useState(false);
  const [ragChunks, setRagChunks] = useState<number | null>(null);
  const [reindexing, setReindexing] = useState(false);

  useEffect(() => {
    api.resumeRagStatus()
      .then((s) => setRagChunks(s.chunks_count))
      .catch(() => {});
    if (user?.has_smtp_password) {
      api.getSmtpPassword()
        .then((res) => {
          if (res.smtp_password) setSmtpPassword(res.smtp_password);
        })
        .catch(() => {});
    }
  }, [user?.has_smtp_password]);

  const portfolioError = !isValidHttpUrl(portfolioUrl) ? 'Must start with http:// or https://' : '';
  const githubError = !isValidHttpUrl(githubUrl) ? 'Must start with http:// or https://' : '';
  const linkedinError = !isValidHttpUrl(linkedinUrl) ? 'Must start with http:// or https://' : '';
  const smtpEmailError = !isValidEmail(smtpEmail) ? 'Enter a valid email address.' : '';
  const normalizedSmtpPassword = smtpPassword.replace(/\s+/g, '');
  const smtpPasswordError =
    normalizedSmtpPassword.length > 0 && normalizedSmtpPassword.length !== 16
      ? 'Gmail App Password must be 16 characters (spaces ignored).'
      : '';
  const hasValidationError = Boolean(
    portfolioError || githubError || linkedinError || smtpEmailError || smtpPasswordError
  );

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (hasValidationError) return;
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        full_name: fullName,
        phone,
        portfolio_url: portfolioUrl,
        github_url: githubUrl,
        linkedin_url: linkedinUrl,
        smtp_email: smtpEmail,
        job_portals: jobPortals.join(', '),
      };
      if (smtpPassword.trim()) payload.smtp_password = smtpPassword.trim();
      const updated = await api.updateProfile(payload);
      setUser(updated);
      refreshOutreachStatus();
      enqueueSnackbar('Settings saved securely.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to save settings', { variant: 'error' });
    } finally {
      setSaving(false);
    }
  }

  async function handleResumeUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setResumeState('uploading');
    setResumeError(null);
    try {
      const updated = await api.uploadResume(file);
      setUser(updated);
      setResumeState('completed');
      api.resumeRagStatus().then((s) => setRagChunks(s.chunks_count)).catch(() => {});
      enqueueSnackbar(`Uploaded resume: ${updated.resume_filename}`, { variant: 'success' });
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Resume upload failed';
      setResumeState('failed');
      setResumeError(msg);
      enqueueSnackbar(msg, { variant: 'error' });
    } finally {
      e.target.value = '';
    }
  }

  async function handlePreviewResume() {
    setDownloadingResume(true);
    try {
      const token = getToken();
      const res = await fetch(api.resumeDownloadUrl(), {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        enqueueSnackbar('Could not load uploaded resume PDF.', { variant: 'error' });
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      window.open(url, '_blank', 'noopener,noreferrer');
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to open resume', { variant: 'error' });
    } finally {
      setDownloadingResume(false);
    }
  }

  return (
    <div className={styles.root}>
      <div className={styles.header}>
        <Typography variant="h6" className={styles.title}>
          Profile &amp; Setup
        </Typography>
        <Typography variant="body2" color="text.secondary">
          Manage your resume, profile links, encrypted Gmail App Password, and preferred job portals.
        </Typography>
      </div>

      <Paper className={styles.resumeCard}>
        <div className={styles.resumeTop}>
          <div className={styles.resumeInfo}>
            <Typography variant="subtitle2" className={styles.title}>
              PDF Resume
            </Typography>
            <div className={styles.resumeMeta}>
              <Typography variant="caption" color="text.secondary">
                {user?.resume_filename ? `Active file: ${user.resume_filename}` : 'No resume uploaded yet (.pdf only)'}
              </Typography>
              {resumeState === 'completed' && (
                <Chip size="small" color="success" variant="outlined" label="Uploaded" />
              )}
              {resumeState === 'failed' && (
                <Chip size="small" color="error" variant="outlined" label="Upload Failed" />
              )}
              {ragChunks !== null && (
                <Chip
                  size="small"
                  color={ragChunks > 0 ? 'primary' : 'default'}
                  variant="outlined"
                  label={ragChunks > 0 ? `Resume Ready for AI (${ragChunks} sections)` : 'AI Resume: Not Ready'}
                />
              )}
            </div>
            {resumeError && (
              <Typography variant="caption" color="error">
                {resumeError}
              </Typography>
            )}
          </div>
          <div className={styles.resumeActions}>
            {user?.resume_filename && (
              <>
                <Button
                  variant="outlined"
                  size="small"
                  color="secondary"
                  disabled={reindexing}
                  startIcon={reindexing ? <CircularProgress size={14} color="inherit" /> : <AutoAwesomeIcon />}
                  onClick={async () => {
                    setReindexing(true);
                    try {
                      const res = await api.reindexResume();
                      setRagChunks(res.chunks_count);
                      enqueueSnackbar(`Refreshed ${res.chunks_count} resume sections for AI personalization.`, { variant: 'success' });
                    } catch (err) {
                      enqueueSnackbar(err instanceof Error ? err.message : 'Refresh failed', { variant: 'error' });
                    } finally {
                      setReindexing(false);
                    }
                  }}
                >
                  {reindexing ? 'Refreshing...' : 'Refresh AI Resume'}
                </Button>
                <Button
                  variant="outlined"
                  size="small"
                  color="inherit"
                  disabled={downloadingResume}
                  startIcon={
                    downloadingResume ? <CircularProgress size={14} color="inherit" /> : <VisibilityOutlinedIcon />
                  }
                  onClick={handlePreviewResume}
                >
                  {downloadingResume ? 'Opening...' : 'Preview PDF'}
                </Button>
              </>
            )}
            <Button
              component="label"
              variant="outlined"
              size="small"
              disabled={resumeState === 'uploading'}
              startIcon={
                resumeState === 'uploading' ? <CircularProgress size={14} color="inherit" /> : <UploadFileIcon />
              }
            >
              {resumeState === 'uploading' ? 'Uploading...' : 'Upload PDF'}
              <input
                type="file"
                accept="application/pdf,.pdf"
                disabled={resumeState === 'uploading'}
                onChange={handleResumeUpload}
                className={styles.hiddenInput}
              />
            </Button>
          </div>
        </div>
        {resumeState === 'uploading' && <LinearProgress />}
      </Paper>

      <Paper component="form" onSubmit={handleSave} className={styles.formCard}>
        <Typography variant="subtitle2" className={styles.title}>
          Candidate Profile &amp; Gmail Connection
        </Typography>

        <div className={styles.gridTwo}>
          <TextField label="Full name" size="small" value={fullName} onChange={(e) => setFullName(e.target.value)} />
          <TextField label="Phone" size="small" value={phone} onChange={(e) => setPhone(e.target.value)} />
          <TextField
            label="Portfolio URL"
            type="url"
            size="small"
            value={portfolioUrl}
            onChange={(e) => setPortfolioUrl(e.target.value)}
            error={Boolean(portfolioError)}
            helperText={portfolioError}
          />
          <TextField
            label="GitHub URL"
            type="url"
            size="small"
            value={githubUrl}
            onChange={(e) => setGithubUrl(e.target.value)}
            error={Boolean(githubError)}
            helperText={githubError}
          />
        </div>

        <TextField
          label="LinkedIn URL"
          type="url"
          size="small"
          value={linkedinUrl}
          onChange={(e) => setLinkedinUrl(e.target.value)}
          error={Boolean(linkedinError)}
          helperText={linkedinError}
          fullWidth
        />

        <div className={`${styles.sectionDivider} ${styles.gridTwo}`}>
          <TextField
            label="Gmail address"
            type="email"
            size="small"
            value={smtpEmail}
            onChange={(e) => setSmtpEmail(e.target.value)}
            error={Boolean(smtpEmailError)}
            helperText={smtpEmailError}
            placeholder="you@gmail.com"
          />
          <TextField
            label={user?.has_smtp_password ? 'Gmail App Password (saved & encrypted)' : 'Gmail App Password'}
            type={showSmtpPassword ? 'text' : 'password'}
            size="small"
            autoComplete="new-password"
            value={smtpPassword}
            onChange={(e) => setSmtpPassword(e.target.value)}
            error={Boolean(smtpPasswordError)}
            helperText={smtpPasswordError || '16-character Google App Password'}
            placeholder={user?.has_smtp_password ? '•••••••••••• (leave blank to keep)' : '16-character App Password'}
            slotProps={{
              input: {
                endAdornment: (
                  <InputAdornment position="end">
                    <IconButton
                      size="small"
                      aria-label={showSmtpPassword ? 'Hide password' : 'Show password'}
                      onClick={() => setShowSmtpPassword((prev) => !prev)}
                      edge="end"
                    >
                      {showSmtpPassword ? <VisibilityOffOutlinedIcon fontSize="small" /> : <VisibilityOutlinedIcon fontSize="small" />}
                    </IconButton>
                  </InputAdornment>
                ),
              },
            }}
          />
        </div>

        <div className={styles.sectionDivider}>
          <ChipInput
            label="Preferred Job Portals (for faster search)"
            value={jobPortals}
            onChange={setJobPortals}
            placeholder="getclera.com, wellfound.com, naukri.com"
            helperText="Job portal domains searched first during lead discovery. Press Enter or comma to add."
            suggestions={['getclera.com', 'wellfound.com', 'naukri.com', 'linkedin.com', 'instahyre.com']}
          />
        </div>

        <div className={styles.actions}>
          <Button
            type="submit"
            variant="contained"
            disabled={saving || hasValidationError}
            startIcon={saving ? <CircularProgress size={14} color="inherit" /> : undefined}
          >
            {saving ? 'Saving...' : 'Save Settings'}
          </Button>
        </div>
      </Paper>
    </div>
  );
}
