import type { ReactNode } from 'react';
import type { ColumnDef, SortingState } from '@tanstack/react-table';
import { Ban, Check, ExternalLink } from 'lucide-react';
import type { KeywordDiscoveryItem } from '@/shared/api/types';
import { formatShortUrl } from '@/shared/lib/cn';
import { Badge, Button } from '@/shared/ui/primitives';

const INT_FMT = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 });
const DEC_FMT = new Intl.NumberFormat('tr-TR', { minimumFractionDigits: 1, maximumFractionDigits: 2 });

const COMPETITION_ORDER: Record<string, number> = {
  LOW: 1,
  MEDIUM: 2,
  HIGH: 3,
};

const POOL_STATE_ORDER: Record<KeywordDiscoveryItem['pool_state'], number> = {
  new: 0,
  active: 1,
  excluded: 2,
};

export function numMetric(item: KeywordDiscoveryItem, key: string): number | undefined {
  const raw = item.metrics[key];
  if (typeof raw === 'number' && Number.isFinite(raw)) return raw;
  if (typeof raw === 'string' && raw.trim() !== '') {
    const parsed = Number(raw);
    if (Number.isFinite(parsed)) return parsed;
  }
  return undefined;
}

export function strMetric(item: KeywordDiscoveryItem, key: string): string {
  const raw = item.metrics[key];
  return typeof raw === 'string' ? raw.trim() : '';
}

function formatInt(val: number | undefined): string {
  return val === undefined ? '—' : INT_FMT.format(val);
}

function formatPercent(val: number | undefined): string {
  return val === undefined ? '—' : `%${DEC_FMT.format(val)}`;
}

function formatCurrency(val: number | undefined): string {
  return val === undefined ? '—' : `${DEC_FMT.format(val)}`;
}

function PositionCell({ value }: { value: number | undefined }) {
  if (value === undefined) return <span className="text-fg-muted">—</span>;
  const tone = value <= 3 ? 'emerald' : value <= 10 ? 'sky' : value <= 20 ? 'amber' : 'neutral';
  return <Badge tone={tone}>#{DEC_FMT.format(value)}</Badge>;
}

function RelevanceCell({ value, reason }: { value: number | undefined; reason: string }) {
  if (value === undefined) return <span className="text-fg-muted">—</span>;
  const tone = value >= 7 ? 'emerald' : value >= 4 ? 'amber' : 'rose';
  return (
    <span title={reason || undefined}>
      <Badge tone={tone}>{INT_FMT.format(value)}/10</Badge>
    </span>
  );
}

function CompetitionCell({ value }: { value: string }) {
  if (!value) return <span className="text-fg-muted">—</span>;
  const upper = value.toUpperCase();
  if (upper === 'LOW') return <Badge tone="emerald">Düşük</Badge>;
  if (upper === 'MEDIUM') return <Badge tone="amber">Orta</Badge>;
  if (upper === 'HIGH') return <Badge tone="rose">Yüksek</Badge>;
  return <Badge tone="neutral">{value}</Badge>;
}

function ScoreCell({ value }: { value: number | undefined }) {
  if (value === undefined) return <span className="text-fg-muted">—</span>;
  const tone = value >= 80 ? 'emerald' : value >= 60 ? 'sky' : value >= 40 ? 'amber' : 'neutral';
  return <Badge tone={tone}>{INT_FMT.format(value)}</Badge>;
}

function IntentCell({ value }: { value: string }) {
  if (!value) return <span className="text-fg-muted">—</span>;
  const labels: Record<string, { text: string; tone: 'sky' | 'emerald' | 'amber' | 'accent' | 'neutral' }> = {
    commercial: { text: 'Ticari', tone: 'emerald' },
    transactional: { text: 'Satın Alma', tone: 'accent' },
    informational: { text: 'Bilgilendirici', tone: 'sky' },
    navigational: { text: 'Marka / Yön', tone: 'amber' },
    site_search: { text: 'Site İçi Arama', tone: 'sky' },
    organic_linked: { text: 'Organik', tone: 'emerald' },
  };
  const mapped = labels[value.toLowerCase()];
  return <Badge tone={mapped?.tone ?? 'neutral'}>{mapped?.text ?? value}</Badge>;
}

function PageUrlCell({ url }: { url: string }) {
  if (!url) return <span className="text-fg-muted">—</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      title={url}
      className="inline-flex items-center gap-1 font-mono text-[11px] text-fg-secondary hover:text-accent max-w-[190px]"
    >
      <span className="truncate">{formatShortUrl(url)}</span>
      <ExternalLink className="h-3 w-3 shrink-0" />
    </a>
  );
}

function numericColumn(
  id: string,
  header: string,
  key: string,
  options?: {
    sortDescFirst?: boolean;
    format?: (v: number | undefined) => string;
    render?: (v: number | undefined, row: KeywordDiscoveryItem) => ReactNode;
  },
): ColumnDef<KeywordDiscoveryItem> {
  return {
    id,
    header,
    accessorFn: (row) => numMetric(row, key),
    sortUndefined: 'last',
    sortDescFirst: options?.sortDescFirst ?? true,
    meta: { align: 'right' },
    cell: ({ getValue, row }) => {
      const val = getValue<number | undefined>();
      if (options?.render) return options.render(val, row.original);
      return (
        <span className="font-mono tabular-nums text-fg-primary">
          {(options?.format ?? formatInt)(val)}
        </span>
      );
    },
  };
}

export function getDefaultSorting(source: string, items: KeywordDiscoveryItem[]): SortingState {
  if (source === 'gsc') return [{ id: 'impressions', desc: true }];
  if (source === 'ga4') return [{ id: 'impressions', desc: true }];
  if (source === 'llm') return [{ id: 'score', desc: true }];
  if (source === 'google_ads') {
    const hasVolume = items.some((it) => numMetric(it, 'search_volume') !== undefined);
    return [{ id: hasVolume ? 'search_volume' : 'impressions', desc: true }];
  }
  return [{ id: 'keyword', desc: false }];
}

export function buildDiscoveryColumns(
  source: string,
  items: KeywordDiscoveryItem[],
  onQuickApply?: (action: 'add' | 'exclude', keyword: string) => void,
): ColumnDef<KeywordDiscoveryItem>[] {
  const baseColumns: ColumnDef<KeywordDiscoveryItem>[] = [
    {
      accessorKey: 'keyword',
      id: 'keyword',
      header: 'Aday Kelime',
      sortDescFirst: false,
      cell: ({ row }) => (
        <span className="font-medium text-fg-primary">{row.original.keyword}</span>
      ),
    },
    {
      id: 'pool_state',
      header: 'Durum',
      accessorFn: (row) => POOL_STATE_ORDER[row.pool_state],
      sortDescFirst: false,
      cell: ({ row }) => {
        const state = row.original.pool_state;
        return (
          <Badge tone={state === 'active' ? 'emerald' : state === 'excluded' ? 'rose' : 'accent'}>
            {state === 'active' ? 'Aktif' : state === 'excluded' ? 'Hariç' : 'Yeni'}
          </Badge>
        );
      },
    },
  ];

  const notesCol: ColumnDef<KeywordDiscoveryItem> = {
    id: 'notes',
    header: 'Not / Gerekçe',
    accessorFn: (row) => {
      const parts = [strMetric(row, 'relevance_reason'), strMetric(row, 'notes')].filter(Boolean);
      return parts.join(' · ') || undefined;
    },
    sortUndefined: 'last',
    sortDescFirst: false,
    cell: ({ getValue }) => {
      const val = getValue<string | undefined>();
      return val ? (
        <span className="text-[11px] text-fg-secondary block truncate max-w-[240px]" title={val}>
          {val}
        </span>
      ) : (
        <span className="text-fg-muted">—</span>
      );
    },
  };

  const pageCol: ColumnDef<KeywordDiscoveryItem> = {
    id: 'page_url',
    header: 'Sayfa',
    accessorFn: (row) => strMetric(row, 'page_url') || undefined,
    sortUndefined: 'last',
    sortDescFirst: false,
    cell: ({ getValue }) => <PageUrlCell url={getValue<string | undefined>() ?? ''} />,
  };

  const actionsCol: ColumnDef<KeywordDiscoveryItem>[] = onQuickApply
    ? [
        {
          id: 'quick_actions',
          header: 'İşlem',
          enableSorting: false,
          meta: { align: 'right' },
          cell: ({ row }) => {
            const state = row.original.pool_state;
            const kw = row.original.keyword;
            return (
              <div className="inline-flex items-center gap-1">
                {state !== 'active' ? (
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="h-6 w-6 text-emerald-400 hover:bg-emerald-500/15"
                    title="Aktif havuza ekle"
                    onClick={() => onQuickApply('add', kw)}
                  >
                    <Check className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
                {state !== 'excluded' ? (
                  <Button
                    type="button"
                    size="icon"
                    variant="ghost"
                    className="h-6 w-6 text-rose-400 hover:bg-rose-500/15"
                    title="Hariç tut"
                    onClick={() => onQuickApply('exclude', kw)}
                  >
                    <Ban className="h-3.5 w-3.5" />
                  </Button>
                ) : null}
              </div>
            );
          },
        },
      ]
    : [];

  if (source === 'gsc') {
    return [
      ...baseColumns,
      numericColumn('relevance_score', 'Alaka (1-10)', 'relevance_score', {
        render: (v, row) => <RelevanceCell value={v} reason={strMetric(row, 'relevance_reason')} />,
      }),
      numericColumn('clicks', 'Tıklama', 'clicks'),
      numericColumn('impressions', 'Gösterim', 'impressions'),
      numericColumn('ctr', 'TO (%)', 'ctr', { format: formatPercent }),
      numericColumn('position', 'Ort. Sıra', 'position', {
        sortDescFirst: false,
        render: (v) => <PositionCell value={v} />,
      }),
      pageCol,
      notesCol,
      ...actionsCol,
    ];
  }

  if (source === 'ga4') {
    return [
      ...baseColumns,
      numericColumn('impressions', 'Olay / Gösterim', 'impressions'),
      numericColumn('clicks', 'Tıklama', 'clicks'),
      numericColumn('sessions', 'Kullanıcı', 'sessions'),
      numericColumn('position', 'Ort. Sıra', 'position', {
        sortDescFirst: false,
        render: (v) => <PositionCell value={v} />,
      }),
      {
        id: 'intent',
        header: 'Tür',
        accessorFn: (row) => strMetric(row, 'intent') || undefined,
        sortUndefined: 'last',
        cell: ({ getValue }) => <IntentCell value={getValue<string | undefined>() ?? ''} />,
      },
      notesCol,
      ...actionsCol,
    ];
  }

  if (source === 'google_ads') {
    const hasSearchTerms = items.some(
      (it) => numMetric(it, 'impressions') !== undefined || numMetric(it, 'clicks') !== undefined,
    );
    const hasPlanner =
      !hasSearchTerms || items.some((it) => numMetric(it, 'search_volume') !== undefined);

    const adsCols: ColumnDef<KeywordDiscoveryItem>[] = [];
    if (hasPlanner) {
      adsCols.push(
        numericColumn('search_volume', 'Aylık Hacim', 'search_volume'),
        {
          id: 'competition',
          header: 'Rekabet',
          accessorFn: (row) => {
            const c = strMetric(row, 'competition').toUpperCase();
            return c ? (COMPETITION_ORDER[c] ?? 99) : undefined;
          },
          sortUndefined: 'last',
          sortDescFirst: true,
          cell: ({ row }) => <CompetitionCell value={strMetric(row.original, 'competition')} />,
        },
        numericColumn('cpc_low', 'Min. TBM', 'cpc_low', { format: formatCurrency }),
        numericColumn('cpc_high', 'Maks. TBM', 'cpc_high', { format: formatCurrency }),
      );
    }
    if (hasSearchTerms) {
      adsCols.push(
        numericColumn('impressions', 'Gösterim', 'impressions'),
        numericColumn('clicks', 'Tıklama', 'clicks'),
        numericColumn('ctr', 'TO (%)', 'ctr', { format: formatPercent }),
        numericColumn('conversions', 'Dönüşüm', 'conversions', { format: formatCurrency }),
      );
    }
    return [...baseColumns, ...adsCols, notesCol, ...actionsCol];
  }

  if (source === 'llm') {
    return [
      ...baseColumns,
      numericColumn('score', 'Skor', 'score', { render: (v) => <ScoreCell value={v} /> }),
      {
        id: 'intent',
        header: 'Niyet',
        accessorFn: (row) => strMetric(row, 'intent') || undefined,
        sortUndefined: 'last',
        cell: ({ getValue }) => <IntentCell value={getValue<string | undefined>() ?? ''} />,
      },
      pageCol,
      notesCol,
      ...actionsCol,
    ];
  }

  return [...baseColumns, notesCol, ...actionsCol];
}
