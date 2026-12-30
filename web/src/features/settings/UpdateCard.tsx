import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowDownToLine, CheckCircle2, GitCommitHorizontal, RefreshCw, RotateCcw, TriangleAlert } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { UpdateCheck, UpdateStatus } from '@/shared/api/types';
import { cn, formatDateTime } from '@/shared/lib/cn';
import { Badge, Button, Card } from '@/shared/ui/primitives';

function formatKb(bytes: number): string {
  if (!bytes) return '—';
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function UpdateCard() {
  const qc = useQueryClient();
  const [restarting, setRestarting] = useState(false);
  const [liveStatus, setLiveStatus] = useState<UpdateStatus | null>(null);

  const { data: info, isFetching } = useQuery({
    queryKey: ['system-update-check'],
    queryFn: () => apiFetch<UpdateCheck>('/system/update/check'),
    staleTime: 300_000,
    retry: false,
  });

  const forceCheckMut = useMutation({
    mutationFn: () => apiFetch<UpdateCheck>('/system/update/check?force=true'),
    onSuccess: (fresh) => {
      qc.setQueryData(['system-update-check'], fresh);
      if (fresh.error) {
        toast.warning(fresh.error);
      } else if (fresh.update_available) {
        toast.info(`Yeni sürüm mevcut: ${fresh.latest_short_sha}`);
      } else {
        toast.success('Uygulama güncel.');
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const waitForRestart = (expectedSha?: string | null) => {
    setRestarting(true);
    let attempts = 0;
    const poll = window.setInterval(async () => {
      attempts += 1;
      if (attempts > 30) {
        window.clearInterval(poll);
        setRestarting(false);
        toast.warning('Worker yanıtı beklenenden uzun sürdü. Sayfayı yenileyebilirsiniz.');
        return;
      }
      try {
        const fresh = await apiFetch<UpdateCheck>('/system/update/check?force=true');
        if (!expectedSha || fresh.current_short_sha === expectedSha || attempts >= 4) {
          window.clearInterval(poll);
          toast.success(`Güncelleme aktif (${fresh.current_short_sha}). Sayfa yenileniyor...`);
          window.setTimeout(() => window.location.reload(), 600);
        }
      } catch {
        // Worker is mid-restart; retry on next tick
      }
    }, 1000);
  };

  const applyMut = useMutation({
    mutationFn: () => apiFetch<UpdateStatus>('/system/update/apply', { method: 'POST' }),
    onSuccess: (st) => {
      setLiveStatus(st);
      if (st.state === 'restarting') {
        toast.info(st.step || 'Worker yeni sürümle yeniden başlatılıyor...');
        waitForRestart(st.target_sha);
      } else {
        toast.success(st.step || 'Güncelleme tamamlandı.');
        void qc.invalidateQueries({ queryKey: ['system-update-check'] });
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const rollbackMut = useMutation({
    mutationFn: () => apiFetch<UpdateStatus>('/system/update/rollback', { method: 'POST' }),
    onSuccess: (st) => {
      setLiveStatus(st);
      if (st.state === 'restarting') {
        toast.info(st.step || 'Önceki sürüme dönülüyor...');
        waitForRestart(st.target_sha);
      } else {
        toast.success(st.step || 'Rollback tamamlandı.');
        void qc.invalidateQueries({ queryKey: ['system-update-check'] });
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  useEffect(() => {
    if (!restarting) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [restarting]);

  const busy = applyMut.isPending || rollbackMut.isPending || restarting;

  return (
    <Card className="p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xs font-semibold text-fg-primary">
              GitHub Sürüm &amp; Hızlı Güncelleme
            </h2>
            {info ? (
              info.update_available ? (
                <Badge tone="amber">Yeni sürüm: {info.latest_short_sha}</Badge>
              ) : info.error ? (
                <Badge tone="neutral">Kontrol beklemede</Badge>
              ) : (
                <Badge tone="emerald">
                  <CheckCircle2 className="h-3 w-3" /> Güncel
                </Badge>
              )
            ) : null}
            {info ? (
              <Badge tone="neutral">
                {info.supervised ? 'Konteynersiz Hızlı Yenileme' : 'Manuel Yenileme'}
              </Badge>
            ) : null}
            {info?.delivery_mode === 'source_archive' ? (
              <Badge tone="sky">Doğrudan GitHub Modu</Badge>
            ) : null}
          </div>
          <p className="text-[11px] text-fg-muted">
            GitHub üzerinde derlenmiş hafif paketi (~600 KB) indirir; sunucuda build CPU tüketmez ve
            konteyneri yeniden başlatmaz.
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {info?.can_rollback ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => rollbackMut.mutate()}
              disabled={busy}
            >
              <RotateCcw className="h-3.5 w-3.5" /> Geri Al
            </Button>
          ) : null}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => forceCheckMut.mutate()}
            disabled={busy || forceCheckMut.isPending || isFetching}
          >
            <RefreshCw
              className={cn('h-3.5 w-3.5', (forceCheckMut.isPending || isFetching) && 'animate-spin')}
            />
            Kontrol Et
          </Button>
          {info?.update_available && !info.deps_changed ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => applyMut.mutate()}
              disabled={busy}
            >
              <ArrowDownToLine className="h-3.5 w-3.5" />
              {restarting ? 'Worker Yenileniyor...' : 'Şimdi Güncelle'}
            </Button>
          ) : null}
        </div>
      </div>

      {info ? (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2">
            <div className="text-[10px] text-fg-muted">Mevcut Sürüm</div>
            <div className="font-mono font-semibold mt-0.5">
              v{info.current_version} · {info.current_short_sha}
            </div>
          </div>
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2">
            <div className="text-[10px] text-fg-muted">GitHub Son Sürüm</div>
            <div className="font-mono font-semibold mt-0.5">
              {info.latest_short_sha ? `v${info.latest_version ?? info.current_version} · ${info.latest_short_sha}` : '—'}
            </div>
          </div>
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2">
            <div className="text-[10px] text-fg-muted">Paket / Kanal</div>
            <div className="font-mono font-semibold mt-0.5">
              {info.delivery_mode === 'source_archive'
                ? 'GitHub Arşivi'
                : formatKb(info.bundle_size)}
            </div>
          </div>
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2">
            <div className="text-[10px] text-fg-muted">Çalışma Kaynağı</div>
            <div className="font-mono font-semibold mt-0.5">{info.runtime_source}</div>
          </div>
        </div>
      ) : null}

      {info?.deps_changed ? (
        <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-300">
          <TriangleAlert className="h-4 w-4 shrink-0 mt-0.5" />
          <div>
            Bu sürümde yeni Python/Playwright bağımlılıkları eklendiği için tek seferlik Coolify
            Redeploy (veya yerelde <code className="font-mono">uv sync</code>) gereklidir.
          </div>
        </div>
      ) : null}

      {info?.error ? (
        <p className="text-[11px] text-fg-muted">Durum: {info.error}</p>
      ) : null}

      {liveStatus && liveStatus.logs.length > 0 ? (
        <div className="rounded-lg border border-border-subtle bg-bg-canvas p-3 space-y-1 font-mono text-[11px] text-fg-secondary">
          {liveStatus.logs.map((line, i) => (
            <div key={i}>{line}</div>
          ))}
        </div>
      ) : null}

      {info && info.commits.length > 0 ? (
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-fg-muted">
            GitHub Son Değişiklikler ({info.repo})
          </div>
          <div className="space-y-1 max-h-40 overflow-y-auto pr-0.5">
            {info.commits.slice(0, 6).map((c) => (
              <div
                key={c.sha}
                className="flex items-center justify-between gap-2 rounded-md border border-border-subtle bg-bg-canvas px-2.5 py-1.5 text-[11px]"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <GitCommitHorizontal className="h-3.5 w-3.5 text-fg-muted shrink-0" />
                  <span className="font-mono text-accent shrink-0">{c.sha}</span>
                  <span className="truncate text-fg-primary">{c.message}</span>
                </div>
                <span className="text-[10px] text-fg-muted shrink-0">
                  {formatDateTime(c.date)}
                </span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  );
}
