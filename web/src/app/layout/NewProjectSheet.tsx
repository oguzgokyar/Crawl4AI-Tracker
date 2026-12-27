import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { ProjectSummary } from '@/shared/api/types';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Button, Input, Sheet, Textarea } from '@/shared/ui/primitives';
import { routes } from '../routes';

export function NewProjectSheet() {
  const open = useWorkspaceStore((s) => s.newProjectOpen);
  const setOpen = useWorkspaceStore((s) => s.setNewProjectOpen);
  const setLastDomain = useWorkspaceStore((s) => s.setLastDomain);
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [domain, setDomain] = useState('');
  const [keywordsText, setKeywordsText] = useState('');

  const mutation = useMutation({
    mutationFn: () => {
      const keywords = keywordsText
        .split('\n')
        .map((k) => k.trim())
        .filter(Boolean);
      return apiFetch<ProjectSummary>('/projects', {
        method: 'POST',
        json: { domain: domain.trim(), keywords },
      });
    },
    onSuccess: (created) => {
      toast.success(`${created.domain} projesi oluşturuldu.`);
      void qc.invalidateQueries({ queryKey: ['projects'] });
      setLastDomain(created.domain);
      setDomain('');
      setKeywordsText('');
      setOpen(false);
      navigate(routes.project(created.domain).overview());
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <Sheet
      open={open}
      onClose={() => setOpen(false)}
      title="Yeni SEO Projesi"
      subtitle="Alan adını ve takip edilecek başlangıç anahtar kelimelerini ekleyin."
      widthClass="max-w-md"
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (!domain.trim()) return;
          mutation.mutate();
        }}
      >
        <div className="space-y-1.5">
          <label className="text-xs font-medium text-fg-secondary">Alan Adı (Domain)</label>
          <Input
            placeholder="ornek.com"
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            autoFocus
            required
          />
          <p className="text-[11px] text-fg-muted">Protokol ve www otomatik temizlenir.</p>
        </div>

        <div className="space-y-1.5">
          <label className="text-xs font-medium text-fg-secondary">
            Başlangıç Anahtar Kelimeleri (İsteğe bağlı, her satıra bir kelime)
          </label>
          <Textarea
            rows={7}
            placeholder={'beton silim\nepoksi zemin kaplama\nendüstriyel zemin'}
            value={keywordsText}
            onChange={(e) => setKeywordsText(e.target.value)}
          />
        </div>

        <div className="flex items-center justify-end gap-2 pt-2">
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
            İptal
          </Button>
          <Button type="submit" variant="primary" disabled={mutation.isPending || !domain.trim()}>
            {mutation.isPending ? 'Oluşturuluyor...' : 'Projeyi Oluştur'}
          </Button>
        </div>
      </form>
    </Sheet>
  );
}
