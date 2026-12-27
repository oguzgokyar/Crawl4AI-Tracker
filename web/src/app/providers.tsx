import { useEffect, type ReactNode } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { Toaster, toast } from 'sonner';
import type { ScanStatus } from '@/shared/api/types';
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
  const setLiveDrawerOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: number | null = null;
    let disposed = false;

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
          const msg = JSON.parse(evt.data) as { type: string; status?: ScanStatus; domain?: string; outcome?: string; error?: string };
          if (msg.status) {
            setStatus(msg.status);
          }
          if (msg.type === 'scan.captcha_paused') {
            toast.warning('Google CAPTCHA algılandı — doğrulama gerekiyor.');
            setLiveDrawerOpen(true);
          } else if (msg.type === 'scan.completed') {
            if (msg.outcome === 'completed') {
              toast.success(`${msg.domain ?? 'Proje'} taraması tamamlandı.`);
            } else {
              toast.info(`${msg.domain ?? 'Proje'} taraması durduruldu.`);
            }
            void qc.invalidateQueries({ queryKey: ['projects'] });
            void qc.invalidateQueries({ queryKey: ['overview'] });
            void qc.invalidateQueries({ queryKey: ['rankings'] });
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
      ws?.close();
    };
  }, [qc, setConnected, setLiveDrawerOpen, setStatus]);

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
