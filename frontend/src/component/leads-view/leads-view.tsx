'use client';

import { useCallback, useEffect, useState } from 'react';
import {
  Alert, Button, Chip, CircularProgress, Dialog, DialogActions,
  DialogContent, DialogContentText, DialogTitle, Divider, IconButton,
  InputAdornment, MenuItem, Paper, Select, Skeleton, Tab, Table,
  TableBody, TableCell, TableContainer, TableHead, TablePagination,
  TableRow, TableSortLabel, Tabs, TextField, Tooltip, Typography,
} from '@mui/material';
import SearchIcon from '@mui/icons-material/Search';
import ClearIcon from '@mui/icons-material/Clear';
import BlockIcon from '@mui/icons-material/Block';
import DownloadIcon from '@mui/icons-material/Download';
import UploadFileIcon from '@mui/icons-material/UploadFile';
import RefreshIcon from '@mui/icons-material/Refresh';
import InfiniteScroll from 'react-infinite-scroll-component';
import { api, getToken, Lead } from '@/service/api.service';
import { useAppContext } from '@/component/app-shell';
import { useSnackbar } from 'notistack';
import styles from './leads-view.module.css';

type SortKey = 'company_name' | 'city' | 'email' | 'verification_status' | 'mail_status' | 'mail_sent_at';
type SortDir = 'asc' | 'desc';

const MAIL_STATUS_TABS = [
  { label: 'All', value: 'ALL' },
  { label: 'Ready to Send', value: 'pending_inbox' },
  { label: 'Waiting in Line', value: 'queued' },
  { label: 'Sent', value: 'sent' },
  { label: 'Bounced', value: 'bounced' },
  { label: 'Failed', value: 'failed' },
  { label: 'Blocked', value: 'suppressed' },
];

const VERIFY_OPTIONS = [
  { label: 'All Checks', value: 'ALL' },
  { label: 'Verified ✓', value: 'VERIFIED_MAILBOX' },
  { label: 'Accepts All', value: 'CATCH_ALL' },
  { label: 'Valid Domain', value: 'EXTRACTED_MX_ONLY' },
  { label: 'Blocked', value: 'BLOCKED' },
  { label: 'Bounced', value: 'BOUNCED' },
  { label: 'Not Found', value: 'INVALID_MAILBOX' },
];

function statusChip(status: string, verificationStatus?: string) {
  if (verificationStatus === 'BLOCKED') {
    return <Chip size="small" label="Blocked" color="default" variant="outlined" />;
  }
  const key = status.toLowerCase();
  const map: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' | 'info' | 'primary' }> = {
    pending_inbox: { label: 'Ready to Send', color: 'info' },
    pending: { label: 'Ready to Send', color: 'info' },
    queued: { label: 'Waiting in Line', color: 'warning' },
    in_progress: { label: 'Sending…', color: 'warning' },
    sent: { label: 'Sent', color: 'success' },
    bounced: { label: 'Bounced', color: 'error' },
    failed: { label: 'Failed', color: 'error' },
    suppressed: { label: 'Blocked', color: 'default' },
    cancelled: { label: 'Cancelled', color: 'default' },
  };
  const cfg = map[key] ?? { label: status, color: 'default' };
  return <Chip size="small" label={cfg.label} color={cfg.color} variant="outlined" />;
}

function verifyChip(v: string) {
  const key = v.toUpperCase();
  const map: Record<string, { label: string; color: 'default' | 'success' | 'warning' | 'error' | 'info' }> = {
    VERIFIED_MAILBOX: { label: 'Verified ✓', color: 'success' },
    VALID: { label: 'Verified ✓', color: 'success' },
    CATCH_ALL: { label: 'Accepts All', color: 'warning' },
    EXTRACTED_MX_ONLY: { label: 'Valid Domain', color: 'info' },
    BLOCKED: { label: 'Blocked', color: 'default' },
    BOUNCED: { label: 'Bounced', color: 'error' },
    INVALID_MAILBOX: { label: 'Not Found', color: 'error' },
    UNVERIFIED: { label: 'Unchecked', color: 'default' },
  };
  const cfg = map[key] ?? { label: v, color: 'default' };
  return <Chip size="small" label={cfg.label} color={cfg.color} variant="filled" />;
}

export function LeadsView() {
  const { subscribeEvents } = useAppContext();
  const { enqueueSnackbar } = useSnackbar();

  const [q, setQ] = useState('');
  const [city, setCity] = useState('');
  const [verifyFilter, setVerifyFilter] = useState('ALL');
  const [statusTab, setStatusTab] = useState('ALL');

  const [sortBy, setSortBy] = useState<SortKey>('mail_status');
  const [sortDir, setSortDir] = useState<SortDir>('asc');
  const [page, setPage] = useState(0);
  const [rowsPerPage, setRowsPerPage] = useState(25);

  const [leads, setLeads] = useState<Lead[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [isMobile, setIsMobile] = useState(false);
  const [mobileLeads, setMobileLeads] = useState<Lead[]>([]);
  const [mobilePage, setMobilePage] = useState(1);
  const [mobileHasMore, setMobileHasMore] = useState(true);
  const [mobileLoading, setMobileLoading] = useState(false);

  const [blockTarget, setBlockTarget] = useState<Lead | null>(null);
  const [blocking, setBlocking] = useState(false);

  const [importOpen, setImportOpen] = useState(false);
  const [importTab, setImportTab] = useState<'file' | 'paste'>('file');
  const [importFiles, setImportFiles] = useState<File[]>([]);
  const [pasteText, setPasteText] = useState('');
  const [importing, setImporting] = useState(false);
  const [importResult, setImportResult] = useState<string | null>(null);

  useEffect(() => {
    function check() { setIsMobile(window.innerWidth <= 768); }
    check();
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);

  const fetchLeads = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.listLeads({
        q: q.trim() || undefined,
        city: city.trim() || undefined,
        status: statusTab !== 'ALL' ? statusTab : undefined,
        verification_status: verifyFilter !== 'ALL' ? verifyFilter : undefined,
        page: page + 1,
        page_size: rowsPerPage,
        sort_by: sortBy,
        sort_order: sortDir,
      });
      setLeads(res.leads);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load leads');
    } finally {
      setLoading(false);
    }
  }, [q, city, statusTab, verifyFilter, page, rowsPerPage, sortBy, sortDir]);

  useEffect(() => {
    if (!isMobile) fetchLeads();
  }, [fetchLeads, isMobile]);

  const fetchMobilePage1 = useCallback(async () => {
    setMobileLoading(true);
    setMobileLeads([]);
    setMobilePage(1);
    setMobileHasMore(true);
    try {
      const res = await api.listLeads({
        q: q.trim() || undefined,
        city: city.trim() || undefined,
        status: statusTab !== 'ALL' ? statusTab : undefined,
        verification_status: verifyFilter !== 'ALL' ? verifyFilter : undefined,
        page: 1,
        page_size: 20,
        sort_by: sortBy,
        sort_order: sortDir,
      });
      setMobileLeads(res.leads);
      setMobileHasMore(res.leads.length < res.total);
      setTotal(res.total);
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Load error', { variant: 'error' });
    } finally {
      setMobileLoading(false);
    }
  }, [q, city, statusTab, verifyFilter, sortBy, sortDir, enqueueSnackbar]);

  async function fetchMobileNext() {
    const nextPage = mobilePage + 1;
    try {
      const res = await api.listLeads({
        q: q.trim() || undefined,
        city: city.trim() || undefined,
        status: statusTab !== 'ALL' ? statusTab : undefined,
        verification_status: verifyFilter !== 'ALL' ? verifyFilter : undefined,
        page: nextPage,
        page_size: 20,
        sort_by: sortBy,
        sort_order: sortDir,
      });
      setMobileLeads(prev => [...prev, ...res.leads]);
      setMobilePage(nextPage);
      setMobileHasMore(mobileLeads.length + res.leads.length < res.total);
    } catch { /* silent */ }
  }

  useEffect(() => {
    if (isMobile) fetchMobilePage1();
  }, [fetchMobilePage1, isMobile]);

  useEffect(() => {
    return subscribeEvents(evt => {
      if (
        [
          'discovery:lead_added',
          'leads:imported',
          'leads:suppressed',
          'outreach:sent',
          'outreach:failed',
          'outreach:in_progress',
          'outreach:cancelled',
          'outreach:bounces_synced',
        ].includes(evt.type)
      ) {
        if (!isMobile) fetchLeads();
        else fetchMobilePage1();
      }
    });
  }, [subscribeEvents, fetchLeads, fetchMobilePage1, isMobile]);

  function handleSort(col: SortKey) {
    if (col === sortBy) {
      setSortDir(d => d === 'asc' ? 'desc' : 'asc');
    } else {
      setSortBy(col);
      setSortDir('asc');
    }
    setPage(0);
  }

  function handleFilterChange() {
    setPage(0);
  }

  async function handleBlock() {
    if (!blockTarget) return;
    setBlocking(true);
    try {
      await api.suppressLead(blockTarget.id);
      enqueueSnackbar(`${blockTarget.email} blocked.`, { variant: 'info' });
      setBlockTarget(null);
      if (!isMobile) fetchLeads();
      else fetchMobilePage1();
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Block failed', { variant: 'error' });
    } finally {
      setBlocking(false);
    }
  }

  function handleExport() {
    const token = getToken();
    const url = `${api.exportCsvUrl()}${token ? `?token=${encodeURIComponent(token)}` : ''}`;
    window.open(url, '_blank', 'noopener');
  }

  async function handleImportSubmit() {
    setImporting(true);
    setImportResult(null);
    try {
      let imported = 0;
      let skipped = 0;
      let invalid = 0;
      if (importTab === 'file') {
        if (importFiles.length === 0) return;
        for (const f of importFiles) {
          const res = await api.importExcel(f);
          imported += res.imported_count;
          skipped += res.skipped_existing_count;
          invalid += res.invalid_count;
        }
      } else {
        const tokens = pasteText
          .split(/[\n,;]+/)
          .map(s => s.trim())
          .filter(s => s.includes('@'));
        if (tokens.length === 0) {
          enqueueSnackbar('Paste at least one valid email address.', { variant: 'warning' });
          setImporting(false);
          return;
        }
        const items = tokens.map(em => {
          const email = em.toLowerCase();
          const dom = email.split('@')[1] || 'company.com';
          const comp = dom.split('.')[0].replace(/[-_]/g, ' ');
          return {
            company_name: comp.charAt(0).toUpperCase() + comp.slice(1),
            email,
          };
        });
        const res = await api.seedLeads(items);
        imported = res.imported_count;
        skipped = res.skipped_existing_count;
        invalid = res.invalid_count;
      }
      const summary = `Imported ${imported} new lead(s), skipped ${skipped} existing${invalid > 0 ? `, ${invalid} invalid` : ''}.`;
      setImportResult(summary);
      enqueueSnackbar(summary, { variant: 'success' });
      setImportFiles([]);
      setPasteText('');
      if (!isMobile) fetchLeads();
      else fetchMobilePage1();
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Import failed', { variant: 'error' });
    } finally {
      setImporting(false);
    }
  }

  function clearFilters() {
    setQ('');
    setCity('');
    setVerifyFilter('ALL');
    setStatusTab('ALL');
    setPage(0);
  }

  const hasFilters = q || city || verifyFilter !== 'ALL' || statusTab !== 'ALL';

  return (
    <div className={styles.root}>
      <div className={styles.toolbar}>
        <Typography variant="h6" sx={{ flexShrink: 0, fontWeight: 700 }}>
          Contacts
          {total > 0 && (
            <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>
              ({total.toLocaleString()} total)
            </Typography>
          )}
        </Typography>
        <div className={styles.toolbarActions}>
          <Tooltip title="Refresh">
            <IconButton size="small" onClick={() => { if (!isMobile) fetchLeads(); else fetchMobilePage1(); }}>
              <RefreshIcon fontSize="small" />
            </IconButton>
          </Tooltip>
          <Button size="small" startIcon={<UploadFileIcon />} onClick={() => { setImportResult(null); setImportOpen(true); }} variant="outlined">
            Import
          </Button>
          <Button size="small" startIcon={<DownloadIcon />} onClick={handleExport} variant="outlined">
            Export CSV
          </Button>
        </div>
      </div>

      <div className={styles.filters}>
        <TextField
          size="small"
          placeholder="Search company or email…"
          value={q}
          onChange={e => { setQ(e.target.value); handleFilterChange(); }}
          className={styles.searchInput}
          slotProps={{
            input: {
              startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment>,
              endAdornment: q ? (
                <InputAdornment position="end">
                  <IconButton size="small" onClick={() => { setQ(''); handleFilterChange(); }}>
                    <ClearIcon fontSize="small" />
                  </IconButton>
                </InputAdornment>
              ) : null,
            },
          }}
        />
        <TextField
          size="small"
          placeholder="Filter city…"
          value={city}
          onChange={e => { setCity(e.target.value); handleFilterChange(); }}
          className={styles.cityInput}
        />
        <Select
          size="small"
          value={verifyFilter}
          onChange={e => { setVerifyFilter(e.target.value); handleFilterChange(); }}
          className={styles.verifySelect}
        >
          {VERIFY_OPTIONS.map(o => (
            <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>
          ))}
        </Select>
        {hasFilters && (
          <Button size="small" color="inherit" onClick={clearFilters} startIcon={<ClearIcon />}>
            Clear
          </Button>
        )}
      </div>

      <Tabs
        value={statusTab}
        onChange={(_, v) => { setStatusTab(v); setPage(0); }}
        variant="scrollable"
        scrollButtons="auto"
        sx={{ borderBottom: 1, borderColor: 'divider', mb: 1, minHeight: 40 }}
      >
        {MAIL_STATUS_TABS.map(t => (
          <Tab key={t.value} value={t.value} label={t.label} sx={{ minHeight: 40, textTransform: 'none' }} />
        ))}
      </Tabs>

      {error && (
        <Alert severity="error" action={
          <Button size="small" onClick={fetchLeads}>Retry</Button>
        }>{error}</Alert>
      )}

      {isMobile ? (
        <div id="mobileScrollParent" className={styles.mobileList}>
          {mobileLoading && mobileLeads.length === 0 ? (
            Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} variant="rounded" height={90} sx={{ mb: 1 }} />)
          ) : mobileLeads.length === 0 ? (
            <div className={styles.emptyState}>
              <Typography color="text.secondary">No leads match your filters.</Typography>
              {hasFilters && <Button size="small" onClick={clearFilters}>Clear Filters</Button>}
            </div>
          ) : (
            <InfiniteScroll
              dataLength={mobileLeads.length}
              next={fetchMobileNext}
              hasMore={mobileHasMore}
              loader={<CircularProgress size={20} sx={{ display: 'block', mx: 'auto', my: 2 }} />}
              endMessage={<Typography variant="caption" color="text.secondary" sx={{ display: 'block', textAlign: 'center', py: 2 }}>All leads loaded</Typography>}
              scrollableTarget="mobileScrollParent"
            >
              {mobileLeads.map(lead => <LeadCard key={lead.id} lead={lead} onBlock={() => setBlockTarget(lead)} />)}
            </InfiniteScroll>
          )}
        </div>
      ) : (
        <Paper elevation={0} sx={{ border: '1px solid rgba(0,0,0,0.08)', borderRadius: 2, overflow: 'hidden' }}>
          <TableContainer>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {([
                    { id: 'company_name', label: 'Company' },
                    { id: 'email', label: 'Email' },
                    { id: 'city', label: 'City' },
                    { id: 'verification_status', label: 'Email Health' },
                    { id: 'mail_status', label: 'Status' },
                    { id: 'mail_sent_at', label: 'Sent At' },
                  ] as { id: SortKey; label: string }[]).map(col => (
                    <TableCell key={col.id} sortDirection={sortBy === col.id ? sortDir : false}>
                      <TableSortLabel
                        active={sortBy === col.id}
                        direction={sortBy === col.id ? sortDir : 'asc'}
                        onClick={() => handleSort(col.id)}
                      >
                        {col.label}
                      </TableSortLabel>
                    </TableCell>
                  ))}
                  <TableCell align="right">Actions</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {loading ? (
                  Array.from({ length: rowsPerPage }).map((_, i) => (
                    <TableRow key={i}>
                      {Array.from({ length: 7 }).map((_, j) => (
                        <TableCell key={j}><Skeleton variant="text" /></TableCell>
                      ))}
                    </TableRow>
                  ))
                ) : leads.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} align="center" sx={{ py: 6 }}>
                      <Typography color="text.secondary">No leads match your filters.</Typography>
                      {hasFilters && <Button size="small" sx={{ mt: 1 }} onClick={clearFilters}>Clear Filters</Button>}
                    </TableCell>
                  </TableRow>
                ) : (
                  leads.map(lead => (
                    <TableRow key={lead.id} hover>
                      <TableCell>
                        <Typography variant="body2" sx={{ fontWeight: 500 }}>{lead.company_name}</Typography>
                        <Typography variant="caption" color="text.secondary">{lead.role_title}</Typography>
                      </TableCell>
                      <TableCell sx={{ fontFamily: 'monospace', fontSize: '0.8rem' }}>{lead.email}</TableCell>
                      <TableCell>{lead.city ?? '—'}</TableCell>
                      <TableCell>{verifyChip(lead.verification_status)}</TableCell>
                      <TableCell>
                        {statusChip(lead.mail_status, lead.verification_status)}
                        {lead.status_reason && (
                          <Tooltip title={lead.status_reason}>
                            <Typography
                              variant="caption"
                              color="error"
                              sx={{
                                display: 'block',
                                mt: 0.4,
                                maxWidth: 230,
                                whiteSpace: 'nowrap',
                                overflow: 'hidden',
                                textOverflow: 'ellipsis',
                              }}
                            >
                              {lead.status_reason}
                            </Typography>
                          </Tooltip>
                        )}
                      </TableCell>
                      <TableCell sx={{ fontSize: '0.75rem', color: '#6b7280' }}>
                        {lead.mail_sent_at ? new Date(lead.mail_sent_at).toLocaleString() : '—'}
                      </TableCell>
                      <TableCell align="right">
                        {lead.verification_status !== 'BLOCKED' && lead.mail_status !== 'suppressed' && (
                          <Tooltip title="Block this lead">
                            <IconButton size="small" color="error" onClick={() => setBlockTarget(lead)}>
                              <BlockIcon fontSize="small" />
                            </IconButton>
                          </Tooltip>
                        )}
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </TableContainer>
          <Divider />
          <TablePagination
            component="div"
            count={total}
            page={page}
            rowsPerPage={rowsPerPage}
            onPageChange={(_, p) => setPage(p)}
            onRowsPerPageChange={e => { setRowsPerPage(parseInt(e.target.value, 10)); setPage(0); }}
            rowsPerPageOptions={[10, 25, 50, 100]}
          />
        </Paper>
      )}

      <Dialog open={Boolean(blockTarget)} onClose={() => setBlockTarget(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Block this lead?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            <strong>{blockTarget?.email}</strong> will be suppressed and no emails will be sent to them.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setBlockTarget(null)}>Cancel</Button>
          <Button
            color="error"
            variant="contained"
            disabled={blocking}
            startIcon={blocking ? <CircularProgress size={14} color="inherit" /> : undefined}
            onClick={handleBlock}
          >
            {blocking ? 'Blocking…' : 'Block'}
          </Button>
        </DialogActions>
      </Dialog>

      <Dialog open={importOpen} onClose={() => !importing && setImportOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle>Import Email Batches</DialogTitle>
        <DialogContent>
          <Tabs
            value={importTab}
            onChange={(_, v: 'file' | 'paste') => setImportTab(v)}
            sx={{ borderBottom: 1, borderColor: 'divider', mb: 2 }}
          >
            <Tab value="file" label="Upload Excel / CSV / JSON" sx={{ textTransform: 'none' }} />
            <Tab value="paste" label="Paste Emails" sx={{ textTransform: 'none' }} />
          </Tabs>

          {importTab === 'file' ? (
            <div>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                Select one or multiple <code>.xlsx</code>, <code>.xls</code>, <code>.csv</code>, or <code>.json</code> batch files. Existing emails are automatically skipped.
              </Typography>
              <Button component="label" variant="outlined" startIcon={<UploadFileIcon />}>
                {importFiles.length > 0 ? `${importFiles.length} file(s) selected` : 'Choose Batch File(s)'}
                <input
                  type="file"
                  hidden
                  multiple
                  accept=".xlsx,.xls,.csv,.json"
                  onChange={e => setImportFiles(Array.from(e.target.files ?? []))}
                />
              </Button>
              {importFiles.length > 0 && (
                <Typography variant="caption" sx={{ display: 'block', mt: 1, color: 'text.secondary' }}>
                  {importFiles.map(f => f.name).join(', ')}
                </Typography>
              )}
            </div>
          ) : (
            <TextField
              multiline
              rows={6}
              fullWidth
              size="small"
              label="Emails (one per line or comma-separated)"
              placeholder={'hr@company1.com\ncareers@company2.io'}
              value={pasteText}
              onChange={e => setPasteText(e.target.value)}
            />
          )}

          {importResult && (
            <Alert severity="success" sx={{ mt: 2 }}>
              {importResult}
            </Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setImportOpen(false)} disabled={importing}>Close</Button>
          <Button
            variant="contained"
            disabled={importing || (importTab === 'file' ? importFiles.length === 0 : !pasteText.trim())}
            startIcon={importing ? <CircularProgress size={14} color="inherit" /> : <UploadFileIcon />}
            onClick={handleImportSubmit}
          >
            {importing ? 'Importing…' : 'Import Leads'}
          </Button>
        </DialogActions>
      </Dialog>
    </div>
  );
}

function LeadCard({ lead, onBlock }: { lead: Lead; onBlock: () => void }) {
  return (
    <Paper className={styles.leadCard} elevation={0}>
      <div className={styles.leadCardTop}>
        <div>
          <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>{lead.company_name}</Typography>
          <Typography variant="caption" color="text.secondary">{lead.role_title}</Typography>
        </div>
        <div className={styles.leadCardChips}>
          {verifyChip(lead.verification_status)}
          {statusChip(lead.mail_status, lead.verification_status)}
        </div>
      </div>
      <Typography variant="body2" sx={{ fontFamily: 'monospace', fontSize: '0.78rem', mt: 0.5 }}>
        {lead.email}
      </Typography>
      {lead.status_reason && (
        <Typography variant="caption" color="error" sx={{ display: 'block', mt: 0.25 }}>
          Reason: {lead.status_reason}
        </Typography>
      )}
      <div className={styles.leadCardBottom}>
        <Typography variant="caption" color="text.secondary">{lead.city ?? '—'}</Typography>
        {lead.verification_status !== 'BLOCKED' && lead.mail_status !== 'suppressed' && (
          <IconButton size="small" color="error" onClick={onBlock} aria-label="Block lead">
            <BlockIcon fontSize="small" />
          </IconButton>
        )}
      </div>
    </Paper>
  );
}
