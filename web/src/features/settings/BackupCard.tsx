import { useRef, useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Archive, CheckCircle2, Download, ShieldAlert, Upload } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch, apiUrl } from '@/shared/api/client';
import { Badge, Button, Card } from '@/shared/ui/primitives';

interface BackupImportResult {
  success: boolean;
  counts: Record<string, number>;
  vault_key_restored: boolean;
  reencrypted_secrets: number;
  pre_restore_backup: string | null;
  message: string;
}

export function BackupCard() {
  const qc = useQueryClient();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [includeVaultKey, setIncludeVaultKey] = useState(true);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [lastResult, setLastResult] = useState<BackupImportResult | null>(null);

  const importMut = useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append('file', file);
      return apiFetch<BackupImportResult>('/system/backup/import', {
        method: 'POST',
        body: form,
      });
    },
    onSuccess: (res) => {
      setLastResult(res);
      setSelectedFile(null);
      if (fileRef.current) fileRef.current.value = '';
      toast.success(res.message);
      void qc.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const handleExport = () => {
    const url = apiUrl(`/system/backup/export?include_vault_key=${includeVaultKey ? 'true' : 'false'}`);
    window.location.href = url;
    toast.info('Tam yedek paketi (.zip) indiriliyor...');
  };

  const handleImport = () => {
    if (!selectedFile) return;
    if (
      !window.confirm(
        `"${selectedFile.name}" yedeği geri yüklenecek. Mevcut veritabanının güvenlik kopyası (.pre_restore.bak) otomatik alınır. Devam edilsin mi?`,
      )
    ) {
      return;
    }
    importMut.mutate(selectedFile);
  };

  return (
    <Card className="p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <Archive className="h-3.5 w-3.5 text-accent" /> Veri Yedekleme & Sunucu Taşıma (.zip)
          </h2>
          <p className="text-[11px] text-fg-muted mt-0.5">
            Yereldeki tüm projeleri, sıralama geçmişini, Serper havuzunu, şifreli GSC/GA4/Ads Vault
            kayıtlarını ve MCP anahtarlarını tek paketle dışa aktarıp başka bir sunucuya içe aktarın.
          </p>
        </div>
        <Badge tone="sky">WAL Güvenli Yedek</Badge>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div className="rounded-lg border border-border-subtle bg-bg-canvas/70 p-3.5 space-y-3">
          <div className="text-xs font-medium text-fg-primary flex items-center gap-1.5">
            <Download className="h-3.5 w-3.5 text-accent" /> 1. Dışa Aktar (Yedek İndir)
          </div>
          <label className="flex items-start gap-2 text-[11px] text-fg-secondary cursor-pointer select-none">
            <input
              type="checkbox"
              checked={includeVaultKey}
              onChange={(e) => setIncludeVaultKey(e.target.checked)}
              className="mt-0.5 accent-accent"
            />
            <span>
              Şifreli Kimlik Kasası anahtarını (<code className="font-mono">.vault.key</code>)
              pakete dahil et. Yeni sunucuya taşırken GSC/GA4/Ads ve MCP anahtarlarının sorunsuz
              açılması için önerilir.
            </span>
          </label>
          {includeVaultKey ? (
            <div className="flex items-center gap-1.5 text-[11px] text-amber-400">
              <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
              <span>İndirilen .zip gizli anahtarlarınızı içerir; Git&apos;e veya herkese açık yere yüklemeyin.</span>
            </div>
          ) : null}
          <Button variant="primary" size="sm" onClick={handleExport}>
            <Download className="h-3.5 w-3.5" /> Tam Yedek İndir (.zip)
          </Button>
        </div>

        <div className="rounded-lg border border-border-subtle bg-bg-canvas/70 p-3.5 space-y-3">
          <div className="text-xs font-medium text-fg-primary flex items-center gap-1.5">
            <Upload className="h-3.5 w-3.5 text-accent" /> 2. İçe Aktar (Yedekten Geri Yükle)
          </div>
          <p className="text-[11px] text-fg-muted leading-relaxed">
            Yüklenen yedek bütünlük kontrolünden geçirilir, mevcut DB otomatik yedeklenir ve yeni
            sunucuda farklı bir <code className="font-mono">VAULT_MASTER_KEY</code> varsa şifreli
            kayıtlar otomatik yeniden şifrelenir.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileRef}
              type="file"
              accept=".zip,application/zip"
              onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
              className="text-[11px] text-fg-secondary file:mr-2.5 file:rounded-md file:border file:border-border-subtle file:bg-bg-surface file:px-2.5 file:py-1 file:text-[11px] file:font-medium file:text-fg-primary hover:file:bg-bg-hover cursor-pointer"
            />
            <Button
              variant="secondary"
              size="sm"
              onClick={handleImport}
              disabled={!selectedFile || importMut.isPending}
            >
              <Upload className="h-3.5 w-3.5" />
              {importMut.isPending ? 'Geri Yükleniyor...' : 'Yedeği İçe Aktar'}
            </Button>
          </div>
        </div>
      </div>

      {lastResult ? (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-300 flex flex-wrap items-center gap-2">
          <CheckCircle2 className="h-4 w-4 shrink-0" />
          <span>{lastResult.message}</span>
          {lastResult.reencrypted_secrets > 0 ? (
            <Badge tone="emerald">{lastResult.reencrypted_secrets} gizli kayıt yeniden şifrelendi</Badge>
          ) : null}
        </div>
      ) : null}
    </Card>
  );
}
