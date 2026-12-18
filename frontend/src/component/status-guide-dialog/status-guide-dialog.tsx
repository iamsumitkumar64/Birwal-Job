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
import styles from '@/component/workspace-view/workspace-view.module.css';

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
    label: 'Waiting',
    color: 'info',
    description:
      'The auto-sender is active and waiting for the next scheduled batch (countdown shown in "Next Batch In").',
  },
  {
    label: 'Sending Now',
    color: 'success',
    description:
      'Actively searching for contacts or sending queued emails right now. Live updates appear automatically.',
  },
  {
    label: 'Paused',
    color: 'default',
    description:
      'The background auto-sender is currently offline or restarting.',
  },
  {
    label: 'Waiting to Send',
    color: 'warning',
    description:
      'Emails queued up to be sent in safe small batches with natural human-like gaps between each email.',
  },
  {
    label: 'Safety Pause',
    color: 'warning',
    description:
      'Automatic 15-minute safety pause triggered after repeated email errors to protect your Gmail account.',
  },
];

const CHECK_GUIDE: GuideItem[] = [
  {
    label: 'Verified ✓',
    color: 'success',
    description:
      'Confirmed that this exact email inbox exists and can receive messages. Best chance of delivery.',
  },
  {
    label: 'Valid Domain',
    color: 'default',
    description:
      'The company website has a valid email server and this email was found directly on a hiring page.',
  },
  {
    label: 'Accepts All',
    color: 'warning',
    description:
      'The company email server accepts messages for any address at its domain, so individual inboxes cannot be pre-checked.',
  },
  {
    label: 'Bounced',
    color: 'error',
    description:
      'Previously bounced back as undeliverable. Automatically blocked so we never email it again.',
  },
];

const MAIL_GUIDE: GuideItem[] = [
  {
    label: 'Ready to Send',
    color: 'default',
    description:
      'Verified contact ready for your email. Go to Write & Send to start sending.',
  },
  {
    label: 'Sending...',
    color: 'info',
    description:
      'Currently being sent from your connected Gmail account.',
  },
  {
    label: 'Sent',
    color: 'success',
    description:
      'Successfully delivered to the contact. Use "Check Bounces" later to catch any delayed bounce-backs.',
  },
  {
    label: 'Bounced',
    color: 'error',
    description:
      'Rejected by the recipient mail server. Blocked permanently so you never resend to it.',
  },
  {
    label: 'Failed',
    color: 'error',
    description:
      'Could not send after retries. Check Profile & Setup to make sure your Gmail App Password is valid.',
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
      <DialogTitle>What Do These Statuses Mean?</DialogTitle>
      <DialogContent dividers className={styles.guideContent}>
        <GuideSection title="BACKGROUND WORKER STATUS" items={CRON_GUIDE} />
        <Divider />
        <GuideSection title="EMAIL HEALTH CHECKS" items={CHECK_GUIDE} />
        <Divider />
        <GuideSection title="EMAIL DELIVERY STATUS" items={MAIL_GUIDE} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} variant="contained" size="small">
          Got it
        </Button>
      </DialogActions>
    </Dialog>
  );
}
