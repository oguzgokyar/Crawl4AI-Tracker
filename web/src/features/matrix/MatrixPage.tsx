import { useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
} from '@tanstack/react-table';
import { ArrowDown, ArrowUp, ArrowUpDown, Grid3X3, Loader2, RefreshCw, Search } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { MatrixRefreshAdsResponse, MatrixResponse, MatrixRow } from '@/shared/api/types';
import { LiveScanBanner } from '@/shared/components/LiveScanBanner';
import { DeltaBadge, RankBadge } from '@/shared/components/Metrics';
import { cn } from '@/shared/lib/cn';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { Badge, Button, Card, EmptyState, Input, PageHeader, Skeleton } from '@/shared/ui/primitives';

const VERTICALS = [
  { id: 'web', label: 'Web' },
  { id: 'images', label: 'Görseller' },
  { id: 'videos', label: 'Videolar' },
  { id: 'shopping', label: 'Alışveriş' },
];

const INT_FMT = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 });
const DEC_FMT = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const COMP_ORDER: Record<string, number> = { LOW: 1, MEDIUM: 2, HIGH: 3 };

const ENGINE_LABELS: Record<string, string> = {
  google: 'Google',
  bing: 'Bing',
  yandex: 'Yandex',
  duckduckgo: 'DuckDuckGo',
};

function formatEngineLabel(slot: string): string {
  const clean = slot.split('_')[0]?.toLowerCase() ?? slot.toLowerCase();
  return ENGINE_LABELS[clean] ?? clean.charAt(0).toUpperCase() + clean.slice(1);
}

function engineKeywordKey(engine: string, keyword: string): string {
  return `${engine.toLowerCase()}|${keyword.trim().toLowerCase()}`;
}

function CompetitionBadge({ value, title }: { value: string | null | undefined; title?: string }) {
  if (!value) return <span className="text-fg-muted">—</span>;
  const u = value.toUpperCase();
  const content =
    u === 'LOW' ? (
      <Badge tone="emerald">Düşük</Badge>
    ) : u === 'MEDIUM' ? (
      <Badge tone="amber">Orta</Badge>
    ) : u === 'HIGH' ? (
      <Badge tone="rose">Yüksek</Badge>
    ) : (
      <Badge tone="neutral">{value}</Badge>
    );
  return <span title={title}>{content}</span>;
}

export default function MatrixPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const qc = useQueryClient();

  const vertical = searchParams.get('vertical') || 'web';
  const [query, setQuery] = useState('');
  const [sorting, setSorting] = useState<SortingState>([{ id: 'search_volume', desc: true }]);
  const liveStatus = useLiveScanStore((s) => s.status);
  const recentUpdates = useLiveScanStore((s) => s.recentUpdates);

  const { activeEngineKeys, activeKeywords } = useMemo(() => {
    const engineKeys = new Set<string>();
    const kwSet = new Set<string>();
    if (
      liveStatus.is_scanning &&
      liveStatus.domain?.toLowerCase() === domain.toLowerCase() &&
      liveStatus.search_type.toLowerCase() === vertical.toLowerCase()
    ) {
      for (const t of liveStatus.active_targets ?? []) {
        engineKeys.add(engineKeywordKey(t.engine, t.keyword));
        kwSet.add(t.keyword.trim().toLowerCase());
      }
    }
    return { activeEngineKeys: engineKeys, activeKeywords: kwSet };
  }, [liveStatus, domain, vertical]);

  const recentEngineKeys = useMemo(() => {
    const set = new Set<string>();
    for (const key of Object.keys(recentUpdates)) {
      const [eng, _dev, ...rest] = key.split('|');
      const kw = rest.join('|');
      if (eng && kw) set.add(engineKeywordKey(eng, kw));
    }
    return set;
  }, [recentUpdates]);

  const { data, isLoading } = useQuery({
    queryKey: ['matrix', domain, vertical],
    queryFn: () =>
      apiFetch<MatrixResponse>(`/projects/${encodeURIComponent(domain)}/matrix?search_type=${vertical}`),
    enabled: Boolean(domain),
  });

  const refreshAdsMut = useMutation({
    mutationFn: () =>
      apiFetch<MatrixRefreshAdsResponse>(
        `/projects/${encodeURIComponent(domain)}/matrix/refresh-ads`,
        { method: 'POST', json: { location: 'tr', language: 'tr' } },
      ),
    onSuccess: (res) => {
      toast.success(
        `${res.matched_count} / ${res.total_keywords} kelimenin güncel Google Ads metrikleri çekildi.`,
      );
      void qc.invalidateQueries({ queryKey: ['matrix', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const filteredRows = useMemo(() => {
    const rows = data?.rows ?? [];
    const q = query.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((r) => r.keyword.toLowerCase().includes(q));
  }, [data?.rows, query]);

  const columns = useMemo<ColumnDef<MatrixRow>[]>(() => {
    const slots = data?.slots ?? [];
    const base: ColumnDef<MatrixRow>[] = [
      {
        accessorKey: 'keyword',
        id: 'keyword',
        header: 'Anahtar Kelime',
        sortDescFirst: false,
        meta: { sticky: true },
        cell: ({ row }) => {
          const isRowActive = activeKeywords.has(row.original.keyword.trim().toLowerCase());
          return (
            <span className="inline-flex items-center gap-2 font-medium text-fg-primary">
              {isRowActive ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent shrink-0" />
              ) : null}
              <span>{row.original.keyword}</span>
            </span>
          );
        },
      },
      {
        id: 'search_volume',
        header: 'Aylık Hacim',
        accessorFn: (row) => row.ads_metrics?.search_volume ?? undefined,
        sortUndefined: 'last',
        sortDescFirst: true,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const m = row.original.ads_metrics;
          const v = m?.search_volume;
          return (
            <span
              className="font-mono tabular-nums text-fg-primary"
              title={m?.fetched_at ? `Güncelleme: ${m.fetched_at}` : undefined}
            >
              {v !== null && v !== undefined ? INT_FMT.format(v) : '—'}
            </span>
          );
        },
      },
      {
        id: 'competition',
        header: 'Rekabet',
        accessorFn: (row) => {
          const c = row.ads_metrics?.competition?.toUpperCase();
          return c ? (COMP_ORDER[c] ?? 99) : undefined;
        },
        sortUndefined: 'last',
        sortDescFirst: true,
        meta: { align: 'center' },
        cell: ({ row }) => {
          const m = row.original.ads_metrics;
          return (
            <CompetitionBadge
              value={m?.competition}
              title={m?.fetched_at ? `Güncelleme: ${m.fetched_at}` : undefined}
            />
          );
        },
      },
      {
        id: 'cpc_low',
        header: 'Min. TBM',
        accessorFn: (row) => row.ads_metrics?.cpc_low ?? undefined,
        sortUndefined: 'last',
        sortDescFirst: true,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const v = row.original.ads_metrics?.cpc_low;
          return (
            <span className="font-mono tabular-nums text-fg-secondary">
              {v !== null && v !== undefined ? DEC_FMT.format(v) : '—'}
            </span>
          );
        },
      },
      {
        id: 'cpc_high',
        header: 'Maks. TBM',
        accessorFn: (row) => row.ads_metrics?.cpc_high ?? undefined,
        sortUndefined: 'last',
        sortDescFirst: true,
        meta: { align: 'right' },
        cell: ({ row }) => {
          const v = row.original.ads_metrics?.cpc_high;
          return (
            <span className="font-mono tabular-nums text-fg-secondary">
              {v !== null && v !== undefined ? DEC_FMT.format(v) : '—'}
            </span>
          );
        },
      },
    ];

    const slotCols: ColumnDef<MatrixRow>[] = slots.map((slot) => {
      const eng = slot.split('_')[0]?.toLowerCase() ?? slot.toLowerCase();
      return {
        id: `slot_${slot}`,
        header: formatEngineLabel(slot),
        accessorFn: (row) => row.cells[slot]?.rank ?? undefined,
        sortUndefined: 'last',
        sortDescFirst: false,
        meta: { align: 'center' },
        cell: ({ row }) => {
          const targetKey = engineKeywordKey(eng, row.original.keyword);
          const isScanningCell = activeEngineKeys.has(targetKey);
          const isFreshCell = !isScanningCell && recentEngineKeys.has(targetKey);
          if (isScanningCell) {
            return (
              <span className="inline-flex items-center gap-1 rounded-md border border-accent/40 bg-accent-soft/60 px-2 py-0.5 text-[11px] font-medium text-accent animate-pulse">
                <Loader2 className="h-3 w-3 animate-spin" />
                <span>Taranıyor</span>
              </span>
            );
          }
          const cell = row.original.cells[slot];
          return (
            <div
              className={cn(
                'inline-flex items-center gap-1.5 rounded-md px-1.5 py-0.5 transition-colors duration-500',
                isFreshCell && 'bg-emerald-500/15 ring-1 ring-emerald-500/30',
              )}
            >
              {cell ? (
                <>
                  <RankBadge rank={cell.rank} />
                  {cell.delta ? <DeltaBadge delta={cell.delta} /> : null}
                </>
              ) : (
                <span className="text-fg-muted">—</span>
              )}
            </div>
          );
        },
      };
    });

    return [...base, ...slotCols];
  }, [data?.slots, activeKeywords, activeEngineKeys, recentEngineKeys]);

  const table = useReactTable({
    data: filteredRows,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    enableSortingRemoval: false,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  return (
    <div className="space-y-4">
      <PageHeader
        title={`${domain} — Çoklu Motor Matrisi`}
        description="Google Ads aranma hacimleri, rekabet/TBM ve tüm arama motorlarında pozisyon karşılaştırması."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              onClick={() => refreshAdsMut.mutate()}
              disabled={refreshAdsMut.isPending}
            >
              <RefreshCw className={cn('h-3.5 w-3.5', refreshAdsMut.isPending && 'animate-spin')} />
              {refreshAdsMut.isPending ? 'Ads Metrikleri Çekiliyor...' : 'Google Ads Metriklerini Güncelle'}
            </Button>

            <div className="flex items-center gap-1 rounded-lg bg-bg-surface p-1 border border-border-subtle">
              {VERTICALS.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  onClick={() => setSearchParams({ vertical: v.id }, { replace: true })}
                  className={cn(
                    'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
                    vertical === v.id ? 'bg-accent text-white' : 'text-fg-secondary hover:text-fg-primary',
                  )}
                >
                  {v.label}
                </button>
              ))}
            </div>
          </div>
        }
      />

      <LiveScanBanner domain={domain} />

      {isLoading ? (
        <Skeleton className="h-72" />
      ) : !data || data.rows.length === 0 ? (
        <EmptyState
          icon={<Grid3X3 className="h-5 w-5" />}
          title="Matris verisi yok"
          description="Çoklu motor matrisini görmek için anahtar kelime ekleyin veya en az bir tarama tamamlayın."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-bg-canvas/40 px-3.5 py-2.5">
            <div className="relative flex-1 min-w-44 max-w-xs">
              <Search className="h-3.5 w-3.5 text-fg-muted absolute left-2.5 top-2.5" />
              <Input
                className="h-8 pl-8 text-xs"
                placeholder="Anahtar kelime ara..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-fg-muted">
              <span>
                Gösterilen: <strong className="text-fg-primary tabular-nums">{filteredRows.length}</strong> /{' '}
                <span className="tabular-nums">{data.rows.length}</span>
              </span>
              <Badge tone={data.ads_last_updated ? 'sky' : 'neutral'}>
                {data.ads_last_updated
                  ? `Ads Güncelleme: ${data.ads_last_updated} UTC`
                  : 'Ads metrikleri henüz çekilmedi'}
              </Badge>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                {table.getHeaderGroups().map((hg) => (
                  <tr
                    key={hg.id}
                    className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted"
                  >
                    {hg.headers.map((header) => {
                      const dir = header.column.getIsSorted();
                      const meta = header.column.columnDef.meta as
                        | { align?: 'left' | 'right' | 'center'; sticky?: boolean }
                        | undefined;
                      return (
                        <th
                          key={header.id}
                          className={cn(
                            'px-3.5 py-2.5 font-medium whitespace-nowrap select-none',
                            meta?.sticky && 'sticky left-0 bg-bg-surface z-10',
                            meta?.align === 'right' && 'text-right',
                            meta?.align === 'center' && 'text-center',
                          )}
                        >
                          <button
                            type="button"
                            onClick={header.column.getToggleSortingHandler()}
                            className={cn(
                              'inline-flex items-center gap-1 hover:text-fg-primary transition-colors cursor-pointer',
                              meta?.align === 'right' && 'flex-row-reverse',
                              dir && 'text-accent font-semibold',
                            )}
                            title="Artan / Azalan sırala"
                          >
                            <span>
                              {flexRender(header.column.columnDef.header, header.getContext())}
                            </span>
                            {dir === 'asc' ? (
                              <ArrowUp className="h-3 w-3 text-accent shrink-0" />
                            ) : dir === 'desc' ? (
                              <ArrowDown className="h-3 w-3 text-accent shrink-0" />
                            ) : (
                              <ArrowUpDown className="h-3 w-3 opacity-45 shrink-0" />
                            )}
                          </button>
                        </th>
                      );
                    })}
                  </tr>
                ))}
              </thead>

              <tbody className="divide-y divide-border-subtle">
                {table.getRowModel().rows.map((row) => (
                  <tr key={row.original.keyword} className="hover:bg-bg-hover/60 transition-colors">
                    {row.getVisibleCells().map((cell) => {
                      const meta = cell.column.columnDef.meta as
                        | { align?: 'left' | 'right' | 'center'; sticky?: boolean }
                        | undefined;
                      return (
                        <td
                          key={cell.id}
                          className={cn(
                            'px-3.5 py-2.5 whitespace-nowrap',
                            meta?.sticky && 'sticky left-0 bg-bg-surface',
                            meta?.align === 'right' && 'text-right',
                            meta?.align === 'center' && 'text-center',
                          )}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </td>
                      );
                    })}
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
