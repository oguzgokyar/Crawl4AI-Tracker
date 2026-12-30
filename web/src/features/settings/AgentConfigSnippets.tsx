import { useState } from 'react';
import { Check, Copy, ExternalLink, Terminal, Wrench } from 'lucide-react';
import { toast } from 'sonner';
import type { AgentApiSettingsView } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Badge, Button, Card } from '@/shared/ui/primitives';

type SnippetTab = 'http' | 'stdio' | 'curl';

export function AgentConfigSnippets({
  data,
  activePlainKey,
}: {
  data: AgentApiSettingsView;
  activePlainKey: string | null;
}) {
  const [tab, setTab] = useState<SnippetTab>('http');
  const [copied, setCopied] = useState<string | null>(null);

  const injectKey = (tpl: string) =>
    activePlainKey ? tpl.replaceAll('YOUR_API_KEY', activePlainKey) : tpl;

  const currentCode =
    tab === 'http'
      ? injectKey(data.mcp_http_config)
      : tab === 'stdio'
        ? data.mcp_stdio_config
        : injectKey(data.curl_example);

  const handleCopy = async (id: string, text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(id);
      toast.success(`${label} panoya kopyalandı.`);
      window.setTimeout(() => setCopied((cur) => (cur === id ? null : cur)), 1800);
    } catch {
      toast.error('Panoya kopyalanamadı.');
    }
  };

  return (
    <div className="space-y-4">
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <Terminal className="h-3.5 w-3.5 text-accent" /> Hızlı Bağlantı & Konfigürasyon
          </h2>
          <div className="flex items-center gap-1 rounded-lg bg-bg-elevated p-0.5 border border-border-subtle">
            {(
              [
                ['http', 'MCP HTTP (VPS / Uzak)'],
                ['stdio', 'MCP Lokal (stdio)'],
                ['curl', 'REST API (curl)'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id)}
                className={cn(
                  'rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer',
                  tab === id
                    ? 'bg-bg-surface text-fg-primary shadow-xs'
                    : 'text-fg-muted hover:text-fg-primary',
                )}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] text-fg-muted">
          <span>MCP Uç Noktası:</span>
          <code className="rounded bg-bg-canvas border border-border-subtle px-2 py-0.5 font-mono text-fg-primary">
            {data.mcp_url}
          </code>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => void handleCopy('mcp-url', data.mcp_url, 'MCP adresi')}
          >
            {copied === 'mcp-url' ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          </Button>
          <a
            href={data.guide_url}
            target="_blank"
            rel="noreferrer"
            className="ml-auto inline-flex items-center gap-1 text-accent hover:underline"
          >
            Canlı Rehber (/guide) <ExternalLink className="h-3 w-3" />
          </a>
        </div>

        <div className="relative">
          <pre className="overflow-x-auto rounded-lg bg-bg-canvas border border-border-subtle p-3 pr-24 text-[11px] font-mono leading-relaxed text-fg-primary">
            {currentCode}
          </pre>
          <Button
            size="sm"
            variant="secondary"
            className="absolute top-2.5 right-2.5"
            onClick={() => void handleCopy('snippet', currentCode, 'Konfigürasyon')}
          >
            {copied === 'snippet' ? (
              <>
                <Check className="h-3 w-3 text-emerald-400" /> Kopyalandı
              </>
            ) : (
              <>
                <Copy className="h-3 w-3" /> Kopyala
              </>
            )}
          </Button>
        </div>

        <p className="text-[11px] text-fg-muted leading-relaxed">
          Sunucuyu başka bir VPS&apos;e veya alan adına taşıdığınızda yukarıdaki adres otomatik olarak
          yeni alan adını/IP&apos;yi gösterir.
          {activePlainKey
            ? ' Yeni ürettiğiniz anahtar yukarıdaki şablona otomatik yerleştirildi.'
            : ' YOUR_API_KEY yerine ürettiğiniz anahtarı yazın.'}
        </p>
      </Card>

      <Card className="p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-xs font-semibold flex items-center gap-1.5">
            <Wrench className="h-3.5 w-3.5 text-accent" /> Dışarıya Açık MCP Araçları ({data.tools_count})
          </h2>
          <Badge tone="neutral">Zero-Secret Vault Proxy</Badge>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {data.tools.map((tool) => (
            <div
              key={tool.name}
              className="flex items-start justify-between gap-2 rounded-lg border border-border-subtle bg-bg-canvas/60 px-3 py-2"
            >
              <div className="min-w-0">
                <div className="font-mono text-[11px] font-semibold text-fg-primary truncate">
                  {tool.name}
                </div>
                <div className="text-[11px] text-fg-muted leading-snug mt-0.5">{tool.summary}</div>
              </div>
              <Badge tone={tool.scope === 'read' ? 'emerald' : 'sky'} className="shrink-0">
                {tool.scope}
              </Badge>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
