import { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/shared/api/client';
import type { ProjectSummary } from '@/shared/api/types';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Skeleton } from '@/shared/ui/primitives';
import { AdminShell } from './layout/AdminShell';
import { routes } from './routes';

const ProjectsPage = lazy(() => import('@/features/projects/ProjectsPage'));
const OverviewPage = lazy(() => import('@/features/overview/OverviewPage'));
const RankingsPage = lazy(() => import('@/features/rankings/RankingsPage'));
const MatrixPage = lazy(() => import('@/features/matrix/MatrixPage'));
const ScannerPage = lazy(() => import('@/features/scanner/ScannerPage'));
const KeywordsPage = lazy(() => import('@/features/keywords/KeywordsPage'));
const DiscoveryPage = lazy(() => import('@/features/keywords/DiscoveryPage'));
const SchedulerPage = lazy(() => import('@/features/scheduler/SchedulerPage'));
const GlobalSchedulesPage = lazy(() => import('@/features/scheduler/GlobalSchedulesPage'));
const IndexNowPage = lazy(() => import('@/features/indexnow/IndexNowPage'));
const BacklinksPage = lazy(() => import('@/features/backlinks/BacklinksPage'));
const IntegrationsPage = lazy(() => import('@/features/settings/IntegrationsPage'));
const VaultPage = lazy(() => import('@/features/settings/VaultPage'));
const ApiPoolPage = lazy(() => import('@/features/settings/ApiPoolPage'));
const AgentApiPage = lazy(() => import('@/features/settings/AgentApiPage'));
const SystemHealthPage = lazy(() => import('@/features/settings/SystemHealthPage'));

function PageFallback() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-12 w-64" />
      <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
        <Skeleton className="h-24" />
      </div>
      <Skeleton className="h-72" />
    </div>
  );
}

function RootRedirect() {
  const lastDomain = useWorkspaceStore((s) => s.lastDomain);
  const { data: projects, isLoading } = useQuery({
    queryKey: ['projects'],
    queryFn: () => apiFetch<ProjectSummary[]>('/projects'),
  });

  if (isLoading) return <PageFallback />;
  const target =
    (lastDomain && projects?.some((p) => p.domain === lastDomain) ? lastDomain : null) ||
    projects?.[0]?.domain;

  if (target) {
    return <Navigate to={routes.project(target).overview()} replace />;
  }
  return <Navigate to={routes.projects()} replace />;
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route element={<AdminShell />}>
            <Route index element={<RootRedirect />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/schedules" element={<GlobalSchedulesPage />} />
            <Route path="/settings/vault" element={<VaultPage />} />
            <Route path="/settings/api-pool" element={<ApiPoolPage />} />
            <Route path="/settings/agent-api" element={<AgentApiPage />} />
            <Route path="/settings/system" element={<SystemHealthPage />} />

            {/* Dedicated per-project URLs */}
            <Route path="/projects/:domain">
              <Route index element={<Navigate to="overview" replace />} />
              <Route path="overview" element={<OverviewPage />} />
              <Route path="rankings" element={<RankingsPage />} />
              <Route path="matrix" element={<MatrixPage />} />
              <Route path="scan" element={<ScannerPage />} />
              <Route path="keywords" element={<KeywordsPage />} />
              <Route path="keywords/discover" element={<DiscoveryPage />} />
              <Route path="scheduler" element={<SchedulerPage />} />
              <Route path="indexnow" element={<IndexNowPage />} />
              <Route path="backlinks" element={<BacklinksPage />} />
              <Route path="integrations" element={<IntegrationsPage />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
