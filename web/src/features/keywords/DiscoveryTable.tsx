import { useEffect, useMemo, useState } from 'react';
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type SortingState,
} from '@tanstack/react-table';
import { ArrowDown, ArrowUp, ArrowUpDown, Search } from 'lucide-react';
import type { KeywordDiscoveryItem } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Button, Card, Input, Select } from '@/shared/ui/primitives';
import { buildDiscoveryColumns, getDefaultSorting, numMetric, strMetric } from './discoveryColumns';

interface DiscoveryTableProps {
  source: string;
  discoveries: KeywordDiscoveryItem[];
  selected: string[];
  onToggleSelect: (keyword: string) => void;
  onReplaceSelection: (keywords: string[]) => void;
  onQuickApply?: (action: 'add' | 'exclude', keyword: string) => void;
}

type PoolFilter = 'all' | 'new' | 'active' | 'excluded';

export function DiscoveryTable({
  source,
  discoveries,
  selected,
  onToggleSelect,
  onReplaceSelection,
  onQuickApply,
}: DiscoveryTableProps) {
  const [query, setQuery] = useState('');
  const [poolFilter, setPoolFilter] = useState<PoolFilter>('all');
  const [sorting, setSorting] = useState<SortingState>(() => getDefaultSorting(source, discoveries));

  useEffect(() => {
    setSorting(getDefaultSorting(source, discoveries));
  }, [source, discoveries.length]);

  const counts = useMemo(() => {
    let newly = 0;
    let active = 0;
    let excluded = 0;
    for (const d of discoveries) {
      if (d.pool_state === 'new') newly += 1;
      else if (d.pool_state === 'active') active += 1;
      else if (d.pool_state === 'excluded') excluded += 1;
    }
    return { total: discoveries.length, newly, active, excluded };
  }, [discoveries]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return discoveries.filter((item) => {
      if (poolFilter !== 'all' && item.pool_state !== poolFilter) return false;
      if (q) {
        const hay =
          `${item.keyword} ${strMetric(item, 'page_url')} ${strMetric(item, 'notes')} ${strMetric(item, 'relevance_reason')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [discoveries, poolFilter, query]);

  const relevanceBuckets = useMemo(() => {
    const low: string[] = [];
    const high: string[] = [];
    for (const item of filtered) {
      const score = numMetric(item, 'relevance_score');
      if (score === undefined) continue;
      if (score <= 3 && item.pool_state !== 'excluded') low.push(item.keyword);
      if (score >= 7 && item.pool_state !== 'active') high.push(item.keyword);
    }
    return { low, high, hasAny: filtered.some((d) => numMetric(d, 'relevance_score') !== undefined) };
  }, [filtered]);

  const columns = useMemo(
    () => buildDiscoveryColumns(source, discoveries, onQuickApply),
    [source, discoveries, onQuickApply],
  );

  const table = useReactTable({
    data: filtered,
    columns,
    state: { sorting },
    onSortingChange: setSorting,
    enableSortingRemoval: false,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
  });

  const visibleKeywords = useMemo(() => filtered.map((d) => d.keyword), [filtered]);
  const selectedSet = useMemo(() => new Set(selected), [selected]);
  const allVisibleSelected =
    visibleKeywords.length > 0 && visibleKeywords.every((kw) => selectedSet.has(kw));

  const activeSort = sorting[0];
  const activeSortCol = activeSort
    ? table.getAllLeafColumns().find((c) => c.id === activeSort.id)
    : undefined;
  const activeSortLabel =
    typeof activeSortCol?.columnDef.header === 'string'
      ? activeSortCol.columnDef.header
      : activeSort?.id;

  const flipSortDirection = () => {
    if (!activeSort) return;
    setSorting([{ id: activeSort.id, desc: !activeSort.desc }]);
  };

  return (
    <Card className="overflow-hidden">
      {/* Table Filter & Sort Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle bg-bg-canvas/40 px-3.5 py-2.5">
        <div className="flex flex-wrap items-center gap-2 flex-1 min-w-56">
          <div className="relative flex-1 min-w-44 max-w-xs">
            <Search className="h-3.5 w-3.5 text-fg-muted absolute left-2.5 top-2.5" />
            <Input
              className="h-8 pl-8 text-xs"
              placeholder="Kelime, sayfa veya gerekçe ara..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          <Select
            className="h-8 w-44 text-xs"
            value={poolFilter}
            onChange={(e) => setPoolFilter(e.target.value as PoolFilter)}
          >
            <option value="all">Tümü ({counts.total})</option>
            <option value="new">Sadece Yeni ({counts.newly})</option>
            <option value="active">Aktif Havuzda ({counts.active})</option>
            <option value="excluded">Hariç Tutulan ({counts.excluded})</option>
          </Select>

          {relevanceBuckets.hasAny ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="danger"
                className="h-7 px-2 text-[11px]"
                disabled={relevanceBuckets.low.length === 0}
                onClick={() => onReplaceSelection(relevanceBuckets.low)}
              >
                Alakasızları Seç ≤3 ({relevanceBuckets.low.length})
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="h-7 px-2 text-[11px] border-emerald-500/30 text-emerald-400"
                disabled={relevanceBuckets.high.length === 0}
                onClick={() => onReplaceSelection(relevanceBuckets.high)}
              >
                Alakalıları Seç ≥7 ({relevanceBuckets.high.length})
              </Button>
            </div>
          ) : null}
        </div>

        <div className="flex items-center gap-2 text-[11px] text-fg-muted">
          <span>
            Gösterilen: <strong className="text-fg-primary tabular-nums">{filtered.length}</strong> /{' '}
            <span className="tabular-nums">{discoveries.length}</span>
          </span>
          {activeSort && activeSortLabel ? (
            <Button
              size="sm"
              variant="secondary"
              className="h-7 px-2 text-[11px]"
              onClick={flipSortDirection}
              title="Sıralama yönünü değiştir (Artan / Azalan)"
            >
              {activeSort.desc ? (
                <ArrowDown className="h-3 w-3 text-accent" />
              ) : (
                <ArrowUp className="h-3 w-3 text-accent" />
              )}
              <span>
                {activeSortLabel}: {activeSort.desc ? 'Azalan' : 'Artan'}
              </span>
            </Button>
          ) : null}
        </div>
      </div>

      {/* Sortable Data Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr
                key={hg.id}
                className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted"
              >
                <th className="px-3.5 py-2.5 w-8">
                  <input
                    type="checkbox"
                    aria-label="Görünür tüm satırları seç"
                    checked={allVisibleSelected}
                    onChange={(e) => onReplaceSelection(e.target.checked ? visibleKeywords : [])}
                  />
                </th>
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort();
                  const dir = header.column.getIsSorted();
                  const meta = header.column.columnDef.meta as { align?: 'left' | 'right' } | undefined;
                  const isRight = meta?.align === 'right';
                  return (
                    <th
                      key={header.id}
                      className={cn(
                        'px-3.5 py-2.5 font-medium whitespace-nowrap select-none',
                        isRight && 'text-right',
                      )}
                    >
                      {canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className={cn(
                            'inline-flex items-center gap-1 hover:text-fg-primary transition-colors cursor-pointer',
                            isRight && 'flex-row-reverse',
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
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </th>
                  );
                })}
              </tr>
            ))}
          </thead>

          <tbody className="divide-y divide-border-subtle">
            {table.getRowModel().rows.map((row) => {
              const kw = row.original.keyword;
              const isChecked = selectedSet.has(kw);
              return (
                <tr
                  key={row.original.id}
                  className={cn(
                    'transition-colors hover:bg-bg-hover/60',
                    isChecked && 'bg-accent-soft/30',
                  )}
                >
                  <td className="px-3.5 py-2">
                    <input
                      type="checkbox"
                      checked={isChecked}
                      onChange={() => onToggleSelect(kw)}
                    />
                  </td>
                  {row.getVisibleCells().map((cell) => {
                    const meta = cell.column.columnDef.meta as { align?: 'left' | 'right' } | undefined;
                    return (
                      <td
                        key={cell.id}
                        className={cn(
                          'px-3.5 py-2 whitespace-nowrap',
                          meta?.align === 'right' && 'text-right',
                        )}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    );
                  })}
                </tr>
              );
            })}

            {filtered.length === 0 ? (
              <tr>
                <td
                  colSpan={columns.length + 1}
                  className="px-4 py-10 text-center text-fg-muted"
                >
                  {discoveries.length === 0
                    ? 'Bu kaynak için henüz keşif adayı yok. Yukarıdan veri çekebilirsiniz.'
                    : 'Arama veya durum filtresine uyan kayıt bulunamadı.'}
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
