'use client';

import { Typography } from '@mui/material';
import { JobsStatusBar } from '@/components/WorkspaceView/JobsStatusBar';
import { useAppContext } from '@/components/AppShell';
import styles from './ActivityView.module.css';

const STATUS_TERMS = [
  {
    section: 'Cron & Queue',
    items: [
      { term: 'RUNNING', def: 'The outreach cron worker is actively processing a batch of emails right now.' },
      { term: 'IDLE', def: 'Cron worker completed its last tick and is waiting for the next scheduled interval.' },
      { term: 'OFFLINE', def: 'No heartbeat received. Worker may be starting up or crashed — check Docker logs.' },
      { term: 'In Queue', def: 'Emails lined up and ready to be sent on the next cron tick.' },
      { term: 'Sending Now', def: 'Emails currently locked by an active cron worker tick (in-flight).' },
      { term: 'Cooldown', def: 'Safety pause after a bounce spike or error. Prevents mass failures.' },
    ],
  },
  {
    section: 'Email Check',
    items: [
      { term: 'Valid ✓', def: 'The email passed SMTP verification — mailbox confirmed to exist.' },
      { term: 'Catch-all', def: "Domain accepts all emails. Can't verify individual mailbox, but we still try." },
      { term: 'Unknown', def: 'Server timed out or refused to answer during verification. Treat as uncertain.' },
      { term: 'Invalid', def: 'SMTP rejected the address — mailbox does not exist. Will not be emailed.' },
      { term: 'Unverified', def: 'Email found but not yet checked against SMTP. Will be verified before sending.' },
    ],
  },
  {
    section: 'Mail Delivery',
    items: [
      { term: 'Ready', def: 'Email discovered and verified, sitting in inbox queue waiting to be scheduled.' },
      { term: 'Queued', def: 'Added to outreach send queue — will be picked up on the next cron tick.' },
      { term: 'Sent', def: "Email was delivered to the recipient's mail server successfully." },
      { term: 'Bounced', def: 'Email was rejected after delivery (hard bounce). Will not be retried.' },
      { term: 'Failed', def: 'Sending failed due to SMTP or network error. May be retried automatically.' },
      { term: 'Blocked', def: 'Manually suppressed by you. No emails will ever be sent to this address.' },
      { term: 'Cancelled', def: 'Removed from queue by using the Clear Queue action.' },
    ],
  },
];

export function ActivityView() {
  const { crawlerRunning, outreachStatus, cancellingQueue, stoppingSearch, handleClearQueue, handleStopSearch } =
    useAppContext();

  return (
    <div className={styles.root}>
      <Typography variant="h6" sx={{ mb: 1, fontWeight: 700 }}>
        Activity &amp; Queue
      </Typography>

      <JobsStatusBar
        crawlerRunning={crawlerRunning}
        outreachStatus={outreachStatus}
        cancellingQueue={cancellingQueue}
        stoppingSearch={stoppingSearch}
        onClearQueue={handleClearQueue}
        onStopSearch={handleStopSearch}
      />

      <Typography variant="subtitle2" color="text.secondary" sx={{ mt: 2, mb: 1, textTransform: 'uppercase', letterSpacing: '0.08em', fontSize: '0.7rem' }}>
        Status &amp; Terms Reference
      </Typography>
      <div className={styles.termsGrid}>
        {STATUS_TERMS.map(group => (
          <div key={group.section} className={styles.termGroup}>
            <Typography variant="caption" sx={{ display: 'block', mb: 1, fontWeight: 700, color: '#374151', textTransform: 'uppercase', letterSpacing: '0.07em' }}>
              {group.section}
            </Typography>
            <div className={styles.termList}>
              {group.items.map(item => (
                <div key={item.term} className={styles.termItem}>
                  <code className={styles.termCode}>{item.term}</code>
                  <span className={styles.termDef}>{item.def}</span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
