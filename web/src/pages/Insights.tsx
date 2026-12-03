import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type CaseRow, type Metrics } from '../api'
import { PageHeader } from '../Layout'
import { REASONS, ago } from '../labels'
import { Card, Kpi, Label, StatusPill, cx } from '../ui'
import { useRole } from '../role'

const OUTCOME = [
  { key: 'approved', label: 'Approved', cls: 'bg-good' },
  { key: 'pending', label: 'Pending', cls: 'bg-warn' },
  { key: 'rejected', label: 'Rejected', cls: 'bg-bad' },
] as const

export default function Insights() {
  const [m, setM] = useState<Metrics | null>(null)
  const [cases, setCases] = useState<CaseRow[]>([])
  const [vendors, setVendors] = useState<any[]>([])
  const nav = useNavigate()
  const { setRole } = useRole()
  // Insights is the head of procurement's page: arrive in that view. Only on arrival: switching role from here must
  // leave the page (an effect that reset the role whenever it changed trapped people in this view).
  useEffect(() => {
    setRole('exec')
  }, [setRole])
  useEffect(() => {
    const load = () => {
      api.metrics().then(setM)
      api.cases().then(setCases)
      api.vendors().then(setVendors)
    }
    load()
    const t = setInterval(load, 4000)
    return () => clearInterval(t)
  }, [])

  const done = cases.filter((c) => ['approved', 'pending', 'rejected'].includes(c.status))
  const reasons = useMemo(() => {
    const counts: Record<string, number> = {}
    done.filter((c) => c.primary_reason && c.primary_reason !== 'all_checks_pass').forEach((c) => (counts[c.primary_reason!] = (counts[c.primary_reason!] ?? 0) + 1))
    return Object.entries(counts).sort((a, b) => b[1] - a[1])
  }, [done])
  const stopped = Math.max(1, reasons.reduce((t, [, n]) => t + n, 0))
  const caught = done.filter((c) => c.status === 'rejected' || c.lane === 'internal')
  const added = vendors.filter((v) => v.source_case)
  const waits = [
    { k: 'On the vendor', v: m?.awaiting.vendor ?? 0, d: 'Fix link sent, one question per item', st: (c: CaseRow) => c.status === 'pending' && c.lane === 'vendor' },
    { k: 'On an owner', v: m?.awaiting.owner ?? 0, d: 'Procurement, Finance or Compliance has one question to answer', st: (c: CaseRow) => ['awaiting_owner', 'proposed_approve', 'proposed_reject'].includes(c.review_state ?? '') },
    { k: 'On a second person', v: m?.awaiting.checker ?? 0, d: 'Rejections waiting to be confirmed', st: (c: CaseRow) => c.review_state === 'awaiting_checker' },
  ]

  return (
    <div>
      <PageHeader eyebrow="Insights · read only" title="How vendor onboarding is going" />
      <div className="space-y-10 px-10 py-8">
        <p className="max-w-3xl text-[17px] leading-relaxed text-ink-2">
          {m ? (
            <>
              <span className="font-medium text-ink">{m.cases} vendors</span> processed in this demo: {m.approved} approved,{' '}
              {m.touchless} of them without anyone touching the case. <span className="font-medium text-ink">{caught.length} risky submissions</span>{' '}
              were stopped before anyone was paid, and the team saved an estimated <span className="font-medium text-ink">{m.hours_saved} hours</span>.
            </>
          ) : (
            '…'
          )}
        </p>

        <Card className="grid grid-cols-4 overflow-hidden">
          <Kpi label="Vendors processed" value={m?.cases ?? '–'} sub="in this demo, synthetic data" />
          <Kpi label="No human touch" value={m ? `${m.touchless_rate}%` : '–'} sub={m ? `${m.touchless} approved straight through` : ''} />
          <Kpi label="Stopped before payment" value={caught.length} sub="rejected, or held for a person" />
          <Kpi label="Analyst hours saved" accent value={m?.hours_saved ?? '–'} sub={m ? `estimate, vs ${m.assumptions.manual_minutes_per_vendor} min manual` : ''} />
        </Card>

        {/* outcome split: parts of a whole */}
        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-medium tracking-tight">Outcomes</h2>
            <Label>{done.length} cases</Label>
          </div>
          <Card className="p-5">
            <div className="flex h-3 gap-[2px] overflow-hidden rounded-full">
              {OUTCOME.map((o) => {
                const n = m ? (m as any)[o.key] : 0
                return n ? (
                  <div key={o.key} title={`${o.label}: ${n}`} className={cx('h-full first:rounded-l-full last:rounded-r-full', o.cls)} style={{ flexGrow: n }} />
                ) : null
              })}
            </div>
            <div className="mt-4 flex gap-8">
              {OUTCOME.map((o) => (
                <div key={o.key} className="flex items-center gap-2 text-sm">
                  <span className={cx('h-2.5 w-2.5 rounded-sm', o.cls)} />
                  <span className="text-ink-2">{o.label}</span>
                  <span className="font-mono tabular-nums">{m ? (m as any)[o.key] : '–'}</span>
                </div>
              ))}
            </div>
          </Card>
        </section>

        <div className="grid grid-cols-1 gap-8 lg:grid-cols-2">
          {/* reasons ranked */}
          <section>
            <h2 className="mb-3 text-lg font-medium tracking-tight">Why cases stop</h2>
            <Card className="space-y-3 p-5">
              {reasons.length === 0 && <div className="text-sm text-ink-3">No stopped cases yet.</div>}
              {reasons.map(([code, n]) => (
                <div key={code} title={`${REASONS[code] ?? code}: ${n} of ${stopped} stopped cases`}>
                  <div className="mb-1 flex justify-between text-sm">
                    <span className="text-ink-2">{REASONS[code] ?? code}</span>
                    <span className="font-mono text-xs text-ink-3 tabular-nums">
                      <span className="text-ink">{n}</span> of {stopped}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-r bg-bone">
                    <div className="h-full rounded-r bg-ink-2" style={{ width: `${(100 * n) / stopped}%` }} />
                  </div>
                </div>
              ))}
            </Card>
          </section>

          {/* where pending waits */}
          <section>
            <h2 className="mb-3 text-lg font-medium tracking-tight">Where cases are waiting</h2>
            <Card className="divide-y divide-line">
              {waits.map((w) => {
                const oldest = cases.filter(w.st).sort((a, b) => a.updated_at - b.updated_at)[0]
                return (
                  <div key={w.k} className="flex items-center gap-5 px-5 py-4">
                    <div className="w-12 text-[28px] leading-none font-medium tabular-nums">{w.v}</div>
                    <div className="flex-1">
                      <div className="text-sm font-medium">{w.k}</div>
                      <div className="text-xs text-ink-3">{w.d}</div>
                    </div>
                    <div className="text-right text-xs text-ink-3">{oldest ? `oldest ${ago(oldest.updated_at)}` : '–'}</div>
                  </div>
                )
              })}
            </Card>
          </section>
        </div>

        {/* risk caught */}
        <section>
          <h2 className="mb-3 text-lg font-medium tracking-tight">Stopped before payment</h2>
          <Card className="overflow-hidden">
            <table className="w-full text-sm">
              <tbody>
                {caught.map((c) => (
                  <tr key={c.id} onClick={() => nav(`/cases/${c.id}`)} className="cursor-pointer border-b border-line last:border-0 hover:bg-bone/40">
                    <td className="px-5 py-3 font-medium">{c.vendor_name}</td>
                    <td className="px-5 py-3">
                      <StatusPill status={c.status} lane={c.lane} />
                    </td>
                    <td className="px-5 py-3 text-ink-2">{REASONS[c.primary_reason ?? ''] ?? c.primary_reason}</td>
                  </tr>
                ))}
                {caught.length === 0 && (
                  <tr>
                    <td className="px-5 py-4 text-ink-3">Nothing stopped yet. Run V04 or V06 from the analyst view.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </Card>
        </section>

        {/* payment terms compliance */}
        <section>
          <div className="mb-3 flex items-baseline justify-between">
            <h2 className="text-lg font-medium tracking-tight">Vendors set up by Vetted</h2>
            <Label>Micro and small enterprises: 45-day legal cap</Label>
          </div>
          <Card className="overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-bone/50 text-left">
                  {['Vendor ID', 'Vendor', 'MSME', 'Payment terms', 'Bank details'].map((h) => (
                    <th key={h} className="mono-label px-5 py-2.5 font-normal">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {added.map((v) => (
                  <tr key={v.vendor_id} className="border-b border-line last:border-0">
                    <td className="px-5 py-2.5 font-mono text-xs">{v.vendor_id}</td>
                    <td className="px-5 py-2.5">{v.legal_name}</td>
                    <td className="px-5 py-2.5 text-xs">{v.msme_type || '–'}</td>
                    <td className="px-5 py-2.5 font-mono text-xs">
                      {v.payment_terms_days} days{['Micro', 'Small'].includes(v.msme_type) && <span className="ml-2 text-good">✓ within cap</span>}
                    </td>
                    <td className="px-5 py-2.5 text-xs text-ink-3">{v.bank_locked ? 'Locked' : '–'}</td>
                  </tr>
                ))}
                {added.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-5 py-4 text-ink-3">
                      None yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </Card>
          {m && (
            <p className="mt-3 text-xs text-ink-4">
              Hours saved is an estimate: {m.assumptions.manual_minutes_per_vendor} minutes of manual checking per vendor, minus {m.assumptions.review_minutes}{' '}
              minutes for each case a person reviews and {m.assumptions.confirm_minutes} per confirmation. A real rollout would time today’s process first.
            </p>
          )}
        </section>
      </div>
    </div>
  )
}
