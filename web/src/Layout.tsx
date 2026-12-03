import { motion } from 'motion/react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useEffect, useState, type ReactNode } from 'react'
import { api } from './api'
import { usePalette } from './CommandPalette'
import { ROLES, useRole, type GuideStep, type RoleId } from './role'
import { cx } from './ui'

/** The logo: the nine-stage pipeline as a V of check dots, the last one lit blue when a vendor is approved.
 *  Below about 20px the five dots blur, so small uses get a three-dot version (the same one as the favicon). */
export function Mark({ className, compact }: { className?: string; compact?: boolean }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      {compact ? (
        <>
          <rect width="32" height="32" rx="8" fill="#171717" />
          <path d="M8.5 10 L16 22.5 L23.5 10" stroke="#ffffff" strokeOpacity=".4" strokeWidth="2.4" fill="none" strokeLinejoin="round" />
          <circle cx="8.5" cy="10" r="3.4" fill="#fff" />
          <circle cx="16" cy="22.5" r="3.4" fill="#fff" />
          <circle cx="23.5" cy="10" r="4" fill="#3d84ff" />
        </>
      ) : (
        <>
          <rect width="32" height="32" rx="8" fill="#171717" />
          <path d="M8 9.5 L16 23 L24 9.5" stroke="#ffffff" strokeOpacity=".28" strokeWidth="1.4" fill="none" strokeLinejoin="round" />
          <circle cx="8" cy="9.5" r="2.3" fill="#fff" />
          <circle cx="12" cy="16.25" r="2.3" fill="#fff" />
          <circle cx="16" cy="23" r="2.3" fill="#fff" />
          <circle cx="20" cy="16.25" r="2.3" fill="#fff" />
          <circle cx="24" cy="9.5" r="3" fill="#3d84ff" />
        </>
      )}
    </svg>
  )
}

/* Small line icons for the sidebar, one per page. */
const ICON: Record<string, ReactNode> = {
  '/': <path d="M3 8.5L8 4l5 4.5M4.5 7.5V13h7V7.5" />,
  '/overview': (
    <>
      <rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1" />
      <rect x="9" y="2.5" width="4.5" height="4.5" rx="1" />
      <rect x="2.5" y="9" width="4.5" height="4.5" rx="1" />
      <rect x="9" y="9" width="4.5" height="4.5" rx="1" />
    </>
  ),
  '/new': (
    <>
      <circle cx="8" cy="8" r="5.5" />
      <path d="M7 5.8l3 2.2-3 2.2z" fill="currentColor" />
    </>
  ),
  '/review': (
    <>
      <path d="M2.5 9.5h3l1 2h3l1-2h3" />
      <path d="M2.5 9.5l1.5-6h8l1.5 6v3.5h-11z" />
    </>
  ),
  '/vendors': (
    <>
      <circle cx="6" cy="5.5" r="2.3" />
      <path d="M2 13c.4-2.4 2-3.6 4-3.6s3.6 1.2 4 3.6" />
      <path d="M10.5 3.5a2.2 2.2 0 010 4.2M12 9.6c1.1.5 1.8 1.6 2 3.4" />
    </>
  ),
  '/insights': <path d="M2.5 13.5h11M4.5 11V8M8 11V4.5M11.5 11V6.5" />,
  '/accuracy': (
    <>
      <circle cx="8" cy="8" r="5.5" />
      <circle cx="8" cy="8" r="2.5" />
      <circle cx="8" cy="8" r="0.6" fill="currentColor" />
    </>
  ),
}

export function NavIcon({ to }: { to: string }) {
  return (
    <svg viewBox="0 0 16 16" className="h-4 w-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round">
      {ICON[to]}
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
  useEffect(() => {
    if (!open) return
    const close = () => setOpen(false)
    window.addEventListener('click', close)
    return () => window.removeEventListener('click', close)
  }, [open])
  return (
    <div className="relative" onClick={(e) => e.stopPropagation()}>
      <button
        onClick={() => setOpen(!open)}
        className={cx(
          'flex w-full items-center gap-2.5 rounded-lg border border-line bg-raised text-left transition-colors hover:border-line-2',
          compact ? 'px-2.5 py-1.5' : 'px-2.5 py-2',
        )}
      >
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[10px] text-paper">{role.initials}</span>
        <span className="min-w-0 flex-1">
          <span className="mono-label block !text-[10px]">Viewing as</span>
          <span className="block truncate text-[13px] leading-snug font-medium">{role.label}</span>
        </span>
        <svg viewBox="0 0 16 16" className={cx('h-3.5 w-3.5 shrink-0 text-ink-3 transition-transform', open && 'rotate-180')} fill="none" stroke="currentColor" strokeWidth="1.6">
          <path d="M4 6l4 4 4-4" />
        </svg>
      </button>
      {open && (
        <motion.div
          initial={{ opacity: 0, y: compact ? -6 : 6 }}
          animate={{ opacity: 1, y: 0 }}
          className={cx('absolute z-40 w-72 rounded-xl border border-line bg-raised p-1.5 shadow-xl', compact ? 'top-full right-0 mt-2' : 'bottom-full left-0 mb-2')}
        >
          <div className="flex items-center justify-between px-2.5 pt-1.5 pb-2">
            <span className="mono-label !text-[10px]">Switch view</span>
            <span className="rounded-full bg-accent-soft px-1.5 font-mono text-[9px] tracking-wider text-accent uppercase">For judges</span>
          </div>
          {Object.values(ROLES).map((r) => (
            <button
              key={r.id}
              onClick={() => pick(r.id)}
              className={cx('flex w-full items-start gap-3 rounded-lg px-2.5 py-2 text-left hover:bg-bone', r.id === role.id && 'bg-bone')}
            >
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[10px] text-paper">{r.initials}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium">{r.label}</span>
                <span className="block text-xs leading-snug text-ink-3">{r.person}</span>
              </span>
              {r.id === role.id && <span className="mt-1 text-xs text-accent">✓</span>}
            </button>
          ))}
        </motion.div>
      )}
    </div>
  )
}

/** Guide strip: each step is a button that takes you to exactly where it happens. */
function GuideStrip() {
  const { role, setRole } = useRole()
  const nav = useNavigate()
  const key = `vetted.guide.${role.id}`
  const [, rerender] = useState(0)
  const hidden = localStorage.getItem(key) === 'hidden'
  const setHidden = (h: boolean) => {
    if (h) localStorage.setItem(key, 'hidden')
    else localStorage.removeItem(key)
    rerender((n) => n + 1)
  }
  const [busy, setBusy] = useState<number | null>(null)
  const go = async (g: GuideStep, i: number) => {
    if (g.run) {
      setBusy(i)
      setRole('analyst')
      const r = await api.run(g.run)
      setBusy(null)
      nav(`/cases/${r.case_id}?run=${r.run_id}`)
    } else if (g.to) nav(g.to)
  }
  if (hidden)
    return (
      <button
        onClick={() => setHidden(false)}
        className="absolute top-3 right-6 z-10 rounded-full border border-line bg-raised px-2.5 py-1 font-mono text-[10px] text-ink-3 hover:text-ink"
      >
        Show guide
      </button>
    )
  return (
    <div className="border-b border-accent/15 bg-accent-soft/50 px-10 py-3">
      <div className="mb-2 flex items-center gap-3">
        <span className="mono-label !text-accent">Guide · {role.label}</span>
        <span className="truncate text-[13px] text-ink-2">{role.blurb}</span>
        <button
          onClick={() => setHidden(true)}
          className="ml-auto shrink-0 text-xs text-ink-3 hover:text-ink"
        >
          Hide
        </button>
      </div>
      <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${Math.max(2, role.guide.length)}, minmax(0, 1fr))` }}>
        {role.guide.map((g, i) => {
          const actionable = !!(g.run || g.to)
          return (
            <button
              key={i}
              disabled={!actionable || busy !== null}
              onClick={() => go(g, i)}
              className={cx(
                'group flex items-start gap-2 rounded-lg border border-accent/15 bg-raised/80 px-3 py-2 text-left text-[12.5px] leading-snug text-ink-2 transition-all',
                actionable && 'hover:-translate-y-px hover:border-accent/50 hover:text-ink hover:shadow-sm',
              )}
            >
              <span className="mt-px flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-accent font-mono text-[9px] text-white">{i + 1}</span>
              <span className="flex-1">{g.t}</span>
              {actionable && (
                <span className="mt-px shrink-0 font-medium text-accent transition-transform group-hover:translate-x-0.5">
                  {busy === i ? '…' : g.run ? 'Run →' : 'Open →'}
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}

export default function Layout() {
  const { role } = useRole()
  const { open } = usePalette()
  const [waiting, setWaiting] = useState(0)
  const [buyer, setBuyer] = useState('')
  const [db, setDb] = useState('')
  const nav = useNavigate()
  const loc = useLocation()
  useEffect(() => {
    api.meta().then((m) => {
      setBuyer(m.buyer)
      setDb(m.database)
    })
    const tick = () => api.metrics().then((m) => setWaiting(m.awaiting.owner + m.awaiting.checker))
    tick()
    const t = setInterval(tick, 4000)
    return () => clearInterval(t)
  }, [role.id])
  // The vendor view is an outside supplier: it never sees internal pages, even from a pasted link.
  if (role.id === 'vendor') return <Navigate to="/portal" replace />
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-[248px] shrink-0 flex-col border-r border-line bg-paper px-4 py-5">
        <button onClick={() => nav('/')} className="mb-6 flex items-center gap-2.5 px-2 text-left" title="Back to the home page">
          <Mark className="h-7 w-7" />
          <div>
            <div className="text-[15px] leading-tight font-semibold tracking-tight">Vetted</div>
            <div className="text-[11px] leading-tight text-ink-3">Vendor onboarding</div>
          </div>
        </button>

        <button
          onClick={open}
          className="mb-6 flex items-center gap-2 rounded-lg border border-line bg-raised px-2.5 py-2 text-left text-[13px] text-ink-3 transition-colors hover:border-line-2 hover:text-ink-2"
        >
          <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.6">
            <circle cx="7" cy="7" r="4.5" />
            <path d="M10.5 10.5L14 14" strokeLinecap="round" />
          </svg>
          <span className="flex-1">Jump to…</span>
          <kbd className="rounded border border-line bg-bone px-1.5 font-mono text-[10px]">⌘K</kbd>
        </button>

        <div className="mono-label mb-2 px-2">{role.label}</div>
        <nav className="flex flex-col gap-0.5">
          {role.nav.map((n) => (
            <NavLink
              key={n.to}
              to={n.to}
              className={({ isActive }) =>
                cx(
                  'flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm transition-colors',
                  isActive ? 'bg-bone font-medium text-ink' : 'text-ink-2 hover:bg-bone/70',
                )
              }
            >
              <NavIcon to={n.to} />
              <span className="flex-1">{n.label}</span>
              {n.badge === 'review' && waiting > 0 && <span className="rounded-full bg-ink px-1.5 py-px font-mono text-[10px] text-paper">{waiting}</span>}
            </NavLink>
          ))}
          <NavLink to="/" className="mt-1 flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm text-ink-3 transition-colors hover:bg-bone/70 hover:text-ink-2">
            <NavIcon to="/" />
            Home
          </NavLink>
        </nav>

        <div className="mt-auto space-y-3">
          <div className="rounded-lg border border-line bg-bone/60 p-3">
            <div className="mono-label mb-1">Buyer</div>
            <div className="text-sm font-medium">{buyer || '…'}</div>
            <div className="mt-1.5 text-[11px] leading-snug text-ink-3">
              Registries are mocked over generated test data{db ? `, stored in ${db}` : ''}.
            </div>
          </div>
          <div>
            <div className="mb-1.5 flex items-center justify-between px-1">
              <span className="mono-label !text-[10px]">Demo view</span>
              <span className="rounded-full bg-accent-soft px-1.5 font-mono text-[9px] tracking-wider text-accent uppercase">For judges</span>
            </div>
            <RoleSwitcher />
          </div>
        </div>
      </aside>
      <main className="relative min-w-0 flex-1">
        <GuideStrip />
        <motion.div key={loc.pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: 'easeOut' }}>
          <Outlet />
        </motion.div>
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
