"""Pydantic schemas for Credential Vault, Domain Integrations, and Google API Pool."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class VaultStatusResponse(BaseModel):
    key_source: str
    providers: list[str]
    total_secrets: int


class VaultSecretOut(BaseModel):
    id: int
    name: str
    provider: str
    status: str
    summary: dict[str, Any] = Field(default_factory=dict)
    last_verified_at: str | None = None
    last_error: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class VaultSecretCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    provider: str
    payload: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)


class VaultSecretUpdate(BaseModel):
    name: str | None = None
    payload: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None


class DomainIntegrationOut(BaseModel):
    domain: str
    gsc_vault_id: int | None = None
    gsc_site_url: str = ""
    ga4_vault_id: int | None = None
    ga4_property_id: str = ""
    gads_vault_id: int | None = None
    gads_customer_id: str = ""
    gads_login_customer_id: str = ""
    llm_vault_id: int | None = None
    llm_model: str = ""
    updated_at: str | None = None


class DomainIntegrationUpdate(BaseModel):
    gsc_vault_id: int | None = None
    gsc_site_url: str = ""
    ga4_vault_id: int | None = None
    ga4_property_id: str = ""
    gads_vault_id: int | None = None
    gads_customer_id: str = ""
    gads_login_customer_id: str = ""
    llm_vault_id: int | None = None
    llm_model: str = ""


class GoogleApiKeyOut(BaseModel):
    id: int
    name: str
    api_key_masked: str
    cx: str
    daily_limit: int
    usage_today: int
    remaining: int
    is_active: bool
    last_error: str | None = None
    created_at: str | None = None


class GoogleApiPoolResponse(BaseModel):
    keys: list[GoogleApiKeyOut]
    total_keys: int
    active_keys: int
    total_capacity: int
    total_used: int
    total_remaining: int


class GoogleApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=5)
    cx: str = Field(..., min_length=3)
    daily_limit: int = Field(default=100, ge=1, le=10000)


class GoogleApiKeyTestRequest(BaseModel):
    id: int | None = None
    api_key: str | None = None
    cx: str | None = None


class CliproxyModelEntry(BaseModel):
    id: str
    owned_by: str = ""


class CliproxyProbeRequest(BaseModel):
    base_url: str = Field(default="http://127.0.0.1:8317/v1", min_length=1)
    api_key: str = ""


class CliproxyModelsResponse(BaseModel):
    success: bool = True
    models: list[str] = Field(default_factory=list)
    entries: list[CliproxyModelEntry] = Field(default_factory=list)
