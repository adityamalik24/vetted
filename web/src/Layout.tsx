import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { api } from './api'
import { ROLES, useRole, type RoleId } from './role'
import { cx } from './ui'

export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="7" fill="#171717" />
      <path d="M9 16.5l4.5 4.5L23 11.5" stroke="#fdfdfd" strokeWidth="3" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/** "View as" control. Lets a judge step into each person's shoes. */
export function RoleSwitcher({ compact }: { compact?: boolean }) {
  const { role, setRole } = useRole()
  const nav = useNavigate()
  const [open, setOpen] = useState(false)
  const pick = (id: RoleId) => {
    setRole(id)
    setOpen(false)
    nav(ROLES[id].home)
  }
  return (
    <div className="relative">
      <button
        onClick={() => setOpen(!open)}
        className={cx(
          'flex w-full items-center gap-2.5 rounded-md border border-line bg-raised text-left hover:border-line-2',
          compact ? 'px-2.5 py-1.5' : 'px-2.5 py-2',
        )}
      >
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[10px] text-paper">{role.initials}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5">
            <span className="mono-label !text-[10px]">Viewing as</span>
            <span className="rounded-full bg-accent-soft px-1.5 font-mono text-[9px] tracking-wider text-accent uppercase">For judges</span>
          </span>
          <span className="block truncate text-sm font-medium">{role.label}</span>
        </span>
        <svg viewBox="0 0 16 16" className="h-3.5 w-3.5 text-ink-3" fill="none" stroke="currentColor" strokeWidth="1.6">
          <path d="M4 6l4 4 4-4" />
        </svg>
      </button>
      {open && (
        <div className={cx('absolute z-40 w-72 rounded-lg border border-line bg-raised p-1.5 shadow-xl', compact ? 'top-full right-0 mt-2' : 'bottom-full left-0 mb-2')}>
          {Object.values(ROLES).map((r) => (
            <button
              key={r.id}
              onClick={() => pick(r.id)}
              className={cx('flex w-full items-start gap-3 rounded-md px-2.5 py-2 text-left hover:bg-bone', r.id === role.id && 'bg-bone')}
            >
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[10px] text-paper">{r.initials}</span>
              <span>
                <span className="block text-sm font-medium">{r.label}</span>
                <span className="block text-xs leading-snug text-ink-3">{r.person}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function GuideStrip() {
  const { role } = useRole()
  const key = `vetted.guide.${role.id}`
  const [hidden, setHidden] = useState(() => localStorage.getItem(key) === 'hidden')
  useEffect(() => setHidden(localStorage.getItem(key) === 'hidden'), [key])
  if (hidden)
    return (
      <button
        onClick={() => {
          localStorage.removeItem(key)
          setHidden(false)
        }}
        className="absolute top-3 right-6 z-10 rounded-full border border-line bg-raised px-2.5 py-1 font-mono text-[10px] text-ink-3 hover:text-ink"
      >
        Show guide
      </button>
    )
  return (
    <div className="border-b border-accent/15 bg-accent-soft/50 px-10 py-3">
      <div className="flex items-start gap-4">
        <span className="mono-label mt-0.5 shrink-0 !text-accent">Guide · {role.label}</span>
        <div className="min-w-0 flex-1 text-[13px] leading-relaxed text-ink-2">
          <span className="text-ink">{role.blurb}</span>
          <ol className="mt-1 flex flex-wrap gap-x-5 gap-y-0.5">
            {role.guide.map((g, i) => (
              <li key={i}>
                <span className="font-mono text-[11px] text-ink-4">{i + 1}.</span> {g}
              </li>
            ))}
          </ol>
        </div>
        <button
          onClick={() => {
            localStorage.setItem(key, 'hidden')
            setHidden(true)
          }}
          className="shrink-0 text-xs text-ink-3 hover:text-ink"
        >
          Hide
        </button>
      </div>
    </div>
  )
}

export default function Layout() {
  const { role } = useRole()
  const [waiting, setWaiting] = useState(0)
  const [buyer, setBuyer] = useState('')
  const nav = useNavigate()
  useEffect(() => {
    api.meta().then((m) => setBuyer(m.buyer))
    const tick = () =>
      api.metrics().then((m) => setWaiting(role.id === 'lead' ? m.awaiting.checker + m.awaiting.owner : m.awaiting.owner + m.awaiting.checker))
    tick()
    const t = setInterval(tick, 4000)
    return () => clearInterval(t)
  }, [role.id])
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-[240px] shrink-0 flex-col border-r border-line bg-paper px-4 py-5">
        <button onClick={() => nav('/')} className="mb-8 flex items-center gap-2.5 px-2 text-left">
          <Mark className="h-7 w-7" />
          <div>
            <div className="text-[15px] leading-tight font-semibold tracking-tight">Vetted</div>
            <div className="text-[11px] leading-tight text-ink-3">Vendor onboarding</div>
          </div>
        </button>
        <div className="mono-label mb-2 px-2">{role.label}</div>
        <nav className="flex flex-col gap-0.5">
          {role.nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              className={({ isActive }) =>
                cx(
                  'flex items-center justify-between rounded-md px-2 py-1.5 text-sm transition-colors',
                  isActive ? 'bg-bone font-medium text-ink' : 'text-ink-2 hover:bg-bone/70',
                )
              }
            >
              {n.label}
              {n.badge === 'review' && waiting > 0 && (
                <span className="rounded-full bg-ink px-1.5 py-px font-mono text-[10px] text-paper">{waiting}</span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto space-y-3">
          <div className="rounded-md border border-line bg-bone/60 p-3">
            <div className="mono-label mb-1">Buyer</div>
            <div className="text-sm font-medium">{buyer || '…'}</div>
            <div className="mt-1.5 text-[11px] leading-snug text-ink-3">Registries are mocked over generated test data.</div>
          </div>
          <RoleSwitcher />
        </div>
      </aside>
      <main className="relative min-w-0 flex-1">
        <GuideStrip />
        <Outlet />
      </main>
    </div>
  )
}

export function PageHeader({ eyebrow, title, children }: { eyebrow?: string; title: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex items-end justify-between gap-6 border-b border-line px-10 pt-10 pb-6">
      <div>
        {eyebrow && <div className="mono-label mb-2">{eyebrow}</div>}
        <h1 className="text-[28px] leading-tight font-medium tracking-[-0.02em]">{title}</h1>
      </div>
      <div className="flex shrink-0 items-center gap-2">{children}</div>
    </div>
  )
}
