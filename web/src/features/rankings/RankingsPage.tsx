import { useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table';
import { ArrowUpDown, Download, ExternalLink, Loader2, Play, Search } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch, apiUrl } from '@/shared/api/client';
import type { RankingItem, RankingsResponse, ScanStatus } from '@/shared/api/types';
import { LiveScanBanner } from '@/shared/components/LiveScanBanner';
import {
  DeltaBadge,
  RankBadge,
  SerpFeaturePills,
  Sparkline,
  StatCard,
} from '@/shared/components/Metrics';
import { cn, formatShortUrl } from '@/shared/lib/cn';
import { scanTargetKey, useLiveScanStore } from '@/shared/stores/liveScan';
import { Badge, Button, Card, EmptyState, Input, PageHeader, Select, Skeleton } from '@/shared/ui/primitives';
import { KeywordDetailSheet } from './KeywordDetailSheet';

const ENGINES = ['google', 'bing', 'yandex', 'duckduckgo'] as const;
const VERTICALS = [
  { id: 'web', label: 'Web' },
  { id: 'images', label: 'Görseller' },
  { id: 'videos', label: 'Videolar' },
  { id: 'shopping', label: 'Alışveriş' },
] as const;

export default function RankingsPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const [searchParams, setSearchParams] = useSearchParams();

  const engine = searchParams.get('engine') || 'google';
  const vertical = searchParams.get('vertical') || 'web';
  const device = searchParams.get('device') || 'all';
  const query = searchParams.get('q') || '';
  const statusFilter = searchParams.get('filter') || 'all';
  const selectedKeyword = searchParams.get('keyword');

  const [sorting, setSorting] = useState<SortingState>([]);
  const liveStatus = useLiveScanStore((s) => s.status);
  const recentUpdates = useLiveScanStore((s) => s.recentUpdates);

  const scanOneMut = useMutation({
    mutationFn: (item: { keyword: string; engine: string; device: string }) =>
      apiFetch<ScanStatus>('/scanner/start', {
        method: 'POST',
        json: {
          domain,
          engines: [item.engine],
          devices: [item.device === 'mobile' ? 'mobile' : 'desktop'],
          location: 'tr',
          language: 'tr',
          search_type: vertical,
          limit: 30,
          keywords: [item.keyword],
        },
      }),
    onSuccess: (_res, item) => {
      toast.success(`"${item.keyword}" (${item.engine}) için özel tarama başlatıldı.`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const activeKeySet = useMemo(() => {
    const set = new Set<string>();
    if (!liveStatus.is_scanning) return set;
    if (liveStatus.domain?.toLowerCase() !== domain.toLowerCase()) return set;
    if (liveStatus.search_type.toLowerCase() !== vertical.toLowerCase()) return set;
    for (const t of liveStatus.active_targets ?? []) {
      set.add(scanTargetKey(t.engine, t.device, t.keyword));
    }
    return set;
  }, [liveStatus, domain, vertical]);

  const updateParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value === 'all') {
      if (key !== 'engine' && key !== 'vertical') next.delete(key);
      else next.set(key, value || '');
    } else {
      next.set(key, value);
    }
    setSearchParams(next, { replace: true });
  };

  const { data, isLoading } = useQuery({
    queryKey: ['rankings', domain, engine, vertical, device],
    queryFn: () =>
      apiFetch<RankingsResponse>(
        `/projects/${encodeURIComponent(domain)}/rankings?engine=${engine}&search_type=${vertical}&device=${device}`,
      ),
    enabled: Boolean(domain),
  });

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    const q = query.trim().toLowerCase();
    return items.filter((item) => {
      if (statusFilter === 'top3' && !(item.rank !== null && item.rank <= 3)) return false;
      if (statusFilter === 'top10' && !(item.rank !== null && item.rank <= 10)) return false;
      if (statusFilter === 'ranked' && item.rank === null) return false;
      if (statusFilter === 'unranked' && item.rank !== null) return false;
      if (q) {
        const hay = `${item.keyword} ${item.url || ''} ${item.top_competitor_domain || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [data?.items, query, statusFilter]);

  const columns = useMemo<ColumnDef<RankingItem>[]>(
    () => [
      {
        accessorKey: 'keyword',
        header: 'Anahtar Kelime',
        cell: ({ row }) => {
          const isScanningRow = activeKeySet.has(
            scanTargetKey(row.original.engine, row.original.device, row.original.keyword),
          );
          return (
            <button
              type="button"
              onClick={() => updateParam('keyword', row.original.keyword)}
              className="inline-flex items-center gap-2 text-left font-medium text-fg-primary hover:text-accent transition-colors cursor-pointer"
            >
              {isScanningRow ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent shrink-0" />
              ) : null}
              <span>{row.original.keyword}</span>
              {isScanningRow ? (
                <Badge tone="accent" className="text-[10px] animate-pulse">
                  Taranıyor
                </Badge>
              ) : null}
              {row.original.is_excluded ? (
                <Badge tone="rose" className="text-[10px]">
                  Hariç
                </Badge>
              ) : null}
            </button>
          );
        },
      },
      {
        accessorKey: 'device',
        header: 'Cihaz',
        cell: ({ row }) => <Badge tone="neutral">{row.original.device === 'mobile' ? 'Mobil' : 'Masaüstü'}</Badge>,
      },
      {
        accessorKey: 'rank',
        header: 'Sıra',
        sortingFn: (a, b) => (a.original.rank ?? 999) - (b.original.rank ?? 999),
        cell: ({ row }) => {
          const isScanningRow = activeKeySet.has(
            scanTargetKey(row.original.engine, row.original.device, row.original.keyword),
          );
          return isScanningRow ? (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-accent">
              <Loader2 className="h-3 w-3 animate-spin" />
              <span>...</span>
            </span>
          ) : (
            <RankBadge rank={row.original.rank} />
          );
        },
      },
      {
        accessorKey: 'delta',
        header: 'Değişim',
        cell: ({ row }) => <DeltaBadge delta={row.original.delta} fallback={row.original.change} />,
      },
      {
        id: 'sparkline',
        header: 'Trend',
        enableSorting: false,
        cell: ({ row }) => <Sparkline values={row.original.sparkline} />,
      },
      {
        id: 'serp',
        header: 'SERP Özellikleri',
        enableSorting: false,
        cell: ({ row }) => <SerpFeaturePills features={row.original.serp_features} />,
      },
      {
        accessorKey: 'url',
        header: 'Bulunan URL',
        enableSorting: false,
        cell: ({ row }) =>
          row.original.url ? (
            <a
              href={row.original.url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-mono text-[11px] text-fg-secondary hover:text-accent max-w-[220px]"
            >
              <span className="truncate">{formatShortUrl(row.original.url)}</span>
              <ExternalLink className="h-3 w-3 shrink-0" />
            </a>
          ) : (
            <span className="text-fg-muted">—</span>
          ),
      },
      {
        accessorKey: 'top_competitor_domain',
        header: '1. Rakip',
        cell: ({ row }) => (
          <span className="text-xs text-fg-secondary font-mono">
            {row.original.top_competitor_domain || '—'}
          </span>
        ),
      },
      {
        id: 'scan_action',
        header: 'Tarama',
        enableSorting: false,
        cell: ({ row }) => {
          const item = row.original;
          const isScanningRow = activeKeySet.has(
            scanTargetKey(item.engine, item.device, item.keyword),
          );
          return (
            <Button
              type="button"
              size="sm"
              variant="secondary"
              className="h-7 px-2 text-[11px]"
              disabled={liveStatus.is_scanning || scanOneMut.isPending}
              title={
                liveStatus.is_scanning
                  ? 'Devam eden tarama bitince tekrar deneyin'
                  : `"${item.keyword}" kelimesini şimdi tara`
              }
              onClick={() =>
                scanOneMut.mutate({
                  keyword: item.keyword,
                  engine: item.engine || engine,
                  device: item.device || (device === 'mobile' ? 'mobile' : 'desktop'),
                })
              }
            >
              {isScanningRow ? (
                <Loader2 className="h-3 w-3 animate-spin text-accent" />
              ) : (
                <Play className="h-3 w-3 text-accent" />
              )}
              <span>{isScanningRow ? 'Taranıyor' : 'Tara'}</span>
            </Button>
          );
        },
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [searchParams, activeKeySet, liveStatus.is_scanning, scanOneMut.isPending],
  );

  const table = useReactTable({
    data: filteredItems,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title={`${domain} — Sıralama Raporları`}
        description="URL ile senkronize motor, kanal ve cihaz filtreleri. Satıra tıklayarak kelime detayını açın."
        actions={
          <>
            <a href={apiUrl(`/projects/${encodeURIComponent(domain)}/export/csv?engine=${engine}&search_type=${vertical}`)}>
              <Button variant="secondary" size="sm">
                <Download className="h-3.5 w-3.5" /> CSV
              </Button>
            </a>
            <a href={apiUrl(`/projects/${encodeURIComponent(domain)}/export/md?engine=${engine}&search_type=${vertical}`)}>
              <Button variant="secondary" size="sm">
                <Download className="h-3.5 w-3.5" /> Markdown
              </Button>
            </a>
          </>
        }
      />

      {/* Live Scan Banner */}
      <LiveScanBanner domain={domain} />

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatCard label="Toplam Kelime" value={data?.total_keywords ?? 0} />
        <StatCard label="Top 3" value={data?.top3_count ?? 0} />
        <StatCard label="Top 10" value={data?.top10_count ?? 0} />
        <StatCard label="Ortalama Sıra" value={data?.avg_rank ? `#${data.avg_rank}` : '—'} />
      </div>

      {/* Filters Toolbar */}
      <Card className="p-3 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1 rounded-lg bg-bg-canvas p-1 border border-border-subtle">
            {ENGINES.map((eng) => (
              <button
                key={eng}
                type="button"
                onClick={() => updateParam('engine', eng)}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-medium capitalize transition-colors cursor-pointer',
                  engine === eng ? 'bg-accent text-white' : 'text-fg-secondary hover:text-fg-primary',
                )}
              >
                {eng}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1 rounded-lg bg-bg-canvas p-1 border border-border-subtle">
            {VERTICALS.map((v) => (
              <button
                key={v.id}
                type="button"
                onClick={() => updateParam('vertical', v.id)}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
                  vertical === v.id ? 'bg-bg-elevated text-fg-primary' : 'text-fg-secondary hover:text-fg-primary',
                )}
              >
                {v.label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
          <div className="relative">
            <Search className="h-3.5 w-3.5 text-fg-muted absolute left-3 top-2.5" />
            <Input
              className="pl-8"
              placeholder="Kelime, URL veya rakip ara..."
              value={query}
              onChange={(e) => updateParam('q', e.target.value || null)}
            />
          </div>
          <Select value={device} onChange={(e) => updateParam('device', e.target.value)}>
            <option value="all">Tüm Cihazlar</option>
            <option value="desktop">Masaüstü</option>
            <option value="mobile">Mobil</option>
          </Select>
          <Select value={statusFilter} onChange={(e) => updateParam('filter', e.target.value)}>
            <option value="all">Tüm Sonuçlar ({data?.items.length ?? 0})</option>
            <option value="top3">İlk 3 Sıra</option>
            <option value="top10">İlk 10 Sıra</option>
            <option value="ranked">Sıralananlar</option>
            <option value="unranked">Bulunamayanlar</option>
          </Select>
        </div>
      </Card>

      {/* DataTable */}
      {isLoading ? (
        <Skeleton className="h-72" />
      ) : filteredItems.length === 0 ? (
        <EmptyState
          icon={<Search className="h-5 w-5" />}
          title="Kayıt bulunamadı"
          description="Seçili motor/filtre kombinasyonu için sıralama kaydı yok."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                {table.getHeaderGroups().map((hg) => (
                  <tr key={hg.id} className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted">
                    {hg.headers.map((header) => (
                      <th key={header.id} className="px-3.5 py-2.5 font-medium whitespace-nowrap">
                        {header.column.getCanSort() ? (
                          <button
                            type="button"
                            onClick={header.column.getToggleSortingHandler()}
                            className="inline-flex items-center gap-1 hover:text-fg-primary cursor-pointer"
                          >
                            {flexRender(header.column.columnDef.header, header.getContext())}
                            <ArrowUpDown className="h-3 w-3" />
                          </button>
                        ) : (
                          flexRender(header.column.columnDef.header, header.getContext())
                        )}
                      </th>
                    ))}
                  </tr>
                ))}
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {table.getRowModel().rows.map((row) => {
                  const key = scanTargetKey(
                    row.original.engine,
                    row.original.device,
                    row.original.keyword,
                  );
                  const isScanningRow = activeKeySet.has(key);
                  const isFreshRow = !isScanningRow && Boolean(recentUpdates[key]);
                  return (
                    <tr
                      key={row.id}
                      className={cn(
                        'transition-colors duration-500 hover:bg-bg-hover/60',
                        isScanningRow && 'bg-accent-soft/45 shadow-[inset_3px_0_0_0_var(--color-accent)]',
                        isFreshRow && 'bg-emerald-500/10',
                      )}
                    >
                      {row.getVisibleCells().map((cell) => (
                        <td key={cell.id} className="px-3.5 py-2.5 whitespace-nowrap">
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <KeywordDetailSheet
        domain={domain}
        keyword={selectedKeyword}
        defaultEngine={engine}
        defaultDevice={device}
        defaultVertical={vertical}
        onClose={() => updateParam('keyword', null)}
      />
    </div>
  );
}
