export interface ProjectSummary {
  domain: string;
  keywords_count: number;
  excluded_count: number;
  ranked_count: number;
  top3_count: number;
  top10_count: number;
  avg_rank: number | null;
  visibility_score: number;
  last_scanned_at: string | null;
  created_at: string | null;
}

export interface RankMoverItem {
  keyword: string;
  engine: string;
  device: string;
  rank: number | null;
  prev_rank: number | null;
  delta: number;
  url: string | null;
  scanned_at?: string | null;
  prev_scanned_at?: string | null;
}

export interface ProjectMoversResponse {
  domain: string;
  period: 'daily' | 'weekly' | 'monthly' | string;
  engine: string;
  anchor_date: string | null;
  total_gainers: number;
  total_losers: number;
  gainers: RankMoverItem[];
  losers: RankMoverItem[];
}

export interface TrendPoint {
  date: string;
  avg_rank: number | null;
  visibility: number;
  ranked_count: number;
  top10_count: number;
}

export interface EngineBreakdownItem {
  engine: string;
  total_keywords: number;
  ranked_count: number;
  top3_count: number;
  top10_count: number;
  avg_rank: number | null;
}

export interface ProjectOverview {
  project: ProjectSummary;
  trend: TrendPoint[];
  gainers: RankMoverItem[];
  losers: RankMoverItem[];
  engines: EngineBreakdownItem[];
  schedule_enabled: boolean;
  next_scheduled_run: string | null;
  api_pool_remaining: number;
  api_pool_capacity: number;
}

export interface SerpFeatures {
  maps: boolean;
  maps_position: number | null;
  featured_snippet: boolean;
  images_pack: boolean;
  video_pack: boolean;
  social_profiles: string[];
  ai_overview: boolean;
}

export interface CompetitorItem {
  rank: number;
  domain: string;
  url: string;
  title: string;
}

export interface RankingItem {
  keyword: string;
  engine: string;
  device: string;
  search_type: string;
  found: boolean;
  rank: number | null;
  prev_rank: number | null;
  delta: number | null;
  max_rank: number;
  change: string;
  url: string | null;
  title: string | null;
  top_competitor_domain: string | null;
  top_competitor_url: string | null;
  top_competitors: CompetitorItem[];
  serp_features: SerpFeatures;
  sparkline: Array<number | null>;
  scanned_at: string | null;
  is_excluded: boolean;
}

export interface RankingsResponse {
  domain: string;
  engine: string;
  search_type: string;
  device: string;
  last_updated: string | null;
  total_keywords: number;
  ranked_count: number;
  top3_count: number;
  top10_count: number;
  avg_rank: number | null;
  items: RankingItem[];
}

export interface KeywordDetail {
  domain: string;
  keyword: string;
  latest_by_slot: RankingItem[];
  history: Array<{
    scanned_at: string;
    engine: string;
    device: string;
    search_type: string;
    rank: number | null;
    url: string | null;
  }>;
}

export interface MatrixAdsMetrics {
  search_volume: number | null;
  competition: string | null;
  competition_index: number | null;
  cpc_low: number | null;
  cpc_high: number | null;
  fetched_at: string | null;
}

export interface MatrixRow {
  keyword: string;
  cells: Record<
    string,
    {
      rank: number | null;
      prev_rank: number | null;
      delta: number | null;
      url: string | null;
      scanned_at: string | null;
    }
  >;
  ads_metrics: MatrixAdsMetrics | null;
}

export interface MatrixResponse {
  domain: string;
  search_type: string;
  slots: string[];
  rows: MatrixRow[];
  ads_last_updated: string | null;
}

export interface MatrixRefreshAdsResponse {
  success: boolean;
  domain: string;
  total_keywords: number;
  matched_count: number;
  fetched_at: string;
}

export interface CliproxyModelEntry {
  id: string;
  owned_by: string;
}

export interface CliproxyModelsResponse {
  success: boolean;
  models: string[];
  entries: CliproxyModelEntry[];
}

export interface ScanRunSummary {
  id: number;
  domain: string;
  engine: string;
  device: string;
  search_type: string;
  location: string;
  language: string;
  max_rank: number;
  scanned_at: string | null;
  keyword_count: number;
  found_count: number;
}

export interface ScanLogEntry {
  keyword: string;
  engine: string;
  device: string;
  found: boolean;
  rank: number | null;
  max_rank: number;
  time: string;
  url: string | null;
}

export interface ActiveScanTarget {
  keyword: string;
  engine: string;
  device: string;
}

export interface ScanStatus {
  state: 'idle' | 'queued' | 'running' | 'paused_captcha' | 'stopping';
  is_scanning: boolean;
  domain: string | null;
  engines: string[];
  devices: string[];
  search_type: string;
  limit: number;
  total_keywords: number;
  total_steps: number;
  completed_steps: number;
  current_keyword: string | null;
  current_engine: string | null;
  current_device: string | null;
  active_targets?: ActiveScanTarget[];
  phase_title: string;
  started_at: string | null;
  paused_for_captcha: boolean;
  blocked_keyword: string | null;
  novnc_url: string;
  browser_mode: string;
  logs: ScanLogEntry[];
}

export interface KeywordPool {
  domain: string;
  keywords: string[];
  excluded: string[];
}

export interface KeywordDiscoveryItem {
  id: number;
  domain: string;
  keyword: string;
  source: string;
  metrics: Record<string, unknown>;
  status: string;
  discovered_at: string | null;
  in_active: boolean;
  in_excluded: boolean;
  pool_state: 'active' | 'excluded' | 'new';
}

export interface ScheduleConfig {
  domain: string;
  enabled: boolean;
  engine: string;
  device: string;
  location: string;
  language: string;
  search_type: string;
  interval_hours: number;
  schedule_mode: 'interval' | 'fixed_time';
  run_time: string;
  timezone: string;
  weekdays: number[];
  window_enabled: boolean;
  window_start: string;
  window_end: string;
  last_run: string | null;
  next_run: string | null;
  last_outcome: string | null;
  last_error: string | null;
  updated_at: string | null;
}

export interface IndexNowKey {
  domain: string;
  api_key: string;
  key_location: string;
  created_at: string | null;
}

export interface IndexNowSubmission {
  id: number;
  domain: string;
  sitemap_url: string | null;
  total_urls: number;
  status_code: number | null;
  status_text: string | null;
  submitted_at: string | null;
  response_body?: string | null;
  submitted_urls?: string[];
}

export interface BacklinkProfile {
  domain: string;
  name: string;
  url: string;
  description: string;
  long_description: string;
  email: string;
  categories: string[];
  updated_at: string | null;
}

export interface BacklinkTarget {
  name: string;
  url: string;
  submit_url?: string;
  category: string;
  category_key: string;
  dr?: number;
  notes?: string;
}

export interface BacklinkSubmission {
  id: number;
  domain: string;
  site_name: string;
  target_url: string;
  status: string;
  status_text: string | null;
  screenshot_path: string | null;
  response_notes: string | null;
  submitted_at: string | null;
}

export interface VaultSecret {
  id: number;
  name: string;
  provider: string;
  status: string;
  summary: Record<string, unknown>;
  last_verified_at: string | null;
  last_error: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface DomainIntegration {
  domain: string;
  gsc_vault_id: number | null;
  gsc_site_url: string;
  ga4_vault_id: number | null;
  ga4_property_id: string;
  gads_vault_id: number | null;
  gads_customer_id: string;
  gads_login_customer_id: string;
  llm_vault_id: number | null;
  llm_model: string;
  updated_at: string | null;
}

export interface GoogleApiPool {
  keys: Array<{
    id: number;
    name: string;
    provider: string;
    api_key_masked: string;
    daily_limit: number;
    usage_today: number;
    remaining: number;
    is_active: boolean;
    last_error: string | null;
    created_at: string | null;
  }>;
  total_keys: number;
  active_keys: number;
  total_capacity: number;
  total_used: number;
  total_remaining: number;
}

export interface SystemMeta {
  version: string;
  browser_mode: string;
  scheduler_active: boolean;
  novnc_url: string;
  engines: Array<{ id: string; name: string; supports_verticals: string[] }>;
  devices: Array<{ id: string; name: string }>;
  locations: Array<{ id: string; name: string; default_lang: string }>;
  languages: Array<{ id: string; name: string }>;
  search_types: Array<{ id: string; name: string }>;
}

export interface SystemHealth {
  healthy: boolean;
  python_version: string;
  browser_mode: string;
  profile_dir: string;
  db_path: string;
  active_ws_clients: number;
  checks: Array<{ name: string; ok: boolean; detail: string }>;
}

export interface UpdateCommitItem {
  sha: string;
  message: string;
  date: string;
}

export interface UpdateCheck {
  repo: string;
  release_tag: string;
  current_version: string;
  current_sha: string;
  current_short_sha: string;
  runtime_source: string;
  supervised: boolean;
  can_rollback: boolean;
  update_available: boolean;
  latest_version: string | null;
  latest_sha: string | null;
  latest_short_sha: string | null;
  latest_built_at: string | null;
  bundle_size: number;
  delivery_mode?: string;
  deps_changed: boolean;
  commits: UpdateCommitItem[];
  checked_at: string;
  error: string | null;
}

export interface UpdateStatus {
  state: string;
  is_updating: boolean;
  step: string;
  target_sha: string | null;
  error: string | null;
  logs: string[];
}

export interface DiscoveredBrowserItem {
  path: string;
  source: string;
  revisions: string[];
  compatible: boolean;
  read_only: boolean;
}

export interface BrowserSettings {
  mode: 'auto' | 'custom_path' | 'cdp' | string;
  browsers_path: string;
  profile_dir: string;
  cdp_url: string;
  default_profile_dir: string;
  active_browsers_path: string;
  active_profile_dir: string;
  active_cdp_url: string;
  active_source: string;
  required_revision: string;
  playwright_version?: string;
  status?: 'ok' | 'outdated' | 'missing' | string;
  status_message?: string;
  upgrade_command?: string;
  recommended_path: string | null;
  discovered: DiscoveredBrowserItem[];
  updated_at: string | null;
}

export interface BrowserTestResult {
  success: boolean;
  mode: string;
  browser_version: string;
  browsers_path: string;
  profile_dir: string;
  duration_ms: number;
  message: string;
}

export interface AgentToolInfo {
  name: string;
  scope: 'read' | 'read/write' | string;
  summary: string;
}

export interface AgentApiSettingsView {
  enabled: boolean;
  mcp_url: string;
  rest_base_url: string;
  guide_url: string;
  has_write_key: boolean;
  db_write_key_set: boolean;
  env_write_key_set: boolean;
  write_key_masked: string;
  has_readonly_key: boolean;
  db_readonly_key_set: boolean;
  env_readonly_key_set: boolean;
  readonly_key_masked: string;
  localhost_open_mode: boolean;
  rate_limit_rpm: number;
  expensive_rpm: number;
  serp_cache_ttl: number;
  analytics_cache_ttl: number;
  cache_entries: number;
  serper_pool_remaining: number;
  tools_count: number;
  tools: AgentToolInfo[];
  mcp_http_config: string;
  mcp_stdio_config: string;
  curl_example: string;
  updated_at: string | null;
}

export interface AgentKeyRotateResponse {
  success: boolean;
  scope: 'write' | 'read';
  api_key: string;
  settings: AgentApiSettingsView;
}

export interface AgentSelfTestResponse {
  success: boolean;
  enabled: boolean;
  mcp_url: string;
  mcp_tools_loaded: number;
  projects_count: number;
  serper_remaining: number;
  message: string;
}
