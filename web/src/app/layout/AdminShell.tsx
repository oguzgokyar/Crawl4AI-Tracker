import { useEffect } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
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
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plug,
  Plus,
  Radar,
  RefreshCw,
  Search,
  ShieldAlert,
  Sparkles,
  Sun,
  Tags,
  TriangleAlert,
  Zap,
} from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { BrowserSettings, ProjectSummary, ScanStatus, UpdateCheck } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Button } from '@/shared/ui/primitives';
import { routes } from '../routes';
import { CommandMenu } from './CommandMenu';
import { LiveScanDrawer } from './LiveScanDrawer';
import { NewProjectSheet } from './NewProjectSheet';

interface NavItem {
  label: string;
  to: string;
  icon: typeof BarChart3;
}

export function AdminShell() {
  const { domain: paramDomain } = useParams<{ domain?: string }>();
  const location = useLocation();
  const navigate = useNavigate();

  const lastDomain = useWorkspaceStore((s) => s.lastDomain);
  const setLastDomain = useWorkspaceStore((s) => s.setLastDomain);
  const sidebarCollapsed = useWorkspaceStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useWorkspaceStore((s) => s.toggleSidebar);
  const mobileMenuOpen = useWorkspaceStore((s) => s.mobileMenuOpen);
  const setMobileMenuOpen = useWorkspaceStore((s) => s.setMobileMenuOpen);
  const theme = useWorkspaceStore((s) => s.theme);
  const toggleTheme = useWorkspaceStore((s) => s.toggleTheme);
  const setCommandOpen = useWorkspaceStore((s) => s.setCommandOpen);
  const setLiveDrawerOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);
  const setNewProjectOpen = useWorkspaceStore((s) => s.setNewProjectOpen);

  const wsConnected = useLiveScanStore((s) => s.connected);
  const scanStatus = useLiveScanStore((s) => s.status);

  const { data: projects = [] } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<ProjectSummary[]>('/projects'),
  });

  const { data: updateInfo } = useQuery({
    queryKey: ['system-update-check'],
    queryFn: () => apiFetch<UpdateCheck>('/system/update/check'),
    staleTime: 600_000,
    retry: false,
  });

  const { data: browserInfo } = useQuery({
    queryKey: ['system-browser-settings'],
    queryFn: () => apiFetch<BrowserSettings>('/system/browser'),
    staleTime: 600_000,
    retry: false,
  });

  const activeDomain = paramDomain || lastDomain || projects[0]?.domain || null;

  useEffect(() => {
    if (paramDomain && paramDomain !== lastDomain) {
      setLastDomain(paramDomain);
    }
  }, [paramDomain, lastDomain, setLastDomain]);

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname, setMobileMenuOpen]);

  const quickScanMut = useMutation({
    mutationFn: async (dom: string) =>
      apiFetch<ScanStatus>('/scanner/start', {
        method: 'POST',
        json: { domain: dom, engines: ['google'], devices: ['desktop'], search_type: 'web', limit: 30 },
      }),
    onSuccess: () => {
      toast.success('Hızlı tarama başlatıldı.');
      setLiveDrawerOpen(true);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const pct =
    scanStatus.total_steps > 0
      ? Math.min(100, Math.round((scanStatus.completed_steps / scanStatus.total_steps) * 100))
      : 0;

  const projectGroups: Array<{ heading: string; items: NavItem[] }> = activeDomain
    ? [
        {
          heading: 'Analiz',
          items: [
            { label: 'Genel Bakış', to: routes.project(activeDomain).overview(), icon: BarChart3 },
            { label: 'Sıralamalar', to: routes.project(activeDomain).rankings(), icon: Search },
            { label: 'Motor Matrisi', to: routes.project(activeDomain).matrix(), icon: Grid3X3 },
          ],
        },
        {
          heading: 'Operasyon',
          items: [
            { label: 'Canlı Tarama', to: routes.project(activeDomain).scan(), icon: Radar },
            { label: 'Kelime Havuzu', to: routes.project(activeDomain).keywords(), icon: Tags },
            { label: 'Kelime Keşfi', to: routes.project(activeDomain).discover(), icon: Sparkles },
            { label: 'Zamanlayıcı', to: routes.project(activeDomain).scheduler(), icon: Clock },
          ],
        },
        {
          heading: 'Büyüme',
          items: [
            { label: 'IndexNow', to: routes.project(activeDomain).indexnow(), icon: Zap },
            { label: 'Backlink Pilot', to: routes.project(activeDomain).backlinks(), icon: Link2 },
            { label: 'Entegrasyonlar', to: routes.project(activeDomain).integrations(), icon: Plug },
          ],
        },
      ]
    : [];

  const systemGroup: { heading: string; items: NavItem[] } = {
    heading: 'Sistem',
    items: [
      { label: 'Tüm Projeler', to: routes.projects(), icon: FolderKanban },
      { label: 'Tüm Zamanlayıcılar', to: routes.schedules(), icon: Clock },
      { label: 'Kimlik Kasası (Vault)', to: routes.settingsVault(), icon: KeyRound },
      { label: 'Serper.dev API Havuzu', to: routes.settingsApiPool(), icon: Globe },
      { label: 'MCP & Agent API', to: routes.settingsAgentApi(), icon: Bot },
      { label: 'Sistem Sağlığı', to: routes.settingsSystem(), icon: Activity },
    ],
  };

  const handleProjectSwitch = (nextDomain: string) => {
    if (!nextDomain) return;
    setLastDomain(nextDomain);
    if (paramDomain) {
      const nextPath = location.pathname.replace(
        `/projects/${encodeURIComponent(paramDomain)}`,
        `/projects/${encodeURIComponent(nextDomain)}`,
      );
      navigate(`${nextPath}${location.search}`);
    } else {
      navigate(routes.project(nextDomain).overview());
    }
  };

  const renderSidebarContent = (collapsed: boolean) => (
    <div className="flex h-full flex-col bg-bg-surface">
      {/* Brand */}
      <div className="flex h-13 items-center justify-between border-b border-border-subtle px-3">
        <Link to={routes.projects()} className="flex items-center gap-2.5 min-w-0">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-accent text-white font-semibold text-xs">
            C4
          </div>
          {!collapsed ? (
            <div className="min-w-0">
              <div className="text-xs font-semibold tracking-tight text-fg-primary truncate">
                Crawl4AI Tracker
              </div>
              <div className="text-[10px] text-fg-muted leading-none mt-0.5">SERP Intelligence</div>
            </div>
          ) : null}
        </Link>
        {!collapsed ? (
          <Button variant="ghost" size="icon" onClick={toggleSidebar} className="hidden md:inline-flex" title="Menüyü daralt">
            <PanelLeftClose className="h-3.5 w-3.5" />
          </Button>
        ) : null}
      </div>

      {/* Project Switcher */}
      <div className="border-b border-border-subtle p-2.5">
        {collapsed ? (
          <Button
            variant="secondary"
            size="icon"
            className="w-full"
            onClick={() => setNewProjectOpen(true)}
            title="Yeni Proje"
          >
            <Plus className="h-3.5 w-3.5" />
          </Button>
        ) : (
          <div className="flex items-center gap-1.5">
            <select
              aria-label="Aktif Proje"
              value={activeDomain ?? ''}
              onChange={(e) => handleProjectSwitch(e.target.value)}
              className="h-8 flex-1 min-w-0 rounded-lg border border-border-subtle bg-bg-canvas px-2 text-xs font-medium text-fg-primary focus:outline-none focus:border-accent"
            >
              {projects.length === 0 ? <option value="">Proje yok</option> : null}
              {projects.map((p) => (
                <option key={p.domain} value={p.domain}>
                  {p.domain}
                </option>
              ))}
            </select>
            <Button
              variant="secondary"
              size="icon"
              onClick={() => setNewProjectOpen(true)}
              title="Yeni Proje Ekle"
            >
              <Plus className="h-3.5 w-3.5" />
            </Button>
          </div>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-4">
        {[...projectGroups, systemGroup].map((group) => (
          <div key={group.heading} className="space-y-0.5">
            {!collapsed ? (
              <div className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-wider text-fg-muted">
                {group.heading}
              </div>
            ) : null}
            {group.items.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === routes.projects() || item.to === routes.project(activeDomain || '').keywords()}
                title={collapsed ? item.label : undefined}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors',
                    collapsed && 'justify-center px-0',
                    isActive
                      ? 'bg-accent-soft text-accent'
                      : 'text-fg-secondary hover:text-fg-primary hover:bg-bg-hover',
                  )
                }
              >
                <item.icon className="h-3.5 w-3.5 shrink-0" />
                {!collapsed ? <span className="truncate">{item.label}</span> : null}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>

      {/* Footer status */}
      <div className="border-t border-border-subtle p-2.5 flex items-center justify-between text-[11px] text-fg-muted">
        <div className="flex items-center gap-2 min-w-0">
          <span
            className={cn(
              'h-2 w-2 rounded-full shrink-0',
              wsConnected ? 'bg-emerald-400' : 'bg-amber-400',
            )}
          />
          {!collapsed ? <span className="truncate">{wsConnected ? 'Canlı Bağlı' : 'Yeniden bağlanıyor...'}</span> : null}
        </div>
        {collapsed ? (
          <Button variant="ghost" size="icon" onClick={toggleSidebar} title="Menüyü genişlet">
            <PanelLeftOpen className="h-3.5 w-3.5" />
          </Button>
        ) : updateInfo?.update_available ? (
          <Link
            to={routes.settingsSystem()}
            className="rounded-md border border-amber-500/35 bg-amber-500/12 px-1.5 py-0.5 text-[10px] font-medium text-amber-300 hover:bg-amber-500/20 transition-colors"
            title={`Yeni sürüm mevcut: ${updateInfo.latest_short_sha ?? ''}`}
          >
            Güncelle
          </Link>
        ) : (
          <span className="font-mono text-[10px]">
            {updateInfo?.current_short_sha && updateInfo.current_short_sha !== 'unknown'
              ? updateInfo.current_short_sha
              : 'v2.0'}
          </span>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-bg-canvas text-fg-primary">
      {/* Desktop Sidebar */}
      <aside
        className={cn(
          'hidden md:block shrink-0 border-r border-border-subtle sticky top-0 h-screen transition-[width] duration-200',
          sidebarCollapsed ? 'w-14' : 'w-58',
        )}
      >
        {renderSidebarContent(sidebarCollapsed)}
      </aside>

      {/* Mobile Sidebar Overlay */}
      {mobileMenuOpen ? (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-black/60" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative z-10 w-64 h-full border-r border-border-subtle">
            {renderSidebarContent(false)}
          </aside>
        </div>
      ) : null}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-13 items-center justify-between gap-3 border-b border-border-subtle bg-bg-canvas/85 backdrop-blur-md px-4 lg:px-6">
          <div className="flex items-center gap-2.5 min-w-0">
            <Button
              variant="ghost"
              size="icon"
              className="md:hidden"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="Menü"
            >
              <Menu className="h-4 w-4" />
            </Button>

            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              className="hidden sm:flex items-center gap-2 h-8 w-56 lg:w-72 rounded-lg border border-border-subtle bg-bg-surface px-2.5 text-xs text-fg-muted hover:border-border-strong transition-colors cursor-pointer"
            >
              <Search className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">Sayfa veya proje ara...</span>
              <kbd className="ml-auto rounded border border-border-subtle bg-bg-elevated px-1.5 py-0.5 text-[10px] font-mono">
                ⌘K
              </kbd>
            </button>
          </div>

          <div className="flex items-center gap-2">
            {browserInfo && (browserInfo.status === 'outdated' || browserInfo.status === 'missing') ? (
              <Link
                to={routes.settingsSystem()}
                title={browserInfo.status_message || 'Chromium sürüm uyarısı'}
                className="inline-flex items-center gap-1.5 h-8 rounded-lg border border-amber-500/40 bg-amber-500/12 px-2.5 text-xs font-medium text-amber-300 hover:bg-amber-500/20 transition-colors"
              >
                <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden md:inline">
                  {browserInfo.status === 'outdated' ? 'Chromium Yükselt' : 'Chromium Eksik'}
                </span>
              </Link>
            ) : null}

            {scanStatus.is_scanning || scanStatus.paused_for_captcha ? (
              <button
                type="button"
                onClick={() => setLiveDrawerOpen(true)}
                className={cn(
                  'inline-flex items-center gap-2 h-8 rounded-lg border px-2.5 text-xs font-medium cursor-pointer transition-colors',
                  scanStatus.paused_for_captcha
                    ? 'border-amber-500/40 bg-amber-500/12 text-amber-300'
                    : 'border-accent/35 bg-accent-soft text-accent',
                )}
              >
                {scanStatus.paused_for_captcha ? (
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <span className="h-2 w-2 rounded-full bg-accent animate-pulse" />
                )}
                <span className="hidden sm:inline truncate max-w-36">
                  {scanStatus.paused_for_captcha ? 'CAPTCHA Gerekli' : scanStatus.domain}
                </span>
                <span className="font-mono tabular-nums">{pct}%</span>
              </button>
            ) : (
              <Button variant="ghost" size="sm" onClick={() => setLiveDrawerOpen(true)} title="Canlı Tarama Monitörü">
                <Radar className="h-3.5 w-3.5" />
                <span className="hidden lg:inline">Monitör</span>
              </Button>
            )}

            {activeDomain ? (
              <Button
                variant="primary"
                size="sm"
                onClick={() => quickScanMut.mutate(activeDomain)}
                disabled={quickScanMut.isPending || scanStatus.is_scanning}
              >
                <RefreshCw className={cn('h-3.5 w-3.5', quickScanMut.isPending && 'animate-spin')} />
                <span className="hidden sm:inline">Hızlı Tara</span>
              </Button>
            ) : null}

            <Button variant="ghost" size="icon" onClick={toggleTheme} title="Tema değiştir">
              {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </Button>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>
      </div>

      <CommandMenu currentDomain={activeDomain} />
      <LiveScanDrawer />
      <NewProjectSheet />
    </div>
  );
}
