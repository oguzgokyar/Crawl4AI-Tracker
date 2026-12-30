/**
 * Dedicated URL route builders for every page in Crawl4AI Tracker.
 * Every view has its own clean, bookmarkable, deep-linkable URL.
 */
export const routes = {
  projects: () => '/projects',
  schedules: () => '/schedules',
  settingsVault: () => '/settings/vault',
  settingsApiPool: () => '/settings/api-pool',
  settingsAgentApi: () => '/settings/agent-api',
  settingsSystem: () => '/settings/system',

  project: (domain: string) => {
    const d = encodeURIComponent(domain);
    return {
      overview: () => `/projects/${d}/overview`,
      rankings: () => `/projects/${d}/rankings`,
      matrix: () => `/projects/${d}/matrix`,
      scan: () => `/projects/${d}/scan`,
      keywords: () => `/projects/${d}/keywords`,
      discover: () => `/projects/${d}/keywords/discover`,
      scheduler: () => `/projects/${d}/scheduler`,
      indexnow: () => `/projects/${d}/indexnow`,
      backlinks: () => `/projects/${d}/backlinks`,
      integrations: () => `/projects/${d}/integrations`,
    };
  },
} as const;
