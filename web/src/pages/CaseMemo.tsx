import { useEffect, useState } from 'react'
import { Link, Navigate, useParams } from 'react-router-dom'
import { api, type CaseDetail, type Stage } from '../api'
import { REASONS } from '../labels'
import { useRole } from '../role'
import { Button, StatusPill } from '../ui'

const ACTION: Record<string, string> = {
  propose_approve: 'Proposed approval',
  propose_reject: 'Proposed rejection',
  confirm: 'Confirmed',
  decline: 'Sent back',
}
const PERSON: Record<string, string> = { analyst: 'Procurement analyst', lead: 'Finance lead' }
const when = (ts: number) => new Date(ts * 1000).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

/** One page an auditor can read or file: what was decided, why, which checks ran, and who signed off. */
export default function CaseMemo() {
  const { id = '' } = useParams()
  const { role } = useRole()
  const [d, setD] = useState<CaseDetail | null>(null)
  const [stages, setStages] = useState<Stage[]>([])
  const [err, setErr] = useState<string | null>(null)
  const [generated] = useState(() => Date.now() / 1000)
  const [audit, setAudit] = useState<{ ok: boolean; events: number; broken_at: number | null; last_hash?: string } | null>(null)
  useEffect(() => {
    api.case(id).then(setD).catch((e) => setErr(e.message))
    api.meta().then((m) => setStages(m.stages))
  }, [id])
  // recompute the audit trail's hash chain for the run this memo describes
  const runId = d ? [...d.runs].reverse().find((r) => r.version === d.case.current_version && r.decision)?.id : undefined
  useEffect(() => {
    if (runId) api.verify(runId).then(setAudit).catch(() => undefined)
  }, [runId])

  if (role.id === 'vendor') return <Navigate to="/portal" replace />
  if (err) return <div className="p-10 text-sm text-bad">{err}</div>
  if (!d) return <div className="p-10 text-sm text-ink-3">Loading…</div>

  const c = d.case
  const run = [...d.runs].reverse().find((r) => r.version === c.current_version && r.decision)
  const dec = run?.decision
  const findings = run?.result?.findings ?? []
  const sub = d.versions.find((v) => v.version === c.current_version)?.submission ?? {}
  const msg = [...d.messages].reverse().find((m) => m.version === c.current_version)
  const notPassed = findings.filter((f) => f.result === 'fail' || f.result === 'warn')
  const stage = (n: number) => stages.find((s) => s.n === n)?.name ?? `Stage ${n}`

  return (
    <div className="min-h-screen bg-bone/60 print:bg-white">
      <div className="mx-auto flex max-w-3xl items-center justify-between px-8 pt-6 print:hidden">
        <Link to={`/cases/${id}`} className="mono-label hover:!text-ink">← Back to the case</Link>
        <div className="flex gap-2">
          <a href={api.exportUrl(id)} download>
            <Button variant="secondary">Download case file (JSON)</Button>
          </a>
          <Button onClick={() => window.print()}>Print or save as PDF</Button>
        </div>
      </div>
      <article className="mx-auto my-6 max-w-3xl space-y-7 rounded-lg border border-line bg-paper px-10 py-9 text-[14px] leading-relaxed print:my-0 print:border-0 print:px-0">
        <header className="flex items-start justify-between gap-6 border-b border-line pb-5">
          <div>
            <div className="mono-label mb-1">Halcyon Retail · Vendor onboarding decision memo</div>
            <h1 className="text-[24px] font-medium tracking-tight">{c.vendor_name}</h1>
            <div className="mt-1 text-ink-3">
              Case {c.id} · version {c.current_version}
              {c.request?.type === 'bank_change' ? ` · bank-details change for ${c.request.vendor_id}` : ` · ${c.constitution}`}
            </div>
          </div>
          <StatusPill status={c.status} lane={c.lane} size="lg" />
        </header>

        <section>
          <h2 className="mb-2 text-[15px] font-medium">Decision</h2>
          {dec ? (
            <>
              <p>
                <span className="font-medium">{REASONS[dec.primary_reason] ?? dec.primary_reason}.</span>{' '}
                {dec.primary_reason !== 'all_checks_pass' && dec.headline}
              </p>
              <p className="mt-1 text-ink-2">
                Rules decided <b>{dec.status}</b>
                {c.status !== dec.status && <>; after human review the case is <b>{c.status}</b></>}
                {c.vendor_id && <>. Vendor ID {c.vendor_id}</>}
                {dec.payment_terms_days && c.status === 'approved' && <>, payment terms {dec.payment_terms_days} days{dec.msme_type ? ` (MSME ${dec.msme_type})` : ''}</>}.
              </p>
              {dec.reasons.length > 1 && (
                <ul className="mt-2 list-disc space-y-0.5 pl-5 text-ink-2">
                  {dec.reasons.map((r, i) => (
                    <li key={i}>
                      {REASONS[r.code] ?? r.code}: {r.detail}
                    </li>
                  ))}
                </ul>
              )}
              {dec.status === 'pending' && dec.lane === 'vendor' && (
                <div className="mt-3">
                  <div className="mono-label mb-1">Asked of the vendor</div>
                  <ol className="list-decimal space-y-0.5 pl-5">
                    {dec.vendor_asks.map((a, i) => (
                      <li key={i}>{a.ask}</li>
                    ))}
                  </ol>
                </div>
              )}
              {dec.owner_question && (dec.lane === 'internal' || dec.status === 'rejected') && (
                <p className="mt-3">
                  <span className="mono-label mr-2">Question for {dec.owner ?? 'Compliance'}</span>
                  {dec.owner_question}
                </p>
              )}
            </>
          ) : (
            <p className="text-ink-3">No finished run for this version yet.</p>
          )}
        </section>

        <section>
          <h2 className="mb-2 text-[15px] font-medium">Checks</h2>
          <table className="w-full text-[13px]">
            <thead>
              <tr className="border-b border-line text-left text-ink-3">
                <th className="py-1.5 font-normal">Stage</th>
                <th className="py-1.5 text-right font-normal">Passed</th>
                <th className="py-1.5 text-right font-normal">Not passed</th>
                <th className="py-1.5 text-right font-normal">Not applicable</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {[...new Set(findings.map((f) => f.stage))].map((n) => {
                const fs = findings.filter((f) => f.stage === n)
                return (
                  <tr key={n} className="border-b border-line last:border-0">
                    <td className="py-1.5">
                      {n}. {stage(n)}
                    </td>
                    <td className="py-1.5 text-right">{fs.filter((f) => f.result === 'pass').length}</td>
                    <td className="py-1.5 text-right">{fs.filter((f) => f.result === 'fail' || f.result === 'warn').length}</td>
                    <td className="py-1.5 text-right">{fs.filter((f) => f.result === 'skip' || f.result === 'info').length}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {notPassed.length > 0 && (
            <ul className="mt-3 space-y-1">
              {notPassed.map((f) => (
                <li key={f.id}>
                  <span className="font-medium">{f.title}</span> <span className="text-ink-3">({stage(f.stage)})</span>: {f.detail}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-xs text-ink-3">
            {findings.length} checks{!!run?.duration_ms && <> in {run.duration_ms < 1000 ? `${run.duration_ms} ms` : `${(run.duration_ms / 1000).toFixed(1)} s`}</>}
            {dec && dec.reused > 0 && <>, {dec.reused} reused unchanged from the previous version</>}. Policy version {run?.policy_version ?? 1}.
          </p>
        </section>

        <section>
          <h2 className="mb-2 text-[15px] font-medium">People</h2>
          {d.reviews.length ? (
            <ul className="space-y-1">
              {d.reviews.map((r) => (
                <li key={r.id}>
                  {when(r.ts)} · <span className="font-medium">{PERSON[r.actor] ?? r.actor}</span>: {ACTION[r.action] ?? r.action}
                  {r.note && <span className="text-ink-2"> — “{r.note}”</span>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-2">
              {c.status === 'approved' ? 'None: every check passed, so no one needed to touch this case.' : 'No one has acted on this case yet.'}
            </p>
          )}
        </section>

        {msg && (
          <section>
            <h2 className="mb-2 text-[15px] font-medium">Message to the vendor</h2>
            <p className="text-ink-2">
              “{msg.subject}”{msg.to && <> to {msg.to}</>}
              {c.status === 'rejected' && c.review_state !== 'confirmed' && <>, held until a second person confirms the rejection</>}.
            </p>
          </section>
        )}

        {audit && (
          <section>
            <h2 className="mb-2 text-[15px] font-medium">Audit trail</h2>
            <p className={audit.ok ? 'text-ink-2' : 'font-medium text-bad'}>
              {audit.ok
                ? `${audit.events} events, each sealed with a hash of the one before. Recomputed now: intact, nothing edited, removed or reordered.`
                : `The audit trail does not verify: event ${audit.broken_at} was changed after it was written.`}
            </p>
            {audit.ok && audit.last_hash && <p className="mt-1 font-mono text-[11px] break-all text-ink-4">Seal {audit.last_hash}</p>}
          </section>
        )}

        <footer className="border-t border-line pt-4 text-xs text-ink-3">
          Submitted {sub.submitted_at ?? '–'}
          {run && <> · run {run.id} started {when(run.started_at)}</>} · generated by Vetted from the case record on {when(generated)}.
          All data is synthetic.
        </footer>
      </article>
    </div>
  )
}
