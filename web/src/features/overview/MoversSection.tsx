import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { ChevronDown, ChevronUp, Monitor, Smartphone, TrendingDown, TrendingUp } from 'lucide-react';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { ProjectMoversResponse, RankMoverItem, SystemMeta } from '@/shared/api/types';
import { DeltaBadge, EngineBadge, RankBadge } from '@/shared/components/Metrics';
import { cn } from '@/shared/lib/cn';
import { Badge, Card, Skeleton } from '@/shared/ui/primitives';

type MoverPeriod = 'daily' | 'weekly' | 'monthly';

const PERIODS: Array<{ id: MoverPeriod; label: string }> = [
  { id: 'daily', label: 'Günlük' },
  { id: 'weekly', label: 'Haftalık' },
  { id: 'monthly', label: 'Aylık' },
];

function isPeriod(v: string | null): v is MoverPeriod {
  return v === 'daily' || v === 'weekly' || v === 'monthly';
}

function MoverListCard({
  domain,
  kind,
  items,
  expanded,
  onToggleExpand,
}: {
  domain: string;
  kind: 'gainers' | 'losers';
  items: RankMoverItem[];
  expanded: boolean;
  onToggleExpand: () => void;
}) {
  const isGainer = kind === 'gainers';
  const r = routes.project(domain);

  return (
    <Card className="p-4 flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <div
          className={cn(
            'flex items-center gap-2 text-xs font-semibold',
            isGainer ? 'text-emerald-400' : 'text-rose-400',
          )}
        >
          {isGainer ? <TrendingUp className="h-4 w-4" /> : <TrendingDown className="h-4 w-4" />}
          <span>{isGainer ? 'En Çok Yükselenler' : 'En Çok Düşenler'}</span>
          <Badge tone={isGainer ? 'emerald' : 'rose'}>{items.length}</Badge>
        </div>

        {items.length > 8 ? (
          <button
            type="button"
            onClick={onToggleExpand}
            className="inline-flex items-center gap-1 text-[11px] text-fg-muted hover:text-fg-primary transition-colors cursor-pointer"
          >
            {expanded ? (
              <>
                Daralt <ChevronUp className="h-3 w-3" />
              </>
            ) : (
              <>
                Tümünü Göster ({items.length}) <ChevronDown className="h-3 w-3" />
              </>
            )}
          </button>
        ) : null}
      </div>

      {items.length === 0 ? (
        <p className="text-xs text-fg-muted py-4">
          {isGainer
            ? 'Seçili dönem ve motor için yükseliş verisi yok.'
            : 'Seçili dönem ve motor için düşüş verisi yok.'}
        </p>
      ) : (
        <div className={cn('space-y-1.5 pr-0.5', !expanded && 'max-h-[440px] overflow-y-auto')}>
          {items.map((m) => (
            <Link
              key={`${m.keyword}-${m.engine}-${m.device}`}
              to={`${r.rankings()}?engine=${encodeURIComponent(m.engine)}&device=${encodeURIComponent(m.device)}&keyword=${encodeURIComponent(m.keyword)}`}
              className="flex items-center justify-between gap-2 rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs hover:border-border-strong transition-colors"
            >
              <div className="min-w-0 flex items-center gap-2">
                <span className="truncate font-medium text-fg-primary">{m.keyword}</span>
                <EngineBadge engine={m.engine} />
                <span
                  title={m.device === 'mobile' ? 'Mobil' : 'Masaüstü'}
                  className="inline-flex items-center text-fg-muted shrink-0"
                >
                  {m.device === 'mobile' ? (
                    <Smartphone className="h-3 w-3" />
                  ) : (
                    <Monitor className="h-3 w-3" />
                  )}
                </span>
              </div>
              <div className="flex items-center gap-2 shrink-0 tabular-nums">
                {m.prev_rank !== null ? (
                  <span className="text-[11px] font-mono text-fg-muted">#{m.prev_rank} →</span>
                ) : null}
                <RankBadge rank={m.rank} />
                <DeltaBadge delta={m.delta} />
              </div>
            </Link>
          ))}
        </div>
      )}
    </Card>
  );
}

export function MoversSection({ domain }: { domain: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const [expanded, setExpanded] = useState(false);

  const rawPeriod = searchParams.get('period');
  const period: MoverPeriod = isPeriod(rawPeriod) ? rawPeriod : 'daily';
  const engine = searchParams.get('engine') || 'all';

  const { data: meta } = useQuery({
    queryKey: ['system-meta'],
    queryFn: () => apiFetch<SystemMeta>('/system/meta'),
    staleTime: 300_000,
  });

  const { data: movers, isLoading, isFetching } = useQuery({
    queryKey: ['overview-movers', domain, period, engine],
    queryFn: () =>
      apiFetch<ProjectMoversResponse>(
        `/projects/${encodeURIComponent(domain)}/movers?period=${period}&engine=${encodeURIComponent(engine)}`,
      ),
    enabled: Boolean(domain),
    placeholderData: keepPreviousData,
  });

  const setFilter = (next: { period?: MoverPeriod; engine?: string }) => {
    const params = new URLSearchParams(searchParams);
    params.set('period', next.period ?? period);
    params.set('engine', next.engine ?? engine);
    setSearchParams(params, { replace: true });
  };

  const engineOptions = [
    { id: 'all', name: 'Tüm Motorlar' },
    ...(meta?.engines ?? [
      { id: 'google', name: 'Google' },
      { id: 'bing', name: 'Bing' },
      { id: 'yandex', name: 'Yandex' },
      { id: 'duckduckgo', name: 'DuckDuckGo' },
    ]),
  ];

  return (
    <div className="space-y-3">
      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border-subtle bg-bg-surface px-3.5 py-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1 rounded-lg bg-bg-canvas p-1 border border-border-subtle">
            {PERIODS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setFilter({ period: p.id })}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
                  period === p.id
                    ? 'bg-accent text-white'
                    : 'text-fg-secondary hover:text-fg-primary',
                )}
              >
                {p.label}
              </button>
            ))}
          </div>

          <div className="inline-flex flex-wrap items-center gap-1 rounded-lg bg-bg-canvas p-1 border border-border-subtle">
            {engineOptions.map((eng) => (
              <button
                key={eng.id}
                type="button"
                onClick={() => setFilter({ engine: eng.id })}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
                  engine === eng.id
                    ? 'bg-bg-elevated text-fg-primary border border-border-strong'
                    : 'text-fg-secondary hover:text-fg-primary border border-transparent',
                )}
              >
                {eng.name}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center gap-2 text-[11px] text-fg-muted">
          {isFetching ? <span>Güncelleniyor...</span> : null}
          <span>±1 ve üzeri tüm sıralama değişimleri</span>
        </div>
      </div>

      {/* Gainers & Losers Cards */}
      {isLoading && !movers ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <MoverListCard
            domain={domain}
            kind="gainers"
            items={movers?.gainers ?? []}
            expanded={expanded}
            onToggleExpand={() => setExpanded((prev) => !prev)}
          />
          <MoverListCard
            domain={domain}
            kind="losers"
            items={movers?.losers ?? []}
            expanded={expanded}
            onToggleExpand={() => setExpanded((prev) => !prev)}
          />
        </div>
      )}
    </div>
  );
}
