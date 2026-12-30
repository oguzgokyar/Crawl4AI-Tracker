import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Command } from 'cmdk';
import {
  Activity,
  BarChart3,
  Bot,
  Clock,
  FolderKanban,
  Globe,
  Grid3X3,
  KeyRound,
  Link2,
  Plug,
  Plus,
  Radar,
  Search,
  Sparkles,
  Tags,
  Zap,
} from 'lucide-react';
import { apiFetch } from '@/shared/api/client';
import type { ProjectSummary } from '@/shared/api/types';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { routes } from '../routes';

export function CommandMenu({ currentDomain }: { currentDomain: string | null }) {
  const open = useWorkspaceStore((s) => s.commandOpen);
  const setOpen = useWorkspaceStore((s) => s.setCommandOpen);
  const setLastDomain = useWorkspaceStore((s) => s.setLastDomain);
  const setNewProjectOpen = useWorkspaceStore((s) => s.setNewProjectOpen);
  const navigate = useNavigate();

  const { data: projects = [] } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<ProjectSummary[]>('/projects'),
  });

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen(!open);
      } else if (e.key === 'Escape' && open) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, setOpen]);

  if (!open) return null;

  const go = (path: string) => {
    setOpen(false);
    navigate(path);
  };

  const activeDom = currentDomain || projects[0]?.domain || null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[14vh] px-4">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-[2px]" onClick={() => setOpen(false)} />
      <Command className="relative z-10 w-full max-w-lg overflow-hidden rounded-xl border border-border-strong bg-bg-surface shadow-2xl">
        <div className="flex items-center border-b border-border-subtle px-3">
          <Search className="h-4 w-4 text-fg-muted mr-2 shrink-0" />
          <Command.Input
            autoFocus
            placeholder="Sayfa, proje veya aksiyon ara..."
            className="h-11 w-full bg-transparent text-xs text-fg-primary placeholder:text-fg-muted focus:outline-none"
          />
          <kbd className="rounded border border-border-subtle bg-bg-elevated px-1.5 py-0.5 text-[10px] font-mono text-fg-muted">
            ESC
          </kbd>
        </div>
        <Command.List className="max-h-80 overflow-y-auto p-2 text-xs">
          <Command.Empty className="py-8 text-center text-fg-muted">Sonuç bulunamadı.</Command.Empty>

          {activeDom ? (
            <Command.Group heading={`Aktif Proje (${activeDom})`} className="[&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-fg-muted">
              {[
                { label: 'Genel Bakış', icon: BarChart3, path: routes.project(activeDom).overview() },
                { label: 'Sıralama Raporları', icon: Search, path: routes.project(activeDom).rankings() },
                { label: 'Çoklu Motor Matrisi', icon: Grid3X3, path: routes.project(activeDom).matrix() },
                { label: 'Canlı Tarama', icon: Radar, path: routes.project(activeDom).scan() },
                { label: 'Anahtar Kelime Havuzu', icon: Tags, path: routes.project(activeDom).keywords() },
                { label: 'Kelime Keşfi (GSC / GA4 / Ads / LLM)', icon: Sparkles, path: routes.project(activeDom).discover() },
                { label: 'Proje Zamanlayıcı', icon: Clock, path: routes.project(activeDom).scheduler() },
                { label: 'IndexNow Hızlı İndeks', icon: Zap, path: routes.project(activeDom).indexnow() },
                { label: 'Backlink Pilot', icon: Link2, path: routes.project(activeDom).backlinks() },
                { label: 'Proje Entegrasyonları', icon: Plug, path: routes.project(activeDom).integrations() },
              ].map((item) => (
                <Command.Item
                  key={item.path}
                  value={`${item.label} ${item.path}`}
                  onSelect={() => go(item.path)}
                  className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-fg-primary aria-selected:bg-bg-hover cursor-pointer"
                >
                  <item.icon className="h-3.5 w-3.5 text-fg-muted" />
                  <span>{item.label}</span>
                  <span className="ml-auto text-[10px] font-mono text-fg-muted">{item.path}</span>
                </Command.Item>
              ))}
            </Command.Group>
          ) : null}

          <Command.Group heading="Projeler" className="mt-1 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-fg-muted">
            <Command.Item
              value="yeni proje ekle"
              onSelect={() => {
                setOpen(false);
                setNewProjectOpen(true);
              }}
              className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-accent aria-selected:bg-bg-hover cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Yeni Proje Oluştur</span>
            </Command.Item>
            {projects.map((p) => (
              <Command.Item
                key={p.domain}
                value={`proje ${p.domain}`}
                onSelect={() => {
                  setLastDomain(p.domain);
                  go(routes.project(p.domain).overview());
                }}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-fg-primary aria-selected:bg-bg-hover cursor-pointer"
              >
                <Globe className="h-3.5 w-3.5 text-fg-muted" />
                <span>{p.domain}</span>
                <span className="ml-auto text-[10px] text-fg-muted tabular-nums">{p.keywords_count} kelime</span>
              </Command.Item>
            ))}
          </Command.Group>

          <Command.Group heading="Sistem" className="mt-1 [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1 [&_[cmdk-group-heading]]:text-[10px] [&_[cmdk-group-heading]]:font-semibold [&_[cmdk-group-heading]]:uppercase [&_[cmdk-group-heading]]:tracking-wider [&_[cmdk-group-heading]]:text-fg-muted">
            {[
              { label: 'Tüm Projeler', icon: FolderKanban, path: routes.projects() },
              { label: 'Merkezi Zamanlayıcılar', icon: Clock, path: routes.schedules() },
              { label: 'Kimlik Kasası (Vault)', icon: KeyRound, path: routes.settingsVault() },
              { label: 'Serper.dev API Havuzu', icon: Globe, path: routes.settingsApiPool() },
              { label: 'MCP & Agent API', icon: Bot, path: routes.settingsAgentApi() },
              { label: 'Sistem Sağlığı (Doctor)', icon: Activity, path: routes.settingsSystem() },
            ].map((item) => (
              <Command.Item
                key={item.path}
                value={`${item.label} ${item.path}`}
                onSelect={() => go(item.path)}
                className="flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-fg-primary aria-selected:bg-bg-hover cursor-pointer"
              >
                <item.icon className="h-3.5 w-3.5 text-fg-muted" />
                <span>{item.label}</span>
                <span className="ml-auto text-[10px] font-mono text-fg-muted">{item.path}</span>
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </Command>
    </div>
  );
}
