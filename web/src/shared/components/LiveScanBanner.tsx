import { Loader2, Radar } from 'lucide-react';
import { useLiveScanStore } from '@/shared/stores/liveScan';
import { useWorkspaceStore } from '@/shared/stores/workspace';
import { Badge, Button, Card } from '@/shared/ui/primitives';

export function LiveScanBanner({ domain }: { domain: string }) {
  const status = useLiveScanStore((s) => s.status);
  const setLiveDrawerOpen = useWorkspaceStore((s) => s.setLiveDrawerOpen);

  const isForDomain =
    Boolean(domain) &&
    status.domain?.toLowerCase() === domain.toLowerCase() &&
    (status.is_scanning || status.paused_for_captcha);

  if (!isForDomain) return null;

  const pct =
    status.total_steps > 0
      ? Math.min(100, Math.round((status.completed_steps / status.total_steps) * 100))
      : 0;
  const targets = status.active_targets ?? [];

  return (
    <Card className="p-3 border-accent/40 bg-accent-soft/30 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 min-w-0">
          {status.paused_for_captcha ? (
            <Badge tone="amber">CAPTCHA Bekliyor</Badge>
          ) : (
            <span className="inline-flex items-center gap-1.5 font-medium text-accent">
              <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
              Canlı Tarama Aktif
            </span>
          )}
          <span className="text-fg-secondary truncate">{status.phase_title}</span>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className="font-mono text-[11px] text-fg-primary tabular-nums">
            {status.completed_steps}/{status.total_steps} ({pct}%)
          </span>
          <Button size="sm" variant="secondary" className="h-7 px-2 text-[11px]" onClick={() => setLiveDrawerOpen(true)}>
            <Radar className="h-3 w-3" /> Canlı Konsol
          </Button>
        </div>
      </div>

      <div className="h-1.5 w-full overflow-hidden rounded-full bg-bg-elevated">
        <div
          className="h-full rounded-full bg-accent transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>

      {targets.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="text-fg-muted">Şu an taranan:</span>
          {targets.slice(0, 6).map((t) => (
            <Badge key={`${t.engine}-${t.device}-${t.keyword}`} tone="accent" className="animate-pulse">
              {t.keyword} · {t.engine}
            </Badge>
          ))}
        </div>
      ) : null}
    </Card>
  );
}
