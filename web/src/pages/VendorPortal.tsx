import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Mark, RoleSwitcher } from '../Layout'
import { usePalette } from '../CommandPalette'
import { useRole } from '../role'
import { Card, cx } from '../ui'

type Item = {
  case_id: string
  vendor: string
  contact: string
  email: string
  state: 'Approved' | 'Not approved' | 'Action needed' | 'Under review'
  message: { subject: string; body: string; ts: number } | null
  token: string | null
}

const TONE: Record<string, string> = {
  Approved: 'bg-good-soft text-good',
  'Not approved': 'bg-bad-soft text-bad',
  'Action needed': 'bg-accent text-white',
  'Under review': 'bg-bone text-ink-2',
}

export default function VendorPortal() {
  const [items, setItems] = useState<Item[]>([])
  const [sel, setSel] = useState<string | null>(null)
  const nav = useNavigate()
  const { open } = usePalette()
  const { setRole } = useRole()
  // Opening the portal means viewing as the vendor. Only on arrival: switching role from here must leave the portal.
  useEffect(() => {
    setRole('vendor')
  }, [setRole])
  useEffect(() => {
    fetch('/api/vendor-inbox')
      .then((r) => r.json())
      .then((x: Item[]) => {
        const order = ['Action needed', 'Under review', 'Approved', 'Not approved']
        x.sort((a, b) => order.indexOf(a.state) - order.indexOf(b.state))
        setItems(x)
        setSel((s) => s ?? x[0]?.case_id ?? null)
      })
  }, [])
  const cur = items.find((i) => i.case_id === sel)

  return (
    <div className="min-h-screen bg-bone/60">
      <div className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-3.5">
          <div className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[#1f3a5f] text-[12px] font-semibold text-white">HR</span>
            <div className="text-sm font-medium">Halcyon Retail · Supplier portal</div>
          </div>
          <div className="flex items-center gap-3">
            <button onClick={() => nav('/')} className="flex items-center gap-1.5 text-[13px] text-ink-3 hover:text-ink">
              <Mark className="h-4 w-4" compact /> Vetted home
            </button>
            <button onClick={open} className="rounded-md border border-line px-2 py-1 font-mono text-[11px] text-ink-3 hover:text-ink">
              ⌘K
            </button>
            <div className="w-60">
              <RoleSwitcher compact />
            </div>
          </div>
        </div>
      </div>
      <div className="border-b border-accent/15 bg-accent-soft/50">
        <div className="mx-auto max-w-5xl px-6 py-2.5 text-[13px] text-ink-2">
          <span className="mono-label mr-3 !text-accent">Guide · Vendor</span>
          A supplier sees only the emails sent to them and, when something is missing, a link listing exactly what to send. Each row
          below is a different demo vendor’s inbox.
          <button onClick={() => nav('/apply')} className="ml-3 font-medium text-accent underline">
            Apply as a new vendor →
          </button>
        </div>
      </div>
      <div className="mx-auto grid max-w-5xl grid-cols-[300px_minmax(0,1fr)] gap-6 px-6 py-8">
        <div>
          <div className="mono-label mb-2">Demo vendors</div>
          <div className="space-y-1.5">
            {items.map((i) => (
              <button
                key={i.case_id}
                onClick={() => setSel(i.case_id)}
                className={cx(
                  'w-full rounded-md border px-3.5 py-2.5 text-left transition-colors',
                  sel === i.case_id ? 'border-ink bg-raised' : 'border-line bg-raised/60 hover:border-line-2',
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate text-sm font-medium">{i.vendor}</span>
                </div>
                <span className={cx('mt-1.5 inline-block rounded-full px-2 py-0.5 text-[11px] font-medium', TONE[i.state])}>{i.state}</span>
              </button>
            ))}
            {items.length === 0 && <div className="text-sm text-ink-3">No applications yet.</div>}
          </div>
        </div>
        <div>
          {cur && (
            <Card className="overflow-hidden">
              <div className="border-b border-line px-6 py-4">
                <div className="mono-label mb-1">Inbox · {cur.email}</div>
                <div className="text-lg font-medium">{cur.message?.subject ?? 'Your application is with us'}</div>
              </div>
              <div className="px-6 py-5">
                {cur.message ? (
                  <pre className="font-sans text-[14px] leading-relaxed whitespace-pre-wrap text-ink-2">
                    {cur.message.body.split(/(\/fix\/[A-Za-z0-9_-]+)/).map((part, k) =>
                      part.startsWith('/fix/') ? (
                        <button key={k} onClick={() => nav(part)} className="text-accent underline">
                          {window.location.host}
                          {part}
                        </button>
                      ) : (
                        part
                      ),
                    )}
                  </pre>
                ) : (
                  <p className="text-sm text-ink-2">Thanks for applying. Your application is being reviewed and we’ll email you shortly.</p>
                )}
              </div>
              {cur.token && (
                <div className="flex items-center justify-between border-t border-line bg-bone/50 px-6 py-4">
                  <span className="text-sm text-ink-2">Something is needed from you.</span>
                  <button onClick={() => nav(`/fix/${cur.token}`)} className="rounded-md bg-ink px-4 py-2 text-sm font-medium text-paper">
                    Open my link
                  </button>
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  )
}
