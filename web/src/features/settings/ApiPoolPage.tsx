import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, FlaskConical, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { GoogleApiPool } from '@/shared/api/types';
import { StatCard } from '@/shared/components/Metrics';
import { Badge, Button, Card, Input, PageHeader } from '@/shared/ui/primitives';

export default function ApiPoolPage() {
  const qc = useQueryClient();
  const { data } = useQuery({
    queryKey: ['google-api-pool'],
    queryFn: () => apiFetch<GoogleApiPool>('/settings/google-keys'),
  });

  const [name, setName] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [dailyLimit, setDailyLimit] = useState(2500);

  const addMut = useMutation({
    mutationFn: () =>
      apiFetch('/settings/google-keys', {
        method: 'POST',
        json: {
          name,
          api_key: apiKey,
          daily_limit: dailyLimit,
        },
      }),
    onSuccess: () => {
      toast.success('Serper.dev API anahtarı havuza eklendi.');
      setName('');
      setApiKey('');
      void qc.invalidateQueries({ queryKey: ['google-api-pool'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testMut = useMutation({
    mutationFn: (payload: { id?: number; api_key?: string }) =>
      apiFetch<{ success: boolean; message: string }>('/settings/google-keys/test', {
        method: 'POST',
        json: payload,
      }),
    onSuccess: (res) => {
      if (res.success) toast.success(res.message);
      else toast.error(res.message);
      void qc.invalidateQueries({ queryKey: ['google-api-pool'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => apiFetch(`/settings/google-keys/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      toast.info('API anahtarı havuzdan kaldırıldı.');
      void qc.invalidateQueries({ queryKey: ['google-api-pool'] });
    },
  });

  const canTestNew = Boolean(apiKey.trim());
  const canAddNew = Boolean(name.trim()) && canTestNew;

  return (
    <div className="space-y-5">
      <PageHeader
        title="Serper.dev API Havuzu"
        description="Google Web, Görsel, Video ve Alışveriş taramaları için sıfır CAPTCHA, çoklu anahtar rotasyonlu SERP API havuzu."
      />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard label="Aktif Anahtar" value={data?.active_keys ?? 0} />
        <StatCard label="Toplam Kapasite" value={data?.total_capacity ?? 0} />
        <StatCard label="Bugün Kullanılan" value={data?.total_used ?? 0} />
        <StatCard label="Kalan Kota" value={data?.total_remaining ?? 0} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <Card className="p-4 lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold flex items-center gap-1.5">
              <Plus className="h-3.5 w-3.5 text-accent" /> Yeni Serper.dev Anahtarı Ekle
            </h2>
            <a
              href="https://serper.dev/api-key"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 text-[11px] text-accent hover:underline"
            >
              API Key Al <ExternalLink className="h-3 w-3" />
            </a>
          </div>

          <Input
            placeholder="Tanım (örn: Serper Ana Hesap)"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Input
            type="password"
            placeholder="Serper.dev API Key (X-API-KEY)"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
          />
          <div className="space-y-1">
            <label className="text-[11px] text-fg-muted">Günlük kredi sınırı (koruma limiti)</label>
            <Input
              type="number"
              min={1}
              max={100000}
              value={dailyLimit}
              onChange={(e) => setDailyLimit(Number(e.target.value) || 2500)}
            />
          </div>

          <p className="text-[11px] text-fg-muted leading-relaxed">
            Anahtarı eklediğinizde Google taramaları tarayıcı açmadan ve reCAPTCHA&apos;ya takılmadan
            doğrudan Serper.dev API üzerinden çalışır. Birden fazla anahtar eklerseniz kredi bittiğinde
            sıradaki anahtara otomatik geçer.
          </p>

          <div className="flex gap-2">
            <Button
              variant="secondary"
              onClick={() => testMut.mutate({ api_key: apiKey })}
              disabled={testMut.isPending || !canTestNew}
            >
              <FlaskConical className="h-3.5 w-3.5" /> Test Et
            </Button>
            <Button
              variant="primary"
              className="flex-1"
              onClick={() => addMut.mutate()}
              disabled={addMut.isPending || !canAddNew}
            >
              Havuza Ekle
            </Button>
          </div>
        </Card>

        <Card className="p-4 lg:col-span-3 space-y-3">
          <h2 className="text-xs font-semibold">Havuzdaki Anahtarlar ({data?.total_keys ?? 0})</h2>
          {(data?.keys ?? []).length === 0 ? (
            <p className="text-xs text-fg-muted py-10 text-center">
              Henüz Serper.dev API anahtarı eklenmedi. Sıfır CAPTCHA Google taraması için sol panelden
              anahtarınızı ekleyin.
            </p>
          ) : (
            <div className="space-y-2">
              {(data?.keys ?? []).map((k) => (
                <div
                  key={k.id}
                  className="rounded-lg border border-border-subtle bg-bg-canvas p-3 flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{k.name}</span>
                      <Badge tone="sky">Serper.dev</Badge>
                      <span className="font-mono text-[11px] text-fg-muted">{k.api_key_masked}</span>
                      <Badge tone={k.remaining > 0 ? 'emerald' : 'amber'}>
                        {k.usage_today}/{k.daily_limit}
                      </Badge>
                    </div>
                    {k.last_error ? (
                      <p className="text-[11px] text-rose-400 truncate">{k.last_error}</p>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => testMut.mutate({ id: k.id })}
                      disabled={testMut.isPending}
                    >
                      Test
                    </Button>
                    <Button size="icon" variant="ghost" onClick={() => deleteMut.mutate(k.id)}>
                      <Trash2 className="h-3.5 w-3.5 text-fg-muted hover:text-rose-400" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
