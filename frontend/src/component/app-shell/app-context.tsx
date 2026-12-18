'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api, getToken, setToken, User, OutreachStatus } from '@/service/api.service';
import { LiveEvent, useEventSocket } from '@/service/event-socket.service';
import { useSnackbar } from 'notistack';

interface AppContextValue {
  user: User | null;
  setUser: (u: User | null) => void;
  checking: boolean;
  outreachStatus: OutreachStatus | null;
  crawlerRunning: boolean;
  cancellingQueue: boolean;
  stoppingSearch: boolean;
  handleClearQueue: () => void;
  handleStopSearch: () => void;
  signOut: () => void;
  subscribeEvents: (handler: (evt: LiveEvent) => void) => () => void;
  refreshOutreachStatus: () => void;
}

const AppContext = createContext<AppContextValue | null>(null);

export function useAppContext(): AppContextValue {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useAppContext must be used inside AppProvider');
  return ctx;
}

export function AppProvider({ children }: { children: React.ReactNode }) {
  const { enqueueSnackbar } = useSnackbar();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  const [outreachStatus, setOutreachStatus] = useState<OutreachStatus | null>(null);
  const [crawlerRunning, setCrawlerRunning] = useState(false);
  const [cancellingQueue, setCancellingQueue] = useState(false);
  const [stoppingSearch, setStoppingSearch] = useState(false);

  const subscribersRef = useRef<Set<(evt: LiveEvent) => void>>(new Set());
  const refreshTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function subscribeEvents(handler: (evt: LiveEvent) => void) {
    subscribersRef.current.add(handler);
    return () => { subscribersRef.current.delete(handler); };
  }

  const refreshOutreachStatus = useCallback(async () => {
    try {
      const status = await api.outreachStatus();
      setOutreachStatus(status);
    } catch { /* silent */ }
  }, []);

  const scheduleRefreshOutreachStatus = useCallback(() => {
    if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
    refreshTimerRef.current = setTimeout(() => {
      refreshTimerRef.current = null;
      refreshOutreachStatus();
    }, 250);
  }, [refreshOutreachStatus]);

  useEffect(() => {
    return () => {
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current);
    };
  }, []);

  const handleSocketEvent = useCallback((evt: LiveEvent) => {
    if (evt.type === 'cron:status') {
      const cronPayload = evt.data as unknown as NonNullable<OutreachStatus['cron']>;
      setOutreachStatus(prev => {
        if (!prev) {
          scheduleRefreshOutreachStatus();
          return prev;
        }
        return { ...prev, cron: cronPayload };
      });
    } else if (
      evt.type === 'outreach:queued' ||
      evt.type === 'outreach:expanded' ||
      evt.type === 'outreach:in_progress' ||
      evt.type === 'outreach:sent' ||
      evt.type === 'outreach:failed' ||
      evt.type === 'outreach:cancelled' ||
      evt.type === 'outreach:circuit_breaker' ||
      evt.type === 'outreach:bounces_synced' ||
      evt.type === 'settings:updated'
    ) {
      scheduleRefreshOutreachStatus();
    } else if (evt.type === 'discovery:queued' || evt.type === 'discovery:started') {
      setCrawlerRunning(true);
    } else if (evt.type === 'discovery:completed') {
      setCrawlerRunning(false);
    }
    subscribersRef.current.forEach(h => h(evt));
  }, [scheduleRefreshOutreachStatus]);

  const handleSocketReconnect = useCallback(() => {
    refreshOutreachStatus();
    api.crawlerStatus().then(st => setCrawlerRunning(st.is_running)).catch(() => {});
  }, [refreshOutreachStatus]);

  useEventSocket(handleSocketEvent, handleSocketReconnect);

  useEffect(() => {
    async function initUser() {
      const token = getToken();
      if (!token) { setChecking(false); return; }
      try {
        const u = await api.me();
        setUser(u);
        const [status, cStatus] = await Promise.allSettled([api.outreachStatus(), api.crawlerStatus()]);
        if (status.status === 'fulfilled') setOutreachStatus(status.value);
        if (cStatus.status === 'fulfilled') setCrawlerRunning(cStatus.value.is_running);
      } catch {
        setToken(null);
      } finally {
        setChecking(false);
      }
    }
    initUser();
  }, []);

  function signOut() {
    setToken(null);
    setUser(null);
  }

  async function handleClearQueue() {
    setCancellingQueue(true);
    try {
      const res = await api.cancelOutreach();
      enqueueSnackbar(`Cleared ${res.cancelled_count} queued emails.`, { variant: 'info' });
      refreshOutreachStatus();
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
      enqueueSnackbar('Search stopped.', { variant: 'info' });
    } catch (err) {
      enqueueSnackbar(err instanceof Error ? err.message : 'Failed to stop search', { variant: 'error' });
    } finally {
      setStoppingSearch(false);
    }
  }

  return (
    <AppContext.Provider value={{
      user, setUser, checking,
      outreachStatus, crawlerRunning,
      cancellingQueue, stoppingSearch,
      handleClearQueue, handleStopSearch,
      signOut, subscribeEvents, refreshOutreachStatus,
    }}>
      {children}
    </AppContext.Provider>
  );
}
