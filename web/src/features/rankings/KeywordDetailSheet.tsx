import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ExternalLink, Loader2, Play } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { KeywordDetail, ScanStatus } from '@/shared/api/types';
import { DeltaBadge, EngineBadge, RankBadge, SerpFeaturePills } from '@/shared/components/Metrics';
import { cn, formatDateTime, formatShortUrl } from '@/shared/lib/cn';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { Badge, Button, Card, Select, Sheet, Skeleton } from '@/shared/ui/primitives';

const ENGINES = ['google', 'bing', 'yandex', 'duckduckgo'] as const;

export function KeywordDetailSheet({
  domain,
  keyword,
  defaultEngine = 'google',
  defaultDevice = 'desktop',
  defaultVertical = 'web',
  onClose,
}: {
  domain: string;
  keyword: string | null;
  defaultEngine?: string;
  defaultDevice?: string;
  defaultVertical?: string;
  onClose: () => void;
}) {
  const liveStatus = useLiveScanStore((s) => s.status);
  const [scanEngines, setScanEngines] = useState<string[]>([defaultEngine || 'google']);
  const [scanDevices, setScanDevices] = useState<string[]>(
    defaultDevice === 'all' ? ['desktop', 'mobile'] : [defaultDevice || 'desktop'],
  );
  const [scanVertical, setScanVertical] = useState<string>(defaultVertical || 'web');

  useEffect(() => {
    if (!keyword) return;
    setScanEngines([defaultEngine || 'google']);
    setScanDevices(defaultDevice === 'all' ? ['desktop', 'mobile'] : [defaultDevice || 'desktop']);
    setScanVertical(defaultVertical || 'web');
  }, [keyword, defaultEngine, defaultDevice, defaultVertical]);

  const { data, isLoading } = useQuery({
    queryKey: ['keyword-detail', domain, keyword],
    queryFn: () =>
      apiFetch<KeywordDetail>(
        `/projects/${encodeURIComponent(domain)}/rankings/keyword?keyword=${encodeURIComponent(keyword!)}`,
      ),
    enabled: Boolean(domain && keyword),
  });

  const scanMut = useMutation({
    mutationFn: () =>
      apiFetch<ScanStatus>('/scanner/start', {
        method: 'POST',
        json: {
          domain,
          engines: scanEngines,
          devices: scanDevices,
          location: 'tr',
          language: 'tr',
          search_type: scanVertical,
          limit: 30,
          keywords: keyword ? [keyword] : [],
        },
      }),
    onSuccess: () => {
      toast.success(`"${keyword}" için özel tarama başlatıldı.`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const toggleList = (list: string[], val: string, setter: (v: string[]) => void) => {
    if (list.includes(val)) {
      if (list.length > 1) setter(list.filter((i) => i !== val));
    } else {
      setter([...list, val]);
    }
  };

  const isScanningThisKeyword =
    Boolean(keyword) &&
    liveStatus.is_scanning &&
    liveStatus.domain?.toLowerCase() === domain.toLowerCase() &&
    (liveStatus.active_targets ?? []).some(
      (t) => t.keyword.trim().toLowerCase() === keyword!.trim().toLowerCase(),
    );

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
      subtitle={`${domain} · Özel tarama, geçmiş grafik ve ilk rakipler`}
      widthClass="max-w-2xl"
    >
      <div className="space-y-5">
        {/* Dedicated Single-Keyword Scan Card */}
        <Card className="p-3.5 space-y-3 border-accent/30 bg-bg-canvas/60">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <h3 className="text-xs font-semibold text-fg-primary">Bu Kelimeyi Özel Tara</h3>
              {isScanningThisKeyword ? (
                <Badge tone="accent" className="animate-pulse">
                  <Loader2 className="h-3 w-3 animate-spin" /> Taranıyor
                </Badge>
              ) : null}
            </div>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={!keyword || liveStatus.is_scanning || scanMut.isPending}
              onClick={() => scanMut.mutate()}
            >
              {isScanningThisKeyword || scanMut.isPending ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Play className="h-3.5 w-3.5" />
              )}
              <span>{isScanningThisKeyword ? 'Taranıyor...' : 'Özel Taramayı Başlat'}</span>
            </Button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap items-center gap-1">
              {ENGINES.map((eng) => {
                const active = scanEngines.includes(eng);
                return (
                  <button
                    key={eng}
                    type="button"
                    onClick={() => toggleList(scanEngines, eng, setScanEngines)}
                    className={cn(
                      'rounded-md border px-2 py-1 text-[11px] font-medium capitalize transition-colors cursor-pointer',
                      active
                        ? 'border-accent bg-accent-soft text-accent'
                        : 'border-border-subtle bg-bg-surface text-fg-secondary hover:text-fg-primary',
                    )}
                  >
                    {eng}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-1">
              {(['desktop', 'mobile'] as const).map((d) => {
                const active = scanDevices.includes(d);
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() => toggleList(scanDevices, d, setScanDevices)}
                    className={cn(
                      'rounded-md border px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer',
                      active
                        ? 'border-accent bg-accent-soft text-accent'
                        : 'border-border-subtle bg-bg-surface text-fg-secondary hover:text-fg-primary',
                    )}
                  >
                    {d === 'desktop' ? 'Masaüstü' : 'Mobil'}
                  </button>
                );
              })}
            </div>

            <Select
              className="h-7 w-28 text-[11px]"
              value={scanVertical}
              onChange={(e) => setScanVertical(e.target.value)}
            >
              <option value="web">Web</option>
              <option value="images">Görseller</option>
              <option value="videos">Videolar</option>
              <option value="shopping">Alışveriş</option>
            </Select>
          </div>
        </Card>

        {isLoading || !data ? (
          <div className="space-y-4">
            <Skeleton className="h-44" />
            <Skeleton className="h-32" />
          </div>
        ) : (
          <>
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
          </>
        )}
      </div>
    </Sheet>
  );
}
