'use client';

import { Typography } from '@mui/material';
import { JobsStatusBar } from '@/components/WorkspaceView/JobsStatusBar';
import { useAppContext } from '@/components/AppShell';
import styles from './ActivityView.module.css';

const STATUS_TERMS = [
  {
    section: 'Auto-Sender & Queue',
    items: [
      { term: 'Sending Now', def: 'The auto-sender is actively sending a batch of emails right now.' },
      { term: 'Waiting', def: 'Auto-sender finished the last batch and is counting down to the next one.' },
      { term: 'Paused', def: 'Background auto-sender is currently offline or starting up.' },
      { term: 'Waiting to Send', def: 'Emails lined up and ready to be sent in the next batch.' },
      { term: 'Sending Right Now', def: 'Emails currently being delivered to the recipient mail server.' },
      { term: 'Safety Pause', def: 'Automatic 15-minute pause after repeated errors to protect your Gmail account.' },
    ],
  },
  {
    section: 'Email Health',
    items: [
      { term: 'Verified ✓', def: 'Email inbox was confirmed to exist and accept messages.' },
      { term: 'Accepts All', def: 'Company server accepts all addresses at this domain; we still try sending.' },
      { term: 'Valid Domain', def: 'Company website has a valid mail server and email was found on a hiring page.' },
      { term: 'Not Found', def: 'Mail server said this address does not exist. Will not be emailed.' },
      { term: 'Unchecked', def: 'Email found but not yet checked. Will be checked before sending.' },
    ],
  },
  {
    section: 'Delivery Status',
    items: [
      { term: 'Ready to Send', def: 'Contact found and verified, waiting for you to start sending.' },
      { term: 'Waiting in Line', def: 'Added to your sending list — will go out automatically in upcoming batches.' },
      { term: 'Sent', def: "Email was delivered to the recipient's inbox." },
      { term: 'Bounced', def: 'Email bounced back as undeliverable. Automatically blocked from future sends.' },
      { term: 'Failed', def: 'Sending failed due to an email server or network error. Check Profile & Setup if needed.' },
      { term: 'Blocked', def: 'Manually blocked by you. No emails will ever be sent to this address.' },
      { term: 'Cancelled', def: 'Removed from the waiting list using Cancel Pending.' },
    ],
  },
];

export function ActivityView() {
  const { crawlerRunning, outreachStatus, cancellingQueue, stoppingSearch, handleClearQueue, handleStopSearch } =
    useAppContext();

  return (
    <div className={styles.root}>
      <Typography variant="h6" sx={{ mb: 1, fontWeight: 700 }}>
        Sending Status &amp; Queue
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
        What These Labels Mean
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
