'use client';

import { useEffect, useState } from 'react';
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
import { OutreachStatus } from '@/lib/api';
import { StatusGuideDialog } from './StatusGuideDialog';
import styles from './WorkspaceView.module.css';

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
  const dailyLimit = outreachStatus?.daily_limit || 100;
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
      ? 'Outreach Cron: Running'
      : cronState === 'IDLE'
        ? `Outreach Cron: Idle (${formatDuration(liveIdleSeconds)})`
        : 'Outreach Cron: Offline';

  return (
    <Paper className={styles.jobsBar}>
      <div className={styles.jobsTopRow}>
        <div className={styles.jobsMetrics}>
          <Typography variant="caption" color="text.secondary" className={styles.sectionLabel}>
            CRON &amp; QUEUE
          </Typography>
          <Chip
            size="small"
            variant="outlined"
            color={crawlerRunning ? 'success' : 'default'}
            label={crawlerRunning ? 'Search: Running' : 'Search: Idle'}
          />
          <Tooltip
            title={
              cron
                ? `Worker: ${cron.worker_id || 'outreach_cron'} • Interval: ${intervalSec}s`
                : 'No heartbeat received from outreach_cron worker yet'
            }
          >
            <Chip size="small" variant="outlined" color={cronChipColor} label={cronLabel} />
          </Tooltip>
          {cronState === 'IDLE' && cron?.next_run_at && (
            <Tooltip title={`Next tick scheduled at ${formatLocalTime(cron.next_run_at)}`}>
              <Chip
                size="small"
                variant="outlined"
                color="primary"
                icon={<ScheduleIcon />}
                label={
                  liveNextRunSeconds === 0
                    ? 'Next Cron: Starting...'
                    : `Next Cron: ${formatDuration(liveNextRunSeconds)}`
                }
              />
            </Tooltip>
          )}
          <Chip
            size="small"
            variant="outlined"
            color={activeSending > 0 ? 'info' : 'default'}
            label={`Sending Now: ${activeSending}`}
          />
          <Chip
            size="small"
            variant="outlined"
            color={queuedCount > 0 ? 'warning' : 'default'}
            label={`In Queue: ${queuedCount}`}
          />
          <Chip
            size="small"
            variant="outlined"
            label={`Sent Today: ${sentToday}/${dailyLimit}`}
          />
          {deadCount > 0 && (
            <Chip size="small" variant="outlined" color="error" label={`Failed: ${deadCount}`} />
          )}
          {cooldownActive && (
            <Tooltip title={outreachStatus?.circuit_breaker_reason || 'Safety cooldown active'}>
              <Chip
                size="small"
                color="warning"
                label={`Cooldown until ${formatLocalTime(outreachStatus?.cooldown_until)}`}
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
            {cancellingQueue ? 'Clearing...' : `Clear Queue (${queuedCount})`}
          </Button>
          <Tooltip title="View meaning of Idle, Bounced, Catch-All, and other statuses">
            <Button
              size="small"
              color="inherit"
              startIcon={<HelpOutlineIcon />}
              onClick={() => setGuideOpen(true)}
            >
              Status Guide
            </Button>
          </Tooltip>
        </div>
      </div>

      <StatusGuideDialog open={guideOpen} onClose={() => setGuideOpen(false)} />

      <Dialog open={confirmAction !== null} onClose={() => setConfirmAction(null)} maxWidth="xs" fullWidth>
        <DialogTitle>
          {confirmAction === 'stop_search' ? 'Stop HR Email Search?' : 'Clear Outreach Queue?'}
        </DialogTitle>
        <DialogContent>
          <DialogContentText>
            {confirmAction === 'stop_search'
              ? 'This will halt live portal discovery immediately. Any verified HR emails already discovered will remain saved in your table.'
              : `This will cancel all ${queuedCount} pending email(s) in the outreach queue. Emails already in transit cannot be recalled.`}
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmAction(null)} color="inherit">
            Cancel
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
            {confirmAction === 'stop_search' ? 'Stop Search' : 'Clear Queue'}
          </Button>
        </DialogActions>
      </Dialog>

      <div className={styles.cronMetaRow}>
        <Typography variant="caption" color="text.secondary" className={styles.cronMetaItem}>
          <HourglassEmptyIcon fontSize="inherit" />
          Batch: <strong>{batchPerTick} emails / {formatDuration(intervalSec)}</strong>
        </Typography>
        <Typography variant="caption" color="text.secondary">
          SMTP Jitter: <strong>{minDelay}–{maxDelay}s</strong>
        </Typography>
        <Typography variant="caption" color="text.secondary">
          Last Tick:{' '}
          <strong>
            {cron?.last_finished_at
              ? `${formatLocalTime(cron.last_finished_at)} (${cron.last_sent_count} sent${cron.last_failed_count > 0 ? `, ${cron.last_failed_count} retry/fail` : ''})`
              : 'Waiting for first tick'}
          </strong>
        </Typography>
        {queuedCount > 0 && (
          <Typography variant="caption" color="text.secondary">
            Est. Queue Clear: <strong>~{formatDuration(estQueueSeconds)}</strong>
          </Typography>
        )}
        {outreachStatus?.next_retry_at && (
          <Typography variant="caption" color="warning.main">
            Next Retry: <strong>{formatLocalTime(outreachStatus.next_retry_at)}</strong>
          </Typography>
        )}
      </div>
    </Paper>
  );
}
