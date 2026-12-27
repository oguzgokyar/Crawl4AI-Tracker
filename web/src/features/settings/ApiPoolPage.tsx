import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FlaskConical, Plus, Trash2 } from 'lucide-react';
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
  const [cx, setCx] = useState('');
  const [dailyLimit, setDailyLimit] = useState(100);

  const addMut = useMutation({
    mutationFn: () =>
      apiFetch('/settings/google-keys', {
        method: 'POST',
        json: { name, api_key: apiKey, cx, daily_limit: dailyLimit },
      }),
    onSuccess: () => {
      toast.success('Google Custom Search anahtarı eklendi.');
      setName('');
      setApiKey('');
      setCx('');
      void qc.invalidateQueries({ queryKey: ['google-api-pool'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testMut = useMutation({
    mutationFn: (payload: { id?: number; api_key?: string; cx?: string }) =>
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
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['google-api-pool'] }),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Google Custom Search API Havuzu"
        description="Çoklu API Key + CX rotasyonu ile sıfır CAPTCHA Google Web sıralama sorguları."
      />

      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <StatCard label="Aktif Anahtar" value={data?.active_keys ?? 0} />
        <StatCard label="Toplam Kapasite" value={data?.total_capacity ?? 0} />
        <StatCard label="Bugün Kullanılan" value={data?.total_used ?? 0} />
        <StatCard label="Kalan Kota" value={data?.total_remaining ?? 0} />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <Card className="p-4 lg:col-span-2 space-y-3">
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <Plus className="h-3.5 w-3.5 text-accent" /> Yeni Anahtar Ekle
          </h2>
          <Input placeholder="Tanım (örn: Anahtar #1)" value={name} onChange={(e) => setName(e.target.value)} />
          <Input type="password" placeholder="Google API Key" value={apiKey} onChange={(e) => setApiKey(e.target.value)} />
          <Input placeholder="Search Engine ID (CX)" value={cx} onChange={(e) => setCx(e.target.value)} />
          <Input
            type="number"
            min={1}
            max={10000}
            value={dailyLimit}
            onChange={(e) => setDailyLimit(Number(e.target.value) || 100)}
          />
          <div className="flex gap-2">
            <Button
              variant="secondary"
              onClick={() => testMut.mutate({ api_key: apiKey, cx })}
              disabled={testMut.isPending || !apiKey || !cx}
            >
              <FlaskConical className="h-3.5 w-3.5" /> Test Et
            </Button>
            <Button
              variant="primary"
              className="flex-1"
              onClick={() => addMut.mutate()}
              disabled={addMut.isPending || !name || !apiKey || !cx}
            >
              Havuza Ekle
            </Button>
          </div>
        </Card>

        <Card className="p-4 lg:col-span-3 space-y-3">
          <h2 className="text-xs font-semibold">Havuzdaki Anahtarlar ({data?.total_keys ?? 0})</h2>
          {(data?.keys ?? []).length === 0 ? (
            <p className="text-xs text-fg-muted py-10 text-center">Henüz Google Custom Search anahtarı yok.</p>
          ) : (
            <div className="space-y-2">
              {(data?.keys ?? []).map((k) => (
                <div
                  key={k.id}
                  className="rounded-lg border border-border-subtle bg-bg-canvas p-3 flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold">{k.name}</span>
                      <span className="font-mono text-[11px] text-fg-muted">{k.api_key_masked}</span>
                      <Badge tone={k.remaining > 0 ? 'emerald' : 'amber'}>
                        {k.usage_today}/{k.daily_limit}
                      </Badge>
                    </div>
                    {k.last_error ? <p className="text-[11px] text-rose-400 truncate">{k.last_error}</p> : null}
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <Button size="sm" variant="secondary" onClick={() => testMut.mutate({ id: k.id })}>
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
