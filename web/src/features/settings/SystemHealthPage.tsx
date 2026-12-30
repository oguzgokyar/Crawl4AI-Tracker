import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Database, RefreshCw, XCircle } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { SystemHealth } from '@/shared/api/types';
import { StatCard } from '@/shared/components/Metrics';
import { Badge, Button, Card, PageHeader, Skeleton } from '@/shared/ui/primitives';
import { BackupCard } from './BackupCard';
import { BrowserSettingsCard } from './BrowserSettingsCard';
import { UpdateCard } from './UpdateCard';

export default function SystemHealthPage() {
  const qc = useQueryClient();
  const { data, isLoading, refetch } = useQuery({
    queryKey: ['system-health'],
    queryFn: () => apiFetch<SystemHealth>('/system/health'),
  });

  const migrateMut = useMutation({
    mutationFn: () =>
      apiFetch<{ success: boolean; imported: Record<string, number> }>('/system/migrate-legacy', {
        method: 'POST',
      }),
    onSuccess: (res) => {
      toast.success(`Eski raporlar kontrol edildi: ${JSON.stringify(res.imported)}`);
      void qc.invalidateQueries({ queryKey: ['projects'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !data) return <Skeleton className="h-72" />;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Sistem Sağlığı (Doctor)"
        description="Python çalışma zamanı, Playwright Chromium, SQLite WAL veritabanı ve canlı bağlantılar."
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => migrateMut.mutate()} disabled={migrateMut.isPending}>
              <Database className="h-3.5 w-3.5" /> Eski Raporları İçe Aktar
            </Button>
            <Button variant="primary" size="sm" onClick={() => void refetch()}>
              <RefreshCw className="h-3.5 w-3.5" /> Yeniden Kontrol Et
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard
          label="Genel Durum"
          value={<Badge tone={data.healthy ? 'emerald' : 'rose'}>{data.healthy ? 'Sağlıklı' : 'Eksik Var'}</Badge>}
        />
        <StatCard label="Python" value={data.python_version} />
        <StatCard label="Tarayıcı Modu" value={data.browser_mode} />
        <StatCard label="Aktif WebSocket" value={data.active_ws_clients} />
      </div>

      <UpdateCard />

      <BrowserSettingsCard />

      <BackupCard />

      <Card className="p-4 space-y-2">
        <h2 className="text-xs font-semibold mb-2">Bileşen Kontrolleri</h2>
        {data.checks.map((c) => (
          <div
            key={c.name}
            className="flex items-center justify-between gap-3 rounded-lg border border-border-subtle bg-bg-canvas px-3.5 py-2.5 text-xs"
          >
            <div className="flex items-center gap-2.5">
              {c.ok ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
              ) : (
                <XCircle className="h-4 w-4 text-rose-400 shrink-0" />
              )}
              <span className="font-medium text-fg-primary">{c.name}</span>
            </div>
            <span className="font-mono text-[11px] text-fg-secondary truncate max-w-md">{c.detail}</span>
          </div>
        ))}
      </Card>

      <Card className="p-4 space-y-1.5 text-xs">
        <div className="text-fg-muted">
          Veritabanı: <span className="font-mono text-fg-primary">{data.db_path}</span>
        </div>
        <div className="text-fg-muted">
          Chromium Profili: <span className="font-mono text-fg-primary">{data.profile_dir}</span>
        </div>
      </Card>
    </div>
  );
}
