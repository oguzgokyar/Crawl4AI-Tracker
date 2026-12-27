import { create } from 'zustand';

type ThemeMode = 'dark' | 'light';

interface WorkspaceState {
  lastDomain: string | null;
  sidebarCollapsed: boolean;
  mobileMenuOpen: boolean;
  theme: ThemeMode;
  commandOpen: boolean;
  liveDrawerOpen: boolean;
  newProjectOpen: boolean;
  setLastDomain: (domain: string | null) => void;
  toggleSidebar: () => void;
  setMobileMenuOpen: (open: boolean) => void;
  toggleTheme: () => void;
  setCommandOpen: (open: boolean) => void;
  setLiveDrawerOpen: (open: boolean) => void;
  setNewProjectOpen: (open: boolean) => void;
}

function readTheme(): ThemeMode {
  const saved = localStorage.getItem('crawl4ai_theme');
  return saved === 'light' ? 'light' : 'dark';
}

function applyTheme(theme: ThemeMode) {
  document.documentElement.classList.toggle('dark', theme === 'dark');
  localStorage.setItem('crawl4ai_theme', theme);
}

const initialTheme = typeof window !== 'undefined' ? readTheme() : 'dark';
if (typeof window !== 'undefined') {
  applyTheme(initialTheme);
}

export const useWorkspaceStore = create<WorkspaceState>((set) => ({
  lastDomain: typeof window !== 'undefined' ? localStorage.getItem('crawl4ai_last_domain') : null,
  sidebarCollapsed:
    typeof window !== 'undefined' ? localStorage.getItem('crawl4ai_sidebar_collapsed') === '1' : false,
  mobileMenuOpen: false,
  theme: initialTheme,
  commandOpen: false,
  liveDrawerOpen: false,
  newProjectOpen: false,

  setLastDomain: (domain) => {
    if (domain) {
      localStorage.setItem('crawl4ai_last_domain', domain);
    } else {
      localStorage.removeItem('crawl4ai_last_domain');
    }
    set({ lastDomain: domain });
  },

  toggleSidebar: () =>
    set((s) => {
      const next = !s.sidebarCollapsed;
      localStorage.setItem('crawl4ai_sidebar_collapsed', next ? '1' : '0');
      return { sidebarCollapsed: next };
    }),

  setMobileMenuOpen: (open) => set({ mobileMenuOpen: open }),

  toggleTheme: () =>
    set((s) => {
      const next: ThemeMode = s.theme === 'dark' ? 'light' : 'dark';
      applyTheme(next);
      return { theme: next };
    }),

  setCommandOpen: (open) => set({ commandOpen: open }),
  setLiveDrawerOpen: (open) => set({ liveDrawerOpen: open }),
  setNewProjectOpen: (open) => set({ newProjectOpen: open }),
}));
