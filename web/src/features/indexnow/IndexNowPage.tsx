import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, FileSearch, Send, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { IndexNowKey, IndexNowSubmission } from '@/shared/api/types';
import { formatDateTime } from '@/shared/lib/cn';
import { Badge, Button, Card, Input, PageHeader, Textarea } from '@/shared/ui/primitives';

export default function IndexNowPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();

  const { data: keyInfo } = useQuery({
    queryKey: ['indexnow-key', domain],
    queryFn: () => apiFetch<IndexNowKey>(`/projects/${encodeURIComponent(domain)}/indexnow/key`),
    enabled: Boolean(domain),
  });

  const { data: history = [] } = useQuery({
    queryKey: ['indexnow-history', domain],
    queryFn: () => apiFetch<IndexNowSubmission[]>(`/projects/${encodeURIComponent(domain)}/indexnow/history`),
    enabled: Boolean(domain),
  });

  const [apiKey, setApiKey] = useState('');
  const [keyLoc, setKeyLoc] = useState('');
  const [sitemapUrl, setSitemapUrl] = useState(`https://${domain}/sitemap.xml`);
  const [urlsText, setUrlsText] = useState('');

  useEffect(() => {
    if (keyInfo) {
      setApiKey(keyInfo.api_key);
      setKeyLoc(keyInfo.key_location);
    }
  }, [keyInfo]);

  const saveKeyMut = useMutation({
    mutationFn: () =>
      apiFetch<IndexNowKey>(`/projects/${encodeURIComponent(domain)}/indexnow/key`, {
        method: 'PUT',
        json: { api_key: apiKey, key_location: keyLoc },
      }),
    onSuccess: () => {
      toast.success('IndexNow anahtarı kaydedildi.');
      void qc.invalidateQueries({ queryKey: ['indexnow-key', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const verifyMut = useMutation({
    mutationFn: () =>
      apiFetch<{ verified: boolean; message: string }>(
        `/projects/${encodeURIComponent(domain)}/indexnow/verify`,
        { method: 'POST' },
      ),
    onSuccess: (res) => (res.verified ? toast.success(res.message) : toast.error(res.message)),
    onError: (err: Error) => toast.error(err.message),
  });

  const sitemapMut = useMutation({
    mutationFn: () =>
      apiFetch<{ urls: Array<{ url: string }> }>(
        `/projects/${encodeURIComponent(domain)}/indexnow/sitemap`,
        { method: 'POST', json: { sitemap_url: sitemapUrl } },
      ),
    onSuccess: (res) => {
      setUrlsText(res.urls.map((u) => u.url).join('\n'));
      toast.success(`${res.urls.length} URL ayrıştırıldı.`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const submitMut = useMutation({
    mutationFn: () =>
      apiFetch<{ success: boolean; status_text: string }>(
        `/projects/${encodeURIComponent(domain)}/indexnow/submit`,
        {
          method: 'POST',
          json: {
            sitemap_url: sitemapUrl,
            urls: urlsText
              .split('\n')
              .map((u) => u.trim())
              .filter(Boolean),
          },
        },
      ),
    onSuccess: (res) => {
      if (res.success) toast.success(res.status_text);
      else toast.error(res.status_text);
      void qc.invalidateQueries({ queryKey: ['indexnow-history', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch(`/projects/${encodeURIComponent(domain)}/indexnow/history/${id}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['indexnow-history', domain] }),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — IndexNow (Hızlı İndeks)`}
        description="Bing ve Yandex'e sitemap veya özel URL listesini anında iletin."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">1. Doğrulama Anahtarı</h2>
          <div className="space-y-2">
            <label className="text-[11px] text-fg-muted">IndexNow API Anahtarı</label>
            <Input value={apiKey} onChange={(e) => setApiKey(e.target.value)} className="font-mono" />
          </div>
          <div className="space-y-2">
            <label className="text-[11px] text-fg-muted">Anahtar Dosya Konumu (.txt)</label>
            <Input value={keyLoc} onChange={(e) => setKeyLoc(e.target.value)} className="font-mono" />
          </div>
          <div className="flex gap-2 pt-1">
            <Button variant="secondary" onClick={() => saveKeyMut.mutate()} disabled={saveKeyMut.isPending}>
              Kaydet
            </Button>
            <Button variant="primary" onClick={() => verifyMut.mutate()} disabled={verifyMut.isPending}>
              <CheckCircle2 className="h-3.5 w-3.5" /> Sitede Doğrula
            </Button>
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">2. Sitemap Ayrıştır & Gönder</h2>
          <div className="flex gap-2">
            <Input value={sitemapUrl} onChange={(e) => setSitemapUrl(e.target.value)} placeholder="https://.../sitemap.xml" />
            <Button variant="secondary" onClick={() => sitemapMut.mutate()} disabled={sitemapMut.isPending}>
              <FileSearch className="h-3.5 w-3.5" /> Çek
            </Button>
          </div>
          <Textarea
            rows={5}
            value={urlsText}
            onChange={(e) => setUrlsText(e.target.value)}
            placeholder="Gönderilecek URL'ler (satır satır)..."
          />
          <Button
            variant="primary"
            className="w-full"
            onClick={() => submitMut.mutate()}
            disabled={submitMut.isPending || !urlsText.trim()}
          >
            <Send className="h-3.5 w-3.5" /> IndexNow'a Gönder ({urlsText.split('\n').filter((u) => u.trim()).length} URL)
          </Button>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-border-subtle text-xs font-semibold">
          Gönderim Geçmişi ({history.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted">
                <th className="px-4 py-2 font-medium">Tarih</th>
                <th className="px-4 py-2 font-medium">URL Sayısı</th>
                <th className="px-4 py-2 font-medium">Durum</th>
                <th className="px-4 py-2 font-medium text-right">İşlem</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {history.map((h) => (
                <tr key={h.id} className="hover:bg-bg-hover/60">
                  <td className="px-4 py-2.5 font-mono text-[11px]">{formatDateTime(h.submitted_at)}</td>
                  <td className="px-4 py-2.5 tabular-nums">{h.total_urls}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={h.status_code === 200 || h.status_code === 202 ? 'emerald' : 'rose'}>
                      {h.status_code ?? '—'}
                    </Badge>{' '}
                    <span className="text-fg-secondary ml-1">{h.status_text}</span>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <Button size="icon" variant="ghost" onClick={() => deleteMut.mutate(h.id)}>
                      <Trash2 className="h-3.5 w-3.5 text-fg-muted hover:text-rose-400" />
                    </Button>
                  </td>
                </tr>
              ))}
              {history.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-8 text-center text-fg-muted">
                    Henüz IndexNow gönderimi yok.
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
