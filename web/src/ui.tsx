import type { ReactNode } from 'react'

export function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(' ')
}

const STATUS: Record<string, { label: string; cls: string; dot: string }> = {
  approved: { label: 'Approved', cls: 'bg-good-soft text-good', dot: 'bg-good' },
  pending: { label: 'Pending', cls: 'bg-warn-soft text-warn', dot: 'bg-warn' },
  rejected: { label: 'Rejected', cls: 'bg-bad-soft text-bad', dot: 'bg-bad' },
  running: { label: 'Running', cls: 'bg-accent-soft text-accent', dot: 'bg-accent animate-pulse' },
  error: { label: 'Error', cls: 'bg-bad-soft text-bad', dot: 'bg-bad' },
}

export function StatusPill({ status, lane, size = 'sm' }: { status: string; lane?: string | null; size?: 'sm' | 'lg' }) {
  const s = STATUS[status] ?? STATUS.pending
  const sub = status === 'pending' && lane ? (lane === 'vendor' ? ' · vendor' : ' · internal') : ''
  return (
    <span
      className={cx(
        'inline-flex items-center gap-1.5 rounded-full font-medium whitespace-nowrap',
        size === 'lg' ? 'px-3 py-1 text-sm' : 'px-2 py-0.5 text-xs',
        s.cls,
      )}
    >
      <span className={cx('h-1.5 w-1.5 rounded-full', s.dot)} />
      {s.label}
      {sub && <span className="opacity-70">{sub}</span>}
    </span>
  )
}

export function Label({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('mono-label', className)}>{children}</div>
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx('rounded-lg border border-line bg-raised', className)}>{children}</div>
}

export function Button({
  children,
  onClick,
  variant = 'primary',
  disabled,
  type = 'button',
  className,
}: {
  children: ReactNode
  onClick?: () => void
  variant?: 'primary' | 'secondary' | 'ghost' | 'accent' | 'danger'
  disabled?: boolean
  type?: 'button' | 'submit'
  className?: string
}) {
  const v = {
    primary: 'bg-ink text-paper hover:bg-ink-2',
    accent: 'bg-accent text-white hover:bg-[#0050dd]',
    secondary: 'bg-raised text-ink border border-line-2 hover:border-ink-4',
    ghost: 'text-ink-2 hover:bg-bone',
    danger: 'bg-raised text-bad border border-bad/30 hover:bg-bad-soft',
  }[variant]
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={cx(
        'inline-flex items-center justify-center gap-2 rounded-md px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-40',
        v,
        className,
      )}
    >
      {children}
    </button>
  )
}

export function ResultIcon({ result, running, outcome }: { result: string; running?: boolean; outcome?: string | null }) {
  if (running) return <span className="pulse inline-block h-4 w-4 shrink-0 rounded-full border-2 border-accent bg-accent-soft" />
  const map: Record<string, { c: string; p: ReactNode }> = {
    pass: { c: 'bg-good text-white', p: <path d="M4 8.5l2.5 2.5L12 5.5" /> },
    fail: { c: 'bg-bad text-white', p: <path d="M5 5l6 6M11 5l-6 6" /> },
    warn: { c: 'bg-warn text-white', p: <path d="M8 4.5v4.5M8 11.5v.01" /> },
    skip: { c: 'bg-line-2 text-ink-3', p: <path d="M5 8h6" /> },
    info: { c: 'bg-accent text-white', p: <path d="M8 7.5v4M8 4.5v.01" /> },
  }
  const m = result === 'fail' && outcome && outcome !== 'reject' ? map.warn : map[result] ?? map.info
  return (
    <span className={cx('inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full', m.c)}>
      <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
        {m.p}
      </svg>
    </span>
  )
}

export function Kpi({ label, value, sub, accent }: { label: string; value: ReactNode; sub?: ReactNode; accent?: boolean }) {
  return (
    <div className="flex flex-col gap-2 border-line px-5 py-4 not-last:border-r">
      <Label>{label}</Label>
      <div className={cx('text-[28px] leading-none font-medium tracking-tight tabular-nums', accent && 'text-accent')}>{value}</div>
      {sub && <div className="text-xs text-ink-3">{sub}</div>}
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="dot-grid rounded-lg border border-dashed border-line-2 px-6 py-10 text-center text-sm text-ink-3">{children}</div>
}

export function Spinner() {
  return <span className="inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-line-2 border-t-ink" />
}
