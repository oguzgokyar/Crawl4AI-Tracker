import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Copy, FlaskConical, FolderSearch, Globe, Lock, Save, ShieldCheck, TriangleAlert } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { BrowserSettings, BrowserTestResult } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Badge, Button, Card, Input, Select } from '@/shared/ui/primitives';

type BrowserMode = 'auto' | 'custom_path' | 'cdp';

const SOURCE_LABELS: Record<string, string> = {
  shared: 'Paylaşımlı Host',
  env: 'ENV (PLAYWRIGHT_BROWSERS_PATH)',
  container: 'Konteyner İçi',
  user_cache: 'Kullanıcı Önbelleği',
  custom: 'Özel Dizin',
  custom_path: 'Özel Dizin',
  cdp: 'Harici CDP',
  auto: 'Otomatik',
};

export function BrowserSettingsCard() {
  const qc = useQueryClient();
  const { data, isFetching, refetch } = useQuery({
    queryKey: ['system-browser-settings'],
    queryFn: () => apiFetch<BrowserSettings>('/system/browser'),
  });

  const [mode, setMode] = useState<BrowserMode>('auto');
  const [browsersPath, setBrowsersPath] = useState('');
  const [profileDir, setProfileDir] = useState('');
  const [cdpUrl, setCdpUrl] = useState('');
  const [hydrated, setHydrated] = useState(false);
  const [lastTest, setLastTest] = useState<BrowserTestResult | null>(null);

  useEffect(() => {
    if (!data || hydrated) return;
    const m = data.mode === 'custom_path' || data.mode === 'cdp' ? data.mode : 'auto';
    setMode(m);
    setBrowsersPath(data.browsers_path || '');
    setProfileDir(data.profile_dir || '');
    setCdpUrl(data.cdp_url || '');
    setHydrated(true);
  }, [data, hydrated]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch<BrowserSettings>('/system/browser', {
        method: 'PUT',
        json: {
          mode,
          browsers_path: browsersPath,
          profile_dir: profileDir,
          cdp_url: cdpUrl,
        },
      }),
    onSuccess: (saved) => {
      qc.setQueryData(['system-browser-settings'], saved);
      void qc.invalidateQueries({ queryKey: ['system-health'] });
      toast.success('Tarayıcı yapılandırması kaydedildi ve anında etkinleştirildi.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const testMut = useMutation({
    mutationFn: () => apiFetch<BrowserTestResult>('/system/browser/test', { method: 'POST' }),
    onSuccess: (res) => {
      setLastTest(res);
      if (res.success) toast.success(res.message);
      else toast.error(res.message);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const selectDiscovered = (path: string) => {
    setMode('custom_path');
    setBrowsersPath(path);
  };

  return (
    <Card className="p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xs font-semibold text-fg-primary flex items-center gap-1.5">
              <Globe className="h-3.5 w-3.5 text-accent" />
              Playwright Chromium &amp; İzole Profil Yapılandırması
            </h2>
            {data ? (
              <Badge tone="neutral">Beklenen: {data.required_revision}</Badge>
            ) : null}
            <Badge tone="emerald">
              <ShieldCheck className="h-3 w-3" /> İzole Profil
            </Badge>
          </div>
          <p className="text-[11px] text-fg-muted">
            Sunucudaki mevcut Playwright Chromium kurulumunu salt-okunur (:ro) olarak paylaşır;
            diğer görevleri kesintiye uğratmadan yalnızca kendi izole profilinde çalışır.
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void refetch()}
            disabled={isFetching}
          >
            <FolderSearch className={cn('h-3.5 w-3.5', isFetching && 'animate-pulse')} />
            Diski Tara
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => testMut.mutate()}
            disabled={testMut.isPending}
          >
            <FlaskConical className="h-3.5 w-3.5" />
            {testMut.isPending ? 'Test Ediliyor...' : 'Canlı Test Et'}
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => saveMut.mutate()}
            disabled={saveMut.isPending}
          >
            <Save className="h-3.5 w-3.5" />
            {saveMut.isPending ? 'Kaydediliyor...' : 'Kaydet'}
          </Button>
        </div>
      </div>

      {data && (data.status === 'outdated' || data.status === 'missing') ? (
        <div className="rounded-lg border border-amber-500/35 bg-amber-500/10 p-3 space-y-2 text-xs text-amber-200">
          <div className="flex items-start gap-2">
            <TriangleAlert className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
            <div className="space-y-0.5">
              <div className="font-semibold text-amber-300">
                {data.status === 'outdated'
                  ? `Chromium Sürümü Eski (${data.required_revision} bekleniyor)`
                  : `Chromium Kurulumu Bulunamadı (${data.required_revision})`}
              </div>
              <p className="text-[11px] text-amber-200/90">{data.status_message}</p>
            </div>
          </div>
          {data.upgrade_command ? (
            <div className="flex items-center justify-between gap-2 rounded-md border border-amber-500/25 bg-bg-canvas/90 px-2.5 py-1.5">
              <code className="text-[11px] font-mono text-fg-primary truncate">
                {data.upgrade_command}
              </code>
              <Button
                size="sm"
                variant="ghost"
                className="h-7 px-2 text-[11px] shrink-0"
                onClick={() => {
                  void navigator.clipboard.writeText(data.upgrade_command || '');
                  toast.success('Yükseltme komutu kopyalandı.');
                }}
              >
                <Copy className="h-3 w-3" /> Kopyala
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Mode + Inputs */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label className="text-[11px] text-fg-muted">Tarayıcı Kaynak Modu</label>
          <Select value={mode} onChange={(e) => setMode(e.target.value as BrowserMode)}>
            <option value="auto">Otomatik Keşif — Önerilen (Paylaşımlı / Yerel)</option>
            <option value="custom_path">Özel Playwright Dizini (PLAYWRIGHT_BROWSERS_PATH)</option>
            <option value="cdp">Harici CDP Tarayıcı (İzole Context)</option>
          </Select>
        </div>

        <div className="space-y-1.5">
          <label className="text-[11px] text-fg-muted">
            İzole Profil Dizini (boşsa varsayılan kullanılır)
          </label>
          <Input
            placeholder={data?.default_profile_dir || '/data/chrome_profile_seo'}
            value={profileDir}
            onChange={(e) => setProfileDir(e.target.value)}
          />
        </div>

        {mode === 'custom_path' ? (
          <div className="space-y-1.5 md:col-span-2">
            <label className="text-[11px] text-fg-muted">
              Playwright Tarayıcı Dizini (örn: /shared-browsers veya /opt/data/browsers)
            </label>
            <Input
              placeholder="/shared-browsers"
              value={browsersPath}
              onChange={(e) => setBrowsersPath(e.target.value)}
            />
          </div>
        ) : null}

        {mode === 'cdp' ? (
          <div className="space-y-1.5 md:col-span-2">
            <label className="text-[11px] text-fg-muted">
              Harici CDP Adresi (diğer görevlerden izole context ile bağlanır)
            </label>
            <Input
              placeholder="http://127.0.0.1:9222 veya ws://browserless:3000"
              value={cdpUrl}
              onChange={(e) => setCdpUrl(e.target.value)}
            />
          </div>
        ) : null}
      </div>

      {/* Active Runtime Summary */}
      {data ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 truncate">
            <span className="text-fg-muted">Aktif Tarayıcı: </span>
            <span className="font-mono text-fg-primary">
              {data.mode === 'cdp'
                ? data.active_cdp_url || '—'
                : data.active_browsers_path || 'Bulunamadı'}
            </span>
          </div>
          <div className="rounded-lg border border-border-subtle bg-bg-canvas px-3 py-2 truncate">
            <span className="text-fg-muted">Aktif İzole Profil: </span>
            <span className="font-mono text-fg-primary">{data.active_profile_dir}</span>
          </div>
        </div>
      ) : null}

      {/* Discovered Installations */}
      {data ? (
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium text-fg-muted">
            Sistemde / Bağlı Volume&apos;larda Bulunan Playwright Kurulumları ({data.discovered.length})
          </div>
          {data.discovered.length === 0 ? (
            <p className="text-[11px] text-fg-muted rounded-lg border border-dashed border-border-subtle px-3 py-2.5">
              Tarayıcı dizini bulunamadı. VPS&apos;teki mevcut Playwright dizinini Coolify/Docker
              üzerinden <code className="font-mono">/shared-browsers:ro</code> olarak bağlayıp
              &quot;Diski Tara&quot;ya basın.
            </p>
          ) : (
            <div className="space-y-1.5">
              {data.discovered.map((item) => {
                const isSelected =
                  (mode === 'custom_path' && browsersPath === item.path) ||
                  (mode === 'auto' && data.active_browsers_path === item.path);
                return (
                  <div
                    key={item.path}
                    className={cn(
                      'flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs',
                      isSelected
                        ? 'border-accent/40 bg-accent-soft/40'
                        : 'border-border-subtle bg-bg-canvas',
                    )}
                  >
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-[11px] text-fg-primary truncate">
                          {item.path}
                        </span>
                        <Badge tone={item.compatible ? 'emerald' : 'amber'}>
                          {item.compatible ? 'Uyumlu' : 'Farklı Sürüm'}
                        </Badge>
                        <Badge tone="neutral">
                          {SOURCE_LABELS[item.source] || item.source}
                        </Badge>
                        {item.read_only ? (
                          <Badge tone="sky">
                            <Lock className="h-2.5 w-2.5" /> Salt-Okunur (:ro)
                          </Badge>
                        ) : null}
                      </div>
                      <div className="text-[10px] font-mono text-fg-muted">
                        Revizyonlar: {item.revisions.join(', ')}
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant={isSelected ? 'ghost' : 'secondary'}
                      onClick={() => selectDiscovered(item.path)}
                    >
                      {isSelected ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" /> Seçili
                        </>
                      ) : (
                        'Bunu Kullan'
                      )}
                    </Button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      ) : null}

      {lastTest ? (
        <div
          className={cn(
            'rounded-lg border px-3 py-2 text-xs',
            lastTest.success
              ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
              : 'border-rose-500/30 bg-rose-500/10 text-rose-300',
          )}
        >
          {lastTest.message}
        </div>
      ) : null}
    </Card>
  );
}
