'use client';

import { Button, CircularProgress, Drawer, TextField, Typography } from '@mui/material';
import styles from '@/component/workspace-view/workspace-view.module.css';

interface SendEmailsDrawerProps {
  open: boolean;
  onClose: () => void;
  subject: string;
  onSubjectChange: (v: string) => void;
  bodyHtml: string;
  onBodyHtmlChange: (v: string) => void;
  dailyLimit: number;
  onDailyLimitChange: (v: number) => void;
  minDelay: number;
  onMinDelayChange: (v: number) => void;
  maxDelay: number;
  onMaxDelayChange: (v: number) => void;
  previewSubject: string;
  previewHtml: string;
  onRefreshPreview: () => void;
  onSaveTemplate: () => void;
  onStartSending: (e: React.FormEvent) => void;
  savingTemplate: boolean;
  sending: boolean;
}

export function SendEmailsDrawer({
  open,
  onClose,
  subject,
  onSubjectChange,
  bodyHtml,
  onBodyHtmlChange,
  dailyLimit,
  onDailyLimitChange,
  minDelay,
  onMinDelayChange,
  maxDelay,
  onMaxDelayChange,
  previewSubject,
  previewHtml,
  onRefreshPreview,
  onSaveTemplate,
  onStartSending,
  savingTemplate,
  sending,
}: SendEmailsDrawerProps) {
  const subjectError = !subject.trim() ? 'Subject cannot be empty.' : '';
  const bodyError = bodyHtml.trim().length < 10 ? 'Email body must be at least 10 characters.' : '';
  const dailyLimitError = dailyLimit < 1 || dailyLimit > 1000 ? 'Must be between 1 and 1000.' : '';
  const minDelayError = minDelay < 35 ? 'Minimum 35s required.' : '';
  const maxDelayError = maxDelay < Math.max(35, minDelay) ? 'Must be >= min delay.' : '';
  const hasValidationError = Boolean(subjectError || bodyError || dailyLimitError || minDelayError || maxDelayError);

  return (
    <Drawer anchor="right" open={open} onClose={onClose}>
      <div className={styles.drawerBody}>
        <div>
          <div className={styles.drawerHeader}>
            <div>
              <Typography variant="subtitle1" className={styles.sectionTitle}>
                Send Emails One by One
              </Typography>
              <Typography variant="caption" color="text.secondary">
                Dispatches safely with 35–75s human-like delays and auto-pause on bounces.
              </Typography>
            </div>
            <Button size="small" color="inherit" onClick={onClose}>
              Close
            </Button>
          </div>

          <form id="send-emails-form" onSubmit={onStartSending} className={styles.drawerForm}>
            <TextField
              label="Subject"
              size="small"
              value={subject}
              onChange={(e) => onSubjectChange(e.target.value)}
              error={Boolean(subjectError)}
              helperText={subjectError}
              fullWidth
            />
            <TextField
              label="Email Body (HTML)"
              multiline
              rows={7}
              size="small"
              value={bodyHtml}
              onChange={(e) => onBodyHtmlChange(e.target.value)}
              error={Boolean(bodyError)}
              helperText={bodyError || 'Placeholders: {{ company_name }}, {{ role_title }}, {{ city }}, {{ sender_name }}'}
              fullWidth
            />

            <div className={styles.gridThree}>
              <TextField
                label="Daily limit (max 1000)"
                type="number"
                size="small"
                slotProps={{ htmlInput: { min: 1, max: 1000 } }}
                value={dailyLimit}
                onChange={(e) => onDailyLimitChange(Number(e.target.value))}
                error={Boolean(dailyLimitError)}
                helperText={dailyLimitError}
              />
              <TextField
                label="Min delay (35s+)"
                type="number"
                size="small"
                slotProps={{ htmlInput: { min: 35 } }}
                value={minDelay}
                onChange={(e) => onMinDelayChange(Number(e.target.value))}
                error={Boolean(minDelayError)}
                helperText={minDelayError}
              />
              <TextField
                label="Max delay (s)"
                type="number"
                size="small"
                slotProps={{ htmlInput: { min: 35 } }}
                value={maxDelay}
                onChange={(e) => onMaxDelayChange(Number(e.target.value))}
                error={Boolean(maxDelayError)}
                helperText={maxDelayError}
              />
            </div>

            <div className={styles.previewBox}>
              <div className={styles.previewHeader}>
                <Typography variant="caption" color="text.secondary" className={styles.sectionLabel}>
                  PREVIEW
                </Typography>
                <Button size="small" onClick={onRefreshPreview}>
                  Refresh Preview
                </Button>
              </div>
              <div className={styles.previewSubject}>
                <strong>Subject:</strong> {previewSubject || '—'}
              </div>
              <div className={styles.previewHtml} dangerouslySetInnerHTML={{ __html: previewHtml }} />
            </div>
          </form>
        </div>

        <div className={styles.drawerFooter}>
          <Button
            variant="outlined"
            size="small"
            onClick={onSaveTemplate}
            disabled={savingTemplate || sending || hasValidationError}
            startIcon={savingTemplate ? <CircularProgress size={14} color="inherit" /> : undefined}
          >
            {savingTemplate ? 'Saving...' : 'Save Template'}
          </Button>
          <div className={styles.drawerFooterRight}>
            <Button size="small" color="inherit" onClick={onClose} disabled={sending}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="send-emails-form"
              variant="contained"
              size="small"
              disabled={sending || savingTemplate || hasValidationError}
              startIcon={sending ? <CircularProgress size={14} color="inherit" /> : undefined}
            >
              {sending ? 'Starting...' : 'Start Sending Emails'}
            </Button>
          </div>
        </div>
      </div>
    </Drawer>
  );
}
