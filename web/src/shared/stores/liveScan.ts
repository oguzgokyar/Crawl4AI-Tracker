import { create } from 'zustand';
import type { ScanStatus } from '@/shared/api/types';

export function scanTargetKey(engine: string, device: string, keyword: string): string {
  return `${engine.toLowerCase()}|${device.toLowerCase()}|${keyword.trim().toLowerCase()}`;
}

interface LiveScanState {
  connected: boolean;
  status: ScanStatus;
  recentUpdates: Record<string, number>;
  setConnected: (connected: boolean) => void;
  setStatus: (status: ScanStatus) => void;
  markUpdated: (engine: string, device: string, keyword: string) => void;
  pruneRecentUpdates: () => void;
}

const EMPTY_STATUS: ScanStatus = {
  state: 'idle',
  is_scanning: false,
  domain: null,
  engines: [],
  devices: [],
  search_type: 'web',
  limit: 30,
  total_keywords: 0,
  total_steps: 0,
  completed_steps: 0,
  current_keyword: null,
  current_engine: null,
  current_device: null,
  active_targets: [],
  phase_title: '',
  started_at: null,
  paused_for_captcha: false,
  blocked_keyword: null,
  novnc_url: '',
  browser_mode: 'embedded',
  logs: [],
};

export const useLiveScanStore = create<LiveScanState>((set) => ({
  connected: false,
  status: EMPTY_STATUS,
  recentUpdates: {},
  setConnected: (connected) => set({ connected }),
  setStatus: (status) => set({ status }),
  markUpdated: (engine, device, keyword) =>
    set((state) => ({
      recentUpdates: {
        ...state.recentUpdates,
        [scanTargetKey(engine, device, keyword)]: Date.now(),
      },
    })),
  pruneRecentUpdates: () =>
    set((state) => {
      const cutoff = Date.now() - 2500;
      const next: Record<string, number> = {};
      let changed = false;
      for (const [k, ts] of Object.entries(state.recentUpdates)) {
        if (ts >= cutoff) next[k] = ts;
        else changed = true;
      }
      return changed ? { recentUpdates: next } : state;
    }),
}));
