import { AnimatePresence, motion } from 'motion/react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type CaseRow } from './api'
import { REASONS } from './labels'
import { ROLES, useRole, type RoleId } from './role'
import { StatusPill, cx } from './ui'

type Item = { id: string; group: string; label: string; hint?: string; right?: ReactNode; run: () => void | Promise<void> }

const Ctx = createContext<{ open: () => void }>({ open: () => {} })
export const usePalette = () => useContext(Ctx)

const PAGES: { to: string; label: string; hint: string; role: RoleId }[] = [
  { to: '/overview', label: 'Overview', hint: 'Every case and its status', role: 'analyst' },
  { to: '/new', label: 'New run', hint: 'Run a demo vendor live', role: 'analyst' },
  { to: '/review', label: 'Review queue', hint: 'Cases waiting for a person', role: 'analyst' },
  { to: '/vendors', label: 'Vendor master', hint: 'Halcyon’s supplier list', role: 'analyst' },
  { to: '/insights', label: 'Insights', hint: 'Outcomes, risk caught, hours saved', role: 'exec' },
  { to: '/accuracy', label: 'Accuracy', hint: 'Every decision against the answer key', role: 'analyst' },
  { to: '/portal', label: 'Supplier portal', hint: 'What vendors see', role: 'vendor' },
  { to: '/apply', label: 'Apply as a new vendor', hint: 'The vendor’s form, with test companies', role: 'vendor' },
  { to: '/', label: 'Home', hint: 'The landing page', role: 'analyst' },
]

/** ⌘K anywhere: jump to a page, a case or a role, or run a demo vendor. */
export function PaletteProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(0)
  const [cases, setCases] = useState<CaseRow[]>([])
  const nav = useNavigate()
  const { role, setRole } = useRole()
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLDivElement>(null)
  // opening always starts from an empty search with the first item selected
  const show = useCallback((on: boolean) => {
    if (on) {
      setQ('')
      setSel(0)
    }
    setOpen(on)
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        show(!open)
      } else if (e.key === '/' && !open && !(e.target as HTMLElement)?.closest('input,textarea')) {
        e.preventDefault()
        show(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, show])

  useEffect(() => {
    if (!open) return
    if (role.id !== 'vendor') api.cases().then(setCases) // case search is internal; the vendor view gets pages only
    setTimeout(() => input.current?.focus(), 20)
  }, [open, role.id])

  const items = useMemo<Item[]>(() => {
    const go = (to: string, as?: RoleId) => () => {
      if (as && as !== role.id && (to === '/insights' || to === '/portal' || to === '/apply')) setRole(as)
      nav(to)
    }
    const out: Item[] = [
      ...PAGES.map((p) => ({ id: 'p' + p.to, group: 'Go to', label: p.label, hint: p.hint, run: go(p.to, p.role) })),
      ...cases.map((c) => ({
        id: 'c' + c.id,
        group: 'Cases',
        label: c.vendor_name,
        hint: `${c.id} · ${REASONS[c.primary_reason ?? ''] ?? c.primary_reason ?? ''}`,
        right: <StatusPill status={c.status} lane={c.lane} />,
        run: () => {
          if (role.id === 'vendor' || role.id === 'exec') setRole('analyst')
          nav(`/cases/${c.id}`)
        },
      })),
      ...['V01', 'V03', 'V04', 'V06', 'V07'].map((k) => ({
        id: 'r' + k,
        group: 'Run live',
        label: `Run ${k} live`,
        hint: 'Watch the 9 stages fill in',
        run: async () => {
          setRole('analyst')
          const r = await api.run(k)
          nav(`/cases/${r.case_id}?run=${r.run_id}`)
        },
      })),
      ...(Object.keys(ROLES) as RoleId[]).map((id) => ({
        id: 'v' + id,
        group: 'View as (for judges)',
        label: ROLES[id].label,
        hint: ROLES[id].person,
        right: id === role.id ? <span className="text-[11px] text-ink-4">current</span> : undefined,
        run: () => {
          setRole(id)
          nav(ROLES[id].home)
        },
      })),
    ]
    const t = q.trim().toLowerCase()
    if (!t) {
      let shown = 0
      return out.filter((i) => i.group !== 'Cases' || shown++ < 5)
    }
    return out.filter((i) => (i.label + ' ' + (i.hint ?? '') + ' ' + i.group).toLowerCase().includes(t))
  }, [cases, q, role.id, nav, setRole])

  useEffect(() => {
    list.current?.querySelector(`[data-i="${sel}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [sel])

  const choose = (i: Item | undefined) => {
    if (!i) return
    setOpen(false)
    i.run()
  }

  let last = ''
  return (
    <Ctx.Provider value={{ open: () => show(true) }}>
      {children}
      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="fixed inset-0 z-[100] flex items-start justify-center bg-ink/20 px-4 pt-[14vh] backdrop-blur-[2px]"
            onMouseDown={() => setOpen(false)}
          >
            <motion.div
              initial={{ opacity: 0, y: -8, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: -8, scale: 0.98 }}
              transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
              onMouseDown={(e) => e.stopPropagation()}
              className="w-full max-w-xl overflow-hidden rounded-xl border border-line bg-raised shadow-[0_30px_80px_-20px_rgba(0,0,0,0.35)]"
            >
              <div className="flex items-center gap-3 border-b border-line px-4">
                <svg viewBox="0 0 16 16" className="h-4 w-4 text-ink-4" fill="none" stroke="currentColor" strokeWidth="1.6">
                  <circle cx="7" cy="7" r="4.5" />
                  <path d="M10.5 10.5L14 14" strokeLinecap="round" />
                </svg>
                <input
                  ref={input}
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value)
                    setSel(0)
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowDown') {
                      e.preventDefault()
                      setSel((s) => Math.min(items.length - 1, s + 1))
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault()
                      setSel((s) => Math.max(0, s - 1))
                    } else if (e.key === 'Enter') choose(items[sel])
                    else if (e.key === 'Escape') setOpen(false)
                  }}
                  placeholder="Jump to a page, a vendor or a view…"
                  className="h-12 flex-1 bg-transparent text-[15px] outline-none placeholder:text-ink-4"
                />
                <kbd className="rounded border border-line px-1.5 py-0.5 font-mono text-[10px] text-ink-4">esc</kbd>
              </div>
              <div ref={list} className="max-h-[52vh] overflow-y-auto p-1.5">
                {items.length === 0 && <div className="px-3 py-6 text-center text-sm text-ink-3">Nothing matches “{q}”.</div>}
                {items.map((it, n) => {
                  const head = it.group !== last
                  last = it.group
                  return (
                    <div key={it.id}>
                      {head && <div className="mono-label px-3 pt-3 pb-1.5 !text-[10px]">{it.group}</div>}
                      <button
                        data-i={n}
                        onMouseMove={() => setSel(n)}
                        onClick={() => choose(it)}
                        className={cx('flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left', n === sel ? 'bg-bone' : '')}
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[14px]">{it.label}</span>
                          {it.hint && <span className="block truncate text-[12px] text-ink-3">{it.hint}</span>}
                        </span>
                        {it.right}
                        {n === sel && <span className="font-mono text-[11px] text-ink-4">↵</span>}
                      </button>
                    </div>
                  )
                })}
              </div>
              <div className="flex items-center gap-4 border-t border-line bg-bone/50 px-4 py-2 font-mono text-[10px] text-ink-4">
                <span>↑↓ move</span>
                <span>↵ open</span>
                <span className="ml-auto">⌘K or / anywhere</span>
              </div>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </Ctx.Provider>
  )
}
