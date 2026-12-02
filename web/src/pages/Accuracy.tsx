import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type EvalCase, type EvalStatus } from '../api'
import { PageHeader } from '../Layout'
import { REASONS, ago } from '../labels'
import { Button, Card, Kpi, Label, Spinner, StatusPill, cx } from '../ui'

const STATUSES = ['approved', 'pending', 'rejected'] as const
const FILTERS = [
  { k: 'all', label: 'All', f: () => true },
  { k: 'designed', label: 'Designed edge cases', f: (c: EvalCase) => c.kind === 'designed' },
  { k: 'routine', label: 'Routine', f: (c: EvalCase) => c.kind === 'routine' },
  { k: 'miss', label: 'Differences', f: (c: EvalCase) => !c.match },
] as const

const label = (code: string) => REASONS[code] ?? code
const caseName = (c: EvalCase) => (c.version > 1 ? `${c.case} v${c.version}` : c.case)

export default function Accuracy() {
  const [s, setS] = useState<EvalStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [filter, setFilter] = useState<(typeof FILTERS)[number]['k']>('all')
  const [known, setKnown] = useState<Set<string>>(new Set())
  const nav = useNavigate()
  const running = s?.state === 'running'

  useEffect(() => {
    api.cases().then((cs) => setKnown(new Set(cs.map((c) => c.id))))
  }, [])
  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    const load = () =>
      api
        .evaluation()
        .then((x) => {
          if (stop) return
          setS(x)
          if (x.state === 'running' || x.state === 'idle') timer = setTimeout(load, 700)
        })
        .catch((e) => setErr(e.message))
    load()
    return () => {
      stop = true
      clearTimeout(timer)
    }
  }, [running])

  const r = s?.result
  const byId = useMemo(() => Object.fromEntries((r?.cases ?? []).map((c) => [c.submission_id, c])), [r])
  const rows = (r?.cases ?? []).filter(FILTERS.find((x) => x.k === filter)!.f)
  const letThrough = (r?.basic_false_approvals ?? []).map((id) => byId[id]).filter(Boolean)
  const open = (c: EvalCase) => known.has(c.case) && nav(`/cases/${c.case}`)

  return (
    <div>
      <PageHeader eyebrow="Accuracy · measured, not claimed" title="Does it decide like the answer key?">
        {running ? (
          <span className="flex items-center gap-2 text-sm text-ink-3">
            <Spinner /> Running {s.done}/{s.total || '…'}
          </span>
        ) : (
          <Button variant="secondary" onClick={() => api.runEvaluation().then(setS)}>
            Run again
          </Button>
        )}
      </PageHeader>
      <div className="space-y-10 px-10 py-8">
        {err && <Card className="p-5 text-sm text-bad">{err}</Card>}
        {s?.state === 'error' && <Card className="p-5 text-sm text-bad">The evaluation stopped: {s.error}</Card>}
        <p className="max-w-3xl text-[17px] leading-relaxed text-ink-2">
          Every submission in the dataset goes through the same rules as a live run, and the result is compared with the answer key, which was
          written when each case was designed. It runs on the dataset’s own vendor master, so nothing done in this demo can move a result.
        </p>

        {!r ? (
          <Card className="flex items-center gap-3 p-6 text-sm text-ink-3">
            <Spinner /> Running every submission through the rules…
          </Card>
        ) : (
          <>
            <Card className="grid grid-cols-4 overflow-hidden">
              <Kpi label="Match the answer key" value={`${r.matched}/${r.total}`} sub="same status and same reason" />
              <Kpi label="Wrongly approved" value={r.false_approvals.length} sub={`of ${r.should_stop} that must not be approved`} />
              <Kpi label="Wrongly held up" value={r.false_stops.length} sub={`of ${r.total - r.should_stop} clean vendors`} />
              <Kpi
                label="A basic check would approve"
                accent
                value={`${r.basic_false_approvals.length} of ${r.should_stop}`}
                sub="risky submissions: fields, documents and ID formats only"
              />
            </Card>

            <section>
              <div className="mb-3 flex items-baseline justify-between">
                <h2 className="text-lg font-medium tracking-tight">What a basic check would let through</h2>
                <Label>{letThrough.length} submissions</Label>
              </div>
              <p className="mb-4 max-w-3xl text-sm leading-relaxed text-ink-2">
                The basic check is what many onboarding forms stop at: required fields filled in, required documents attached, and the PAN, GSTIN
                (with its check digit) and IFSC in the right format. Every one of these passes it. Each was stopped here by a check against a registry,
                the documents, the bank or the vendor master.
              </p>
              <Card className="overflow-hidden">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-line text-left">
                      <th className="px-5 py-2.5"><Label>Case</Label></th>
                      <th className="px-3 py-2.5"><Label>Vendor</Label></th>
                      <th className="px-3 py-2.5"><Label>What Vetted found</Label></th>
                      <th className="px-5 py-2.5 text-right"><Label>Vetted</Label></th>
                    </tr>
                  </thead>
                  <tbody>
                    {letThrough.map((c) => (
                      <tr
                        key={c.submission_id}
                        onClick={() => open(c)}
                        className={cx('border-b border-line last:border-0', known.has(c.case) && 'cursor-pointer hover:bg-bone/60')}
                      >
                        <td className="px-5 py-2.5 font-mono text-xs whitespace-nowrap">{caseName(c)}</td>
                        <td className="max-w-[300px] truncate px-3 py-2.5">{c.vendor}</td>
                        <td className="px-3 py-2.5 text-ink-2">{label(c.actual.reason)}</td>
                        <td className="px-5 py-2.5 text-right">
                          <StatusPill status={c.actual.status} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </section>

            <section>
              <div className="mb-3 flex items-baseline justify-between">
                <h2 className="text-lg font-medium tracking-tight">Answer key against Vetted</h2>
                <Label>{r.status_matched} of {r.total} on the diagonal</Label>
              </div>
              <Card className="overflow-hidden">
                <table className="w-full text-sm tabular-nums">
                  <thead>
                    <tr className="border-b border-line">
                      <th className="px-5 py-2.5 text-left"><Label>Answer key says ↓ · Vetted decided →</Label></th>
                      {STATUSES.map((a) => (
                        <th key={a} className="px-5 py-2.5 text-right"><Label>{a}</Label></th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {STATUSES.map((e) => (
                      <tr key={e} className="border-b border-line last:border-0">
                        <td className="px-5 py-2.5 capitalize">{e}</td>
                        {STATUSES.map((a) => {
                          const n = r.confusion[e]?.[a] ?? 0
                          return (
                            <td key={a} className={cx('px-5 py-2.5 text-right', e === a ? 'font-medium' : n ? 'font-medium text-bad' : 'text-ink-4')}>
                              {n}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </section>

            <section>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-medium tracking-tight">Every submission</h2>
                <div className="flex gap-1 rounded-md bg-bone p-0.5">
                  {FILTERS.map((f) => (
                    <button
                      key={f.k}
                      onClick={() => setFilter(f.k)}
                      className={cx('rounded px-2.5 py-1 text-xs', filter === f.k ? 'bg-raised font-medium shadow-sm' : 'text-ink-3')}
                    >
                      {f.label} · {(r.cases ?? []).filter(f.f).length}
                    </button>
                  ))}
                </div>
              </div>
              <Card className="overflow-hidden">
                {rows.length === 0 ? (
                  <div className="px-5 py-6 text-sm text-ink-3">No differences: every decision matches the answer key.</div>
                ) : (
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-line text-left">
                        <th className="px-5 py-2.5"><Label>Case</Label></th>
                        <th className="px-3 py-2.5"><Label>Vendor</Label></th>
                        <th className="px-3 py-2.5"><Label>Answer key</Label></th>
                        <th className="px-3 py-2.5"><Label>Vetted</Label></th>
                        <th className="px-5 py-2.5 text-right"><Label>Basic check</Label></th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.map((c) => (
                        <tr
                          key={c.submission_id}
                          onClick={() => open(c)}
                          className={cx('border-b border-line last:border-0', known.has(c.case) && 'cursor-pointer hover:bg-bone/60')}
                        >
                          <td className="px-5 py-2 font-mono text-xs whitespace-nowrap">{caseName(c)}</td>
                          <td className="max-w-[260px] truncate px-3 py-2">{c.vendor}</td>
                          <td className="px-3 py-2 text-ink-2">
                            <span className="capitalize">{c.expected.status}</span> · {label(c.expected.reason)}
                          </td>
                          <td className={cx('px-3 py-2', c.match ? 'text-good' : 'font-medium text-bad')}>
                            {c.match ? '✓ Same' : `${c.actual.status} · ${label(c.actual.reason)}`}
                          </td>
                          <td className={cx('px-5 py-2 text-right text-xs', c.basic === 'approved' && c.expected.status !== 'approved' ? 'text-bad' : 'text-ink-3')}>
                            {c.basic === 'approved' ? 'would approve' : 'would ask for more'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </Card>
              <p className="mt-3 text-xs text-ink-3">
                Computed {ago(r.computed_at)} in {(r.duration_ms / 1000).toFixed(1)} s, with the policy date {r.policy_today}. The answer key and every
                submission are synthetic; this measures the rules against the cases they were built for, not accuracy on real-world documents.
              </p>
            </section>
          </>
        )}
      </div>
    </div>
  )
}
