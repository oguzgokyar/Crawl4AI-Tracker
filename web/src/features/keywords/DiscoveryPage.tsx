import { useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Ban, Brain, Check, Plug, Sparkles, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { DomainIntegration, KeywordDiscoveryItem } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Badge, Button, Card, Input, PageHeader, Select } from '@/shared/ui/primitives';
import { DiscoveryTable } from './DiscoveryTable';

const SOURCES = [
  { id: 'gsc', label: 'Search Console' },
  { id: 'ga4', label: 'GA4' },
  { id: 'google_ads', label: 'Google Ads' },
  { id: 'llm', label: 'LLM Site Analizi' },
] as const;

export default function DiscoveryPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const qc = useQueryClient();

  const source = searchParams.get('source') || 'gsc';
  const [selected, setSelected] = useState<string[]>([]);
  const [days, setDays] = useState(28);
  const [gscFilter, setGscFilter] = useState('all');
  const [adsMode, setAdsMode] = useState('ideas');
  const [seedInput, setSeedInput] = useState('');
  const [llmMaxPages, setLlmMaxPages] = useState(12);
  const [llmCount, setLlmCount] = useState(30);
  const [businessContext, setBusinessContext] = useState('');
  const [onlyUnscored, setOnlyUnscored] = useState(false);

  const { data: integration } = useQuery({
    queryKey: ['integration', domain],
    queryFn: () => apiFetch<DomainIntegration>(`/projects/${encodeURIComponent(domain)}/integrations`),
    enabled: Boolean(domain),
  });

  const { data: discoveries = [] } = useQuery({
    queryKey: ['discoveries', domain, source],
    queryFn: () =>
      apiFetch<KeywordDiscoveryItem[]>(
        `/projects/${encodeURIComponent(domain)}/keywords/discoveries?source=${source}`,
      ),
    enabled: Boolean(domain),
  });

  const runMut = useMutation({
    mutationFn: async () => {
      if (source === 'gsc') {
        return apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discover/gsc`, {
          method: 'POST',
          json: { days, filter_mode: gscFilter },
        });
      }
      if (source === 'ga4') {
        return apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discover/ga4`, {
          method: 'POST',
          json: { days },
        });
      }
      if (source === 'google_ads') {
        return apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discover/google-ads`, {
          method: 'POST',
          json: {
            mode: adsMode,
            days,
            seed_keywords: seedInput
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean),
          },
        });
      }
      return apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discover/llm`, {
        method: 'POST',
        json: { max_pages: llmMaxPages, target_count: llmCount },
      });
    },
    onSuccess: () => {
      toast.success('Keşif tamamlandı.');
      void qc.invalidateQueries({ queryKey: ['discoveries', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const applyMut = useMutation({
    mutationFn: ({ action, keywords }: { action: 'add' | 'exclude'; keywords: string[] }) =>
      apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discover/apply`, {
        method: 'POST',
        json: { action, keywords },
      }),
    onSuccess: (_res, vars) => {
      toast.success(
        vars.action === 'add'
          ? `${vars.keywords.length} kelime aktif havuza eklendi.`
          : `${vars.keywords.length} kelime hariç tutuldu.`,
      );
      setSelected((prev) => prev.filter((k) => !vars.keywords.includes(k)));
      void qc.invalidateQueries({ queryKey: ['discoveries', domain] });
      void qc.invalidateQueries({ queryKey: ['keywords', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const relevanceMut = useMutation({
    mutationFn: () =>
      apiFetch<{ scored_count: number; total_candidates: number; model: string }>(
        `/projects/${encodeURIComponent(domain)}/keywords/discover/score-relevance`,
        {
          method: 'POST',
          json: {
            source,
            business_context: businessContext,
            only_unscored: onlyUnscored,
          },
        },
      ),
    onSuccess: (res) => {
      toast.success(
        `${res.scored_count} / ${res.total_candidates} kelime (${res.model || 'LLM'}) ile puanlandı.`,
      );
      void qc.invalidateQueries({ queryKey: ['discoveries', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const clearMut = useMutation({
    mutationFn: () =>
      apiFetch(`/projects/${encodeURIComponent(domain)}/keywords/discoveries?source=${source}`, {
        method: 'DELETE',
      }),
    onSuccess: () => {
      setSelected([]);
      void qc.invalidateQueries({ queryKey: ['discoveries', domain] });
      toast.info('Keşif önbelleği temizlendi.');
    },
  });

  const toggleSelect = (kw: string) =>
    setSelected((prev) => (prev.includes(kw) ? prev.filter((k) => k !== kw) : [...prev, kw]));

  return (
    <div className="space-y-4">
      <PageHeader
        title={`${domain} — Çok Kaynaklı Kelime Keşfi`}
        description="GSC, GA4, Google Ads ve LLM site analizinden aday anahtar kelimeler üretin."
        actions={
          <Link to={routes.project(domain).integrations()}>
            <Button variant="secondary" size="sm">
              <Plug className="h-3.5 w-3.5" /> Entegrasyon Ayarları
            </Button>
          </Link>
        }
      />

      {/* Source Tabs + Controls */}
      <Card className="p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1 rounded-lg bg-bg-canvas p-1 border border-border-subtle">
            {SOURCES.map((s) => (
              <button
                key={s.id}
                type="button"
                onClick={() => {
                  setSelected([]);
                  setSearchParams({ source: s.id }, { replace: true });
                }}
                className={cn(
                  'rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer',
                  source === s.id ? 'bg-accent text-white' : 'text-fg-secondary hover:text-fg-primary',
                )}
              >
                {s.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <Badge tone={integration?.gsc_vault_id ? 'emerald' : 'neutral'}>GSC</Badge>
            <Badge tone={integration?.ga4_vault_id ? 'emerald' : 'neutral'}>GA4</Badge>
            <Badge tone={integration?.gads_vault_id ? 'emerald' : 'neutral'}>Ads</Badge>
            <Badge tone={integration?.llm_vault_id ? 'emerald' : 'neutral'}>LLM</Badge>
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          {source === 'gsc' ? (
            <>
              <div className="space-y-1 w-28">
                <label className="text-[11px] text-fg-muted">Son Gün</label>
                <Input type="number" value={days} onChange={(e) => setDays(Number(e.target.value) || 28)} />
              </div>
              <div className="space-y-1 w-44">
                <label className="text-[11px] text-fg-muted">Filtre Modu</label>
                <Select value={gscFilter} onChange={(e) => setGscFilter(e.target.value)}>
                  <option value="all">Tüm Sorgular</option>
                  <option value="opportunities">Fırsatlar (4-35. sıra)</option>
                  <option value="top_clicks">En Çok Tıklanan</option>
                </Select>
              </div>
            </>
          ) : null}

          {source === 'ga4' ? (
            <div className="space-y-1 w-28">
              <label className="text-[11px] text-fg-muted">Son Gün</label>
              <Input type="number" value={days} onChange={(e) => setDays(Number(e.target.value) || 28)} />
            </div>
          ) : null}

          {source === 'google_ads' ? (
            <>
              <div className="space-y-1 w-44">
                <label className="text-[11px] text-fg-muted">Mod</label>
                <Select value={adsMode} onChange={(e) => setAdsMode(e.target.value)}>
                  <option value="ideas">Keyword Planner Fikirleri</option>
                  <option value="search_terms">Kampanya Arama Terimleri</option>
                </Select>
              </div>
              {adsMode === 'ideas' ? (
                <div className="space-y-1 flex-1 min-w-52">
                  <label className="text-[11px] text-fg-muted">Tohum Kelimeler (virgülle)</label>
                  <Input
                    placeholder="beton silim, epoksi zemin"
                    value={seedInput}
                    onChange={(e) => setSeedInput(e.target.value)}
                  />
                </div>
              ) : null}
            </>
          ) : null}

          {source === 'llm' ? (
            <>
              <div className="space-y-1 w-32">
                <label className="text-[11px] text-fg-muted">Maks. Sayfa</label>
                <Input
                  type="number"
                  min={1}
                  max={30}
                  value={llmMaxPages}
                  onChange={(e) => setLlmMaxPages(Number(e.target.value) || 12)}
                />
              </div>
              <div className="space-y-1 w-32">
                <label className="text-[11px] text-fg-muted">Hedef Kelime</label>
                <Input
                  type="number"
                  min={5}
                  max={100}
                  value={llmCount}
                  onChange={(e) => setLlmCount(Number(e.target.value) || 30)}
                />
              </div>
            </>
          ) : null}

          <Button variant="primary" onClick={() => runMut.mutate()} disabled={runMut.isPending}>
            <Sparkles className="h-3.5 w-3.5" /> {runMut.isPending ? 'Keşfediliyor...' : 'Veri Çek / Analiz Et'}
          </Button>
          <Button variant="ghost" onClick={() => clearMut.mutate()} disabled={clearMut.isPending}>
            <Trash2 className="h-3.5 w-3.5" /> Önbelleği Temizle
          </Button>
        </div>

        {source === 'gsc' ? (
          <div className="flex flex-wrap items-end gap-3 pt-3 border-t border-border-subtle">
            <div className="space-y-1 flex-1 min-w-56">
              <label className="text-[11px] text-fg-muted">
                LLM İş Bağlamı (opsiyonel — örn: mikro beton & dekoratif zemin kaplama üreticisi)
              </label>
              <Input
                placeholder="Boş bırakırsanız site içeriği otomatik analiz edilir"
                value={businessContext}
                onChange={(e) => setBusinessContext(e.target.value)}
              />
            </div>
            <label className="inline-flex items-center gap-1.5 text-xs text-fg-secondary h-9 px-1 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={onlyUnscored}
                onChange={(e) => setOnlyUnscored(e.target.checked)}
              />
              Yalnızca puansızlar
            </label>
            <Button
              variant="secondary"
              onClick={() => relevanceMut.mutate()}
              disabled={relevanceMut.isPending || discoveries.length === 0}
            >
              <Brain className="h-3.5 w-3.5 text-accent" />
              {relevanceMut.isPending ? 'Puanlanıyor...' : 'Alaka Puanla (1-10)'}
            </Button>
          </div>
        ) : null}
      </Card>

      {/* Bulk Action Bar */}
      {selected.length > 0 ? (
        <Card className="p-3 flex items-center justify-between border-accent/40 bg-accent-soft/50">
          <span className="text-xs font-medium">{selected.length} aday seçildi</span>
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="primary"
              onClick={() => applyMut.mutate({ action: 'add', keywords: selected })}
              disabled={applyMut.isPending}
            >
              <Check className="h-3.5 w-3.5" /> Havuza Ekle
            </Button>
            <Button
              size="sm"
              variant="danger"
              onClick={() => applyMut.mutate({ action: 'exclude', keywords: selected })}
              disabled={applyMut.isPending}
            >
              <Ban className="h-3.5 w-3.5" /> Hariç Tut
            </Button>
          </div>
        </Card>
      ) : null}

      {/* Candidates Table */}
      <DiscoveryTable
        source={source}
        discoveries={discoveries}
        selected={selected}
        onToggleSelect={toggleSelect}
        onReplaceSelection={setSelected}
        onQuickApply={(action, keyword) => applyMut.mutate({ action, keywords: [keyword] })}
      />
    </div>
  );
}
