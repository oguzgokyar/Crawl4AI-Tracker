import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Save } from 'lucide-react';
import { toast } from 'sonner';
import { apiFetch } from '@/shared/api/client';
import type { ScheduleConfig } from '@/shared/api/types';
import { cn, formatDateTime } from '@/shared/lib/cn';
import { Badge, Button, Card, Input, PageHeader, Select, Skeleton, Switch } from '@/shared/ui/primitives';

const WEEKDAYS = [
  { id: 0, label: 'Pzt' },
  { id: 1, label: 'Sal' },
  { id: 2, label: 'Çar' },
  { id: 3, label: 'Per' },
  { id: 4, label: 'Cum' },
  { id: 5, label: 'Cmt' },
  { id: 6, label: 'Paz' },
];

export default function SchedulerPage() {
  const { domain = '' } = useParams<{ domain: string }>();
  const qc = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ['schedule', domain],
    queryFn: () => apiFetch<ScheduleConfig>(`/projects/${encodeURIComponent(domain)}/schedule`),
    enabled: Boolean(domain),
  });

  const [form, setForm] = useState<ScheduleConfig | null>(null);

  useEffect(() => {
    if (data) setForm(data);
  }, [data]);

  const saveMut = useMutation({
    mutationFn: () =>
      apiFetch<ScheduleConfig>(`/projects/${encodeURIComponent(domain)}/schedule`, {
        method: 'PUT',
        json: form,
      }),
    onSuccess: (updated) => {
      setForm(updated);
      qc.setQueryData(['schedule', domain], updated);
      void qc.invalidateQueries({ queryKey: ['schedules'] });
      toast.success('Zamanlayıcı ayarları kaydedildi.');
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !form) return <Skeleton className="h-72" />;

  const toggleDay = (d: number) => {
    const exists = form.weekdays.includes(d);
    const next = exists ? form.weekdays.filter((x) => x !== d) : [...form.weekdays, d].sort();
    if (next.length > 0) setForm({ ...form, weekdays: next });
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title={`${domain} — Otomasyon & Zamanlayıcı`}
        description="Saat dilimi ve çalışma penceresi destekli periyodik tarama kuralları."
        actions={
          <Button variant="primary" size="sm" onClick={() => saveMut.mutate()} disabled={saveMut.isPending}>
            <Save className="h-3.5 w-3.5" /> Kaydet
          </Button>
        }
      />

      <Card className="p-5 space-y-5 max-w-3xl">
        <div className="flex items-center justify-between pb-4 border-b border-border-subtle">
          <Switch
            checked={form.enabled}
            onChange={(enabled) => setForm({ ...form, enabled })}
            label="Otomatik Zamanlayıcıyı Etkinleştir"
          />
          <div className="flex items-center gap-2 text-xs">
            <span className="text-fg-muted">Sonraki:</span>
            <Badge tone={form.enabled ? 'emerald' : 'neutral'}>
              {form.enabled ? formatDateTime(form.next_run) : 'Kapalı'}
            </Badge>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="space-y-1">
            <label className="text-[11px] text-fg-muted">Arama Motoru</label>
            <Select value={form.engine} onChange={(e) => setForm({ ...form, engine: e.target.value })}>
              <option value="google">Google</option>
              <option value="bing">Bing</option>
              <option value="yandex">Yandex</option>
              <option value="duckduckgo">DuckDuckGo</option>
            </Select>
          </div>
          <div className="space-y-1">
            <label className="text-[11px] text-fg-muted">Cihaz</label>
            <Select value={form.device} onChange={(e) => setForm({ ...form, device: e.target.value })}>
              <option value="desktop">Masaüstü</option>
              <option value="mobile">Mobil</option>
              <option value="both">Her İkisi</option>
            </Select>
          </div>
          <div className="space-y-1">
            <label className="text-[11px] text-fg-muted">Saat Dilimi</label>
            <Input value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="space-y-1">
            <label className="text-[11px] text-fg-muted">Mod</label>
            <Select
              value={form.schedule_mode}
              onChange={(e) =>
                setForm({ ...form, schedule_mode: e.target.value as 'interval' | 'fixed_time' })
              }
            >
              <option value="interval">Aralıklı (Saat Bazlı)</option>
              <option value="fixed_time">Sabit Saat</option>
            </Select>
          </div>
          {form.schedule_mode === 'interval' ? (
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Aralık (Saat)</label>
              <Input
                type="number"
                min={1}
                max={8760}
                value={form.interval_hours}
                onChange={(e) => setForm({ ...form, interval_hours: Number(e.target.value) || 24 })}
              />
            </div>
          ) : (
            <div className="space-y-1">
              <label className="text-[11px] text-fg-muted">Çalışma Saati (HH:MM)</label>
              <Input
                type="time"
                value={form.run_time}
                onChange={(e) => setForm({ ...form, run_time: e.target.value })}
              />
            </div>
          )}
        </div>

        <div className="space-y-2">
          <label className="text-[11px] text-fg-muted">Aktif Günler</label>
          <div className="flex flex-wrap gap-1.5">
            {WEEKDAYS.map((day) => {
              const active = form.weekdays.includes(day.id);
              return (
                <button
                  key={day.id}
                  type="button"
                  onClick={() => toggleDay(day.id)}
                  className={cn(
                    'h-8 px-3 rounded-lg border text-xs font-medium cursor-pointer transition-colors',
                    active
                      ? 'border-accent bg-accent-soft text-accent'
                      : 'border-border-subtle bg-bg-canvas text-fg-secondary',
                  )}
                >
                  {day.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="pt-3 border-t border-border-subtle space-y-3">
          <Switch
            checked={form.window_enabled}
            onChange={(window_enabled) => setForm({ ...form, window_enabled })}
            label="İzinli Çalışma Penceresi Kısıtı Kullan"
          />
          {form.window_enabled ? (
            <div className="grid grid-cols-2 gap-3 max-w-xs">
              <div className="space-y-1">
                <label className="text-[11px] text-fg-muted">Başlangıç</label>
                <Input
                  type="time"
                  value={form.window_start}
                  onChange={(e) => setForm({ ...form, window_start: e.target.value })}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] text-fg-muted">Bitiş</label>
                <Input
                  type="time"
                  value={form.window_end}
                  onChange={(e) => setForm({ ...form, window_end: e.target.value })}
                />
              </div>
            </div>
          ) : null}
        </div>

        {form.last_run || form.last_error ? (
          <div className="rounded-lg border border-border-subtle bg-bg-canvas p-3 text-xs space-y-1">
            <div className="text-fg-secondary">
              Son çalışma: <span className="font-mono text-fg-primary">{formatDateTime(form.last_run)}</span>{' '}
              ({form.last_outcome || '—'})
            </div>
            {form.last_error ? <div className="text-rose-400">Hata: {form.last_error}</div> : null}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
