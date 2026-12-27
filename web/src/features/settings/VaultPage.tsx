import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, FlaskConical, KeyRound, Pencil, Plus, Trash2, X } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { VaultSecret } from '@/shared/api/types';
import { Badge, Button, Card, Input, PageHeader, Select, Textarea } from '@/shared/ui/primitives';
import { ModelPicker } from './ModelPicker';

function strField(summary: Record<string, unknown>, key: string): string {
  const val = summary[key];
  return typeof val === 'string' ? val : '';
}

export default function VaultPage() {
  const qc = useQueryClient();
  const { data: secrets = [] } = useQuery({
    queryKey: ['vault-secrets'],
    queryFn: () => apiFetch<VaultSecret[]>('/vault/secrets'),
  });

  const [editingId, setEditingId] = useState<number | null>(null);
  const [name, setName] = useState('');
  const [provider, setProvider] = useState('cliproxy');
  const [fields, setFields] = useState<Record<string, string>>({
    base_url: 'http://127.0.0.1:8317/v1',
  });

  const resetForm = (nextProvider = 'cliproxy') => {
    setEditingId(null);
    setName('');
    setProvider(nextProvider);
    setFields(nextProvider === 'cliproxy' ? { base_url: 'http://127.0.0.1:8317/v1' } : {});
  };

  const startEdit = (s: VaultSecret) => {
    setEditingId(s.id);
    setName(s.name);
    setProvider(s.provider);
    if (s.provider === 'cliproxy') {
      setFields({
        base_url: strField(s.summary, 'base_url') || 'http://127.0.0.1:8317/v1',
        default_model: strField(s.summary, 'default_model'),
        api_key: '',
      });
    } else if (s.provider === 'google_ads') {
      const oauthId = s.summary.oauth_vault_id;
      setFields({
        developer_token: '',
        login_customer_id: strField(s.summary, 'login_customer_id'),
        oauth_vault_id: oauthId ? String(oauthId) : '',
      });
    } else {
      setFields({});
    }
  };

  const saveMut = useMutation({
    mutationFn: () => {
      if (editingId !== null) {
        return apiFetch<VaultSecret>(`/vault/secrets/${editingId}`, {
          method: 'PUT',
          json: { name, payload: fields },
        });
      }
      return apiFetch<VaultSecret>('/vault/secrets', {
        method: 'POST',
        json: { name, provider, payload: fields },
      });
    },
    onSuccess: () => {
      toast.success(
        editingId !== null
          ? 'Vault kaydı güncellendi.'
          : 'Kimlik bilgisi şifrelenerek kasaya eklendi.',
      );
      resetForm(provider);
      void qc.invalidateQueries({ queryKey: ['vault-secrets'] });
      void qc.invalidateQueries({ queryKey: ['cliproxy-models'] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch<{ success: boolean; message: string }>(`/vault/secrets/${id}/test`, { method: 'POST' }),
    onSuccess: (res) => {
      toast.success(res.message);
      void qc.invalidateQueries({ queryKey: ['vault-secrets'] });
    },
    onError: (err: Error) => {
      toast.error(err.message);
      void qc.invalidateQueries({ queryKey: ['vault-secrets'] });
    },
  });

  const oauthMut = useMutation({
    mutationFn: (id: number) =>
      apiFetch<{ auth_url: string }>(`/vault/google/auth-url/${id}`),
    onSuccess: (res) => {
      window.open(res.auth_url, 'google_oauth', 'width=560,height=700');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: number) => apiFetch(`/vault/secrets/${id}`, { method: 'DELETE' }),
    onSuccess: (_res, id) => {
      if (editingId === id) resetForm();
      toast.info('Vault kaydı silindi.');
      void qc.invalidateQueries({ queryKey: ['vault-secrets'] });
    },
  });

  return (
    <div className="space-y-5">
      <PageHeader
        title="Şifreli Kimlik Kasası (Vault)"
        description="GSC, GA4, Google Ads ve CLIProxyAPI erişim bilgileri Fernet (AES + HMAC) ile şifrelenir."
      />

      <div className="grid grid-cols-1 lg:grid-cols-5 gap-4">
        <Card className="p-4 lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold flex items-center gap-1.5">
              {editingId !== null ? (
                <>
                  <Pencil className="h-3.5 w-3.5 text-accent" /> Kaydı Düzenle (#{editingId})
                </>
              ) : (
                <>
                  <Plus className="h-3.5 w-3.5 text-accent" /> Yeni Kimlik Ekle
                </>
              )}
            </h2>
            {editingId !== null ? (
              <Button size="sm" variant="ghost" className="h-7 px-2 text-[11px]" onClick={() => resetForm()}>
                <X className="h-3 w-3" /> İptal
              </Button>
            ) : null}
          </div>

          <Input
            placeholder="Kayıt adı (örn: CLIProxy Google / Ana Google OAuth)"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Select
            value={provider}
            disabled={editingId !== null}
            onChange={(e) => {
              setProvider(e.target.value);
              setFields(e.target.value === 'cliproxy' ? { base_url: 'http://127.0.0.1:8317/v1' } : {});
            }}
          >
            <option value="cliproxy">CLIProxyAPI / OpenAI-Uyumlu (LLM)</option>
            <option value="google_oauth">Google OAuth 2.0 (GSC / GA4 / Ads)</option>
            <option value="google_service_account">Google Service Account JSON</option>
            <option value="google_ads">Google Ads Developer Token</option>
          </Select>

          {provider === 'cliproxy' ? (
            <>
              <Input
                placeholder="Base URL (http://127.0.0.1:8317/v1)"
                value={fields.base_url || ''}
                onChange={(e) => setFields({ ...fields, base_url: e.target.value })}
              />
              <Input
                type="password"
                placeholder={
                  editingId !== null
                    ? 'API Key (değiştirmek için doldurun, boşsa mevcut kalır)'
                    : 'API Key (opsiyonel)'
                }
                value={fields.api_key || ''}
                onChange={(e) => setFields({ ...fields, api_key: e.target.value })}
              />
              <ModelPicker
                value={fields.default_model || ''}
                onChange={(model) => setFields({ ...fields, default_model: model })}
                vaultId={editingId}
                probeConfig={{
                  baseUrl: fields.base_url || 'http://127.0.0.1:8317/v1',
                  apiKey: fields.api_key || '',
                }}
              />
            </>
          ) : null}

          {provider === 'google_oauth' ? (
            <>
              <Input
                placeholder={editingId !== null ? 'Client ID (boşsa mevcut kalır)' : 'Client ID'}
                value={fields.client_id || ''}
                onChange={(e) => setFields({ ...fields, client_id: e.target.value })}
              />
              <Input
                type="password"
                placeholder={editingId !== null ? 'Client Secret (boşsa mevcut kalır)' : 'Client Secret'}
                value={fields.client_secret || ''}
                onChange={(e) => setFields({ ...fields, client_secret: e.target.value })}
              />
            </>
          ) : null}

          {provider === 'google_service_account' ? (
            <Textarea
              rows={5}
              placeholder='Service Account JSON yapıştırın ({"client_email": "...", "private_key": "..."})'
              value={fields.service_account_json || ''}
              onChange={(e) => setFields({ ...fields, service_account_json: e.target.value })}
            />
          ) : null}

          {provider === 'google_ads' ? (
            <>
              <Input
                type="password"
                placeholder={editingId !== null ? 'Developer Token (boşsa mevcut kalır)' : 'Developer Token'}
                value={fields.developer_token || ''}
                onChange={(e) => setFields({ ...fields, developer_token: e.target.value })}
              />
              <Input
                placeholder="MCC Login Customer ID (opsiyonel)"
                value={fields.login_customer_id || ''}
                onChange={(e) => setFields({ ...fields, login_customer_id: e.target.value })}
              />
              <Input
                placeholder="Bağlı Google OAuth Vault ID"
                value={fields.oauth_vault_id || ''}
                onChange={(e) => setFields({ ...fields, oauth_vault_id: e.target.value })}
              />
            </>
          ) : null}

          <Button
            variant="primary"
            className="w-full"
            onClick={() => saveMut.mutate()}
            disabled={saveMut.isPending || !name.trim()}
          >
            {editingId !== null ? 'Değişiklikleri Kaydet' : 'Kasaya Kaydet'}
          </Button>
        </Card>

        <Card className="p-4 lg:col-span-3 space-y-3">
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <KeyRound className="h-3.5 w-3.5 text-fg-muted" /> Kayıtlı Kimlikler ({secrets.length})
          </h2>
          {secrets.length === 0 ? (
            <p className="text-xs text-fg-muted py-10 text-center">Henüz Vault kaydı eklenmedi.</p>
          ) : (
            <div className="space-y-2">
              {secrets.map((s) => {
                const baseUrl = strField(s.summary, 'base_url');
                const defModel = strField(s.summary, 'default_model');
                return (
                  <div
                    key={s.id}
                    className="rounded-lg border border-border-subtle bg-bg-canvas p-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-fg-primary">
                          #{s.id} {s.name}
                        </span>
                        <Badge tone="neutral">{s.provider}</Badge>
                        <Badge tone={s.status === 'active' ? 'emerald' : 'rose'}>{s.status}</Badge>
                        {defModel ? <Badge tone="sky">{defModel}</Badge> : null}
                      </div>
                      {baseUrl ? (
                        <p className="text-[11px] font-mono text-fg-muted truncate">{baseUrl}</p>
                      ) : null}
                      {s.last_error ? (
                        <p className="text-[11px] text-rose-400 truncate">{s.last_error}</p>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {s.provider === 'google_oauth' ? (
                        <Button size="sm" variant="secondary" onClick={() => oauthMut.mutate(s.id)}>
                          <ExternalLink className="h-3 w-3" /> Yetkilendir
                        </Button>
                      ) : null}
                      <Button size="sm" variant="secondary" onClick={() => startEdit(s)}>
                        <Pencil className="h-3 w-3" /> Düzenle
                      </Button>
                      <Button size="sm" variant="secondary" onClick={() => testMut.mutate(s.id)} disabled={testMut.isPending}>
                        <FlaskConical className="h-3 w-3" /> Test
                      </Button>
                      <Button size="icon" variant="ghost" onClick={() => deleteMut.mutate(s.id)}>
                        <Trash2 className="h-3.5 w-3.5 text-fg-muted hover:text-rose-400" />
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
