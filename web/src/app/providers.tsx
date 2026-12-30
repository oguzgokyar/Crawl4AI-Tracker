import { useEffect, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { Toaster, toast } from 'sonner';
import type { ScanLogEntry, ScanStatus } from '@/shared/api/types';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { useWorkspaceStore } from '@/shared/stores/workspace';

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function WebSocketBridge() {
  const qc = useQueryClient();
  const setConnected = useLiveScanStore((s) => s.setConnected);
  const setStatus = useLiveScanStore((s) => s.setStatus);
  const markUpdated = useLiveScanStore((s) => s.markUpdated);
  const pruneRecentUpdates = useLiveScanStore((s) => s.pruneRecentUpdates);
  const setLiveDrawerOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: number | null = null;
    let liveInvalidateTimer: number | null = null;
    let disposed = false;

    const scheduleLiveRefresh = (domain?: string | null) => {
      if (liveInvalidateTimer !== null) return;
      liveInvalidateTimer = window.setTimeout(() => {
        liveInvalidateTimer = null;
        if (domain) {
          void qc.invalidateQueries({ queryKey: ['rankings', domain] });
          void qc.invalidateQueries({ queryKey: ['keyword-detail', domain] });
          void qc.invalidateQueries({ queryKey: ['matrix', domain] });
          void qc.invalidateQueries({ queryKey: ['overview', domain] });
          void qc.invalidateQueries({ queryKey: ['overview-movers', domain] });
        } else {
          void qc.invalidateQueries({ queryKey: ['rankings'] });
          void qc.invalidateQueries({ queryKey: ['keyword-detail'] });
          void qc.invalidateQueries({ queryKey: ['matrix'] });
        }
      }, 300);
    };

    const connect = () => {
      if (disposed) return;
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      ws = new WebSocket(`${proto}//${window.location.host}/ws/events`);

      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!disposed) {
          timer = window.setTimeout(connect, 3000);
        }
      };
      ws.onerror = () => ws?.close();

      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data) as {
            type: string;
            status?: ScanStatus;
            entry?: ScanLogEntry;
            domain?: string;
            outcome?: string;
            error?: string;
          };
          if (msg.status) {
            setStatus(msg.status);
          }
          if (msg.type === 'scan.progress') {
            if (msg.entry) {
              markUpdated(msg.entry.engine, msg.entry.device, msg.entry.keyword);
              window.setTimeout(() => pruneRecentUpdates(), 2600);
            }
            scheduleLiveRefresh(msg.status?.domain ?? msg.domain);
          } else if (msg.type === 'scan.captcha_paused') {
            toast.warning('Google CAPTCHA algılandı — doğrulama gerekiyor.');
            setLiveDrawerOpen(true);
            scheduleLiveRefresh(msg.status?.domain ?? msg.domain);
          } else if (msg.type === 'scan.completed') {
            if (msg.outcome === 'completed') {
              toast.success(`${msg.domain ?? 'Proje'} taraması tamamlandı.`);
            } else {
              toast.info(`${msg.domain ?? 'Proje'} taraması durduruldu.`);
            }
            void qc.invalidateQueries({ queryKey: ['projects'] });
            void qc.invalidateQueries({ queryKey: ['overview'] });
            void qc.invalidateQueries({ queryKey: ['overview-movers'] });
            void qc.invalidateQueries({ queryKey: ['rankings'] });
            void qc.invalidateQueries({ queryKey: ['keyword-detail'] });
            void qc.invalidateQueries({ queryKey: ['matrix'] });
            void qc.invalidateQueries({ queryKey: ['runs'] });
          } else if (msg.type === 'scan.error' && msg.error) {
            toast.error(`Tarama hatası: ${msg.error}`);
          }
        } catch {
          // ignore malformed ws frame
        }
      };
    };

    connect();
    return () => {
      disposed = true;
      if (timer) window.clearTimeout(timer);
      if (liveInvalidateTimer) window.clearTimeout(liveInvalidateTimer);
      ws?.close();
    };
  }, [qc, setConnected, setLiveDrawerOpen, setStatus, markUpdated, pruneRecentUpdates]);

  return null;
}

export function AppProviders({ children }: { children: ReactNode }) {
  const theme = useWorkspaceStore((s) => s.theme);
  return (
    <QueryClientProvider client={queryClient}>
      <WebSocketBridge />
      {children}
      <Toaster theme={theme} position="bottom-right" richColors closeButton />
    </QueryClientProvider>
  );
}
