'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import {
  Alert, Button, Chip, CircularProgress, FormControlLabel, Paper,
  Switch, TextField, Tooltip, Typography,
} from '@mui/material';
import SearchIcon from '@mui/icons-material/ManageSearch';
import StopIcon from '@mui/icons-material/StopCircleOutlined';
import PeopleIcon from '@mui/icons-material/PeopleAlt';
import SendIcon from '@mui/icons-material/SendOutlined';
import ArrowForwardIcon from '@mui/icons-material/ArrowForward';
import { api } from '@/service/api.service';
import { useAppContext } from '@/component/app-shell';
import { ChipInput } from '@/component/chip-input';
import { useSnackbar } from 'notistack';
import styles from './discover-view.module.css';

function parseCsvList(val?: string | null): string[] {
  if (!val) return [];
  return val.split(',').map((s) => s.trim()).filter(Boolean);
}

export function DiscoverView() {
  const { user, setUser, outreachStatus, crawlerRunning, stoppingSearch, handleStopSearch, subscribeEvents } =
    useAppContext();
  const { enqueueSnackbar } = useSnackbar();
  const router = useRouter();

  const [roles, setRoles] = useState<string[]>(() => parseCsvList(user?.discovery_roles));
  const [cities, setCities] = useState<string[]>(() => parseCsvList(user?.discovery_cities));
  const [target, setTarget] = useState(String(user?.discovery_target_leads ?? 100));
  const [useAi, setUseAi] = useState(true);
  const [searching, setSearching] = useState(false);
  const [totalLeads, setTotalLeads] = useState<number | null>(null);
  const [loadingLeads, setLoadingLeads] = useState(true);
  const [submitted, setSubmitted] = useState(false);

  useEffect(() => {
    api.listLeads({ page: 1, page_size: 1 })
      .then(r => setTotalLeads(r.total))
      .catch(() => setTotalLeads(null))
      .finally(() => setLoadingLeads(false));
  }, []);

  useEffect(() => {
    return subscribeEvents(evt => {
      if (evt.type === 'discovery:lead_added') {
        setTotalLeads(prev => (prev ?? 0) + 1);
      } else if (evt.type === 'leads:imported') {
        const added = Number(evt.data?.imported_count ?? 0);
        if (added > 0) setTotalLeads(prev => (prev ?? 0) + added);
      } else if (evt.type === 'leads:suppressed') {
        setTotalLeads(prev => Math.max(0, (prev ?? 1) - 1));
      }
    });
  }, [subscribeEvents]);

  const rolesError = roles.length === 0 ? 'Add at least one job role' : '';
  const citiesError = cities.length === 0 ? 'Add at least one city' : '';
  const targetNum = parseInt(target, 10);
  const targetError = isNaN(targetNum) || targetNum < 1 ? 'Must be a positive number' : '';

  async function handleFind(e: React.FormEvent) {
    e.preventDefault();
    setSubmitted(true);
    if (rolesError || citiesError || targetError) return;
    setSearching(true);
    try {
      const payload = {
        roles,
        cities,
        days_old: 30,
        target_leads: targetNum,
        use_ai: useAi,
      };
      await api.updateProfile({
        discovery_roles: roles.join(', '),
        discovery_cities: cities.join(', '),
        discovery_target_leads: targetNum,
      }).then(u => setUser(u)).catch(() => {});

      await api.findLeads(payload);
      enqueueSnackbar('Search started — new contacts will appear in the Contacts tab.', { variant: 'success' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to start search', { variant: 'error' });
    } finally {
      setSearching(false);
    }
  }

  const sentToday = outreachStatus?.daily_sent ?? 0;
  const dailyLimit = outreachStatus?.daily_limit ?? 0;
  const queueSize = (outreachStatus?.pending ?? 0) + (outreachStatus?.locked ?? 0);

  return (
    <div className={styles.root}>
      <div className={styles.statsGrid}>
        <StatCard
          label="Verified Contacts"
          value={loadingLeads ? '…' : (totalLeads ?? 0).toLocaleString()}
          color="#059669"
          icon={<PeopleIcon fontSize="small" />}
        />
        <StatCard
          label="Waiting to Send"
          value={queueSize.toLocaleString()}
          color="#0d9488"
          icon={<SendIcon fontSize="small" />}
        />
        <StatCard
          label="Sent Today"
          value={dailyLimit > 0 ? `${sentToday} / ${dailyLimit}` : sentToday.toLocaleString()}
          color="#047857"
          icon={<SendIcon fontSize="small" />}
        />
        <StatCard
          label="Email Search"
          value={crawlerRunning ? 'Searching...' : 'Ready'}
          color={crawlerRunning ? '#d97706' : '#475569'}
          chip={crawlerRunning ? 'Live' : undefined}
          chipColor={crawlerRunning ? 'warning' : undefined}
        />
      </div>

      <Paper component="form" onSubmit={handleFind} className={styles.findCard} elevation={0}>
        <div className={styles.cardHeader}>
          <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>Find HR Emails</Typography>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <Tooltip title="Use AI to find better company career pages and hidden emails (never makes up fake emails)">
              <FormControlLabel
                control={<Switch size="small" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} disabled={crawlerRunning} />}
                label={<Typography variant="caption">Smart AI Search</Typography>}
              />
            </Tooltip>
            {crawlerRunning && (
              <Chip size="small" color="warning" label="Search running" variant="outlined" />
            )}
          </div>
        </div>

        {crawlerRunning && (
          <Alert severity="info" sx={{ mb: 2 }}>
            A search is already running. Stop it first or wait for it to finish.
          </Alert>
        )}

        <div className={styles.findGrid}>
          <ChipInput
            label="Job Roles"
            value={roles}
            onChange={setRoles}
            placeholder="Software Engineer, Backend Developer"
            helperText={submitted && rolesError ? rolesError : 'Type a role and press Enter or comma'}
            error={submitted && Boolean(rolesError)}
            disabled={crawlerRunning}
            suggestions={['Software Engineer', 'Backend Developer', 'Full Stack Developer', 'Frontend Developer', 'DevOps Engineer']}
          />
          <ChipInput
            label="Target Cities"
            value={cities}
            onChange={setCities}
            placeholder="Bangalore, Mumbai, Delhi"
            helperText={submitted && citiesError ? citiesError : 'Type a city and press Enter or comma'}
            error={submitted && Boolean(citiesError)}
            disabled={crawlerRunning}
            suggestions={['Bangalore', 'Mumbai', 'Delhi', 'Hyderabad', 'Pune', 'Gurugram', 'Noida', 'Remote']}
          />
          <TextField
            label="Target Leads"
            size="small"
            type="number"
            value={target}
            onChange={e => setTarget(e.target.value)}
            slotProps={{ htmlInput: { min: 1, max: 2000 } }}
            helperText={targetError || 'Max leads to discover in this run'}
            error={Boolean(targetError) && target !== ''}
            disabled={crawlerRunning}
          />
          <div className={styles.findActions}>
            {crawlerRunning ? (
              <Tooltip title="Stop the running search">
                <span>
                  <Button
                    variant="outlined"
                    color="error"
                    startIcon={stoppingSearch ? <CircularProgress size={14} color="inherit" /> : <StopIcon />}
                    onClick={handleStopSearch}
                    disabled={stoppingSearch}
                  >
                    {stoppingSearch ? 'Stopping…' : 'Stop Search'}
                  </Button>
                </span>
              </Tooltip>
            ) : (
              <Button
                type="submit"
                variant="contained"
                startIcon={searching ? <CircularProgress size={14} color="inherit" /> : <SearchIcon />}
                disabled={searching || Boolean(rolesError) || Boolean(citiesError) || Boolean(targetError)}
              >
                {searching ? 'Starting…' : 'Find HR Emails'}
              </Button>
            )}
          </div>
        </div>
      </Paper>

      <div className={styles.nextSteps}>
        <Typography variant="caption" color="text.secondary" sx={{ mb: 1, display: 'block' }}>
          Next steps
        </Typography>
        <div className={styles.stepCards}>
          <button type="button" className={styles.stepCard} onClick={() => router.push('/leads')}>
            <PeopleIcon sx={{ color: '#059669', fontSize: 22 }} />
            <div>
              <div className={styles.stepTitle}>View Contacts</div>
              <div className={styles.stepDesc}>Browse, filter and manage your saved contacts</div>
            </div>
            <ArrowForwardIcon sx={{ color: '#059669', fontSize: 18 }} />
          </button>
          <button type="button" className={styles.stepCard} onClick={() => router.push('/outreach')}>
            <SendIcon sx={{ color: '#0d9488', fontSize: 22 }} />
            <div>
              <div className={styles.stepTitle}>Write &amp; Send Emails</div>
              <div className={styles.stepDesc}>Write your message and start sending</div>
            </div>
            <ArrowForwardIcon sx={{ color: '#059669', fontSize: 18 }} />
          </button>
        </div>
      </div>
    </div>
  );
}

function StatCard({
  label, value, color, icon, chip, chipColor,
}: {
  label: string;
  value: string;
  color: string;
  icon?: React.ReactNode;
  chip?: string;
  chipColor?: 'warning' | 'success' | 'error' | 'info';
}) {
  return (
    <Paper className={styles.statCard} elevation={0}>
      <div className={styles.statTop}>
        {icon && (
          <span
            style={{
              color,
              backgroundColor: `${color}14`,
              padding: 7,
              borderRadius: 10,
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            {icon}
          </span>
        )}
        {chip && (
          <Chip size="small" label={chip} color={chipColor} variant="outlined" sx={{ ml: 'auto' }} />
        )}
      </div>
      <Typography variant="h5" sx={{ color, fontWeight: 700, letterSpacing: '-0.02em', mt: 0.5 }}>
        {value}
      </Typography>
      <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 500 }}>
        {label}
      </Typography>
    </Paper>
  );
}
