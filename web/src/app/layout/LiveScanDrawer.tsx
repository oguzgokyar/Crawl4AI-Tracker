import { useMutation } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, ExternalLink, Play, ShieldAlert, Square, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import { EngineBadge, RankBadge } from '@/shared/components/Metrics';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Badge, Button, Card, Sheet } from '@/shared/ui/primitives';

export function LiveScanDrawer() {
  const open = useWorkspaceStore((s) => s.liveDrawerOpen);
  const setOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);
  const status = useLiveScanStore((s) => s.status);
  const setStatus = useLiveScanStore((s) => s.setStatus);

  const pct = status.total_steps > 0 ? Math.min(100, Math.round((status.completed_steps / status.total_steps) * 100)) : 0;

  const stopMut = useMutation({
    mutationFn: () => apiFetch<typeof status>('/scanner/stop', { method: 'POST' }),
    onSuccess: (s) => {
      setStatus(s);
      toast.info('Tarama durduruldu.');
    },
  });

  const clearMut = useMutation({
    mutationFn: () => apiFetch<typeof status>('/scanner/clear', { method: 'POST' }),
    onSuccess: (s) => setStatus(s),
  });

  const launchCaptchaMut = useMutation({
    mutationFn: () => apiFetch<{ success: boolean; message: string; novnc_url?: string }>('/scanner/captcha/launch', { method: 'POST' }),
    onSuccess: (res) => {
      toast.info(res.message);
      if (res.novnc_url) window.open(res.novnc_url, '_blank');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const resolveCaptchaMut = useMutation({
    mutationFn: () => apiFetch<{ success: boolean; message: string }>('/scanner/captcha/resolve', { method: 'POST' }),
    onSuccess: (res) => toast.success(res.message),
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <Sheet
      open={open}
      onClose={() => setOpen(false)}
      title="Canlı Tarama Monitörü"
      subtitle={status.domain ? `${status.domain} — ${status.phase_title || status.state}` : 'Aktif tarama yok'}
      widthClass="max-w-lg"
    >
      <div className="space-y-4">
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Badge tone={status.paused_for_captcha ? 'amber' : status.is_scanning ? 'accent' : 'neutral'}>
                {status.paused_for_captcha
                  ? 'CAPTCHA Bekliyor'
                  : status.is_scanning
                    ? 'Taranıyor'
                    : 'Hazır'}
              </Badge>
              {status.domain ? <span className="text-xs font-medium text-fg-primary">{status.domain}</span> : null}
            </div>
            <span className="text-xs font-mono text-fg-secondary tabular-nums">
              {status.completed_steps}/{status.total_steps} ({pct}%)
            </span>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-bg-elevated">
            <div
              className="h-full rounded-full bg-accent transition-all duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>

          <div className="flex items-center justify-between text-[11px] text-fg-muted">
            <span className="truncate">
              Aktif kelime: <strong className="text-fg-primary font-mono">{status.current_keyword || '—'}</strong>
            </span>
            <div className="flex items-center gap-1.5 shrink-0">
              {status.is_scanning ? (
                <Button size="sm" variant="danger" onClick={() => stopMut.mutate()} disabled={stopMut.isPending}>
                  <Square className="h-3 w-3" /> Durdur
                </Button>
              ) : null}
              <Button size="sm" variant="ghost" onClick={() => clearMut.mutate()} disabled={clearMut.isPending}>
                <Trash2 className="h-3 w-3" /> Temizle
              </Button>
            </div>
          </div>
        </Card>

        {status.paused_for_captcha ? (
          <Card className="p-4 border-amber-500/40 bg-amber-500/5 space-y-3">
            <div className="flex items-start gap-2.5">
              <ShieldAlert className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <h3 className="text-xs font-semibold text-amber-300">Google CAPTCHA Doğrulaması Gerekli</h3>
                <p className="text-[11px] text-fg-secondary">
                  Engellenen kelime: <span className="font-mono text-fg-primary">{status.blocked_keyword || '—'}</span>.
                  Doğrulama tarayıcısını açıp CAPTCHA'yı çözün, arama sonuçları açılınca <strong>tarayıcı penceresini kapatın</strong> ve ardından devam ettirin.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => launchCaptchaMut.mutate()} disabled={launchCaptchaMut.isPending}>
                <ExternalLink className="h-3.5 w-3.5" /> Doğrulama Tarayıcısını Aç
              </Button>
              <Button size="sm" variant="primary" onClick={() => resolveCaptchaMut.mutate()} disabled={resolveCaptchaMut.isPending}>
                <Play className="h-3.5 w-3.5" /> Çözdüm, Devam Ettir
              </Button>
            </div>
          </Card>
        ) : null}

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-medium uppercase tracking-wider text-fg-muted">
              Canlı Sonuç Akışı ({status.logs.length})
            </span>
          </div>

          {status.logs.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border-subtle py-10 text-center text-xs text-fg-muted">
              Henüz tarama çıktısı yok.
            </div>
          ) : (
            <div className="space-y-1.5">
              {status.logs.map((entry, idx) => (
                <div
                  key={`${entry.time}-${entry.keyword}-${idx}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    {entry.found ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                    ) : (
                      <AlertTriangle className="h-3.5 w-3.5 text-fg-muted shrink-0" />
                    )}
                    <span className="truncate font-medium text-fg-primary">{entry.keyword}</span>
                    <EngineBadge engine={entry.engine} />
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <RankBadge rank={entry.rank} />
                    <span className="text-[10px] font-mono text-fg-muted">{entry.time}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </Sheet>
  );
}
