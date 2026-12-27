import { useQuery } from '@tanstack/react-query';
import { ExternalLink } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { apiFetch } from '@/shared/api/client';
import type { KeywordDetail } from '@/shared/api/types';
import { DeltaBadge, EngineBadge, RankBadge, SerpFeaturePills } from '@/shared/components/Metrics';
import { formatDateTime, formatShortUrl } from '@/shared/lib/cn';
import { Badge, Card, Sheet, Skeleton } from '@/shared/ui/primitives';

export function KeywordDetailSheet({
  domain,
  keyword,
  onClose,
}: {
  domain: string;
  keyword: string | null;
  onClose: () => void;
}) {
  const { data, isLoading } = useQuery({
    queryKey: ['keyword-detail', domain, keyword],
    queryFn: () =>
      apiFetch<KeywordDetail>(
        `/projects/${encodeURIComponent(domain)}/rankings/keyword?keyword=${encodeURIComponent(keyword!)}`,
      ),
    enabled: Boolean(domain && keyword),
  });

  const chartData = (data?.history ?? [])
    .filter((h) => h.search_type === 'web')
    .map((h) => ({
      date: h.scanned_at.slice(5, 16),
      rank: h.rank,
      slot: `${h.engine} (${h.device})`,
    }));

  const topCompetitors = data?.latest_by_slot[0]?.top_competitors ?? [];

  return (
    <Sheet
      open={Boolean(keyword)}
      onClose={onClose}
      title={keyword || ''}
      subtitle={`${domain} · Anahtar kelime geçmişi, motor karşılaştırması ve ilk rakipler`}
      widthClass="max-w-2xl"
    >
      {isLoading || !data ? (
        <div className="space-y-4">
          <Skeleton className="h-44" />
          <Skeleton className="h-32" />
        </div>
      ) : (
        <div className="space-y-5">
          {/* Latest across slots */}
          <div className="space-y-2">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
              Motor & Cihaz Durumu
            </h3>
            {data.latest_by_slot.length === 0 ? (
              <p className="text-xs text-fg-muted">Bu kelime için henüz tarama kaydı bulunamadı.</p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {data.latest_by_slot.map((slot) => (
                  <Card key={`${slot.engine}-${slot.device}-${slot.search_type}`} className="p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-1.5">
                        <EngineBadge engine={slot.engine} />
                        <Badge tone="neutral">{slot.device}</Badge>
                        <Badge tone="neutral">{slot.search_type}</Badge>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <RankBadge rank={slot.rank} />
                        <DeltaBadge delta={slot.delta} fallback={slot.change} />
                      </div>
                    </div>
                    {slot.url ? (
                      <a
                        href={slot.url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-1 text-[11px] font-mono text-fg-secondary hover:text-accent truncate"
                      >
                        <span className="truncate">{formatShortUrl(slot.url)}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    ) : null}
                    <div className="flex items-center justify-between">
                      <SerpFeaturePills features={slot.serp_features} />
                      <span className="text-[10px] text-fg-muted">{formatDateTime(slot.scanned_at)}</span>
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </div>

          {/* Rank History Chart */}
          <Card className="p-4 space-y-2">
            <h3 className="text-xs font-semibold">Sıralama Geçmişi (Düşük sıra = Daha iyi)</h3>
            {chartData.length < 2 ? (
              <p className="text-xs text-fg-muted py-6 text-center">
                Geçmiş grafiği için en az 2 tarama noktası gerekli.
              </p>
            ) : (
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                    <CartesianGrid stroke="var(--border-subtle)" strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: 'var(--fg-muted)' }} tickLine={false} />
                    <YAxis reversed domain={[1, 30]} tick={{ fontSize: 10, fill: 'var(--fg-muted)' }} tickLine={false} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: 'var(--bg-surface)',
                        border: '1px solid var(--border-strong)',
                        borderRadius: '8px',
                        fontSize: '12px',
                      }}
                    />
                    <Line type="monotone" dataKey="rank" name="Sıra" stroke="#6366f1" strokeWidth={2} dot={{ r: 3 }} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>

          {/* Competitors */}
          <div className="space-y-2">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
              İlk SERP Rakipleri
            </h3>
            {topCompetitors.length === 0 ? (
              <p className="text-xs text-fg-muted">Rakip verisi kaydedilmemiş.</p>
            ) : (
              <div className="space-y-1.5">
                {topCompetitors.map((comp) => (
                  <a
                    key={`${comp.rank}-${comp.domain}`}
                    href={comp.url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-between gap-2 rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs hover:border-border-strong transition-colors"
                  >
                    <div className="min-w-0 flex items-center gap-2.5">
                      <Badge tone="neutral">#{comp.rank}</Badge>
                      <span className="font-medium text-fg-primary truncate">{comp.domain}</span>
                    </div>
                    <ExternalLink className="h-3.5 w-3.5 text-fg-muted shrink-0" />
                  </a>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </Sheet>
  );
}
