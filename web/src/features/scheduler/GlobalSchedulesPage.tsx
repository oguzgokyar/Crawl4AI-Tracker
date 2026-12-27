import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Clock } from 'lucide-react';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { ScheduleConfig } from '@/shared/api/types';
import { EngineBadge } from '@/shared/components/Metrics';
import { formatDateTime } from '@/shared/lib/cn';
import { Badge, Card, EmptyState, PageHeader, Skeleton } from '@/shared/ui/primitives';

export default function GlobalSchedulesPage() {
  const { data: schedules = [], isLoading } = useQuery({
    queryKey: ['schedules'],
    queryFn: () => apiFetch<ScheduleConfig[]>('/schedules'),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title="Tüm Zamanlayıcılar"
        description="Projeler genelindeki otomatik tarama görevlerinin merkezi takvimi."
      />

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : schedules.length === 0 ? (
        <EmptyState
          icon={<Clock className="h-5 w-5" />}
          title="Zamanlayıcı kaydı yok"
          description="Bir proje seçip Zamanlayıcı sayfasından otomatik tarama planlayabilirsiniz."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted">
                  <th className="px-4 py-2.5 font-medium">Proje</th>
                  <th className="px-4 py-2.5 font-medium">Durum</th>
                  <th className="px-4 py-2.5 font-medium">Motor / Cihaz</th>
                  <th className="px-4 py-2.5 font-medium">Plan</th>
                  <th className="px-4 py-2.5 font-medium">Sonraki Çalışma</th>
                  <th className="px-4 py-2.5 font-medium">Son Sonuç</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {schedules.map((s) => (
                  <tr key={s.domain} className="hover:bg-bg-hover/60">
                    <td className="px-4 py-2.5 font-medium">
                      <Link to={routes.project(s.domain).scheduler()} className="text-accent hover:underline">
                        {s.domain}
                      </Link>
                    </td>
                    <td className="px-4 py-2.5">
                      <Badge tone={s.enabled ? 'emerald' : 'neutral'}>
                        {s.enabled ? 'Aktif' : 'Kapalı'}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        <EngineBadge engine={s.engine} />
                        <span className="text-fg-secondary">{s.device}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2.5 text-fg-secondary">
                      {s.schedule_mode === 'fixed_time'
                        ? `Sabit ${s.run_time} (${s.timezone})`
                        : `Her ${s.interval_hours} saatte`}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-[11px]">{formatDateTime(s.next_run)}</td>
                    <td className="px-4 py-2.5 text-fg-secondary">{s.last_outcome || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
