import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, FolderKanban, Globe, Plus, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { ProjectSummary } from '@/shared/api/types';
import { formatDateTime } from '@/shared/lib/cn';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Badge, Button, Card, EmptyState, PageHeader, Skeleton } from '@/shared/ui/primitives';

export default function ProjectsPage() {
  const setNewProjectOpen = useWorkspaceStore((s) => s.setNewProjectOpen);
  const setLastDomain = useWorkspaceStore((s) => s.setLastDomain);
  const qc = useQueryClient();

  const { data: projects = [], isLoading } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<ProjectSummary[]>('/projects'),
  });

  const deleteMut = useMutation({
    mutationFn: (domain: string) => apiFetch(`/projects/${encodeURIComponent(domain)}`, { method: 'DELETE' }),
    onSuccess: (_data, domain) => {
      toast.success(`${domain} projesi silindi.`);
      void qc.invalidateQueries({ queryKey: ['projects'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Projeler"
        description="Takip edilen tüm alan adları, görünürlük skorları ve sıralama özetleri."
        actions={
          <Button variant="primary" onClick={() => setNewProjectOpen(true)}>
            <Plus className="h-3.5 w-3.5" /> Yeni Proje
          </Button>
        }
      />

      {isLoading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          <Skeleton className="h-44" />
          <Skeleton className="h-44" />
          <Skeleton className="h-44" />
        </div>
      ) : projects.length === 0 ? (
        <EmptyState
          icon={<FolderKanban className="h-5 w-5" />}
          title="Henüz proje yok"
          description="İlk alan adınızı ekleyerek Google, Bing, Yandex ve DuckDuckGo sıralamalarınızı takip etmeye başlayın."
          action={
            <Button variant="primary" onClick={() => setNewProjectOpen(true)}>
              <Plus className="h-3.5 w-3.5" /> İlk Projeyi Ekle
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {projects.map((p) => (
            <Card key={p.domain} className="p-4 flex flex-col justify-between gap-4 hover:border-border-strong transition-colors">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <Link
                    to={routes.project(p.domain).overview()}
                    onClick={() => setLastDomain(p.domain)}
                    className="flex items-center gap-2 text-sm font-semibold text-fg-primary hover:text-accent transition-colors truncate"
                  >
                    <Globe className="h-4 w-4 text-accent shrink-0" />
                    <span className="truncate">{p.domain}</span>
                  </Link>
                  <p className="text-[11px] text-fg-muted mt-1">
                    Son tarama: {formatDateTime(p.last_scanned_at)}
                  </p>
                </div>
                <Badge tone="accent">{p.visibility_score}% görünürlük</Badge>
              </div>

              <div className="grid grid-cols-4 gap-2 rounded-lg bg-bg-canvas border border-border-subtle p-2.5 text-center">
                <div>
                  <div className="text-[10px] text-fg-muted">Kelime</div>
                  <div className="text-xs font-semibold tabular-nums mt-0.5">{p.keywords_count}</div>
                </div>
                <div>
                  <div className="text-[10px] text-fg-muted">Top 3</div>
                  <div className="text-xs font-semibold text-amber-400 tabular-nums mt-0.5">{p.top3_count}</div>
                </div>
                <div>
                  <div className="text-[10px] text-fg-muted">Top 10</div>
                  <div className="text-xs font-semibold text-emerald-400 tabular-nums mt-0.5">{p.top10_count}</div>
                </div>
                <div>
                  <div className="text-[10px] text-fg-muted">Ort.</div>
                  <div className="text-xs font-semibold tabular-nums mt-0.5">{p.avg_rank ?? '—'}</div>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <div className="flex items-center gap-2">
                  <Link
                    to={routes.project(p.domain).overview()}
                    onClick={() => setLastDomain(p.domain)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                  >
                    Genel Bakış <ArrowRight className="h-3 w-3" />
                  </Link>
                  <span className="text-fg-muted">·</span>
                  <Link
                    to={routes.project(p.domain).rankings()}
                    onClick={() => setLastDomain(p.domain)}
                    className="text-xs text-fg-secondary hover:text-fg-primary"
                  >
                    Sıralamalar
                  </Link>
                </div>

                <Button
                  size="icon"
                  variant="ghost"
                  title="Projeyi Sil"
                  onClick={() => {
                    if (window.confirm(`"${p.domain}" projesini ve tüm verilerini silmek istiyor musunuz?`)) {
                      deleteMut.mutate(p.domain);
                    }
                  }}
                >
                  <Trash2 className="h-3.5 w-3.5 text-fg-muted hover:text-rose-400" />
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
