import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Save } from 'lucide-react';
import { toast } from 'sonner';
import { routes } from '@/app/routes';
import { apiFetch } from '@/shared/api/client';
import type { DomainIntegration, VaultSecret } from '@/shared/api/types';
import { Badge, Button, Card, Input, PageHeader, Select } from '@/shared/ui/primitives';
import { ModelPicker } from './ModelPicker';

function emptyForm(domain: string): DomainIntegration {
  return {
    domain,
    gsc_vault_id: null,
    gsc_site_url: '',
    ga4_vault_id: null,
    ga4_property_id: '',
    gads_vault_id: null,
    gads_customer_id: '',
    gads_login_customer_id: '',
    llm_vault_id: null,
    llm_model: '',
    updated_at: null,
  };
}

function formsEqual(a: DomainIntegration, b: DomainIntegration): boolean {
  return (
    a.gsc_vault_id === b.gsc_vault_id &&
    a.gsc_site_url === b.gsc_site_url &&
    a.ga4_vault_id === b.ga4_vault_id &&
    a.ga4_property_id === b.ga4_property_id &&
    a.gads_vault_id === b.gads_vault_id &&
    a.gads_customer_id === b.gads_customer_id &&
    a.gads_login_customer_id === b.gads_login_customer_id &&
    a.llm_vault_id === b.llm_vault_id &&
    a.llm_model === b.llm_model
  );
}

export default function IntegrationsPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();

  const { data: secrets = [] } = useQuery({
    queryKey: ['vault-secrets'],
    queryFn: () => apiFetch<VaultSecret[]>('/vault/secrets'),
  });

  const { data: integration, isLoading: loadingIntegration } = useQuery({
    queryKey: ['integration', domain],
    queryFn: () => apiFetch<DomainIntegration>(`/projects/${encodeURIComponent(domain)}/integrations`),
    enabled: Boolean(domain),
  });

  const [form, setForm] = useState<DomainIntegration>(() => emptyForm(domain));
  const [hydratedDomain, setHydratedDomain] = useState<string>('');
  const [dirty, setDirty] = useState(false);

  useEffect(() => {
    setForm(emptyForm(domain));
    setHydratedDomain('');
    setDirty(false);
  }, [domain]);

  useEffect(() => {
    if (!integration || integration.domain !== domain) return;
    if (hydratedDomain !== domain || !dirty) {
      setForm(integration);
      setHydratedDomain(domain);
      setDirty(false);
    }
  }, [integration, domain, hydratedDomain, dirty]);

  const updateForm = (patch: Partial<DomainIntegration>) => {
    setForm((prev) => {
      const next = { ...prev, ...patch };
      const baseline = integration && integration.domain === domain ? integration : emptyForm(domain);
      setDirty(!formsEqual(next, baseline));
      return next;
    });
  };

  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch<DomainIntegration>(`/projects/${encodeURIComponent(domain)}/integrations`, {
        method: 'PUT',
        json: form,
      }),
    onSuccess: (saved) => {
      qc.setQueryData(['integration', domain], saved);
      setForm(saved);
      setHydratedDomain(domain);
      setDirty(false);
      toast.success('Proje entegrasyon eşleştirmeleri kaydedildi.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const googleSecrets = secrets.filter((s) =>
    ['google_oauth', 'google_service_account'].includes(s.provider),
  );
  const adsSecrets = secrets.filter((s) => s.provider === 'google_ads');
  const llmSecrets = secrets.filter((s) => s.provider === 'cliproxy');

  const optInt = (v: string) => (v ? Number(v) : null);

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Proje Entegrasyonları`}
        description="Vault kasasındaki hesapları bu alan adına bağlayın."
        actions={
          <>
            {dirty ? <Badge tone="amber">Kaydedilmemiş değişiklik var</Badge> : null}
            <Link to={routes.settingsVault()}>
              <Button variant="secondary" size="sm">
                <KeyRound className="h-3.5 w-3.5" /> Vault&apos;u Yönet
              </Button>
            </Link>
            <Button
              variant="primary"
              size="sm"
              onClick={() => saveMut.mutate()}
              disabled={saveMut.isPending || (loadingIntegration && hydratedDomain !== domain)}
            >
              <Save className="h-3.5 w-3.5" /> {saveMut.isPending ? 'Kaydediliyor...' : 'Kaydet'}
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 max-w-4xl">
        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">Google Search Console (GSC)</h2>
          <Select
            value={form.gsc_vault_id ?? ''}
            onChange={(e) => updateForm({ gsc_vault_id: optInt(e.target.value) })}
          >
            <option value="">Hesap seçin...</option>
            {googleSecrets.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.provider})
              </option>
            ))}
          </Select>
          <Input
            placeholder={`sc-domain:${domain}`}
            value={form.gsc_site_url}
            onChange={(e) => updateForm({ gsc_site_url: e.target.value })}
          />
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">Google Analytics 4 (GA4)</h2>
          <Select
            value={form.ga4_vault_id ?? ''}
            onChange={(e) => updateForm({ ga4_vault_id: optInt(e.target.value) })}
          >
            <option value="">Hesap seçin...</option>
            {googleSecrets.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.provider})
              </option>
            ))}
          </Select>
          <Input
            placeholder="properties/123456789"
            value={form.ga4_property_id}
            onChange={(e) => updateForm({ ga4_property_id: e.target.value })}
          />
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">Google Ads</h2>
          <Select
            value={form.gads_vault_id ?? ''}
            onChange={(e) => updateForm({ gads_vault_id: optInt(e.target.value) })}
          >
            <option value="">Google Ads hesabı seçin...</option>
            {adsSecrets.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Select>
          <div className="grid grid-cols-2 gap-2">
            <Input
              placeholder="Customer ID (123-456-7890)"
              value={form.gads_customer_id}
              onChange={(e) => updateForm({ gads_customer_id: e.target.value })}
            />
            <Input
              placeholder="MCC Login ID (opsiyonel)"
              value={form.gads_login_customer_id}
              onChange={(e) => updateForm({ gads_login_customer_id: e.target.value })}
            />
          </div>
        </Card>

        <Card className="p-4 space-y-3">
          <h2 className="text-xs font-semibold">CLIProxyAPI (LLM Site Analizi &amp; Alaka Puanı)</h2>
          <Select
            value={form.llm_vault_id ?? ''}
            onChange={(e) => updateForm({ llm_vault_id: optInt(e.target.value) })}
          >
            <option value="">LLM profili seçin...</option>
            {llmSecrets.map((s) => (
              <option key={s.id} value={s.id}>
                #{s.id} {s.name}
              </option>
            ))}
          </Select>
          {form.llm_vault_id ? (
            <ModelPicker
              vaultId={form.llm_vault_id}
              value={form.llm_model}
              onChange={(model) => updateForm({ llm_model: model })}
              allowDefaultEmpty
            />
          ) : (
            <p className="text-[11px] text-fg-muted">
              Model havuzunu otomatik yüklemek için önce bir CLIProxyAPI profili seçin.
            </p>
          )}
        </Card>
      </div>
    </div>
  );
}
