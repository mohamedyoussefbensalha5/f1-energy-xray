import type { ReactNode } from 'react'
import type { Status } from '../api/types'

const STATUS_STYLE: Record<Status, string> = {
  queued: 'bg-slate-500/15 text-slate-300 ring-slate-400/30',
  running: 'bg-sky-500/15 text-sky-300 ring-sky-400/30',
  done: 'bg-emerald-500/15 text-emerald-300 ring-emerald-400/30',
  failed: 'bg-red-500/15 text-red-300 ring-red-400/30',
}

export function StatusPill({ status }: { status: Status }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${STATUS_STYLE[status]}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full bg-current ${status === 'running' ? 'animate-pulse' : ''}`} />
      {status}
    </span>
  )
}

export function Pill({ tone, children }: { tone: 'good' | 'warn' | 'bad' | 'neutral'; children: ReactNode }) {
  const style = {
    good: 'bg-emerald-500/15 text-emerald-300 ring-emerald-400/30',
    warn: 'bg-amber-500/15 text-amber-300 ring-amber-400/30',
    bad: 'bg-red-500/15 text-red-300 ring-red-400/30',
    neutral: 'bg-slate-500/15 text-slate-300 ring-slate-400/30',
  }[tone]
  return <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${style}`}>{children}</span>
}

export function Card({ title, subtitle, children, actions, className = '' }: {
  title?: string
  subtitle?: ReactNode
  children: ReactNode
  actions?: ReactNode
  className?: string
}) {
  return (
    <section className={`card p-5 ${className}`}>
      {(title || actions) && (
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-sm font-semibold tracking-wide text-text">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export function Stat({ label, value, hint, color }: { label: string; value: ReactNode; hint?: ReactNode; color?: string }) {
  return (
    <div className="card px-4 py-3">
      <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">{label}</div>
      <div className="num mt-1 text-2xl font-semibold" style={color ? { color } : undefined}>{value}</div>
      {hint && <div className="num mt-0.5 text-xs text-muted">{hint}</div>}
    </div>
  )
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-sm text-red-200">
      {message}
    </div>
  )
}

export function Loading({ label = 'Loading…' }: { label?: string }) {
  return <p className="animate-pulse text-sm text-muted">{label}</p>
}

export function PageHeader({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return (
    <header className="mb-6">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-accent">{eyebrow}</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight">{title}</h1>
      {children && <div className="mt-2 max-w-3xl text-sm text-muted">{children}</div>}
    </header>
  )
}
