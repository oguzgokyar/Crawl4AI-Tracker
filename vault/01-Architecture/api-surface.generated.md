---
id: arch-api-surface
title: Otomatik Üretilen API Yüzeyi (OpenAPI 3.1)
type: architecture
status: active
scope: backend
tags:
  - architecture
  - openapi
  - generated
source_files:
  - src/crawl4ai_tracker/main.py
last_verified: 2026-12-30
---

# API Yüzeyi (Otomatik Üretildi)

> [!note] Elle Düzenlemeyin
> Bu dosya `web/openapi.json` üzerinden `scripts/check_vault.py` tarafından otomatik üretilir.

## `agent-api`

| Method | Endpoint | İşlem |
|---|---|---|
| `POST` | `/api/v1/agent/backlinks` | Agent Backlinks Action |
| `POST` | `/api/v1/agent/brands/{domain}/indexnow` | Agent Indexnow Action |
| `GET` | `/api/v1/agent/brands/{domain}/keyword` | Agent Brand Keyword |
| `POST` | `/api/v1/agent/brands/{domain}/keywords` | Agent Keywords Action |
| `GET` | `/api/v1/agent/brands/{domain}/movers` | Agent Brand Movers |
| `POST` | `/api/v1/agent/brands/{domain}/refresh-ads` | Agent Refresh Brand Ads |
| `GET` | `/api/v1/agent/brands/{domain}/summary` | Agent Brand Summary |
| `POST` | `/api/v1/agent/content-brief` | Agent Content Brief |
| `GET` | `/api/v1/agent/guide` | Agent Guide |
| `POST` | `/api/v1/agent/integrations/{domain}/ga4` | Agent Query Ga4 |
| `POST` | `/api/v1/agent/integrations/{domain}/google-ads` | Agent Query Google Ads |
| `POST` | `/api/v1/agent/integrations/{domain}/gsc` | Agent Query Gsc |
| `GET` | `/api/v1/agent/projects` | Agent List Projects |
| `POST` | `/api/v1/agent/projects` | Agent Create Project |
| `DELETE` | `/api/v1/agent/projects/{domain}` | Agent Delete Project |
| `POST` | `/api/v1/agent/scanner` | Agent Scanner Action |
| `GET` | `/api/v1/agent/schedules` | Agent Get Schedules |
| `PUT` | `/api/v1/agent/schedules/{domain}` | Agent Update Schedule |
| `POST` | `/api/v1/agent/serp/keyword-metrics` | Agent Keyword Metrics |
| `POST` | `/api/v1/agent/serp/query` | Agent Serp Query |
| `GET` | `/api/v1/agent/system` | Agent System Status |
| `GET` | `/api/v1/settings/agent-api` | Get Agent Api Settings |
| `PUT` | `/api/v1/settings/agent-api` | Update Agent Api Settings |
| `POST` | `/api/v1/settings/agent-api/cache/clear` | Clear Agent Query Cache |
| `POST` | `/api/v1/settings/agent-api/keys/rotate` | Rotate Agent Api Key |
| `DELETE` | `/api/v1/settings/agent-api/keys/{scope}` | Revoke Agent Api Key |
| `POST` | `/api/v1/settings/agent-api/test` | Test Agent Api Self Check |

## `backlinks`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/backlinks/screenshots/{filename}` | Get Screenshot |
| `GET` | `/api/v1/backlinks/targets` | List Targets |
| `GET` | `/api/v1/projects/{domain}/backlinks/history` | History |
| `DELETE` | `/api/v1/projects/{domain}/backlinks/history/{submission_id}` | Delete Submission |
| `GET` | `/api/v1/projects/{domain}/backlinks/profile` | Get Profile |
| `PUT` | `/api/v1/projects/{domain}/backlinks/profile` | Save Profile |
| `POST` | `/api/v1/projects/{domain}/backlinks/submit` | Submit |

## `indexnow`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects/{domain}/indexnow/history` | History |
| `GET` | `/api/v1/projects/{domain}/indexnow/history/{submission_id}` | Submission Detail |
| `DELETE` | `/api/v1/projects/{domain}/indexnow/history/{submission_id}` | Delete Submission |
| `GET` | `/api/v1/projects/{domain}/indexnow/key` | Get Key |
| `PUT` | `/api/v1/projects/{domain}/indexnow/key` | Save Key |
| `POST` | `/api/v1/projects/{domain}/indexnow/sitemap` | Parse Sitemap |
| `POST` | `/api/v1/projects/{domain}/indexnow/submit` | Submit |
| `POST` | `/api/v1/projects/{domain}/indexnow/verify` | Verify Key |

## `keywords`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects/{domain}/keywords` | Get Keywords |
| `PUT` | `/api/v1/projects/{domain}/keywords` | Save Keywords |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/apply` | Apply Discoveries |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/ga4` | Discover Ga4 |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/google-ads` | Discover Ads |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/gsc` | Discover Gsc |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/llm` | Discover Llm |
| `POST` | `/api/v1/projects/{domain}/keywords/discover/score-relevance` | Score Relevance |
| `GET` | `/api/v1/projects/{domain}/keywords/discoveries` | List Discoveries |
| `DELETE` | `/api/v1/projects/{domain}/keywords/discoveries` | Clear Discoveries |

## `projects`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects` | List Projects |
| `POST` | `/api/v1/projects` | Create Project |
| `DELETE` | `/api/v1/projects/{domain}` | Delete Project |
| `GET` | `/api/v1/projects/{domain}/movers` | Project Movers |
| `GET` | `/api/v1/projects/{domain}/overview` | Project Overview |

## `rankings`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects/{domain}/export/csv` | Export Csv |
| `GET` | `/api/v1/projects/{domain}/export/md` | Export Md |
| `GET` | `/api/v1/projects/{domain}/matrix` | Get Matrix |
| `POST` | `/api/v1/projects/{domain}/matrix/refresh-ads` | Refresh Matrix Ads |
| `GET` | `/api/v1/projects/{domain}/rankings` | Get Rankings |
| `GET` | `/api/v1/projects/{domain}/rankings/keyword` | Get Keyword Detail |
| `GET` | `/api/v1/projects/{domain}/runs` | List Runs |
| `GET` | `/api/v1/projects/{domain}/runs/{run_id}` | Get Run Detail |
| `DELETE` | `/api/v1/projects/{domain}/runs/{run_id}` | Delete Run |

## `scanner`

| Method | Endpoint | İşlem |
|---|---|---|
| `POST` | `/api/v1/scanner/captcha/launch` | Captcha Launch |
| `POST` | `/api/v1/scanner/captcha/resolve` | Captcha Resolve |
| `GET` | `/api/v1/scanner/captcha/status` | Captcha Status |
| `POST` | `/api/v1/scanner/clear` | Clear Logs |
| `POST` | `/api/v1/scanner/start` | Start Scan |
| `GET` | `/api/v1/scanner/status` | Get Status |
| `POST` | `/api/v1/scanner/stop` | Stop Scan |

## `scheduler`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects/{domain}/schedule` | Get Project Schedule |
| `PUT` | `/api/v1/projects/{domain}/schedule` | Save Project Schedule |
| `GET` | `/api/v1/schedules` | List All Schedules |

## `system`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/system/backup/export` | Export Backup |
| `POST` | `/api/v1/system/backup/import` | Import Backup |
| `GET` | `/api/v1/system/browser` | Get Browser Config |
| `PUT` | `/api/v1/system/browser` | Update Browser Config |
| `POST` | `/api/v1/system/browser/test` | Test Browser Config |
| `GET` | `/api/v1/system/health` | System Health |
| `GET` | `/api/v1/system/meta` | System Meta |
| `POST` | `/api/v1/system/migrate-legacy` | Run Legacy Migration |
| `POST` | `/api/v1/system/update/apply` | Apply Update |
| `GET` | `/api/v1/system/update/check` | Check Update |
| `POST` | `/api/v1/system/update/rollback` | Rollback Update |
| `GET` | `/api/v1/system/update/status` | Update Status |

## `vault`

| Method | Endpoint | İşlem |
|---|---|---|
| `GET` | `/api/v1/projects/{domain}/integrations` | Get Integration |
| `PUT` | `/api/v1/projects/{domain}/integrations` | Save Integration |
| `GET` | `/api/v1/settings/google-keys` | List Google Keys |
| `POST` | `/api/v1/settings/google-keys` | Add Google Key |
| `POST` | `/api/v1/settings/google-keys/test` | Test Google Key |
| `DELETE` | `/api/v1/settings/google-keys/{key_id}` | Delete Google Key |
| `POST` | `/api/v1/vault/cliproxy/probe-models` | Probe Cliproxy |
| `GET` | `/api/v1/vault/cliproxy/{secret_id}/models` | Cliproxy Models |
| `GET` | `/api/v1/vault/google/auth-url/{secret_id}` | Google Auth Url |
| `GET` | `/api/v1/vault/google/callback` | Google Oauth Callback |
| `GET` | `/api/v1/vault/google/{secret_id}/ads-customers` | Ads Customers |
| `GET` | `/api/v1/vault/google/{secret_id}/ga4-properties` | Ga4 Properties |
| `GET` | `/api/v1/vault/google/{secret_id}/gsc-sites` | Gsc Sites |
| `GET` | `/api/v1/vault/secrets` | List Secrets |
| `POST` | `/api/v1/vault/secrets` | Create Secret |
| `PUT` | `/api/v1/vault/secrets/{secret_id}` | Update Secret |
| `DELETE` | `/api/v1/vault/secrets/{secret_id}` | Delete Secret |
| `POST` | `/api/v1/vault/secrets/{secret_id}/test` | Test Secret |
| `GET` | `/api/v1/vault/status` | Vault Status |
