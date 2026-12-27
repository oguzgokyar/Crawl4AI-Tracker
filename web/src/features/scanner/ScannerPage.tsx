import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Play, Radar, Square, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { KeywordPool, ScanRunSummary, ScanStatus, SystemMeta } from '@/shared/api/types';
import { EngineBadge, RankBadge } from '@/shared/components/Metrics';
import { cn, formatDateTime } from '@/shared/lib/cn';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Badge, Button, Card, Input, PageHeader, Select, Textarea } from '@/shared/ui/primitives';

export default function ScannerPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();
  const status = useLiveScanStore((s) => s.status);
  const setLiveDrawerOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);

  const { data: meta } = useQuery({
    queryKey: ['system-meta'],
    queryFn: () => apiFetch<SystemMeta>('/system/meta'),
  });

  const { data: pool } = useQuery({
    queryKey: ['keywords', domain],
    queryFn: () => apiFetch<KeywordPool>(`/projects/${encodeURIComponent(domain)}/keywords`),
    enabled: Boolean(domain),
  });

  const { data: runs = [] } = useQuery({
    queryKey: ['runs', domain],
    queryFn: () => apiFetch<ScanRunSummary[]>(`/projects/${encodeURIComponent(domain)}/runs`),
    enabled: Boolean(domain),
  });

  const [engines, setEngines] = useState<string[]>(['google']);
  const [devices, setDevices] = useState<string[]>(['desktop']);
  const [location, setLocation] = useState('tr');
  const [language, setLanguage] = useState('tr');
  const [searchType, setSearchType] = useState('web');
  const [limit, setLimit] = useState(30);
  const [keywordsText, setKeywordsText] = useState('');

  useEffect(() => {
    if (pool?.keywords) {
      setKeywordsText(pool.keywords.join('\n'));
    }
  }, [pool]);

  const toggleItem = (list: string[], value: string, setter: (v: string[]) => void) => {
    if (list.includes(value)) {
      if (list.length > 1) setter(list.filter((i) => i !== value));
    } else {
      setter([...list, value]);
    }
  };

  const startMut = useMutation({
    mutationFn: () =>
      apiFetch<ScanStatus>('/scanner/start', {
        method: 'POST',
        json: {
          domain,
          engines,
          devices,
          location,
          language,
          search_type: searchType,
          limit,
          keywords: keywordsText
            .split('\n')
            .map((k) => k.trim())
            .filter(Boolean),
        },
      }),
    onSuccess: () => {
      toast.success('Canlı tarama başlatıldı.');
      setLiveDrawerOpen(true);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const stopMut = useMutation({
    mutationFn: () => apiFetch('/scanner/stop', { method: 'POST' }),
    onSuccess: () => toast.info('Tarama durduruldu.'),
  });

  const deleteRunMut = useMutation({
    mutationFn: (runId: number) =>
      apiFetch(`/projects/${encodeURIComponent(domain)}/runs/${runId}`, { method: 'DELETE' }),
    onSuccess: () => {
      toast.success('Tarama kaydı silindi.');
      void qc.invalidateQueries({ queryKey: ['runs', domain] });
    },
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Canlı Tarama`}
        description="Çoklu motor, cihaz ve dikey arama kanalı ile anlık SERP taraması başlatın."
        actions={
          status.is_scanning ? (
            <Button variant="danger" size="sm" onClick={() => stopMut.mutate()}>
              <Square className="h-3.5 w-3.5" /> Taramayı Durdur
            </Button>
          ) : null
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        {/* Scan Form */}
        <Card className="p-4 lg:col-span-3 space-y-4">
          <div className="space-y-2">
            <label className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
              Arama Motorları
            </label>
            <div className="flex flex-wrap gap-2">
              {(meta?.engines ?? [
                { id: 'google', name: 'Google' },
                { id: 'bing', name: 'Bing' },
                { id: 'yandex', name: 'Yandex' },
                { id: 'duckduckgo', name: 'DuckDuckGo' },
              ]).map((eng) => {
                const active = engines.includes(eng.id);
                return (
                  <button
                    key={eng.id}
                    type="button"
                    onClick={() => toggleItem(engines, eng.id, setEngines)}
                    className={cn(
                      'rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer',
                      active
                        ? 'border-accent bg-accent-soft text-accent'
                        : 'border-border-subtle bg-bg-canvas text-fg-secondary hover:text-fg-primary',
                    )}
                  >
                    {eng.name}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Cihaz</label>
              <div className="flex gap-1">
                {(['desktop', 'mobile'] as const).map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => toggleItem(devices, d, setDevices)}
                    className={cn(
                      'flex-1 h-9 rounded-lg border text-xs font-medium cursor-pointer',
                      devices.includes(d)
                        ? 'border-accent bg-accent-soft text-accent'
                        : 'border-border-subtle bg-bg-canvas text-fg-secondary',
                    )}
                  >
                    {d === 'desktop' ? 'Masaüstü' : 'Mobil'}
                  </button>
                ))}
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Kanal</label>
              <Select value={searchType} onChange={(e) => setSearchType(e.target.value)}>
                <option value="web">Web</option>
                <option value="images">Görseller</option>
                <option value="videos">Videolar</option>
                <option value="shopping">Alışveriş</option>
              </Select>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Konum / Dil</label>
              <div className="flex gap-1">
                <Select value={location} onChange={(e) => setLocation(e.target.value)}>
                  <option value="tr">TR</option>
                  <option value="us">US</option>
                  <option value="de">DE</option>
                  <option value="uk">UK</option>
                </Select>
                <Select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="tr">tr</option>
                  <option value="en">en</option>
                  <option value="de">de</option>
                </Select>
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Derinlik (İlk N)</label>
              <Input
                type="number"
                min={5}
                max={100}
                value={limit}
                onChange={(e) => setLimit(Number(e.target.value) || 30)}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-fg-muted">
                Anahtar Kelimeler (Her satıra bir kelime)
              </label>
              <span className="text-[11px] text-fg-muted tabular-nums">
                {keywordsText.split('\n').filter((k) => k.trim()).length} kelime
              </span>
            </div>
            <Textarea
              rows={8}
              value={keywordsText}
              onChange={(e) => setKeywordsText(e.target.value)}
              placeholder="Anahtar kelimeleri girin..."
            />
          </div>

          <div className="flex items-center justify-end gap-2">
            <Button variant="secondary" onClick={() => setLiveDrawerOpen(true)}>
              <Radar className="h-3.5 w-3.5" /> Canlı Konsolu Aç
            </Button>
            <Button
              variant="primary"
              onClick={() => startMut.mutate()}
              disabled={startMut.isPending || status.is_scanning}
            >
              <Play className="h-3.5 w-3.5" /> {startMut.isPending ? 'Başlatılıyor...' : 'Taramayı Başlat'}
            </Button>
          </div>
        </Card>

        {/* Live Output Feed */}
        <Card className="p-4 lg:col-span-2 flex flex-col gap-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold">Son Canlı Çıktılar</h2>
            <Badge tone={status.is_scanning ? 'accent' : 'neutral'}>
              {status.is_scanning ? `${status.completed_steps}/${status.total_steps}` : 'Hazır'}
            </Badge>
          </div>
          <div className="flex-1 max-h-96 overflow-y-auto space-y-1.5">
            {status.logs.length === 0 ? (
              <div className="h-48 flex items-center justify-center text-xs text-fg-muted border border-dashed border-border-subtle rounded-lg">
                Tarama başlatıldığında sonuçlar burada akar.
              </div>
            ) : (
              status.logs.slice(0, 20).map((log, i) => (
                <div
                  key={`${log.time}-${log.keyword}-${i}`}
                  className="flex items-center justify-between rounded-lg border border-border-subtle bg-bg-canvas px-2.5 py-2 text-xs"
                >
                  <div className="min-w-0 flex items-center gap-2">
                    <span className="truncate font-medium">{log.keyword}</span>
                    <EngineBadge engine={log.engine} />
                  </div>
                  <RankBadge rank={log.rank} />
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {/* Scan History Table */}
      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-border-subtle flex items-center justify-between">
          <h2 className="text-xs font-semibold">Geçmiş Tarama Koşuları ({runs.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted">
                <th className="px-4 py-2 font-medium">Tarih</th>
                <th className="px-4 py-2 font-medium">Motor</th>
                <th className="px-4 py-2 font-medium">Cihaz / Kanal</th>
                <th className="px-4 py-2 font-medium">Bulunan / Toplam</th>
                <th className="px-4 py-2 font-medium text-right">İşlem</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {runs.map((run) => (
                <tr key={run.id} className="hover:bg-bg-hover/60">
                  <td className="px-4 py-2.5 font-mono text-[11px]">{formatDateTime(run.scanned_at)}</td>
                  <td className="px-4 py-2.5">
                    <EngineBadge engine={run.engine} />
                  </td>
                  <td className="px-4 py-2.5 text-fg-secondary">
                    {run.device} · {run.search_type} · {run.location.toUpperCase()}
                  </td>
                  <td className="px-4 py-2.5 tabular-nums">
                    <strong className="text-fg-primary">{run.found_count}</strong> / {run.keyword_count}
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Button
                      size="icon"
                      variant="ghost"
                      onClick={() => deleteRunMut.mutate(run.id)}
                      title="Kaydı Sil"
                    >
                      <Trash2 className="h-3.5 w-3.5 text-fg-muted hover:text-rose-400" />
                    </Button>
                  </td>
                </tr>
              ))}
              {runs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-fg-muted">
                    Bu proje için geçmiş tarama kaydı yok.
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
