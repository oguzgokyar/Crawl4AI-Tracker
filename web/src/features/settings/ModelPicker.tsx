import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { RefreshCw, Search } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { CliproxyModelEntry, CliproxyModelsResponse } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Button, Input, Select } from '@/shared/ui/primitives';

interface ModelPickerProps {
  value: string;
  onChange: (model: string) => void;
  vaultId?: number | null;
  probeConfig?: { baseUrl: string; apiKey: string };
  allowDefaultEmpty?: boolean;
  emptyLabel?: string;
}

function isGoogleModel(entry: CliproxyModelEntry): boolean {
  const hay = `${entry.id} ${entry.owned_by}`.toLowerCase();
  return hay.includes('gemini') || hay.includes('google') || hay.includes('gemma');
}

export function ModelPicker({
  value,
  onChange,
  vaultId,
  probeConfig,
  allowDefaultEmpty = false,
  emptyLabel = 'Vault varsayılan modelini kullan',
}: ModelPickerProps) {
  const [filterMode, setFilterMode] = useState<'all' | 'google'>('all');
  const [search, setSearch] = useState('');
  const [probedEntries, setProbedEntries] = useState<CliproxyModelEntry[]>([]);
  const [probeError, setProbeError] = useState<string | null>(null);
  const [manualMode, setManualMode] = useState(false);

  const savedQuery = useQuery({
    queryKey: ['cliproxy-models', vaultId],
    queryFn: () => apiFetch<CliproxyModelsResponse>(`/vault/cliproxy/${vaultId}/models`),
    enabled: Boolean(vaultId),
    retry: false,
  });

  const probeMut = useMutation({
    mutationFn: () =>
      apiFetch<CliproxyModelsResponse>('/vault/cliproxy/probe-models', {
        method: 'POST',
        json: {
          base_url: probeConfig?.baseUrl || 'http://127.0.0.1:8317/v1',
          api_key: probeConfig?.apiKey || '',
        },
      }),
    onSuccess: (res) => {
      const entries =
        res.entries.length > 0
          ? res.entries
          : res.models.map((id) => ({ id, owned_by: '' }));
      setProbedEntries(entries);
      setProbeError(null);
      setManualMode(false);
      toast.success(`${entries.length} model havuzdan çekildi.`);
    },
    onError: (err: Error) => {
      setProbeError(err.message);
      toast.error(err.message);
    },
  });

  useEffect(() => {
    if (!vaultId) return;
    setProbeError(null);
  }, [vaultId]);

  const rawEntries: CliproxyModelEntry[] = useMemo(() => {
    if (vaultId && savedQuery.data) {
      return savedQuery.data.entries.length > 0
        ? savedQuery.data.entries
        : savedQuery.data.models.map((id) => ({ id, owned_by: '' }));
    }
    return probedEntries;
  }, [vaultId, savedQuery.data, probedEntries]);

  const googleCount = useMemo(
    () => rawEntries.filter((e) => isGoogleModel(e)).length,
    [rawEntries],
  );

  const visibleEntries = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rawEntries.filter((e) => {
      if (filterMode === 'google' && !isGoogleModel(e)) return false;
      if (q && !`${e.id} ${e.owned_by}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [rawEntries, filterMode, search]);

  const isLoading = vaultId ? savedQuery.isFetching : probeMut.isPending;
  const activeError = vaultId
    ? savedQuery.error instanceof Error
      ? savedQuery.error.message
      : null
    : probeError;

  const handleRefresh = () => {
    if (vaultId) {
      void savedQuery.refetch();
    } else if (probeConfig) {
      probeMut.mutate();
    }
  };

  const hasCurrentInList = Boolean(value) && visibleEntries.some((e) => e.id === value);

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-1.5">
        <div className="flex items-center gap-1">
          {rawEntries.length > 0 ? (
            <>
              <button
                type="button"
                onClick={() => setFilterMode('all')}
                className={cn(
                  'rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer border',
                  filterMode === 'all'
                    ? 'bg-accent text-white border-accent'
                    : 'bg-bg-canvas text-fg-secondary border-border-subtle hover:text-fg-primary',
                )}
              >
                Tümü ({rawEntries.length})
              </button>
              <button
                type="button"
                onClick={() => setFilterMode('google')}
                className={cn(
                  'rounded-md px-2 py-0.5 text-[11px] font-medium transition-colors cursor-pointer border',
                  filterMode === 'google'
                    ? 'bg-accent text-white border-accent'
                    : 'bg-bg-canvas text-fg-secondary border-border-subtle hover:text-fg-primary',
                )}
              >
                Google / Gemini ({googleCount})
              </button>
            </>
          ) : (
            <span className="text-[11px] text-fg-muted">
              {vaultId ? 'Model havuzu' : 'Havuzdan model çekin veya manuel yazın'}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1">
          {rawEntries.length > 0 ? (
            <button
              type="button"
              onClick={() => setManualMode((prev) => !prev)}
              className="text-[11px] text-fg-muted hover:text-fg-primary px-1.5 cursor-pointer"
            >
              {manualMode ? 'Listeden seç' : 'Manuel yaz'}
            </button>
          ) : null}
          <Button
            type="button"
            size="sm"
            variant="secondary"
            className="h-7 px-2 text-[11px]"
            onClick={handleRefresh}
            disabled={isLoading || (!vaultId && !probeConfig?.baseUrl)}
          >
            <RefreshCw className={cn('h-3 w-3', isLoading && 'animate-spin')} />
            {rawEntries.length > 0 ? 'Yenile' : 'Modelleri Çek'}
          </Button>
        </div>
      </div>

      {!manualMode && rawEntries.length > 0 ? (
        <div className="space-y-1.5">
          {rawEntries.length > 8 ? (
            <div className="relative">
              <Search className="h-3 w-3 text-fg-muted absolute left-2.5 top-2.5" />
              <Input
                className="h-8 pl-7 text-xs"
                placeholder="Model ara (örn: gemini-2.5-flash)..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          ) : null}
          <Select value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">
              {allowDefaultEmpty ? emptyLabel : 'Havuzdan model seçin...'}
            </option>
            {value && !hasCurrentInList ? (
              <option value={value}>{value} (mevcut seçim)</option>
            ) : null}
            {visibleEntries.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.owned_by ? `${entry.id} (${entry.owned_by})` : entry.id}
              </option>
            ))}
          </Select>
        </div>
      ) : (
        <Input
          placeholder={
            allowDefaultEmpty
              ? 'Varsayılan veya model adı (örn: gemini-2.5-flash)'
              : 'Varsayılan model (örn: gemini-2.5-flash)'
          }
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      )}

      {activeError ? (
        <p className="text-[11px] text-amber-400">
          Havuz okunamadı: {activeError} (Manuel model yazabilirsiniz.)
        </p>
      ) : null}
    </div>
  );
}
