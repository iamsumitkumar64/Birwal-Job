'use client';

import { useEffect, useRef } from 'react';
import { getToken } from '@/service/api.service';

export interface LiveEvent {
  user_id: string | null;
  type: string;
  data: Record<string, unknown>;
}

function getWsUrl(token: string): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) {
    return `${configured.replace(/\/$/, '')}/ws/events?token=${encodeURIComponent(token)}`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const host = window.location.hostname;
  return `${proto}//${host}:8005/ws/events?token=${encodeURIComponent(token)}`;
}

export function useEventSocket(
  onEvent: (evt: LiveEvent) => void,
  onReconnect?: () => void
) {
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;
  const reconnectRef = useRef(onReconnect);
  reconnectRef.current = onReconnect;

  useEffect(() => {
    const token = getToken();
    if (!token || typeof window === 'undefined') return;

    let ws: WebSocket | null = null;
    let closedByCleanup = false;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;

    function connect() {
      const currentToken = getToken();
      if (!currentToken || closedByCleanup) return;
      ws = new WebSocket(getWsUrl(currentToken));

      ws.onopen = () => {
        const wasReconnect = attempt > 0;
        attempt = 0;
        if (wasReconnect && reconnectRef.current) {
          reconnectRef.current();
        }
      };

      ws.onmessage = (msg) => {
        try {
          const parsed = JSON.parse(msg.data) as LiveEvent;
          handlerRef.current(parsed);
        } catch {
          /* ignore malformed event */
        }
      };

      ws.onclose = () => {
        if (closedByCleanup) return;
        const delay = Math.min(15000, 1000 * Math.pow(2, attempt));
        attempt += 1;
        retryTimer = setTimeout(connect, delay);
      };
    }

    connect();

    return () => {
      closedByCleanup = true;
      if (retryTimer) clearTimeout(retryTimer);
      if (ws) ws.close();
    };
  }, []);
}
