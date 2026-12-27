import { Link, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  Award,
  Clock,
  Globe,
  Radar,
  Search,
  Sparkles,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { ProjectOverview } from '@/shared/api/types';
import { DeltaBadge, EngineBadge, RankBadge, StatCard } from '@/shared/components/Metrics';
import { formatDateTime } from '@/shared/lib/cn';
import { Badge, Button, Card, PageHeader, Skeleton } from '@/shared/ui/primitives';

export default function OverviewPage() {
  const { domain = '' } = useParams<{ domain: string }>();

  const { data, isLoading } = useQuery({
    queryKey: ['overview', domain],
    queryFn: () => apiFetch<ProjectOverview>(`/projects/${encodeURIComponent(domain)}/overview`),
    enabled: Boolean(domain),
  });

  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }

  const { project } = data;
  const r = routes.project(domain);

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Genel Bakış`}
        description={`Son tarama: ${formatDateTime(project.last_scanned_at)} · ${project.keywords_count} aktif kelime`}
        actions={
          <>
            <Link to={r.rankings()}>
              <Button variant="secondary" size="sm">
                <Search className="h-3.5 w-3.5" /> Sıralamalar
              </Button>
            </Link>
            <Link to={r.discover()}>
              <Button variant="secondary" size="sm">
                <Sparkles className="h-3.5 w-3.5" /> Kelime Keşfi
              </Button>
            </Link>
            <Link to={r.scan()}>
              <Button variant="primary" size="sm">
                <Radar className="h-3.5 w-3.5" /> Canlı Tarama
              </Button>
            </Link>
          </>
        }
      />

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard
          label="Görünürlük Skoru"
          value={`${project.visibility_score}%`}
          hint={`${project.ranked_count}/${project.keywords_count} ilk 30'da`}
          icon={<Activity className="h-4 w-4" />}
        />
        <StatCard
          label="Top 3 Sıralama"
          value={project.top3_count}
          hint="İlk 3 pozisyon"
          icon={<Award className="h-4 w-4 text-amber-400" />}
        />
        <StatCard
          label="Top 10 Sıralama"
          value={project.top10_count}
          hint="1. sayfa varlığı"
          icon={<TrendingUp className="h-4 w-4 text-emerald-400" />}
        />
        <StatCard
          label="Ortalama Sıra"
          value={project.avg_rank !== null ? `#${project.avg_rank}` : '—'}
          hint={data.schedule_enabled ? 'Zamanlayıcı aktif' : 'Zamanlayıcı kapalı'}
          icon={<Globe className="h-4 w-4" />}
        />
      </div>

      {/* Main Chart + Operational Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="p-4 lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-xs font-semibold text-fg-primary">Görünürlük Trendi (Son 30 Tarama Günü)</h2>
              <p className="text-[11px] text-fg-muted">İlk 30 sıradaki ağırlıklı görünürlük yüzdesi</p>
            </div>
            <Badge tone="neutral">{data.trend.length} veri noktası</Badge>
          </div>
          {data.trend.length < 2 ? (
            <div className="h-56 flex items-center justify-center text-xs text-fg-muted border border-dashed border-border-subtle rounded-lg">
              Trend grafiği için en az 2 farklı günde tarama verisi gereklidir.
            </div>
          ) : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={data.trend} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="visFill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#6366f1" stopOpacity={0.3} />
                      <stop offset="100%" stopColor="#6366f1" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" tick={{ fontSize: 11, fill: 'var(--fg-muted)' }} tickLine={false} axisLine={false} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: 'var(--fg-muted)' }} tickLine={false} axisLine={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: 'var(--bg-surface)',
                      border: '1px solid var(--border-strong)',
                      borderRadius: '8px',
                      fontSize: '12px',
                    }}
                  />
                  <Area type="monotone" dataKey="visibility" name="Görünürlük %" stroke="#6366f1" strokeWidth={2} fill="url(#visFill)" />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold">Motor Kapsamı</span>
              <Link to={r.matrix()} className="text-[11px] text-accent hover:underline">
                Matris →
              </Link>
            </div>
            {data.engines.length === 0 ? (
              <p className="text-xs text-fg-muted">Henüz motor tarama verisi yok.</p>
            ) : (
              <div className="space-y-2">
                {data.engines.map((eng) => (
                  <div
                    key={eng.engine}
                    className="flex items-center justify-between rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs"
                  >
                    <EngineBadge engine={eng.engine} />
                    <div className="flex items-center gap-3 tabular-nums text-[11px]">
                      <span className="text-fg-muted">
                        Bulunan: <strong className="text-fg-primary">{eng.ranked_count}/{eng.total_keywords}</strong>
                      </span>
                      <span className="text-fg-muted">
                        Ort: <strong className="text-fg-primary">{eng.avg_rank ?? '—'}</strong>
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-4 space-y-2.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-fg-muted" /> Otomasyon & Kota
              </span>
              <Link to={r.scheduler()} className="text-[11px] text-accent hover:underline">
                Düzenle
              </Link>
            </div>
            <div className="flex items-center justify-between text-fg-secondary">
              <span>Zamanlayıcı</span>
              <Badge tone={data.schedule_enabled ? 'emerald' : 'neutral'}>
                {data.schedule_enabled ? 'Aktif' : 'Kapalı'}
              </Badge>
            </div>
            {data.next_scheduled_run ? (
              <div className="flex items-center justify-between text-fg-secondary">
                <span>Sonraki çalışma</span>
                <span className="font-mono text-[11px] text-fg-primary">{formatDateTime(data.next_scheduled_run)}</span>
              </div>
            ) : null}
            <div className="flex items-center justify-between text-fg-secondary pt-1 border-t border-border-subtle">
              <span>Google API Havuzu</span>
              <Link to={routes.settingsApiPool()} className="font-mono text-[11px] text-fg-primary hover:text-accent tabular-nums">
                {data.api_pool_remaining}/{data.api_pool_capacity} kalan
              </Link>
            </div>
          </Card>
        </div>
      </div>

      {/* Gainers & Losers */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-emerald-400">
            <TrendingUp className="h-4 w-4" /> En Çok Yükselenler
          </div>
          {data.gainers.length === 0 ? (
            <p className="text-xs text-fg-muted">Henüz yükseliş verisi yok.</p>
          ) : (
            <div className="space-y-1.5">
              {data.gainers.map((m) => (
                <Link
                  key={`${m.keyword}-${m.engine}-${m.device}`}
                  to={`${r.rankings()}?engine=${m.engine}&keyword=${encodeURIComponent(m.keyword)}`}
                  className="flex items-center justify-between rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs hover:border-border-strong transition-colors"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="truncate font-medium">{m.keyword}</span>
                    <EngineBadge engine={m.engine} />
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <RankBadge rank={m.rank} />
                    <DeltaBadge delta={m.delta} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-rose-400">
            <TrendingDown className="h-4 w-4" /> En Çok Düşenler
          </div>
          {data.losers.length === 0 ? (
            <p className="text-xs text-fg-muted">Henüz düşüş verisi yok.</p>
          ) : (
            <div className="space-y-1.5">
              {data.losers.map((m) => (
                <Link
                  key={`${m.keyword}-${m.engine}-${m.device}`}
                  to={`${r.rankings()}?engine=${m.engine}&keyword=${encodeURIComponent(m.keyword)}`}
                  className="flex items-center justify-between rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs hover:border-border-strong transition-colors"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="truncate font-medium">{m.keyword}</span>
                    <EngineBadge engine={m.engine} />
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <RankBadge rank={m.rank} />
                    <DeltaBadge delta={m.delta} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
