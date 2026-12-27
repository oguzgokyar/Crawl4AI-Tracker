import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save, Send, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { BacklinkProfile, BacklinkSubmission, BacklinkTarget } from '@/shared/api/types';
import { formatDateTime } from '@/shared/lib/cn';
import { Badge, Button, Card, Input, PageHeader, Textarea } from '@/shared/ui/primitives';

export default function BacklinksPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();

  const { data: profile } = useQuery({
    queryKey: ['backlink-profile', domain],
    queryFn: () => apiFetch<BacklinkProfile>(`/projects/${encodeURIComponent(domain)}/backlinks/profile`),
    enabled: Boolean(domain),
  });

  const { data: catalog } = useQuery({
    queryKey: ['backlink-targets'],
    queryFn: () => apiFetch<{ total: number; targets: BacklinkTarget[] }>('/backlinks/targets'),
  });

  const { data: history = [] } = useQuery({
    queryKey: ['backlink-history', domain],
    queryFn: () => apiFetch<BacklinkSubmission[]>(`/projects/${encodeURIComponent(domain)}/backlinks/history`),
    enabled: Boolean(domain),
  });

  const [form, setForm] = useState({
    name: '',
    url: '',
    email: '',
    description: '',
    long_description: '',
    categories: '',
  });
  const [targetFilter, setTargetFilter] = useState('');

  useEffect(() => {
    if (profile) {
      setForm({
        name: profile.name,
        url: profile.url,
        email: profile.email,
        description: profile.description,
        long_description: profile.long_description,
        categories: profile.categories.join(', '),
      });
    }
  }, [profile]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch<BacklinkProfile>(`/projects/${encodeURIComponent(domain)}/backlinks/profile`, {
        method: 'PUT',
        json: {
          ...form,
          categories: form.categories
            .split(',')
            .map((c) => c.trim())
            .filter(Boolean),
        },
      }),
    onSuccess: () => {
      toast.success('Backlink profili kaydedildi.');
      void qc.invalidateQueries({ queryKey: ['backlink-profile', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const submitMut = useMutation({
    mutationFn: (target: BacklinkTarget) =>
      apiFetch<BacklinkSubmission>(`/projects/${encodeURIComponent(domain)}/backlinks/submit`, {
        method: 'POST',
        json: { site_name: target.name, target_url: target.submit_url || target.url },
      }),
    onSuccess: (res) => {
      toast.info(`${res.site_name}: ${res.status_text}`);
      void qc.invalidateQueries({ queryKey: ['backlink-history', domain] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch(`/projects/${encodeURIComponent(domain)}/backlinks/history/${id}`, { method: 'DELETE' }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['backlink-history', domain] }),
  });

  const filteredTargets = (catalog?.targets ?? []).filter((t) =>
    `${t.name} ${t.category}`.toLowerCase().includes(targetFilter.toLowerCase()),
  );

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Backlink Pilot`}
        description="Firma/ürün tanıtım profili, hedef dizin kataloğu ve gönderim geçmişi."
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold">Firma / Ürün Profili</h2>
            <Button size="sm" variant="primary" onClick={() => saveMut.mutate()} disabled={saveMut.isPending}>
              <Save className="h-3.5 w-3.5" /> Kaydet
            </Button>
          </div>
          <div className="grid grid-cols-2 gap-2.5">
            <Input placeholder="Marka Adı" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <Input placeholder="E-posta" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          </div>
          <Input placeholder="Web URL" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />
          <Input
            placeholder="Kategoriler (virgülle)"
            value={form.categories}
            onChange={(e) => setForm({ ...form, categories: e.target.value })}
          />
          <Textarea
            rows={2}
            placeholder="Kısa açıklama (160 karakter)"
            value={form.description}
            onChange={(e) => setForm({ ...form, description: e.target.value })}
          />
          <Textarea
            rows={3}
            placeholder="Detaylı açıklama"
            value={form.long_description}
            onChange={(e) => setForm({ ...form, long_description: e.target.value })}
          />
        </Card>

        <Card className="p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold">Hedef Dizin Kataloğu ({filteredTargets.length})</h2>
            <Input
              className="w-44 h-8"
              placeholder="Dizin ara..."
              value={targetFilter}
              onChange={(e) => setTargetFilter(e.target.value)}
            />
          </div>
          <div className="max-h-72 overflow-y-auto space-y-1.5">
            {filteredTargets.length === 0 ? (
              <p className="text-xs text-fg-muted py-10 text-center">
                Hedef kataloğu yüklü değil (`BACKLINK_PILOT_DIR/targets.yaml`).
              </p>
            ) : (
              filteredTargets.slice(0, 60).map((t) => (
                <div
                  key={`${t.name}-${t.url}`}
                  className="flex items-center justify-between gap-2 rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-medium truncate">{t.name}</div>
                    <div className="text-[11px] text-fg-muted">{t.category}</div>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => submitMut.mutate(t)}
                    disabled={submitMut.isPending}
                  >
                    <Send className="h-3 w-3" /> Gönder
                  </Button>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      <Card className="overflow-hidden">
        <div className="px-4 py-3 border-b border-border-subtle text-xs font-semibold">
          Başvuru Geçmişi ({history.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-border-subtle bg-bg-canvas/60 text-[11px] uppercase tracking-wider text-fg-muted">
                <th className="px-4 py-2 font-medium">Tarih</th>
                <th className="px-4 py-2 font-medium">Dizin</th>
                <th className="px-4 py-2 font-medium">Durum</th>
                <th className="px-4 py-2 font-medium text-right">İşlem</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {history.map((h) => (
                <tr key={h.id} className="hover:bg-bg-hover/60">
                  <td className="px-4 py-2.5 font-mono text-[11px]">{formatDateTime(h.submitted_at)}</td>
                  <td className="px-4 py-2.5 font-medium">{h.site_name}</td>
                  <td className="px-4 py-2.5">
                    <Badge tone={h.status === 'success' ? 'emerald' : h.status === 'captcha' ? 'amber' : 'rose'}>
                      {h.status}
                    </Badge>
                    <span className="ml-2 text-fg-secondary">{h.status_text}</span>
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
                    Henüz backlink başvurusu yok.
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
