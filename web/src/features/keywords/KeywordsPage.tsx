import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Ban, Plus, RotateCcw, Sparkles, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { KeywordPool } from '@/shared/api/types';
import { Badge, Button, Card, Input, PageHeader, Skeleton, Textarea } from '@/shared/ui/primitives';

export default function KeywordsPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();

  const { data: pool, isLoading } = useQuery({
    queryKey: ['keywords', domain],
    queryFn: () => apiFetch<KeywordPool>(`/projects/${encodeURIComponent(domain)}/keywords`),
    enabled: Boolean(domain),
  });

  const [singleKw, setSingleKw] = useState('');
  const [bulkText, setBulkText] = useState('');

  const saveMut = useMutation({
    mutationFn: (payload: { keywords?: string[]; excluded?: string[] }) =>
      apiFetch<KeywordPool>(`/projects/${encodeURIComponent(domain)}/keywords`, {
        method: 'PUT',
        json: payload,
      }),
    onSuccess: (next) => {
      qc.setQueryData(['keywords', domain], next);
      void qc.invalidateQueries({ queryKey: ['projects'] });
      toast.success('Anahtar kelime havuzu güncellendi.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !pool) {
    return <Skeleton className="h-72" />;
  }

  const addKeywords = (list: string[]) => {
    const existingLow = new Set(pool.keywords.map((k) => k.toLowerCase()));
    const merged = [...pool.keywords];
    for (const raw of list) {
      const k = raw.trim();
      if (k && !existingLow.has(k.toLowerCase())) {
        merged.push(k);
        existingLow.add(k.toLowerCase());
      }
    }
    const addedSet = new Set(list.map((k) => k.trim().toLowerCase()));
    const nextExcluded = pool.excluded.filter((k) => !addedSet.has(k.toLowerCase()));
    saveMut.mutate({ keywords: merged, excluded: nextExcluded });
  };

  const excludeKeyword = (kw: string) => {
    saveMut.mutate({
      keywords: pool.keywords.filter((k) => k !== kw),
      excluded: [...pool.excluded, kw],
    });
  };

  const restoreKeyword = (kw: string) => {
    saveMut.mutate({
      keywords: [...pool.keywords, kw],
      excluded: pool.excluded.filter((k) => k !== kw),
    });
  };

  const deleteExcluded = (kw: string) => {
    saveMut.mutate({
      excluded: pool.excluded.filter((k) => k !== kw),
    });
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Anahtar Kelime Havuzu`}
        description="Aktif takip kelimelerini ve tarama dışı bırakılan (hariç) kelimeleri yönetin."
        actions={
          <Link to={routes.project(domain).discover()}>
            <Button variant="primary" size="sm">
              <Sparkles className="h-3.5 w-3.5" /> Çok Kaynaklı Kelime Keşfi
            </Button>
          </Link>
        }
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Add Panel */}
        <Card className="p-4 space-y-4">
          <div className="space-y-2">
            <label className="text-xs font-semibold">Tek Kelime Ekle</label>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (!singleKw.trim()) return;
                addKeywords([singleKw]);
                setSingleKw('');
              }}
            >
              <Input
                placeholder="örn: beton silim fiyatları"
                value={singleKw}
                onChange={(e) => setSingleKw(e.target.value)}
              />
              <Button type="submit" variant="primary" disabled={saveMut.isPending}>
                <Plus className="h-3.5 w-3.5" />
              </Button>
            </form>
          </div>

          <div className="space-y-2 pt-3 border-t border-border-subtle">
            <label className="text-xs font-semibold">Toplu Ekle (Satır satır)</label>
            <Textarea
              rows={6}
              placeholder={'epoksi zemin\nzemin parlatma\nfabrika beton silim'}
              value={bulkText}
              onChange={(e) => setBulkText(e.target.value)}
            />
            <Button
              variant="secondary"
              className="w-full"
              disabled={saveMut.isPending || !bulkText.trim()}
              onClick={() => {
                addKeywords(bulkText.split('\n'));
                setBulkText('');
              }}
            >
              Listeyi Havuza Ekle
            </Button>
          </div>
        </Card>

        {/* Active & Excluded Pools */}
        <div className="lg:col-span-2 space-y-4">
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold">Aktif Anahtar Kelimeler</h2>
              <Badge tone="emerald">{pool.keywords.length} aktif</Badge>
            </div>
            {pool.keywords.length === 0 ? (
              <p className="text-xs text-fg-muted py-4">Aktif anahtar kelime bulunmuyor.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {pool.keywords.map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-border-subtle bg-bg-canvas px-2.5 py-1 text-xs"
                  >
                    <span>{kw}</span>
                    <button
                      type="button"
                      title="Hariç Tut"
                      onClick={() => excludeKeyword(kw)}
                      className="text-fg-muted hover:text-rose-400 cursor-pointer"
                    >
                      <Ban className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </Card>

          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-xs font-semibold">Hariç Tutulan Kelimeler</h2>
              <Badge tone="neutral">{pool.excluded.length} hariç</Badge>
            </div>
            {pool.excluded.length === 0 ? (
              <p className="text-xs text-fg-muted">Hariç tutulan kelime yok.</p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {pool.excluded.map((kw) => (
                  <span
                    key={kw}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/25 bg-rose-500/5 px-2.5 py-1 text-xs text-fg-secondary"
                  >
                    <span className="line-through">{kw}</span>
                    <button
                      type="button"
                      title="Geri Al"
                      onClick={() => restoreKeyword(kw)}
                      className="text-fg-muted hover:text-emerald-400 cursor-pointer"
                    >
                      <RotateCcw className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      title="Kalıcı Sil"
                      onClick={() => deleteExcluded(kw)}
                      className="text-fg-muted hover:text-rose-400 cursor-pointer"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
