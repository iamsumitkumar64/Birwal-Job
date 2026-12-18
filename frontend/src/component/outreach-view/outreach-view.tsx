'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Alert, Button, CircularProgress, Divider, Paper,
  TextField, Typography,
} from '@mui/material';
import PreviewIcon from '@mui/icons-material/PreviewOutlined';
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome';
import SendIcon from '@mui/icons-material/Send';
import SaveIcon from '@mui/icons-material/Save';
import { api, EmailTemplate } from '@/service/api.service';
import { useAppContext } from '@/component/app-shell';
import { useSnackbar } from 'notistack';
import styles from './outreach-view.module.css';

export function OutreachView() {
  const { user, setUser, refreshOutreachStatus } = useAppContext();
  const { enqueueSnackbar } = useSnackbar();
  const router = useRouter();

  const [subject, setSubject] = useState('');
  const [body, setBody] = useState('');
  const [templateId, setTemplateId] = useState<string | null>(null);

  const [dailyLimit, setDailyLimit] = useState(String(user?.daily_limit ?? 250));
  const [minDelay, setMinDelay] = useState(String(user?.min_delay_seconds ?? 35));
  const [maxDelay, setMaxDelay] = useState(String(user?.max_delay_seconds ?? 75));

  useEffect(() => {
    if (user?.daily_limit != null) setDailyLimit(String(user.daily_limit));
    if (user?.min_delay_seconds != null) setMinDelay(String(user.min_delay_seconds));
    if (user?.max_delay_seconds != null) setMaxDelay(String(user.max_delay_seconds));
  }, [user?.daily_limit, user?.min_delay_seconds, user?.max_delay_seconds]);

  const [previewHtml, setPreviewHtml] = useState<string | null>(null);
  const [previewSubject, setPreviewSubject] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [tailoring, setTailoring] = useState(false);

  const [saving, setSaving] = useState(false);
  const [sending, setSending] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const dailyNum = parseInt(dailyLimit, 10);
  const minNum = parseInt(minDelay, 10);
  const maxNum = parseInt(maxDelay, 10);

  const subjectError = subject.trim() === '' ? 'Subject is required' : '';
  const bodyError = body.trim() === '' ? 'Email body is required' : '';
  const dailyLimitError = isNaN(dailyNum) || dailyNum < 1 || dailyNum > 1000 ? 'Must be 1–1000' : '';
  const minDelayError = isNaN(minNum) || minNum < 35 ? 'Min 35 seconds' : '';
  const maxDelayError = isNaN(maxNum) || maxNum < Math.max(35, isNaN(minNum) ? 35 : minNum) ? `Must be >= ${Math.max(35, isNaN(minNum) ? 35 : minNum)}s` : '';
  const hasErrors = Boolean(subjectError || bodyError || dailyLimitError || minDelayError || maxDelayError);

  useEffect(() => {
    setLoading(true);
    api.listTemplates()
      .then(res => {
        const tpl: EmailTemplate | undefined = res.templates.find(t => t.is_default) ?? res.templates[0];
        if (tpl) {
          setSubject(tpl.subject_template);
          setBody(tpl.body_html);
          setTemplateId(tpl.id);
        }
      })
      .catch(err => setLoadError(err instanceof Error ? err.message : 'Failed to load template'))
      .finally(() => setLoading(false));
  }, []);

  async function handlePreview() {
    setPreviewing(true);
    try {
      const res = await api.previewEmail({
        custom_subject: subject,
        custom_body_html: body,
        company_name: 'Acme Corp',
        role_title: user?.discovery_roles?.split(',')[0]?.trim() ?? 'Software Engineer',
        city: user?.discovery_cities?.split(',')[0]?.trim() ?? 'Bangalore',
      });
      setPreviewHtml(res.html);
      setPreviewSubject(res.subject);
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Preview failed', { variant: 'error' });
    } finally {
      setPreviewing(false);
    }
  }

  async function handleTailorWithRag() {
    setTailoring(true);
    try {
      const res = await api.tailorEmail({
        company_name: 'Target Company',
        role_title: user?.discovery_roles?.split(',')[0]?.trim() ?? 'Full Stack / AI Engineer',
        city: user?.discovery_cities?.split(',')[0]?.trim() ?? 'Bengaluru',
        current_body_html: body,
      });
      setBody(res.body_html);
      enqueueSnackbar(`Personalized using ${res.chunks_used} sections from your resume.`, { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Resume personalization failed', { variant: 'error' });
    } finally {
      setTailoring(false);
    }
  }

  async function handleSave() {
    if (hasErrors) return;
    setSaving(true);
    try {
      if (templateId) {
        await api.updateTemplate(templateId, { subject_template: subject, body_html: body, is_default: true });
      } else {
        const tpl = await api.createTemplate({ name: 'Default', subject_template: subject, body_html: body, is_default: true });
        setTemplateId(tpl.id);
      }
      const updatedUser = await api.updateProfile({
        daily_limit: dailyNum,
        min_delay_seconds: minNum,
        max_delay_seconds: maxNum,
      });
      setUser(updatedUser);
      refreshOutreachStatus();
      enqueueSnackbar('Template and limits saved.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Save failed', { variant: 'error' });
    } finally {
      setSaving(false);
    }
  }

  async function handleSend() {
    if (hasErrors) return;
    setSending(true);
    try {
      if (templateId) {
        await api.updateTemplate(templateId, { subject_template: subject, body_html: body, is_default: true });
      } else {
        const tpl = await api.createTemplate({ name: 'Default', subject_template: subject, body_html: body, is_default: true });
        setTemplateId(tpl.id);
      }
      const updatedUser = await api.updateProfile({
        daily_limit: dailyNum,
        min_delay_seconds: minNum,
        max_delay_seconds: maxNum,
      });
      setUser(updatedUser);
      refreshOutreachStatus();
      await api.sendOutreach({
        custom_subject: subject,
        custom_body_html: body,
        daily_limit: dailyNum,
        min_delay_seconds: minNum,
        max_delay_seconds: maxNum,
      });
      enqueueSnackbar('Sending started! Emails will go out gradually.', { variant: 'success' });
      router.push('/activity');
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to start outreach', { variant: 'error' });
    } finally {
      setSending(false);
    }
  }

  if (loading) {
    return (
      <div className={styles.loadingCenter}>
        <CircularProgress size={28} />
      </div>
    );
  }

  return (
    <div className={styles.root}>
      {loadError && <Alert severity="error">{loadError}</Alert>}

      <div className={styles.columns}>
        <div className={styles.composer}>
          <Paper elevation={0} className={styles.card}>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }} gutterBottom>Email Template</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ mb: 2, display: 'block' }}>
              Use <code>{'{{company_name}}'}</code>, <code>{'{{role_title}}'}</code>, <code>{'{{city}}'}</code>, <code>{'{{full_name}}'}</code> as placeholders.
            </Typography>

            <TextField
              label="Subject line"
              fullWidth
              size="small"
              value={subject}
              onChange={e => setSubject(e.target.value)}
              error={Boolean(subjectError) && subject !== ''}
              helperText={subjectError || ' '}
              sx={{ mb: 2 }}
            />
            <TextField
              label="Email body (HTML or plain text)"
              fullWidth
              multiline
              rows={14}
              size="small"
              value={body}
              onChange={e => setBody(e.target.value)}
              error={Boolean(bodyError) && body !== ''}
              helperText={bodyError || ' '}
              slotProps={{ htmlInput: { style: { fontFamily: 'monospace', fontSize: '0.8rem' } } }}
            />

            <div className={styles.composerActions}>
              <Button
                variant="outlined"
                size="small"
                startIcon={previewing ? <CircularProgress size={14} color="inherit" /> : <PreviewIcon />}
                onClick={handlePreview}
                disabled={previewing || Boolean(subjectError) || Boolean(bodyError)}
              >
                {previewing ? 'Generating…' : 'Preview Email'}
              </Button>
              <Button
                variant="outlined"
                size="small"
                color="secondary"
                startIcon={tailoring ? <CircularProgress size={14} color="inherit" /> : <AutoAwesomeIcon />}
                onClick={handleTailorWithRag}
                disabled={tailoring}
              >
                {tailoring ? 'Personalizing…' : 'Personalize with My Resume'}
              </Button>
              <Button
                variant="outlined"
                size="small"
                startIcon={saving ? <CircularProgress size={14} color="inherit" /> : <SaveIcon />}
                onClick={handleSave}
                disabled={saving || hasErrors}
              >
                {saving ? 'Saving…' : 'Save Template'}
              </Button>
            </div>
          </Paper>

          <Paper elevation={0} className={styles.card}>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }} gutterBottom>Daily Sending Limits &amp; Pace</Typography>
            <div className={styles.configGrid}>
              <TextField
                label="Daily limit"
                size="small"
                type="number"
                value={dailyLimit}
                onChange={e => setDailyLimit(e.target.value)}
                error={Boolean(dailyLimitError)}
                helperText={dailyLimitError || 'Max emails per day'}
                slotProps={{ htmlInput: { min: 1, max: 1000 } }}
              />
              <TextField
                label="Min delay (s)"
                size="small"
                type="number"
                value={minDelay}
                onChange={e => setMinDelay(e.target.value)}
                error={Boolean(minDelayError)}
                helperText={minDelayError || 'Min seconds between sends'}
                slotProps={{ htmlInput: { min: 35 } }}
              />
              <TextField
                label="Max delay (s)"
                size="small"
                type="number"
                value={maxDelay}
                onChange={e => setMaxDelay(e.target.value)}
                error={Boolean(maxDelayError)}
                helperText={maxDelayError || 'Max seconds between sends'}
              />
            </div>

            <Divider sx={{ my: 2 }} />

            <Button
              variant="contained"
              fullWidth
              size="large"
              startIcon={sending ? <CircularProgress size={16} color="inherit" /> : <SendIcon />}
              onClick={handleSend}
              disabled={sending || hasErrors}
            >
              {sending ? 'Starting…' : 'Start Sending Emails'}
            </Button>
          </Paper>
        </div>

        <div className={styles.preview}>
          <Paper elevation={0} className={styles.card} sx={{ height: '100%' }}>
            <Typography variant="subtitle1" sx={{ fontWeight: 600 }} gutterBottom>Email Preview</Typography>
            {previewHtml ? (
              <>
                {previewSubject && (
                  <Typography variant="body2" sx={{ mb: 1.5, color: 'text.secondary' }}>
                    <strong>Subject:</strong> {previewSubject}
                  </Typography>
                )}
                <div className={styles.previewFrame}>
                  <iframe
                    srcDoc={previewHtml}
                    title="Email Preview"
                    sandbox="allow-same-origin"
                    style={{ width: '100%', height: '100%', border: 'none', borderRadius: 6 }}
                  />
                </div>
              </>
            ) : (
              <div className={styles.previewEmpty}>
                <PreviewIcon sx={{ fontSize: 48, color: '#d1d5db', mb: 1 }} />
                <Typography color="text.secondary" variant="body2">
                  Click <strong>Preview Email</strong> to see how your email will look.
                </Typography>
              </div>
            )}
          </Paper>
        </div>
      </div>
    </div>
  );
}
