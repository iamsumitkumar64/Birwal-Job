'use client';

import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { api, getToken, setToken, User, OutreachStatus } from '@/lib/api';
import { LiveEvent, useEventSocket } from '@/lib/useEventSocket';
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

  useEventSocket(useCallback((evt: LiveEvent) => {
    if (evt.type === 'cron:status') {
      const data = evt.data as Partial<OutreachStatus>;
      setOutreachStatus(prev => prev ? { ...prev, ...data } : (data as OutreachStatus));
    } else if (evt.type === 'outreach:sent' || evt.type === 'outreach:failed' || evt.type === 'outreach:in_progress') {
      refreshOutreachStatus();
    } else if (evt.type === 'crawler:started') {
      setCrawlerRunning(true);
    } else if (evt.type === 'crawler:stopped' || evt.type === 'crawler:done') {
      setCrawlerRunning(false);
    }
    subscribersRef.current.forEach(h => h(evt));
  }, [refreshOutreachStatus]));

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
