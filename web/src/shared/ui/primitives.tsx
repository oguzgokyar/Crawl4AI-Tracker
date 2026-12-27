import type { ButtonHTMLAttributes, HTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from 'react';
import { X } from 'lucide-react';
import { cn } from '@/shared/lib/cn';

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
type ButtonSize = 'sm' | 'md' | 'icon';

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-white hover:bg-accent-hover shadow-xs border border-transparent',
  secondary: 'bg-bg-surface text-fg-primary border border-border-subtle hover:bg-bg-hover hover:border-border-strong',
  ghost: 'bg-transparent text-fg-secondary hover:text-fg-primary hover:bg-bg-hover border border-transparent',
  danger: 'bg-rose-500/10 text-rose-400 border border-rose-500/30 hover:bg-rose-500/20',
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: 'h-8 px-2.5 text-xs gap-1.5',
  md: 'h-9 px-3.5 text-xs gap-2',
  icon: 'h-8 w-8 p-0 justify-center',
};

export function Button({
  variant = 'secondary',
  size = 'md',
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant; size?: ButtonSize }) {
  return (
    <button
      {...props}
      className={cn(
        'inline-flex items-center justify-center rounded-lg font-medium transition-colors cursor-pointer disabled:opacity-50 disabled:pointer-events-none select-none',
        BUTTON_VARIANTS[variant],
        BUTTON_SIZES[size],
        className,
      )}
    />
  );
}

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      {...props}
      className={cn('rounded-xl bg-bg-surface border border-border-subtle', className)}
    />
  );
}

type BadgeTone = 'neutral' | 'accent' | 'emerald' | 'amber' | 'rose' | 'sky';
const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: 'bg-bg-elevated text-fg-secondary border-border-subtle',
  accent: 'bg-accent-soft text-accent border-accent/25',
  emerald: 'bg-emerald-500/12 text-emerald-400 border-emerald-500/25',
  amber: 'bg-amber-500/12 text-amber-400 border-amber-500/25',
  rose: 'bg-rose-500/12 text-rose-400 border-rose-500/25',
  sky: 'bg-sky-500/12 text-sky-400 border-sky-500/25',
};

export function Badge({
  tone = 'neutral',
  className,
  children,
}: {
  tone?: BadgeTone;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium leading-tight tabular-nums',
        BADGE_TONES[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Input({ className, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      {...props}
      className={cn(
        'h-9 w-full rounded-lg bg-bg-canvas border border-border-subtle px-3 text-xs text-fg-primary placeholder:text-fg-muted focus:outline-none focus:border-accent transition-colors',
        className,
      )}
    />
  );
}

export function Textarea({ className, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={cn(
        'w-full rounded-lg bg-bg-canvas border border-border-subtle p-3 text-xs text-fg-primary placeholder:text-fg-muted focus:outline-none focus:border-accent transition-colors resize-y',
        className,
      )}
    />
  );
}

export function Select({ className, ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      {...props}
      className={cn(
        'h-9 w-full rounded-lg bg-bg-canvas border border-border-subtle px-2.5 text-xs text-fg-primary focus:outline-none focus:border-accent transition-colors cursor-pointer',
        className,
      )}
    />
  );
}

export function Switch({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label?: string;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="inline-flex items-center gap-2.5 cursor-pointer select-none"
    >
      <span
        className={cn(
          'relative inline-flex h-5 w-9 shrink-0 rounded-full transition-colors border',
          checked ? 'bg-accent border-accent' : 'bg-bg-elevated border-border-strong',
        )}
      >
        <span
          className={cn(
            'pointer-events-none inline-block h-4 w-4 rounded-full bg-white shadow-xs transition-transform translate-y-[1px]',
            checked ? 'translate-x-4' : 'translate-x-0.5',
          )}
        />
      </span>
      {label ? <span className="text-xs font-medium text-fg-primary">{label}</span> : null}
    </button>
  );
}

export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  widthClass = 'max-w-xl',
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  widthClass?: string;
  children: ReactNode;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-black/60 backdrop-blur-[2px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={cn(
          'relative z-10 flex h-full w-full flex-col bg-bg-surface border-l border-border-subtle shadow-2xl',
          widthClass,
        )}
      >
        <div className="flex items-center justify-between border-b border-border-subtle px-5 py-4">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold text-fg-primary truncate">{title}</h2>
            {subtitle ? <p className="text-xs text-fg-muted truncate mt-0.5">{subtitle}</p> : null}
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Kapat">
            <X className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between pb-4 border-b border-border-subtle">
      <div className="min-w-0">
        <h1 className="text-base font-semibold tracking-tight text-fg-primary">{title}</h1>
        {description ? <p className="text-xs text-fg-muted mt-0.5">{description}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2 shrink-0 flex-wrap">{actions}</div> : null}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-bg-surface/40 px-6 py-12 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-bg-elevated text-fg-muted">
        {icon}
      </div>
      <h3 className="text-sm font-medium text-fg-primary">{title}</h3>
      <p className="mt-1 max-w-sm text-xs text-fg-muted">{description}</p>
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-lg bg-bg-elevated', className)} />;
}
