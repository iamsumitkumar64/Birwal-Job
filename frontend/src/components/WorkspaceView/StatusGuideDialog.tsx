'use client';

import {
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  Typography,
} from '@mui/material';
import styles from './WorkspaceView.module.css';

interface StatusGuideDialogProps {
  open: boolean;
  onClose: () => void;
}

interface GuideItem {
  label: string;
  color: 'default' | 'success' | 'warning' | 'error' | 'info' | 'primary';
  description: string;
}

const CRON_GUIDE: GuideItem[] = [
  {
    label: 'Idle',
    color: 'info',
    description:
      'The background worker is awake and waiting for the next scheduled cycle (countdown shown in "Next Cron").',
  },
  {
    label: 'Running',
    color: 'success',
    description:
      'Actively searching job portals or dispatching queued emails right now. Live updates stream automatically.',
  },
  {
    label: 'Offline',
    color: 'default',
    description:
      'No heartbeat received recently from the background cron worker container.',
  },
  {
    label: 'In Queue',
    color: 'warning',
    description:
      'Emails waiting to be sent in safe batches (e.g. 2 emails per cycle with 35–75s human-like delays).',
  },
  {
    label: 'Cooldown',
    color: 'warning',
    description:
      'Automatic 2-hour safety pause triggered after 3 consecutive SMTP failures to protect your Gmail reputation.',
  },
];

const CHECK_GUIDE: GuideItem[] = [
  {
    label: 'SMTP Verified',
    color: 'success',
    description:
      'Mail server confirmed this exact mailbox exists and accepts messages. Highest deliverability.',
  },
  {
    label: 'MX Verified',
    color: 'default',
    description:
      'Domain has valid mail servers (MX records) and the email was found directly on a hiring page.',
  },
  {
    label: 'Catch-All',
    color: 'warning',
    description:
      'Company mail server accepts all addresses at this domain, so individual mailbox existence cannot be pre-confirmed.',
  },
  {
    label: 'Bounced',
    color: 'error',
    description:
      'Previously returned a delivery failure (DSN) in your Gmail inbox. Automatically blocked from future sends.',
  },
];

const MAIL_GUIDE: GuideItem[] = [
  {
    label: 'Ready',
    color: 'default',
    description:
      'Verified lead ready for outreach. Click "Send Emails" to queue it.',
  },
  {
    label: 'Sending...',
    color: 'info',
    description:
      'Currently claimed by the outreach worker and being dispatched via your Gmail SMTP.',
  },
  {
    label: 'Sent',
    color: 'success',
    description:
      'Successfully delivered to the HR mailbox. Use "Check Bounces" later to detect any delayed bounce-backs.',
  },
  {
    label: 'Bounced',
    color: 'error',
    description:
      'Rejected by the recipient mail server. Suppressed permanently so you never resend to it.',
  },
  {
    label: 'Failed',
    color: 'error',
    description:
      'SMTP send failed after retries (or temporary error). Check Settings if Gmail App Password expired.',
  },
];

function GuideSection({ title, items }: { title: string; items: GuideItem[] }) {
  return (
    <div className={styles.guideSection}>
      <Typography variant="caption" color="text.secondary" className={styles.sectionLabel}>
        {title}
      </Typography>
      <div className={styles.guideList}>
        {items.map((item) => (
          <div key={item.label} className={styles.guideRow}>
            <div className={styles.guideChipCol}>
              <Chip size="small" variant="outlined" color={item.color} label={item.label} />
            </div>
            <Typography variant="body2" color="text.secondary">
              {item.description}
            </Typography>
          </div>
        ))}
      </div>
    </div>
  );
}

export function StatusGuideDialog({ open, onClose }: StatusGuideDialogProps) {
  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Status &amp; Terms Guide</DialogTitle>
      <DialogContent dividers className={styles.guideContent}>
        <GuideSection title="CRON & QUEUE STATES" items={CRON_GUIDE} />
        <Divider />
        <GuideSection title="EMAIL CHECK (VERIFICATION)" items={CHECK_GUIDE} />
        <Divider />
        <GuideSection title="MAIL DELIVERY STATUS" items={MAIL_GUIDE} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} variant="contained" size="small">
          Got it
        </Button>
      </DialogActions>
    </Dialog>
  );
}
