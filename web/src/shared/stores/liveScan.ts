import { create } from 'zustand';
import type { ScanStatus } from '@/shared/api/types';

interface LiveScanState {
  connected: boolean;
  status: ScanStatus;
  setConnected: (connected: boolean) => void;
  setStatus: (status: ScanStatus) => void;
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
  setConnected: (connected) => set({ connected }),
  setStatus: (status) => set({ status }),
}));
