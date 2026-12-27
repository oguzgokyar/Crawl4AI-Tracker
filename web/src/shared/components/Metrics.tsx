import type { ReactNode } from 'react';
import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';
import type { SerpFeatures } from '@/shared/api/types';
import { cn } from '@/shared/lib/cn';
import { Badge, Card } from '@/shared/ui/primitives';

export function StatCard({
  label,
  value,
  hint,
  icon,
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  icon?: ReactNode;
}) {
  return (
    <Card className="p-4 flex flex-col justify-between gap-2">
      <div className="flex items-center justify-between text-fg-muted">
        <span className="text-[11px] font-medium uppercase tracking-wider">{label}</span>
        {icon ? <span className="text-fg-muted">{icon}</span> : null}
      </div>
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-2xl font-semibold tracking-tight text-fg-primary tabular-nums">{value}</span>
        {hint ? <span className="text-[11px] text-fg-muted truncate">{hint}</span> : null}
      </div>
    </Card>
  );
}

export function RankBadge({ rank }: { rank: number | null }) {
  if (rank === null || rank === undefined) {
    return <Badge tone="neutral">—</Badge>;
  }
  if (rank <= 3) return <Badge tone="amber">#{rank}</Badge>;
  if (rank <= 10) return <Badge tone="emerald">#{rank}</Badge>;
  return <Badge tone="sky">#{rank}</Badge>;
}

export function DeltaBadge({ delta, fallback }: { delta: number | null; fallback?: string }) {
  if (delta === null || delta === undefined) {
    if (fallback && fallback.includes('YENİ')) {
      return <Badge tone="accent">YENİ</Badge>;
    }
    return <span className="text-[11px] text-fg-muted tabular-nums">{fallback || '—'}</span>;
  }
  if (delta > 0) {
    return (
      <span className="inline-flex items-center gap-0.5 text-xs font-medium text-emerald-400 tabular-nums">
        <ArrowUpRight className="h-3.5 w-3.5" />+{delta}
      </span>
    );
  }
  if (delta < 0) {
    return (
      <span className="inline-flex items-center gap-0.5 text-xs font-medium text-rose-400 tabular-nums">
        <ArrowDownRight className="h-3.5 w-3.5" />
        {delta}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center text-fg-muted">
      <Minus className="h-3 w-3" />
    </span>
  );
}

export function Sparkline({ values }: { values: Array<number | null> }) {
  const numeric = values.filter((v): v is number => v !== null);
  if (numeric.length < 2) {
    return <span className="text-[11px] text-fg-muted">—</span>;
  }
  const width = 64;
  const height = 20;
  const maxVal = Math.max(...numeric, 10);
  const minVal = Math.min(...numeric, 1);
  const span = Math.max(maxVal - minVal, 1);

  const pts: string[] = [];
  values.forEach((v, idx) => {
    if (v === null) return;
    const x = (idx / Math.max(values.length - 1, 1)) * (width - 4) + 2;
    // Invert Y because rank #1 is best (top)
    const y = ((v - minVal) / span) * (height - 6) + 3;
    pts.push(`${x.toFixed(1)},${y.toFixed(1)}`);
  });

  const improving = numeric[numeric.length - 1] <= numeric[0];
  return (
    <svg width={width} height={height} className="overflow-visible">
      <polyline
        fill="none"
        stroke={improving ? '#34d399' : '#f87171'}
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={pts.join(' ')}
      />
    </svg>
  );
}

export function SerpFeaturePills({ features }: { features: SerpFeatures }) {
  const pills: Array<{ label: string; tone: 'accent' | 'emerald' | 'amber' | 'sky' | 'neutral' }> = [];
  if (features.ai_overview) pills.push({ label: 'AI', tone: 'accent' });
  if (features.featured_snippet) pills.push({ label: 'Snippet', tone: 'amber' });
  if (features.maps) pills.push({ label: features.maps_position ? `Maps #${features.maps_position}` : 'Maps', tone: 'emerald' });
  if (features.images_pack) pills.push({ label: 'Görsel', tone: 'sky' });
  if (features.video_pack) pills.push({ label: 'Video', tone: 'neutral' });
  if (features.social_profiles?.length) {
    pills.push({ label: features.social_profiles.join(', '), tone: 'neutral' });
  }
  if (!pills.length) return <span className="text-[11px] text-fg-muted">—</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {pills.map((p) => (
        <Badge key={p.label} tone={p.tone} className="px-1.5 py-0 text-[10px]">
          {p.label}
        </Badge>
      ))}
    </div>
  );
}

const ENGINE_STYLES: Record<string, string> = {
  google: 'text-rose-400 border-rose-500/25 bg-rose-500/10',
  bing: 'text-sky-400 border-sky-500/25 bg-sky-500/10',
  yandex: 'text-amber-400 border-amber-500/25 bg-amber-500/10',
  duckduckgo: 'text-orange-400 border-orange-500/25 bg-orange-500/10',
};

export function EngineBadge({ engine }: { engine: string }) {
  const key = engine.toLowerCase();
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-medium capitalize',
        ENGINE_STYLES[key] || 'text-fg-secondary border-border-subtle bg-bg-elevated',
      )}
    >
      {engine}
    </span>
  );
}
