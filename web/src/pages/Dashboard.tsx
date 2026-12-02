import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type CaseRow, type Metrics, type Sample } from '../api'
import { PageHeader } from '../Layout'
import { REASONS, ago, nextStep } from '../labels'
import { Button, Card, Empty, Kpi, Label, StatusPill, cx } from '../ui'
import { useRole } from '../role'

const FILTERS = ['all', 'approved', 'pending', 'rejected'] as const

export default function Dashboard() {
  const [m, setM] = useState<Metrics | null>(null)
  const [cases, setCases] = useState<CaseRow[]>([])
  const [waiting, setWaiting] = useState<Sample[]>([])
  const [starting, setStarting] = useState(false)
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all')
  const [resetting, setResetting] = useState(false)
  const nav = useNavigate()

  const load = () => {
    api.metrics().then(setM)
    api.cases().then(setCases)
    api.samples().then((s) => setWaiting(s.filter((x) => !x.case)))
  }
  const busy = starting || cases.some((c) => c.status === 'running')
  useEffect(() => {
    load()
    // refresh quickly while runs are landing, slowly otherwise
    const t = setInterval(load, busy ? 1000 : 3000)
    return () => clearInterval(t)
  }, [busy])

  const shown = cases.filter((c) => filter === 'all' || c.status === filter)
  const runAll = async () => {
    setStarting(true)
    await api.runWaiting()
    setWaiting([])
    setTimeout(() => setStarting(false), 4000)
    load()
  }
  const { role } = useRole() // the read-only view gets no buttons it couldn't use (the server refuses them anyway)
  const reset = async () => {
    setResetting(true)
    await api.reset()
    load()
    setResetting(false)
  }

  return (
    <div>
      <PageHeader eyebrow="Overview" title={<>Vendor onboarding, checked end to end.</>}>
        {role.canAct && (
          <>
            <Button variant="ghost" onClick={reset} disabled={resetting}>
              {resetting ? 'Resetting…' : 'Reset demo'}
            </Button>
            <Button onClick={() => nav('/new')}>New run</Button>
          </>
        )}
      </PageHeader>

      <div className="px-10 py-8">
        <p className="mb-6 max-w-2xl text-[15px] leading-relaxed text-ink-2">
          Every submission goes through 9 stages. Code makes the decision; OCR and AI only read documents and write messages. People see
          a case only when it needs them, with one specific question.
        </p>

        <Card className="mb-10 grid grid-cols-5 overflow-hidden">
          <Kpi label="Vendors processed" value={m?.cases ?? '–'} sub={m ? `${m.approved} approved · ${m.pending} pending · ${m.rejected} rejected` : ''} />
          <Kpi label="No human touch" value={m ? `${m.touchless_rate}%` : '–'} sub={m ? `${m.touchless} approved straight through` : ''} />
          <Kpi
            label="Time to decision"
            value={m?.median_seconds != null ? (m.median_seconds < 1 ? '<1 s' : `${m.median_seconds} s`) : '–'}
            sub="median, per vendor"
          />
          <Kpi
            label="Analyst hours saved"
            accent
            value={m ? m.hours_saved : '–'}
            sub={m ? `vs ${m.assumptions.manual_minutes_per_vendor} min manual per vendor` : ''}
          />
          <Kpi
            label="Waiting on"
            value={m ? m.awaiting.vendor + m.awaiting.owner + m.awaiting.checker : '–'}
            sub={m ? `${m.awaiting.vendor} vendor · ${m.awaiting.owner} owner · ${m.awaiting.checker} checker` : ''}
          />
        </Card>

        {waiting.length > 0 && (
          <Card className="mb-6 flex items-center justify-between gap-6 border-accent/30 bg-accent-soft/40 px-5 py-4">
            <div className="min-w-0">
              <div className="text-sm font-medium">
                {waiting.length} {waiting.length === 1 ? 'vendor is' : 'vendors are'} waiting to be run live
              </div>
              <div className="mt-0.5 truncate text-[13px] text-ink-3">
                {waiting.map((w) => w.vendor.replace(/ Private Limited$/, '')).join(' · ')}
              </div>
            </div>
            {role.canAct && (
              <div className="flex shrink-0 gap-2">
                <Button variant="ghost" onClick={() => nav('/new')}>
                  Pick one
                </Button>
                <Button onClick={runAll} disabled={starting}>
                  {starting ? 'Starting…' : `Run all ${waiting.length}`}
                </Button>
              </div>
            )}
          </Card>
        )}

        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <h2 className="text-lg font-medium tracking-tight">Runs</h2>
            <div className="flex gap-1 rounded-md bg-bone p-0.5">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  className={cx('rounded px-2.5 py-1 text-xs capitalize', filter === f ? 'bg-raised font-medium shadow-sm' : 'text-ink-3')}
                >
                  {f}
                </button>
              ))}
            </div>
          </div>
          <Label>{shown.length} cases</Label>
        </div>

        {shown.length === 0 ? (
          <Empty>
            No runs yet. <Link to="/new" className="text-accent underline">Start one</Link>.
          </Empty>
        ) : (
          <Card className="overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-bone/50 text-left">
                  {['Vendor', 'Status', 'Reason', 'Next step', 'Checks', 'Ver.', 'Updated'].map((h) => (
                    <th key={h} className="mono-label px-4 py-2.5 font-normal">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((c) => (
                  <tr key={c.id} onClick={() => nav(`/cases/${c.id}`)} className="cursor-pointer border-b border-line last:border-0 hover:bg-bone/40">
                    <td className="px-4 py-3">
                      <div className="font-medium">{c.vendor_name}</div>
                      <div className="font-mono text-[11px] text-ink-4">
                        {c.submission_id} · {c.request ? `Bank change for ${c.request.vendor_id}` : c.constitution}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <StatusPill status={c.status} lane={c.lane} />
                    </td>
                    <td className="max-w-[260px] px-4 py-3 text-ink-2">
                      {c.primary_reason ? REASONS[c.primary_reason] ?? c.primary_reason : '–'}
                      {c.signals > 0 && <span className="ml-2 rounded bg-warn-soft px-1.5 py-px text-[10px] text-warn">signal</span>}
                    </td>
                    <td className="px-4 py-3 text-ink-2">{nextStep(c)}</td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-3">{c.checks ?? '–'}</td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-3">v{c.current_version}</td>
                    <td className="px-4 py-3 text-xs whitespace-nowrap text-ink-3">{ago(c.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
        {m && (
          <p className="mt-4 text-xs text-ink-4">
            Hours saved = vendors × {m.assumptions.manual_minutes_per_vendor} min of manual checking, minus {m.assumptions.review_minutes} min for each case a
            person reviews and {m.assumptions.confirm_minutes} min per confirmation. These are stated assumptions, not measurements.
          </p>
        )}
      </div>
    </div>
  )
}
