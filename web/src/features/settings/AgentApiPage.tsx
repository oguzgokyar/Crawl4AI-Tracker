import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Check,
  Copy,
  DatabaseZap,
  FlaskConical,
  KeyRound,
  Power,
  RefreshCw,
  Save,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type {
  AgentApiSettingsView,
  AgentKeyRotateResponse,
  AgentSelfTestResponse,
} from '@/shared/api/types';
import { StatCard } from '@/shared/components/Metrics';
import { Badge, Button, Card, Input, PageHeader, Skeleton } from '@/shared/ui/primitives';
import { AgentConfigSnippets } from './AgentConfigSnippets';

export default function AgentApiPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ['agent-api-settings'],
    queryFn: () => apiFetch<AgentApiSettingsView>('/settings/agent-api'),
  });

  const [rateLimitRpm, setRateLimitRpm] = useState(60);
  const [expensiveRpm, setExpensiveRpm] = useState(15);
  const [serpTtl, setSerpTtl] = useState(14400);
  const [analyticsTtl, setAnalyticsTtl] = useState(1800);
  const [revealedKey, setRevealedKey] = useState<{ scope: 'write' | 'read'; value: string } | null>(
    null,
  );
  const [copiedKey, setCopiedKey] = useState(false);

  useEffect(() => {
    if (!data) return;
    setRateLimitRpm(data.rate_limit_rpm);
    setExpensiveRpm(data.expensive_rpm);
    setSerpTtl(data.serp_cache_ttl);
    setAnalyticsTtl(data.analytics_cache_ttl);
  }, [data]);

  const saveMut = useMutation({
    mutationFn: (overrideEnabled?: boolean) =>
      apiFetch<AgentApiSettingsView>('/settings/agent-api', {
        method: 'PUT',
        json: {
          enabled: overrideEnabled ?? data?.enabled ?? true,
          rate_limit_rpm: rateLimitRpm,
          expensive_rpm: expensiveRpm,
          serp_cache_ttl: serpTtl,
          analytics_cache_ttl: analyticsTtl,
        },
      }),
    onSuccess: (next) => {
      qc.setQueryData(['agent-api-settings'], next);
      toast.success(next.enabled ? 'MCP & Agent API ayarları kaydedildi.' : 'MCP & Agent API kapatıldı.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const rotateMut = useMutation({
    mutationFn: (scope: 'write' | 'read') =>
      apiFetch<AgentKeyRotateResponse>('/settings/agent-api/keys/rotate', {
        method: 'POST',
        json: { scope },
      }),
    onSuccess: (res) => {
      qc.setQueryData(['agent-api-settings'], res.settings);
      setRevealedKey({ scope: res.scope, value: res.api_key });
      setCopiedKey(false);
      toast.success(
        res.scope === 'write'
          ? 'Yeni tam yetkili API anahtarı üretildi. Şimdi kopyalayın.'
          : 'Yeni salt-okunur API anahtarı üretildi. Şimdi kopyalayın.',
      );
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const revokeMut = useMutation({
    mutationFn: (scope: 'write' | 'read') =>
      apiFetch<{ settings: AgentApiSettingsView }>(`/settings/agent-api/keys/${scope}`, {
        method: 'DELETE',
      }),
    onSuccess: (res, scope) => {
      qc.setQueryData(['agent-api-settings'], res.settings);
      if (revealedKey?.scope === scope) setRevealedKey(null);
      toast.info('Panel API anahtarı iptal edildi.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const clearCacheMut = useMutation({
    mutationFn: () =>
      apiFetch<{ success: boolean; deleted: number }>('/settings/agent-api/cache/clear', {
        method: 'POST',
      }),
    onSuccess: (res) => {
      toast.success(`Önbellek temizlendi (${res.deleted} kayıt silindi).`);
      void qc.invalidateQueries({ queryKey: ['agent-api-settings'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testMut = useMutation({
    mutationFn: () => apiFetch<AgentSelfTestResponse>('/settings/agent-api/test', { method: 'POST' }),
    onSuccess: (res) => {
      if (res.success) toast.success(res.message);
      else toast.error(res.message);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const copyRevealed = async () => {
    if (!revealedKey) return;
    try {
      await navigator.clipboard.writeText(revealedKey.value);
      setCopiedKey(true);
      toast.success('API anahtarı panoya kopyalandı.');
    } catch {
      toast.error('Kopyalanamadı.');
    }
  };

  if (isLoading || !data) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-12 w-72" />
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="MCP & Agent API Erişimi"
        description="AI ajanlarınız ve SEO içerik üretici araçlarınız için MCP (/mcp) ve REST (/api/v1/agent/*) veri geçidini açın, anahtar üretin ve yapılandırın."
        actions={
          <div className="flex items-center gap-2">
            <Badge tone={data.enabled ? 'emerald' : 'rose'}>
              {data.enabled ? 'Aktif' : 'Kapalı'}
            </Badge>
            <Button
              variant="secondary"
              onClick={() => testMut.mutate()}
              disabled={testMut.isPending}
            >
              <FlaskConical className="h-3.5 w-3.5" /> Test Et
            </Button>
            <Button
              variant={data.enabled ? 'danger' : 'primary'}
              onClick={() => saveMut.mutate(!data.enabled)}
              disabled={saveMut.isPending}
            >
              <Power className="h-3.5 w-3.5" />
              {data.enabled ? 'Durdur' : 'Başlat'}
            </Button>
          </div>
        }
      />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard
          label="Durum"
          value={
            <span className={data.enabled ? 'text-emerald-400' : 'text-rose-400'}>
              {data.enabled ? 'Çalışıyor' : 'Kapalı'}
            </span>
          }
          hint={data.localhost_open_mode ? 'Yalnızca localhost açık' : 'API anahtarı korumalı'}
        />
        <StatCard label="MCP Aracı" value={data.tools_count} hint="Streamable HTTP + stdio" />
        <StatCard
          label="Önbellek Kaydı"
          value={data.cache_entries}
          hint={`SERP ${Math.round(data.serp_cache_ttl / 3600)}s · Analitik ${Math.round(data.analytics_cache_ttl / 60)}dk`}
        />
        <StatCard
          label="Serper Kalan Kota"
          value={data.serper_pool_remaining}
          hint={`Limit: ${data.rate_limit_rpm}/${data.expensive_rpm} dk`}
        />
      </div>

      {revealedKey ? (
        <Card className="p-4 border-emerald-500/40 bg-emerald-500/8 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold text-emerald-400">
              Yeni {revealedKey.scope === 'write' ? 'Tam Yetkili (Read+Write)' : 'Salt-Okunur (Read)'} API
              Anahtarınız (Tek Seferlik Gösterim)
            </span>
            <Button size="sm" variant="primary" onClick={() => void copyRevealed()}>
              {copiedKey ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
              {copiedKey ? 'Kopyalandı' : 'Anahtarı Kopyala'}
            </Button>
          </div>
          <code className="block rounded-lg bg-bg-canvas border border-border-subtle px-3 py-2 text-xs font-mono text-fg-primary break-all">
            {revealedKey.value}
          </code>
          <p className="text-[11px] text-fg-muted">
            Sayfayı kapattıktan sonra ham anahtar bir daha gösterilmez; aşağıdaki MCP/REST şablonlarına
            geçici olarak yerleştirildi.
          </p>
        </Card>
      ) : null}

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <Card className="p-4 lg:col-span-3 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold flex items-center gap-1.5">
              <KeyRound className="h-3.5 w-3.5 text-accent" /> Erişim Anahtarları & Güvenlik
            </h2>
            <Badge tone={data.localhost_open_mode ? 'amber' : 'emerald'}>
              <ShieldCheck className="h-3 w-3" />
              {data.localhost_open_mode ? 'Lokal Mod (Dış IP Kapalı)' : 'Bearer / X-API-Key Aktif'}
            </Badge>
          </div>

          <div className="space-y-2.5">
            {(
              [
                {
                  scope: 'write' as const,
                  title: 'Tam Yetkili Anahtar (Read + Write)',
                  desc: 'Sorgular, içerik brifi, GSC/GA4/Ads okuma ve tarama/kelime/IndexNow aksiyonları.',
                  masked: data.write_key_masked,
                  dbSet: data.db_write_key_set,
                  envSet: data.env_write_key_set,
                },
                {
                  scope: 'read' as const,
                  title: 'Salt-Okunur Anahtar (Read-Only)',
                  desc: 'İçerik üretici ajanlar için ideal: yalnızca okuma, SERP ve GSC/GA4/Ads sorgusu.',
                  masked: data.readonly_key_masked,
                  dbSet: data.db_readonly_key_set,
                  envSet: data.env_readonly_key_set,
                },
              ] as const
            ).map((item) => (
              <div
                key={item.scope}
                className="rounded-lg border border-border-subtle bg-bg-canvas/70 p-3 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-medium text-fg-primary">{item.title}</span>
                    {item.envSet ? <Badge tone="sky">.env</Badge> : null}
                    {item.dbSet ? <Badge tone="emerald">Panel</Badge> : null}
                  </div>
                  <p className="text-[11px] text-fg-muted">{item.desc}</p>
                  {item.masked ? (
                    <code className="inline-block text-[11px] font-mono text-fg-secondary">
                      {item.masked}
                    </code>
                  ) : (
                    <span className="text-[11px] text-fg-muted italic">Henüz anahtar oluşturulmadı</span>
                  )}
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => rotateMut.mutate(item.scope)}
                    disabled={rotateMut.isPending}
                  >
                    <RefreshCw className="h-3 w-3" />
                    {item.dbSet ? 'Yenile' : 'Üret'}
                  </Button>
                  {item.dbSet ? (
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => revokeMut.mutate(item.scope)}
                      disabled={revokeMut.isPending}
                    >
                      <Trash2 className="h-3 w-3" />
                    </Button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="p-4 lg:col-span-2 space-y-3">
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <DatabaseZap className="h-3.5 w-3.5 text-accent" /> Hız Sınırı & TTL Önbellek
          </h2>

          <div className="grid grid-cols-2 gap-2.5">
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Genel İstek / dk</label>
              <Input
                type="number"
                min={5}
                max={1000}
                value={rateLimitRpm}
                onChange={(e) => setRateLimitRpm(Number(e.target.value) || 60)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Canlı API / dk</label>
              <Input
                type="number"
                min={1}
                max={300}
                value={expensiveRpm}
                onChange={(e) => setExpensiveRpm(Number(e.target.value) || 15)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">SERP Cache (sn)</label>
              <Input
                type="number"
                min={0}
                max={604800}
                value={serpTtl}
                onChange={(e) => setSerpTtl(Number(e.target.value) || 0)}
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">GSC/GA4 Cache (sn)</label>
              <Input
                type="number"
                min={0}
                max={86400}
                value={analyticsTtl}
                onChange={(e) => setAnalyticsTtl(Number(e.target.value) || 0)}
              />
            </div>
          </div>

          <div className="flex gap-2 pt-1">
            <Button
              variant="primary"
              className="flex-1"
              onClick={() => saveMut.mutate(undefined)}
              disabled={saveMut.isPending}
            >
              <Save className="h-3.5 w-3.5" /> Ayarları Kaydet
            </Button>
            <Button
              variant="secondary"
              onClick={() => clearCacheMut.mutate()}
              disabled={clearCacheMut.isPending}
            >
              Önbelleği Temizle
            </Button>
          </div>
        </Card>
      </div>

      <AgentConfigSnippets data={data} activePlainKey={revealedKey?.value ?? null} />
    </div>
  );
}
