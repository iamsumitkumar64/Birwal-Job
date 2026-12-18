'use client';

import { useEffect, useState } from 'react';
import { useAppContext } from '@/component/app-shell';
import {
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Paper,
  Tooltip,
  Typography,
} from '@mui/material';
import ClearAllIcon from '@mui/icons-material/ClearAll';
import StopCircleOutlinedIcon from '@mui/icons-material/StopCircleOutlined';
import ScheduleIcon from '@mui/icons-material/Schedule';
import HourglassEmptyIcon from '@mui/icons-material/HourglassEmpty';
import HelpOutlineIcon from '@mui/icons-material/HelpCenterOutlined';
import { OutreachStatus } from '@/service/api.service';
import { StatusGuideDialog } from '@/component/status-guide-dialog';
import styles from '@/component/workspace-view/workspace-view.module.css';

interface JobsStatusBarProps {
  crawlerRunning: boolean;
  outreachStatus: OutreachStatus | null;
  cancellingQueue: boolean;
  stoppingSearch: boolean;
  onClearQueue: () => void;
  onStopSearch: () => void;
}

function formatDuration(totalSeconds: number | null | undefined): string {
  if (totalSeconds == null || Number.isNaN(totalSeconds)) return '—';
  const sec = Math.max(0, Math.floor(totalSeconds));
  if (sec < 60) return `${sec}s`;
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  if (mins < 60) return rem > 0 ? `${mins}m ${rem}s` : `${mins}m`;
  const hrs = Math.floor(mins / 60);
  const remMins = mins % 60;
  return remMins > 0 ? `${hrs}h ${remMins}m` : `${hrs}h`;
}

function formatLocalTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function JobsStatusBar({
  crawlerRunning,
  outreachStatus,
  cancellingQueue,
  stoppingSearch,
  onClearQueue,
  onStopSearch,
}: JobsStatusBarProps) {
  const { user } = useAppContext();
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [confirmAction, setConfirmAction] = useState<'stop_search' | 'clear_queue' | null>(null);
  const [guideOpen, setGuideOpen] = useState(false);

  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const queuedCount = (outreachStatus?.pending || 0) + (outreachStatus?.pending_inbox || 0);
  const activeSending = outreachStatus?.locked || 0;
  const sentToday = outreachStatus?.daily_sent || 0;
  const dailyLimit = outreachStatus?.daily_limit ?? user?.daily_limit ?? null;
  const deadCount = outreachStatus?.dead || 0;
  const minDelay = outreachStatus?.min_delay_seconds ?? 35;
  const maxDelay = outreachStatus?.max_delay_seconds ?? 75;

  const cron = outreachStatus?.cron || null;
  const cronState = cron?.status || 'OFFLINE';
  const intervalSec = cron?.interval_seconds || 120;
  const batchPerTick = cron?.max_batch_per_tick || 2;

  const liveIdleSeconds =
    cronState === 'IDLE' && cron?.last_finished_at
      ? Math.max(0, Math.floor((nowMs - new Date(cron.last_finished_at).getTime()) / 1000))
      : cron?.idle_seconds ?? null;

  const liveNextRunSeconds =
    cronState === 'IDLE' && cron?.next_run_at
      ? Math.max(0, Math.floor((new Date(cron.next_run_at).getTime() - nowMs) / 1000))
      : cron?.next_run_in_seconds ?? null;

  const estQueueSeconds =
    queuedCount > 0 ? Math.ceil(queuedCount / Math.max(1, batchPerTick)) * intervalSec : 0;

  const cooldownActive =
    Boolean(outreachStatus?.cooldown_until) &&
    new Date(outreachStatus!.cooldown_until!).getTime() > nowMs;

  const cronChipColor =
    cronState === 'RUNNING' ? 'success' : cronState === 'IDLE' ? 'info' : 'default';
  const cronLabel =
    cronState === 'RUNNING'
      ? 'Auto-Sender: Sending Now'
      : cronState === 'IDLE'
        ? `Auto-Sender: Waiting (${formatDuration(liveIdleSeconds)})`
        : 'Auto-Sender: Paused';

  return (
    <Paper className={styles.jobsBar}>
      <div className={styles.jobsTopRow}>
        <div className={styles.jobsMetrics}>
          <Typography variant="caption" color="text.secondary" className={styles.sectionLabel}>
            LIVE BACKGROUND STATUS
          </Typography>
          <Chip
            size="small"
            variant="outlined"
            color={crawlerRunning ? 'success' : 'default'}
            label={crawlerRunning ? 'Email Search: Searching...' : 'Email Search: Ready'}
          />
          <Tooltip
            title={
              cron
                ? `Background sender checks every ${intervalSec}s`
                : 'Background auto-sender is currently paused or starting up'
            }
          >
            <Chip size="small" variant="outlined" color={cronChipColor} label={cronLabel} />
          </Tooltip>
          {cronState === 'IDLE' && cron?.next_run_at && (
            <Tooltip title={`Next email batch starts at ${formatLocalTime(cron.next_run_at)}`}>
              <Chip
                size="small"
                variant="outlined"
                color="primary"
                icon={<ScheduleIcon />}
                label={
                  liveNextRunSeconds === 0
                    ? 'Next Batch In: Starting...'
                    : `Next Batch In: ${formatDuration(liveNextRunSeconds)}`
                }
              />
            </Tooltip>
          )}
          <Chip
            size="small"
            variant="outlined"
            color={activeSending > 0 ? 'info' : 'default'}
            label={`Sending Right Now: ${activeSending}`}
          />
          <Chip
            size="small"
            variant="outlined"
            color={queuedCount > 0 ? 'warning' : 'default'}
            label={`Waiting to Send: ${queuedCount}`}
          />
          <Chip
            size="small"
            variant="outlined"
            label={dailyLimit !== null ? `Sent Today: ${sentToday} of ${dailyLimit}` : `Sent Today: ${sentToday}`}
          />
          {deadCount > 0 && (
            <Chip size="small" variant="outlined" color="error" label={`Failed: ${deadCount}`} />
          )}
          {cooldownActive && (
            <Tooltip title={outreachStatus?.circuit_breaker_reason || 'Safety pause active'}>
              <Chip
                size="small"
                color="warning"
                label={`Safety Pause until ${formatLocalTime(outreachStatus?.cooldown_until)}`}
              />
            </Tooltip>
          )}
        </div>

        <div className={styles.actionGroup}>
          {crawlerRunning && (
            <Button
              size="small"
              variant="outlined"
              color="error"
              startIcon={stoppingSearch ? <CircularProgress size={14} color="inherit" /> : <StopCircleOutlinedIcon />}
              disabled={stoppingSearch}
              onClick={() => setConfirmAction('stop_search')}
            >
              {stoppingSearch ? 'Stopping...' : 'Stop Search'}
            </Button>
          )}
          <Button
            size="small"
            variant="outlined"
            startIcon={cancellingQueue ? <CircularProgress size={14} color="inherit" /> : <ClearAllIcon />}
            disabled={cancellingQueue || queuedCount === 0}
            onClick={() => setConfirmAction('clear_queue')}
          >
            {cancellingQueue ? 'Cancelling...' : `Cancel Pending (${queuedCount})`}
          </Button>
          <Tooltip title="Learn what each status label means in plain English">
            <Button
              size="small"
              color="inherit"
              startIcon={<HelpOutlineIcon />}
              onClick={() => setGuideOpen(true)}
            >
              What Do These Mean?
            </Button>
          </Tooltip>
        </div>
      </div>

      <StatusGuideDialog open={guideOpen} onClose={() => setGuideOpen(false)} />

      <Dialog open={confirmAction !== null} onClose={() => setConfirmAction(null)} maxWidth="xs" fullWidth>
        <DialogTitle>
          {confirmAction === 'stop_search' ? 'Stop Email Search?' : 'Cancel Pending Emails?'}
        </DialogTitle>
        <DialogContent>
          <DialogContentText>
            {confirmAction === 'stop_search'
              ? 'This will stop searching right away. Any contacts already found will stay saved in your Contacts list.'
              : `This will cancel all ${queuedCount} email(s) waiting to be sent. Emails already sent cannot be recalled.`}
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmAction(null)} color="inherit">
            Keep Going
          </Button>
          <Button
            variant="contained"
            color={confirmAction === 'stop_search' ? 'error' : 'warning'}
            onClick={() => {
              const action = confirmAction;
              setConfirmAction(null);
              if (action === 'stop_search') onStopSearch();
              else if (action === 'clear_queue') onClearQueue();
            }}
          >
            {confirmAction === 'stop_search' ? 'Stop Search' : 'Cancel Pending'}
          </Button>
        </DialogActions>
      </Dialog>

      <div className={styles.cronMetaRow}>
        <Typography variant="caption" color="text.secondary" className={styles.cronMetaItem}>
          <HourglassEmptyIcon fontSize="inherit" />
          Sending Speed: <strong>{batchPerTick} emails every {formatDuration(intervalSec)}</strong>
        </Typography>
        <Typography variant="caption" color="text.secondary">
          Gap Between Emails: <strong>{minDelay}–{maxDelay}s</strong>
        </Typography>
        <Typography variant="caption" color="text.secondary">
          Last Checked:{' '}
          <strong>
            {cron?.last_finished_at
              ? `${formatLocalTime(cron.last_finished_at)} (${cron.last_sent_count} sent${cron.last_failed_count > 0 ? `, ${cron.last_failed_count} retry/fail` : ''})`
              : 'Waiting for first check'}
          </strong>
        </Typography>
        {queuedCount > 0 && (
          <Typography variant="caption" color="text.secondary">
            Est. Time to Finish: <strong>~{formatDuration(estQueueSeconds)}</strong>
          </Typography>
        )}
        {outreachStatus?.next_retry_at && (
          <Typography variant="caption" color="warning.main">
            Next Retry At: <strong>{formatLocalTime(outreachStatus.next_retry_at)}</strong>
          </Typography>
        )}
      </div>
    </Paper>
  );
}
