'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  FormControl,
  InputLabel,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Skeleton,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TablePagination,
  TableRow,
  TableSortLabel,
  TextField,
  Tooltip,
  Typography,
  useMediaQuery,
} from '@mui/material';
import InfiniteScroll from 'react-infinite-scroll-component';
import DownloadIcon from '@mui/icons-material/Download';
import SearchIcon from '@mui/icons-material/Search';
import SendIcon from '@mui/icons-material/Send';
import SyncIcon from '@mui/icons-material/Sync';
import { useSnackbar } from 'notistack';
import { api, getToken, Lead, OutreachStatus, User } from '@/lib/api';
import { LiveEvent, useEventSocket } from '@/lib/useEventSocket';
import { JobsStatusBar } from './JobsStatusBar';
import { SendEmailsDrawer } from './SendEmailsDrawer';
import styles from './WorkspaceView.module.css';

const DEFAULT_SUBJECT = 'Application for {{ role_title }} — {{ sender_name }}';
const DEFAULT_BODY = `<p>Hi {{ hr_name }},</p>
<p>I noticed {{ company_name }} is hiring in {{ city }} and wanted to reach out regarding the <strong>{{ role_title }}</strong> role.</p>
<p>I have attached my resume for your review.</p>
<p>Best regards,<br>{{ sender_name }}</p>`;

function statusChipProps(mailStatus: string): {
  label: string;
  color: 'default' | 'success' | 'warning' | 'error' | 'info';
  description: string;
} {
  switch (mailStatus) {
    case 'SENT':
      return { label: 'Sent', color: 'success', description: 'Email was successfully delivered via Gmail SMTP.' };
    case 'IN_PROGRESS':
      return { label: 'Sending...', color: 'info', description: 'Currently being dispatched by the outreach worker.' };
    case 'BOUNCED':
      return { label: 'Bounced', color: 'error', description: 'Bounced back from recipient mail server and permanently suppressed.' };
    case 'FAILED':
      return { label: 'Failed', color: 'error', description: 'Delivery failed after retries. Check Gmail settings or bounce logs.' };
    default:
      return { label: 'Ready', color: 'default', description: 'Verified lead ready to be queued via Send Emails.' };
  }
}

function verifyChipProps(vStatus: string): {
  label: string;
  color: 'default' | 'success' | 'warning' | 'error';
  description: string;
} {
  switch (vStatus) {
    case 'VERIFIED_MAILBOX':
      return { label: 'SMTP Verified', color: 'success', description: 'Mail server confirmed this exact mailbox exists.' };
    case 'CATCH_ALL':
      return { label: 'Catch-All', color: 'warning', description: 'Domain accepts all addresses; individual mailbox cannot be pre-verified.' };
    case 'BOUNCED':
      return { label: 'Bounced', color: 'error', description: 'Previously bounced; blocked from future sends.' };
    case 'BLOCKED':
      return { label: 'Blocked', color: 'error', description: 'Manually blocked by you from future outreach.' };
    default:
      return { label: 'MX Verified', color: 'default', description: 'Domain has valid mail servers and email was found on a hiring page.' };
  }
}

export function WorkspaceView({
  user,
  onOpenSettings,
}: {
  user: User;
  onOpenSettings: () => void;
}) {
  const { enqueueSnackbar } = useSnackbar();
  const isSmallScreen = useMediaQuery('(max-width:768px)');

  const [rolesText, setRolesText] = useState(
    user.discovery_roles || 'Full Stack Developer, Node.js Developer, MERN Developer'
  );
  const [citiesText, setCitiesText] = useState(
    user.discovery_cities || 'Bengaluru, Noida, Gurugram, Remote'
  );
  const [targetLeads, setTargetLeads] = useState(user.discovery_target_leads || 50);
  const [startingDiscovery, setStartingDiscovery] = useState(false);
  const [crawlerRunning, setCrawlerRunning] = useState(false);

  const [leads, setLeads] = useState<Lead[]>([]);
  const [total, setTotal] = useState(0);
  const [query, setQuery] = useState('');
  const [cityFilter, setCityFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [checkFilter, setCheckFilter] = useState('ALL');
  const [sortBy, setSortBy] = useState<'discovered_at' | 'company_name' | 'email' | 'verification_status' | 'role_title' | 'mail_status'>('discovered_at');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const mobilePageRef = useRef(1);
  const [loading, setLoading] = useState(false);
  const [leadsError, setLeadsError] = useState<string | null>(null);

  const [sendDrawerOpen, setSendDrawerOpen] = useState(false);
  const [outreachStatus, setOutreachStatus] = useState<OutreachStatus | null>(null);
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [subject, setSubject] = useState(DEFAULT_SUBJECT);
  const [bodyHtml, setBodyHtml] = useState(DEFAULT_BODY);
  const [dailyLimit, setDailyLimit] = useState(user.daily_limit || 100);
  const [minDelay, setMinDelay] = useState(user.min_delay_seconds || 35);
  const [maxDelay, setMaxDelay] = useState(user.max_delay_seconds || 75);
  const [previewSubject, setPreviewSubject] = useState('');
  const [previewHtml, setPreviewHtml] = useState('');
  const [savingTemplate, setSavingTemplate] = useState(false);
  const [sending, setSending] = useState(false);
  const [cancellingQueue, setCancellingQueue] = useState(false);
  const [stoppingSearch, setStoppingSearch] = useState(false);
  const [checkingBounces, setCheckingBounces] = useState(false);
  const [downloadingCsv, setDownloadingCsv] = useState(false);
  const [blockingId, setBlockingId] = useState<string | null>(null);
  const [blockConfirmLead, setBlockConfirmLead] = useState<Lead | null>(null);

  const rolesList = rolesText.split(',').map((s) => s.trim()).filter(Boolean);
  const citiesList = citiesText.split(',').map((s) => s.trim()).filter(Boolean);
  const rolesError = rolesList.length === 0 ? 'Enter at least one job role.' : '';
  const citiesError = citiesList.length === 0 ? 'Enter at least one city or Remote.' : '';
  const targetError = targetLeads < 5 || targetLeads > 500 ? 'Target must be 5–500.' : '';
  const hasFindValidationError = Boolean(rolesError || citiesError || targetError);

  const needsSetup = !user.resume_filename || !user.smtp_email || !user.has_smtp_password;

  const loadLeads = useCallback(async () => {
    setLoading(true);
    setLeadsError(null);
    try {
      const res = await api.listLeads({
        q: query,
        city: cityFilter,
        status: statusFilter,
        verification_status: checkFilter,
        page: isSmallScreen ? 1 : page,
        page_size: pageSize,
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      setLeads(res.leads);
      setTotal(res.total);
      if (isSmallScreen) mobilePageRef.current = 1;
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Failed to load HR emails';
      setLeadsError(msg);
      enqueueSnackbar(msg, { variant: 'error' });
    } finally {
      setLoading(false);
    }
  }, [query, cityFilter, statusFilter, checkFilter, page, pageSize, sortBy, sortOrder, isSmallScreen, enqueueSnackbar]);

  const loadMoreLeads = useCallback(async () => {
    const nextPage = mobilePageRef.current + 1;
    try {
      const res = await api.listLeads({
        q: query,
        city: cityFilter,
        status: statusFilter,
        verification_status: checkFilter,
        page: nextPage,
        page_size: pageSize,
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      setLeads((prev) => {
        const existing = new Set(prev.map((l) => l.id));
        return [...prev, ...res.leads.filter((l) => !existing.has(l.id))];
      });
      setTotal(res.total);
      mobilePageRef.current = nextPage;
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to load more HR emails', { variant: 'error' });
    }
  }, [query, cityFilter, statusFilter, checkFilter, pageSize, sortBy, sortOrder, enqueueSnackbar]);

  const handleSort = (col: 'company_name' | 'email' | 'verification_status' | 'role_title' | 'mail_status') => {
    setPage(1);
    if (sortBy === col) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortOrder('asc');
    }
  };

  const loadOutreachStatus = useCallback(async () => {
    try {
      setOutreachStatus(await api.outreachStatus());
    } catch {
      /* ignore */
    }
  }, []);

  const refreshPreview = useCallback(async (subj: string, body: string) => {
    try {
      const res = await api.previewEmail({
        custom_subject: subj,
        custom_body_html: body,
        company_name: 'Acme Technologies',
        role_title: 'Full Stack Developer',
        city: 'Bengaluru',
      });
      setPreviewSubject(res.subject);
      setPreviewHtml(res.body_html);
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Preview failed', { variant: 'error' });
    }
  }, [enqueueSnackbar]);

  useEffect(() => {
    if (user.discovery_roles) setRolesText(user.discovery_roles);
    if (user.discovery_cities) setCitiesText(user.discovery_cities);
    if (user.discovery_target_leads) setTargetLeads(user.discovery_target_leads);
  }, [user.discovery_roles, user.discovery_cities, user.discovery_target_leads]);

  useEffect(() => {
    loadLeads();
  }, [loadLeads]);

  useEffect(() => {
    loadOutreachStatus();
    api.crawlerStatus().then((st) => setCrawlerRunning(st.is_running)).catch(() => {});
    api
      .listTemplates()
      .then((res) => {
        const active = res.templates.find((t) => t.is_default) || res.templates[0];
        if (active) {
          setTemplateId(active.id);
          setSubject(active.subject_template);
          setBodyHtml(active.body_html);
          refreshPreview(active.subject_template, active.body_html);
        } else {
          refreshPreview(DEFAULT_SUBJECT, DEFAULT_BODY);
        }
      })
      .catch((err) => {
        enqueueSnackbar(err instanceof Error ? `Failed to load template: ${err.message}` : 'Failed to load template', { variant: 'error' });
        refreshPreview(DEFAULT_SUBJECT, DEFAULT_BODY);
      });
  }, [loadOutreachStatus, refreshPreview, enqueueSnackbar]);

  const handleSocketEvent = useCallback((evt: LiveEvent) => {
    const d = evt.data || {};
    if (evt.type === 'discovery:started') {
      setCrawlerRunning(true);
    } else if (evt.type === 'discovery:lead_added') {
      const newLead = d as unknown as Lead;
      setLeads((prev) => {
        if (prev.some((l) => l.id === newLead.id || l.email === newLead.email)) return prev;
        return [newLead, ...prev].slice(0, 25);
      });
      setTotal((t) => t + 1);
    } else if (evt.type === 'discovery:completed') {
      setCrawlerRunning(false);
      enqueueSnackbar(`Search finished: ${String(d.scraped_new_leads ?? 0)} new verified HR email(s).`, { variant: 'success' });
    } else if (evt.type === 'outreach:in_progress') {
      const cid = String(d.contact_id || '');
      const em = String(d.email || '');
      setLeads((prev) =>
        prev.map((l) => (l.id === cid || l.email === em ? { ...l, mail_status: 'IN_PROGRESS' } : l))
      );
      setOutreachStatus((prev) => (prev ? { ...prev, locked: prev.locked + 1 } : prev));
    } else if (evt.type === 'outreach:sent') {
      const cid = String(d.contact_id || '');
      const em = String(d.email || '');
      const sentAt = d.sent_at ? String(d.sent_at) : new Date().toISOString();
      setLeads((prev) =>
        prev.map((l) => (l.id === cid || l.email === em ? { ...l, mail_status: 'SENT', mail_sent_at: sentAt } : l))
      );
      setOutreachStatus((prev) =>
        prev
          ? {
              ...prev,
              daily_sent: prev.daily_sent + 1,
              sent: prev.sent + 1,
              locked: Math.max(0, prev.locked - 1),
              pending: Math.max(0, prev.pending - 1),
            }
          : prev
      );
    } else if (evt.type === 'outreach:cancelled') {
      setOutreachStatus((prev) =>
        prev ? { ...prev, pending: 0, pending_inbox: 0 } : prev
      );
    } else if (evt.type === 'outreach:failed') {
      const cid = String(d.contact_id || '');
      const em = String(d.email || '');
      const nextStatus = String(d.mail_status || 'FAILED');
      setLeads((prev) =>
        prev.map((l) => (l.id === cid || l.email === em ? { ...l, mail_status: nextStatus } : l))
      );
    } else if (evt.type === 'outreach:circuit_breaker') {
      const reason = String(d.circuit_breaker_reason || 'Paused for safety');
      setOutreachStatus((prev) =>
        prev
          ? {
              ...prev,
              cooldown_until: d.cooldown_until ? String(d.cooldown_until) : null,
              circuit_breaker_reason: reason,
            }
          : prev
      );
      enqueueSnackbar(reason, { variant: 'warning' });
    } else if (evt.type === 'cron:status') {
      const cronPayload = d as unknown as NonNullable<OutreachStatus['cron']>;
      setOutreachStatus((prev) =>
        prev
          ? { ...prev, cron: cronPayload }
          : {
              pending_inbox: 0,
              pending: 0,
              locked: 0,
              sent: 0,
              dead: 0,
              cancelled: 0,
              daily_sent: 0,
              daily_limit: 100,
              cron: cronPayload,
            }
      );
    }
  }, [enqueueSnackbar]);

  useEventSocket(handleSocketEvent);

  async function handleFindEmails(e: React.FormEvent) {
    e.preventDefault();
    if (hasFindValidationError) return;
    setStartingDiscovery(true);
    try {
      const res = await api.findLeads({
        roles: rolesText.split(',').map((s) => s.trim()).filter(Boolean),
        cities: citiesText.split(',').map((s) => s.trim()).filter(Boolean),
        days_old: 7,
        target_leads: targetLeads,
      });
      enqueueSnackbar(res.message, { variant: 'success' });
      setCrawlerRunning(true);
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to start search', { variant: 'error' });
    } finally {
      setStartingDiscovery(false);
    }
  }

  async function handleClearQueue() {
    setCancellingQueue(true);
    try {
      const res = await api.cancelOutreach();
      enqueueSnackbar(res.message, { variant: 'info' });
      loadOutreachStatus();
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to clear queue', { variant: 'error' });
    } finally {
      setCancellingQueue(false);
    }
  }

  async function handleStopSearch() {
    setStoppingSearch(true);
    try {
      await api.cancelCrawler();
      setCrawlerRunning(false);
      enqueueSnackbar('HR email search stopped.', { variant: 'info' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to stop search', { variant: 'error' });
    } finally {
      setStoppingSearch(false);
    }
  }

  async function handleCheckBounces() {
    setCheckingBounces(true);
    try {
      const res = await api.syncBounces();
      enqueueSnackbar(`Checked bounces: ${res.bounced_addresses_found} bounced email(s) blocked.`, { variant: 'info' });
      loadLeads();
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Bounce check failed', { variant: 'error' });
    } finally {
      setCheckingBounces(false);
    }
  }

  async function handleBlockEmail(lead: Lead) {
    setBlockingId(lead.id);
    try {
      const res = await api.suppressLead(lead.id);
      enqueueSnackbar(`Blocked ${res.suppressed}`, { variant: 'info' });
      setLeads((prev) => prev.filter((l) => l.id !== lead.id));
      setTotal((t) => Math.max(0, t - 1));
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to block email', { variant: 'error' });
    } finally {
      setBlockingId(null);
    }
  }

  async function handleDownloadCsv() {
    setDownloadingCsv(true);
    try {
      const token = getToken();
      const res = await fetch(api.exportCsvUrl(), {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        enqueueSnackbar('Failed to download CSV', { variant: 'error' });
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'verified_hr_emails.csv';
      a.click();
      URL.revokeObjectURL(url);
      enqueueSnackbar('CSV exported.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to download CSV', { variant: 'error' });
    } finally {
      setDownloadingCsv(false);
    }
  }

  async function persistTemplateAndLimits() {
    const cleanSubject = subject.trim();
    const cleanBody = bodyHtml.trim();
    if (!cleanSubject) throw new Error('Subject cannot be empty.');
    if (cleanBody.length < 10) throw new Error('Email body must be at least 10 characters.');

    if (templateId) {
      const updated = await api.updateTemplate(templateId, {
        subject_template: cleanSubject,
        body_html: cleanBody,
        is_default: true,
      });
      setTemplateId(updated.id);
    } else {
      const created = await api.createTemplate({
        name: 'Default Outreach Template',
        subject_template: cleanSubject,
        body_html: cleanBody,
        is_default: true,
      });
      setTemplateId(created.id);
    }

    await api.updateProfile({
      daily_limit: Math.min(150, Math.max(1, dailyLimit)),
      min_delay_seconds: Math.max(35, minDelay),
      max_delay_seconds: Math.max(35, minDelay, maxDelay),
    });
  }

  async function handleSaveTemplate() {
    setSavingTemplate(true);
    try {
      await persistTemplateAndLimits();
      await refreshPreview(subject.trim(), bodyHtml.trim());
      enqueueSnackbar('Email template saved.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to save template', { variant: 'error' });
    } finally {
      setSavingTemplate(false);
    }
  }

  async function handleStartSending(e: React.FormEvent) {
    e.preventDefault();
    setSending(true);
    try {
      await persistTemplateAndLimits();
      const res = await api.sendOutreach({
        custom_subject: subject.trim(),
        custom_body_html: bodyHtml.trim(),
        daily_limit: Math.min(150, Math.max(1, dailyLimit)),
        min_delay_seconds: Math.max(35, minDelay),
        max_delay_seconds: Math.max(35, minDelay, maxDelay),
      });
      enqueueSnackbar(res.message, { variant: 'success' });
      setSendDrawerOpen(false);
      loadOutreachStatus();
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to start sending', { variant: 'error' });
    } finally {
      setSending(false);
    }
  }

  return (
    <div className={styles.root}>
      {needsSetup && (
        <Paper className={styles.setupBanner}>
          <Typography variant="caption">
            <strong>Setup required before sending:</strong> Upload your PDF resume and connect your Gmail App Password in Settings.
          </Typography>
          <Button size="small" variant="contained" onClick={onOpenSettings}>
            Open Settings
          </Button>
        </Paper>
      )}

      {outreachStatus?.cooldown_until && (
        <Alert severity="error">
          <strong>Sending Paused (Safety Cooldown):</strong> {outreachStatus.circuit_breaker_reason || '3 consecutive failures'} — resumes after{' '}
          {new Date(outreachStatus.cooldown_until).toLocaleTimeString()}.
        </Alert>
      )}

      <JobsStatusBar
        crawlerRunning={crawlerRunning}
        outreachStatus={outreachStatus}
        cancellingQueue={cancellingQueue}
        stoppingSearch={stoppingSearch}
        onClearQueue={handleClearQueue}
        onStopSearch={handleStopSearch}
      />

      <Paper component="form" onSubmit={handleFindEmails} className={styles.findCard}>
        <div className={styles.findHeader}>
          <Typography variant="caption" color="text.secondary" className={styles.sectionLabel}>
            STEP 1 · FIND VERIFIED HR EMAILS
          </Typography>
          {crawlerRunning && <Chip label="Searching live job portals..." size="small" color="success" variant="outlined" />}
        </div>

        <div className={styles.findGrid}>
          <TextField
            label="Job Roles"
            size="small"
            value={rolesText}
            onChange={(e) => setRolesText(e.target.value)}
            placeholder="Full Stack Developer, Node.js"
            error={Boolean(rolesError)}
            helperText={rolesError}
          />
          <TextField
            label="Cities"
            size="small"
            value={citiesText}
            onChange={(e) => setCitiesText(e.target.value)}
            placeholder="Bengaluru, Noida, Remote"
            error={Boolean(citiesError)}
            helperText={citiesError}
          />
          <TextField
            label="Target"
            type="number"
            size="small"
            slotProps={{ htmlInput: { min: 5, max: 500 } }}
            value={targetLeads}
            onChange={(e) => setTargetLeads(Number(e.target.value))}
            error={Boolean(targetError)}
            helperText={targetError}
          />
          <Button
            type="submit"
            variant="contained"
            startIcon={
              startingDiscovery || crawlerRunning ? (
                <CircularProgress size={16} color="inherit" />
              ) : (
                <SearchIcon />
              )
            }
            disabled={startingDiscovery || crawlerRunning || hasFindValidationError}
            fullWidth
          >
            {startingDiscovery ? 'Starting...' : crawlerRunning ? 'Searching...' : 'Find HR Emails'}
          </Button>
        </div>
      </Paper>

      <div className={styles.tableSection}>
        <div className={styles.tableHeaderRow}>
          <div className={styles.tableTitleGroup}>
            <Typography variant="subtitle2" className={styles.sectionTitle}>
              Step 2 · Verified HR Emails ({total})
            </Typography>
            {outreachStatus && (
              <Typography variant="caption" color="text.secondary">
                Sent today: <strong>{outreachStatus.daily_sent}/{outreachStatus.daily_limit}</strong>
                {outreachStatus.pending + outreachStatus.pending_inbox > 0 && (
                  <> · Queued: <strong>{outreachStatus.pending + outreachStatus.pending_inbox}</strong></>
                )}
              </Typography>
            )}
          </div>

          <div className={styles.actionGroup}>
            <Button
              size="small"
              variant="outlined"
              startIcon={checkingBounces ? <CircularProgress size={14} color="inherit" /> : <SyncIcon />}
              disabled={checkingBounces}
              onClick={handleCheckBounces}
            >
              {checkingBounces ? 'Checking...' : 'Check Bounces'}
            </Button>
            <Button
              size="small"
              variant="outlined"
              startIcon={downloadingCsv ? <CircularProgress size={14} color="inherit" /> : <DownloadIcon />}
              disabled={downloadingCsv}
              onClick={handleDownloadCsv}
            >
              {downloadingCsv ? 'Exporting...' : 'Download CSV'}
            </Button>
            <Button size="small" variant="contained" startIcon={<SendIcon />} onClick={() => setSendDrawerOpen(true)}>
              Send Emails
            </Button>
          </div>
        </div>

        <Paper className={styles.filterBar}>
          <TextField
            size="small"
            placeholder="Search company, HR email, or role..."
            value={query}
            onChange={(e) => {
              setPage(1);
              setQuery(e.target.value);
            }}
            className={styles.searchInput}
          />
          <TextField
            size="small"
            placeholder="Filter city..."
            value={cityFilter}
            onChange={(e) => {
              setPage(1);
              setCityFilter(e.target.value);
            }}
            className={styles.cityFilterInput}
          />
          <FormControl size="small" className={styles.filterSelect}>
            <InputLabel id="check-filter-label">Email Check</InputLabel>
            <Select
              labelId="check-filter-label"
              label="Email Check"
              value={checkFilter}
              onChange={(e) => {
                setPage(1);
                setCheckFilter(e.target.value);
              }}
            >
              <MenuItem value="ALL">All Checks</MenuItem>
              <MenuItem value="VERIFIED_MAILBOX">SMTP Verified</MenuItem>
              <MenuItem value="EXTRACTED_MX_ONLY">MX Verified</MenuItem>
              <MenuItem value="CATCH_ALL">Catch-All</MenuItem>
              <MenuItem value="BOUNCED">Bounced</MenuItem>
              <MenuItem value="BLOCKED">Blocked</MenuItem>
            </Select>
          </FormControl>
          <div className={styles.filterTabs}>
            {([
              { key: 'ALL', label: 'All' },
              { key: 'PENDING', label: 'Ready' },
              { key: 'SENT', label: 'Sent' },
              { key: 'BOUNCED', label: 'Bounced' },
              { key: 'FAILED', label: 'Failed' },
            ] as const).map((t) => (
              <Button
                key={t.key}
                size="small"
                variant={statusFilter === t.key ? 'contained' : 'text'}
                onClick={() => {
                  setPage(1);
                  setStatusFilter(t.key);
                }}
              >
                {t.label}
              </Button>
            ))}
          </div>
        </Paper>

        {leadsError && (
          <Alert
            severity="error"
            action={
              <Button color="inherit" size="small" onClick={loadLeads} disabled={loading}>
                Retry
              </Button>
            }
          >
            {leadsError}
          </Alert>
        )}

        {isSmallScreen ? (
          loading && leads.length === 0 ? (
            <div className={styles.mobileCardsList}>
              {Array.from({ length: 3 }).map((_, idx) => (
                <Paper key={`card-skel-${idx}`} className={styles.leadCard}>
                  <Skeleton variant="text" width="60%" />
                  <Skeleton variant="text" width="85%" />
                  <Skeleton variant="text" width="45%" />
                </Paper>
              ))}
            </div>
          ) : leads.length === 0 ? (
            <Paper className={styles.emptyCell}>
              <Typography variant="body2" color="text.secondary">
                {query || cityFilter || statusFilter !== 'ALL' || checkFilter !== 'ALL' ? (
                  <>
                    No HR emails match your current search or filters.{' '}
                    <Button
                      size="small"
                      onClick={() => {
                        setQuery('');
                        setCityFilter('');
                        setStatusFilter('ALL');
                        setCheckFilter('ALL');
                        setPage(1);
                      }}
                    >
                      Clear Filters
                    </Button>
                  </>
                ) : (
                  <>
                    No HR emails yet. Enter your job roles &amp; cities above and click{' '}
                    <strong>Find HR Emails</strong>.
                  </>
                )}
              </Typography>
            </Paper>
          ) : (
            <InfiniteScroll
              dataLength={leads.length}
              next={loadMoreLeads}
              hasMore={leads.length < total}
              loader={
                <div className={styles.infiniteLoader}>
                  <CircularProgress size={22} />
                </div>
              }
              endMessage={
                <Typography variant="caption" color="text.secondary" className={styles.infiniteEnd}>
                  Showing all {total} HR email(s)
                </Typography>
              }
            >
              <div className={styles.mobileCardsList}>
                {leads.map((lead) => {
                  const vProps = verifyChipProps(lead.verification_status);
                  const sProps = statusChipProps(lead.mail_status);
                  const isBlocking = blockingId === lead.id;
                  return (
                    <Paper key={lead.id} className={styles.leadCard}>
                      <div className={styles.leadCardTop}>
                        <div>
                          <Typography variant="body2" className={styles.companyName}>
                            {lead.company_name}
                          </Typography>
                          <Typography variant="caption" color="text.secondary">
                            {lead.city || lead.company_domain}
                          </Typography>
                        </div>
                        <Tooltip title={sProps.description}>
                          <Chip label={sProps.label} color={sProps.color} size="small" variant="outlined" />
                        </Tooltip>
                      </div>

                      <div className={styles.leadCardEmailRow}>
                        <span className={styles.monoEmail}>{lead.email}</span>
                        {lead.source_url && (
                          <a href={lead.source_url} target="_blank" rel="noreferrer" className={styles.sourceLink}>
                            Source
                          </a>
                        )}
                      </div>

                      <Typography variant="caption" color="text.secondary">
                        Role: <strong>{lead.role_title}</strong>
                      </Typography>

                      <div className={styles.leadCardFooter}>
                        <Tooltip title={vProps.description}>
                          <Chip label={vProps.label} color={vProps.color} size="small" variant="outlined" />
                        </Tooltip>
                        <Button
                          size="small"
                          color="inherit"
                          disabled={isBlocking}
                          startIcon={isBlocking ? <CircularProgress size={12} color="inherit" /> : undefined}
                          onClick={() => setBlockConfirmLead(lead)}
                        >
                          {isBlocking ? 'Blocking...' : 'Block'}
                        </Button>
                      </div>
                    </Paper>
                  );
                })}
              </div>
            </InfiniteScroll>
          )
        ) : (
        <TableContainer component={Paper}>
          {loading && leads.length > 0 && <LinearProgress />}
          <Table size="small">
            <TableHead>
              <TableRow className={styles.tableHeadRow}>
                <TableCell sortDirection={sortBy === 'company_name' ? sortOrder : false}>
                  <TableSortLabel
                    active={sortBy === 'company_name'}
                    direction={sortBy === 'company_name' ? sortOrder : 'asc'}
                    onClick={() => handleSort('company_name')}
                  >
                    Company
                  </TableSortLabel>
                </TableCell>
                <TableCell sortDirection={sortBy === 'email' ? sortOrder : false}>
                  <TableSortLabel
                    active={sortBy === 'email'}
                    direction={sortBy === 'email' ? sortOrder : 'asc'}
                    onClick={() => handleSort('email')}
                  >
                    HR Email
                  </TableSortLabel>
                </TableCell>
                <TableCell sortDirection={sortBy === 'verification_status' ? sortOrder : false}>
                  <TableSortLabel
                    active={sortBy === 'verification_status'}
                    direction={sortBy === 'verification_status' ? sortOrder : 'asc'}
                    onClick={() => handleSort('verification_status')}
                  >
                    Check
                  </TableSortLabel>
                </TableCell>
                <TableCell sortDirection={sortBy === 'role_title' ? sortOrder : false}>
                  <TableSortLabel
                    active={sortBy === 'role_title'}
                    direction={sortBy === 'role_title' ? sortOrder : 'asc'}
                    onClick={() => handleSort('role_title')}
                  >
                    Role
                  </TableSortLabel>
                </TableCell>
                <TableCell sortDirection={sortBy === 'mail_status' ? sortOrder : false}>
                  <TableSortLabel
                    active={sortBy === 'mail_status'}
                    direction={sortBy === 'mail_status' ? sortOrder : 'asc'}
                    onClick={() => handleSort('mail_status')}
                  >
                    Status
                  </TableSortLabel>
                </TableCell>
                <TableCell align="right">Action</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {loading && leads.length === 0 ? (
                Array.from({ length: 5 }).map((_, idx) => (
                  <TableRow key={`skeleton-${idx}`}>
                    <TableCell><Skeleton variant="text" width={120} /></TableCell>
                    <TableCell><Skeleton variant="text" width={180} /></TableCell>
                    <TableCell><Skeleton variant="rounded" width={85} height={24} /></TableCell>
                    <TableCell><Skeleton variant="text" width={130} /></TableCell>
                    <TableCell><Skeleton variant="rounded" width={70} height={24} /></TableCell>
                    <TableCell align="right"><Skeleton variant="rounded" width={55} height={24} /></TableCell>
                  </TableRow>
                ))
              ) : leads.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={6} className={styles.emptyCell}>
                    <Typography variant="body2" color="text.secondary">
                      {query || cityFilter || statusFilter !== 'ALL' || checkFilter !== 'ALL' ? (
                        <>
                          No HR emails match your current search or filters.{' '}
                          <Button
                            size="small"
                            onClick={() => {
                              setQuery('');
                              setCityFilter('');
                              setStatusFilter('ALL');
                              setCheckFilter('ALL');
                              setPage(1);
                            }}
                          >
                            Clear Filters
                          </Button>
                        </>
                      ) : (
                        <>
                          No HR emails yet. Enter your job roles &amp; cities above and click{' '}
                          <strong>Find HR Emails</strong>.
                        </>
                      )}
                    </Typography>
                  </TableCell>
                </TableRow>
              ) : (
                leads.map((lead) => {
                  const vProps = verifyChipProps(lead.verification_status);
                  const sProps = statusChipProps(lead.mail_status);
                  const isBlocking = blockingId === lead.id;
                  return (
                    <TableRow key={lead.id} hover>
                      <TableCell>
                        <Typography variant="body2" className={styles.companyName}>{lead.company_name}</Typography>
                        <Typography variant="caption" color="text.secondary">{lead.city || lead.company_domain}</Typography>
                      </TableCell>
                      <TableCell>
                        <div className={styles.monoEmail}>{lead.email}</div>
                        {lead.source_url && (
                          <a href={lead.source_url} target="_blank" rel="noreferrer" className={styles.sourceLink}>
                            Source
                          </a>
                        )}
                      </TableCell>
                      <TableCell>
                        <Tooltip title={vProps.description}>
                          <Chip label={vProps.label} color={vProps.color} size="small" variant="outlined" />
                        </Tooltip>
                      </TableCell>
                      <TableCell className={styles.roleCell}>{lead.role_title}</TableCell>
                      <TableCell>
                        <Tooltip title={sProps.description}>
                          <Chip label={sProps.label} color={sProps.color} size="small" variant="outlined" />
                        </Tooltip>
                      </TableCell>
                      <TableCell align="right">
                        <Button
                          size="small"
                          color="inherit"
                          disabled={isBlocking}
                          startIcon={isBlocking ? <CircularProgress size={12} color="inherit" /> : undefined}
                          onClick={() => setBlockConfirmLead(lead)}
                        >
                          {isBlocking ? 'Blocking...' : 'Block'}
                        </Button>
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>

          <TablePagination
            component="div"
            count={total}
            page={Math.max(0, page - 1)}
            onPageChange={(_, newPage) => setPage(newPage + 1)}
            rowsPerPage={pageSize}
            onRowsPerPageChange={(e) => {
              setPageSize(Number(e.target.value));
              setPage(1);
            }}
            rowsPerPageOptions={[10, 25, 50, 100]}
            showFirstButton
            showLastButton
          />
        </TableContainer>
        )}
      </div>

      <Dialog open={blockConfirmLead !== null} onClose={() => setBlockConfirmLead(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Block HR Email?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            Blocking <strong>{blockConfirmLead?.email}</strong> ({blockConfirmLead?.company_name}) will permanently
            suppress this address from all future outreach campaigns.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setBlockConfirmLead(null)} color="inherit">
            Cancel
          </Button>
          <Button
            variant="contained"
            color="error"
            onClick={() => {
              const target = blockConfirmLead;
              setBlockConfirmLead(null);
              if (target) handleBlockEmail(target);
            }}
          >
            Block Email
          </Button>
        </DialogActions>
      </Dialog>

      <SendEmailsDrawer
        open={sendDrawerOpen}
        onClose={() => setSendDrawerOpen(false)}
        subject={subject}
        onSubjectChange={setSubject}
        bodyHtml={bodyHtml}
        onBodyHtmlChange={setBodyHtml}
        dailyLimit={dailyLimit}
        onDailyLimitChange={setDailyLimit}
        minDelay={minDelay}
        onMinDelayChange={setMinDelay}
        maxDelay={maxDelay}
        onMaxDelayChange={setMaxDelay}
        previewSubject={previewSubject}
        previewHtml={previewHtml}
        onRefreshPreview={() => refreshPreview(subject, bodyHtml)}
        onSaveTemplate={handleSaveTemplate}
        onStartSending={handleStartSending}
        savingTemplate={savingTemplate}
        sending={sending}
      />
    </div>
  );
}
