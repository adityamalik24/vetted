import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, type CaseDetail, type Decision, type Finding, type Stage } from '../api'
import { DOCS, REASONS } from '../labels'
import { Button, Card, Label, ResultIcon, Spinner, StatusPill, cx } from '../ui'
import { stageStateFromFindings, useRunStream, type StageState } from '../useRun'
import { useRole } from '../role'

const ACTORS = [
  { id: 'analyst', label: 'Procurement analyst' },
  { id: 'lead', label: 'Finance lead' },
]

export default function CaseView() {
  const { id = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const [d, setD] = useState<CaseDetail | null>(null)
  const [stages, setStages] = useState<Stage[]>([])
  // the version picked by hand; it lapses when a newer version arrives, so the newest run is always what's shown
  const [pick, setPick] = useState<{ version: number; latest: number } | null>(null)
  const [doc, setDoc] = useState<{ type: string; version: number } | null>(null)
  const [tab, setTab] = useState<'checks' | 'message' | 'audit'>('checks')
  const roleId = useRole().role.id

  const load = useCallback(() => api.case(id).then(setD), [id])
  const [ids, setIds] = useState<string[]>([])
  useEffect(() => {
    api.cases().then((cs) => setIds(cs.map((x) => x.id).sort()))
  }, [id])
  const at = ids.indexOf(id)
  const prev = at > 0 ? ids[at - 1] : null
  const next = at >= 0 && at < ids.length - 1 ? ids[at + 1] : null
  useEffect(() => {
    load()
    api.meta().then((m) => setStages(m.stages))
  }, [load])

  const latestVersion = d ? Math.max(...d.versions.map((v) => v.version)) : 1
  const version = pick && pick.latest === latestVersion ? pick.version : null
  const setVersion = (x: number | null) => setPick(x === null ? null : { version: x, latest: latestVersion })
  const v = version ?? latestVersion
  const run = d ? [...d.runs].reverse().find((r) => r.version === v) : undefined
  const liveId = params.get('run') ?? (run?.state === 'running' ? run.id : null)
  const streaming = !!liveId && (!run || run.id === liveId) && (run?.state === 'running' || params.has('run'))
  const live = useRunStream(streaming ? liveId : null)

  useEffect(() => {
    if (live.done) {
      load()
    }
  }, [live.done, load])
  useEffect(() => {
    if (!d) return
    if (run?.state === 'running') {
      const t = setInterval(load, 2500)
      return () => clearInterval(t)
    }
  }, [d, run?.state, load])

  const findings: Finding[] = streaming ? live.findings : run?.result?.findings ?? []
  const decision: Decision | null = streaming ? live.decision : run?.decision ?? null
  const stageState: Record<number, StageState> = streaming ? live.stageState : stageStateFromFindings(findings, decision)
  const running = streaming && !live.done
  const changed = streaming ? live.changed : d?.versions.find((x) => x.version === v)?.changed ?? []
  const allStages = live.stages.length ? live.stages : stages
  const msg = d?.messages.filter((m) => m.version === v).at(-1)
  const sub = d?.versions.find((x) => x.version === v)?.submission

  const rerun = async () => {
    const r = await api.run(id)
    setParams({ run: r.run_id })
    load()
  }

  if (!d) return <div className="p-10 text-sm text-ink-3">Loading…</div>
  const c = d.case

  return (
    <div className="pb-20">
      {/* header */}
      <div className="border-b border-line px-10 pt-8 pb-6">
        <div className="mb-3 flex items-center gap-2 text-xs text-ink-3">
          <Link to="/overview" className="hover:text-ink">
            Overview
          </Link>
          <span>/</span>
          <span className="font-mono">{c.submission_id}</span>
          {at >= 0 && (
            <div className="ml-auto flex items-center gap-1">
              <button
                disabled={!prev}
                onClick={() => prev && nav(`/cases/${prev}`)}
                className="rounded-md border border-line px-2 py-1 font-mono hover:border-line-2 hover:text-ink disabled:opacity-30"
              >
                ← {prev ?? ''}
              </button>
              <span className="px-1.5 font-mono text-ink-4">
                {at + 1} of {ids.length}
              </span>
              <button
                disabled={!next}
                onClick={() => next && nav(`/cases/${next}`)}
                className="rounded-md border border-line px-2 py-1 font-mono hover:border-line-2 hover:text-ink disabled:opacity-30"
              >
                {next ?? ''} →
              </button>
            </div>
          )}
        </div>
        <div className="flex items-start justify-between gap-6">
          <div>
            <h1 className="text-[28px] leading-tight font-medium tracking-[-0.02em]">
              {running ? (
                <>
                  Checking {c.vendor_name}
                  <span className="caret" />
                </>
              ) : (
                c.vendor_name
              )}
            </h1>
            <div className="mt-2 flex items-center gap-3 text-sm text-ink-3">
              <StatusPill status={running ? 'running' : c.status} lane={running ? null : c.lane} size="lg" />
              <span>{c.constitution}</span>
              {sub?.request?.type === 'bank_change' && (
                <span className="rounded bg-warn-soft px-1.5 py-px text-xs text-warn">Bank change for {sub.request.vendor_id}</span>
              )}
              {sub?.vendor?.gstin && <span className="font-mono text-xs">GSTIN {sub.vendor.gstin}</span>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            {d.versions.length > 1 && (
              <div className="flex gap-1 rounded-md bg-bone p-0.5">
                {d.versions.map((x) => (
                  <button
                    key={x.version}
                    onClick={() => {
                      setVersion(x.version)
                      setParams({})
                    }}
                    className={cx('rounded px-2.5 py-1 font-mono text-xs', x.version === v ? 'bg-raised font-medium shadow-sm' : 'text-ink-3')}
                  >
                    v{x.version}
                  </button>
                ))}
              </div>
            )}
            {!running && run?.decision && (
              <Button variant="secondary" onClick={() => nav(`/cases/${id}/memo`)}>
                Decision memo
              </Button>
            )}
            {c.source === 'sample' && roleId === 'analyst' && (
              <Button variant="secondary" onClick={rerun} disabled={running}>
                Run again
              </Button>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-[260px_minmax(0,1fr)] gap-10 px-10 pt-8">
        {/* stage rail */}
        <div>
          <div className="sticky top-6">
            <Label className="mb-4">Process · 9 stages</Label>
            <ol className="relative">
              {allStages.map((s, i) => {
                const st = stageState[s.n] ?? 'idle'
                return (
                  <li key={s.n} className="relative flex gap-3 pb-5 last:pb-0">
                    {i < allStages.length - 1 && <span className="absolute top-6 left-[11px] h-[calc(100%-20px)] w-px bg-line-2" />}
                    <StageDot state={st} n={s.n} />
                    <div className={cx('pt-0.5', st === 'idle' && 'opacity-45')}>
                      <div className="text-sm font-medium">{s.name}</div>
                      <div className="text-xs leading-snug text-ink-3">{s.blurb}</div>
                    </div>
                  </li>
                )
              })}
            </ol>
            {(live.durationMs ?? run?.duration_ms) != null && !running && (
              <div className="mt-6 border-t border-line pt-4 text-xs text-ink-3">
                Run took <span className="font-mono text-ink">{(((live.durationMs ?? run?.duration_ms) as number) / 1000).toFixed(1)}s</span> · policy v
                {run?.policy_version ?? 1}
              </div>
            )}
          </div>
        </div>

        {/* main column */}
        <div className="min-w-0">
          {decision && !running && <DecisionPanel d={d} decision={decision} version={v} onChange={load} nav={nav} />}
          {v > 1 && changed.length > 0 && (
            <div className="mb-6 rounded-lg border border-accent/20 bg-accent-soft/60 px-4 py-3 text-sm text-ink-2">
              <span className="font-medium text-accent">Resubmission v{v}.</span> Changed:{' '}
              {changed
                .filter((x) => x.startsWith('doc:'))
                .map((x) => DOCS[x.slice(4)] ?? x)
                .join(', ') || 'form fields'}
              . {decision ? `${decision.reused} of ${decision.checks} checks reused from v${v - 1}; only the affected checks ran again.` : 'Re-running only the affected checks…'}
            </div>
          )}

          {!running && decision && (
            <div className="mb-5 flex gap-5 border-b border-line">
              {(['checks', 'message', 'audit'] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => setTab(t)}
                  className={cx('-mb-px border-b-2 pb-2.5 text-sm', tab === t ? 'border-ink font-medium' : 'border-transparent text-ink-3')}
                >
                  {t === 'checks' ? `Checks (${findings.length})` : t === 'message' ? 'Vendor message' : 'Audit trail'}
                </button>
              ))}
            </div>
          )}

          {(running || tab === 'checks' || !decision) && (
            <>
              <DocStrip caseId={id} version={v} types={(sub?.documents ?? []).map((x: any) => x.type)} findings={findings} onOpen={setDoc} />
              <Feed findings={findings} stages={allStages} stageState={stageState} running={running} onDoc={(t) => setDoc({ type: t, version: v })} />
            </>
          )}
          {!running && decision && tab === 'message' && <MessageView msg={msg} decision={decision} />}
          {!running && decision && tab === 'audit' && <Audit d={d} />}
        </div>
      </div>
      {doc && <Lightbox caseId={id} doc={doc} onClose={() => setDoc(null)} findings={findings.filter((f) => f.doc === doc.type)} />}
    </div>
  )
}

function StageDot({ state, n }: { state: StageState; n: number }) {
  const cls = {
    idle: 'border-line-2 bg-paper text-ink-4',
    running: 'pulse border-accent bg-accent text-white',
    pass: 'border-ink bg-ink text-paper',
    warn: 'border-warn bg-warn text-white',
    fail: 'border-bad bg-bad text-white',
  }[state]
  return (
    <span className={cx('relative z-10 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border font-mono text-[11px]', cls)}>
      {state === 'pass' ? (
        <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
          <path d="M4 8.5l2.5 2.5L12 5.5" />
        </svg>
      ) : (
        n
      )}
    </span>
  )
}

function Feed({
  findings,
  stages,
  stageState,
  running,
  onDoc,
}: {
  findings: Finding[]
  stages: Stage[]
  stageState: Record<number, StageState>
  running: boolean
  onDoc: (t: string) => void
}) {
  const groups = stages.filter((s) => findings.some((f) => f.stage === s.n) || stageState[s.n] === 'running')
  if (!groups.length)
    return (
      <div className="flex items-center gap-3 py-10 text-sm text-ink-3">
        <Spinner /> Starting…
      </div>
    )
  return (
    <div className="space-y-6">
      {groups.map((s) => (
        <section key={s.n}>
          <div className="mb-2 flex items-center gap-2">
            <span className="font-mono text-[11px] text-ink-4">{String(s.n).padStart(2, '0')}</span>
            <span className="text-sm font-medium">{s.name}</span>
            {stageState[s.n] === 'running' && running && <Spinner />}
          </div>
          <div className="space-y-1.5">
            {findings
              .filter((f) => f.stage === s.n)
              .map((f) => (
                <FindingCard key={f.id} f={f} onDoc={onDoc} />
              ))}
          </div>
        </section>
      ))}
    </div>
  )
}

function FindingCard({ f, onDoc }: { f: Finding; onDoc: (t: string) => void }) {
  const [open, setOpen] = useState(f.result === 'fail' || f.result === 'warn')
  const tone =
    f.result === 'fail'
      ? f.outcome === 'reject'
        ? 'border-bad/30 bg-bad-soft/40'
        : 'border-warn/30 bg-warn-soft/40'
      : f.result === 'warn'
        ? 'border-warn/25 bg-warn-soft/30'
        : 'border-line bg-raised'
  const outcomeLabel = f.outcome === 'reject' ? 'Rejects' : f.outcome === 'pending_internal' ? 'Internal review' : f.outcome === 'pending_vendor' ? 'Vendor can fix' : null
  return (
    <div className={cx('rise rounded-md border px-3.5 py-2.5', tone, f.reused && 'opacity-60')}>
      <button className="flex w-full items-center gap-3 text-left" onClick={() => setOpen(!open)}>
        <ResultIcon result={f.result} outcome={f.outcome} />
        <span className="flex-1 text-sm">{f.title}</span>
        {f.reused && <span className="rounded bg-bone px-1.5 py-px font-mono text-[10px] text-ink-3">reused</span>}
        {outcomeLabel && (
          <span
            className={cx(
              'rounded px-1.5 py-px font-mono text-[10px] uppercase tracking-wide',
              f.outcome === 'reject' ? 'bg-bad text-white' : f.outcome === 'pending_internal' ? 'bg-ink text-paper' : 'bg-warn text-white',
            )}
          >
            {outcomeLabel}
          </span>
        )}
        <span className="font-mono text-[10px] text-ink-4">{f.id}</span>
      </button>
      {open && (
        <div className="mt-2 ml-7 space-y-2">
          <p className="text-[13px] leading-relaxed text-ink-2">{f.detail}</p>
          {f.evidence.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {f.evidence.map((e, i) => (
                <span key={i} className="rounded border border-line bg-paper px-2 py-0.5 text-[11px]">
                  <span className="text-ink-4">{e.label} </span>
                  <span className={cx('font-mono', e.status === 'close' && 'text-warn', e.status === 'mismatch' && 'text-bad')}>{e.value}</span>
                </span>
              ))}
            </div>
          )}
          {f.ask && (
            <div className="text-[12px] text-ink-3">
              <span className="mono-label mr-1.5">Ask</span>
              {f.ask}
            </div>
          )}
          {f.doc && (
            <button onClick={() => onDoc(f.doc!)} className="text-[12px] text-accent hover:underline">
              View {DOCS[f.doc] ?? f.doc} →
            </button>
          )}
        </div>
      )}
    </div>
  )
}

function DocStrip({
  caseId,
  version,
  types,
  findings,
  onOpen,
}: {
  caseId: string
  version: number
  types: string[]
  findings: Finding[]
  onOpen: (d: { type: string; version: number }) => void
}) {
  if (!types.length) return null
  return (
    <div className="mb-7">
      <Label className="mb-2">Documents</Label>
      <div className="flex gap-3 overflow-x-auto pb-1">
        {types.map((t) => {
          const f = findings.find((x) => x.id === `doc.${t}`)
          const bad = f?.result === 'fail'
          const sig = findings.some((x) => x.id === `doc.${t}.edits`)
          return (
            <button
              key={t}
              onClick={() => onOpen({ type: t, version })}
              className={cx('group w-[132px] shrink-0 overflow-hidden rounded-md border bg-raised text-left', bad ? 'border-warn' : 'border-line hover:border-line-2')}
            >
              <div className="h-[92px] overflow-hidden bg-bone">
                <img src={api.docUrl(caseId, version, t)} alt={DOCS[t]} className="h-full w-full object-cover object-top transition-transform group-hover:scale-105" />
              </div>
              <div className="flex items-center gap-1.5 px-2 py-1.5">
                {f ? <ResultIcon result={f.result} outcome={f.outcome} /> : <span className="h-4 w-4 rounded-full border border-line-2" />}
                <span className="truncate text-[11px]">{DOCS[t] ?? t}</span>
                {sig && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-warn" title="Edit signal" />}
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}

function Lightbox({ caseId, doc, onClose, findings }: { caseId: string; doc: { type: string; version: number }; onClose: () => void; findings: Finding[] }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', k)
    return () => window.removeEventListener('keydown', k)
  }, [onClose])
  return (
    <div className="fixed inset-0 z-50 flex bg-ink/40 p-8 backdrop-blur-sm" onClick={onClose}>
      <div className="m-auto flex max-h-full w-full max-w-5xl overflow-hidden rounded-lg bg-raised shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex-1 overflow-auto bg-bone p-6">
          <img src={api.docUrl(caseId, doc.version, doc.type)} className="mx-auto max-w-full rounded border border-line shadow-sm" />
        </div>
        <div className="w-80 shrink-0 overflow-auto border-l border-line p-5">
          <div className="mb-1 flex items-center justify-between">
            <Label>Document · v{doc.version}</Label>
            <button onClick={onClose} className="text-ink-3 hover:text-ink">
              ✕
            </button>
          </div>
          <div className="mb-4 text-lg font-medium">{DOCS[doc.type] ?? doc.type}</div>
          <div className="space-y-3">
            {findings.map((f) => (
              <div key={f.id} className="text-sm">
                <div className="flex items-center gap-2">
                  <ResultIcon result={f.result} outcome={f.outcome} />
                  <span className="font-medium">{f.title}</span>
                </div>
                <p className="mt-1 ml-6 text-[13px] text-ink-2">{f.detail}</p>
                {f.evidence.map((e, i) => (
                  <div key={i} className="ml-6 text-[12px] text-ink-3">
                    {e.label}: <span className="font-mono text-ink-2">{e.value}</span>
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

function DecisionPanel({ d, decision, version, onChange, nav }: { d: CaseDetail; decision: Decision; version: number; onChange: () => void; nav: (p: string) => void }) {
  const c = d.case
  const latest = version === Math.max(...d.versions.map((x) => x.version))
  const { role } = useRole()
  // who is acting follows the current view unless picked by hand in this view
  const [picked, setPicked] = useState<{ role: string; actor: string } | null>(null)
  const actor = picked && picked.role === role.id ? picked.actor : role.id === 'lead' ? 'lead' : 'analyst'
  const setActor = (a: string) => setPicked({ role: role.id, actor: a })
  const [err, setErr] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const act = async (action: string) => {
    setErr(null)
    try {
      await api.review(c.id, action, actor, note.trim())
      setNote('')
      onChange()
    } catch (e: any) {
      setErr(e.message)
    }
  }
  const status = latest ? c.status : decision.status
  const tone = { approved: 'border-good/30', pending: 'border-warn/30', rejected: 'border-bad/30' }[status] ?? 'border-line'
  const title =
    status === 'approved'
      ? `Approved${c.vendor_id || decision.vendor_id ? ` as ${c.vendor_id ?? decision.vendor_id}` : ''}`
      : status === 'rejected'
        ? c.review_state === 'confirmed'
          ? 'Rejected and confirmed'
          : 'Rejected, waiting for a second person'
        : decision.lane === 'vendor'
          ? `Waiting on the vendor for ${decision.vendor_asks.length} thing${decision.vendor_asks.length === 1 ? '' : 's'}`
          : `Needs ${decision.owner ?? 'Procurement'}: one question`
  const fixToken = decision.fix_token ?? d.fix_link?.token
  const reviewing =
    role.canAct && latest && (c.review_state === 'awaiting_owner' || c.review_state?.startsWith('proposed') || c.review_state === 'awaiting_checker')
  const readOnlyNote = !role.canAct && latest && c.review_state && c.review_state !== 'confirmed'
  // proposing or sending back is a judgement call: it needs a written reason (the server enforces the same rule)
  const hasReason = note.trim().length >= MIN_REASON
  const proposal = c.review_state?.startsWith('proposed') ? d.reviews.at(-1) : undefined

  return (
    <Card className={cx('rise mb-8 overflow-hidden border', tone)}>
      <div className="flex items-start justify-between gap-6 px-6 pt-5 pb-4">
        <div>
          <Label className="mb-2">Decision · v{version}</Label>
          <div className="text-xl font-medium tracking-tight">{title}</div>
          <div className="mt-1 text-sm text-ink-2">
            {REASONS[decision.primary_reason] ?? decision.primary_reason}
            {decision.primary_reason !== 'all_checks_pass' && <span className="text-ink-3"> — {decision.headline}</span>}
          </div>
        </div>
        <StatusPill status={status} lane={decision.lane} size="lg" />
      </div>

      <div className="border-t border-line bg-bone/40 px-6 py-4">
        {status === 'approved' && (
          <div className="grid grid-cols-3 gap-4 text-sm">
            <Fact k="Vendor master" v={c.vendor_id ?? decision.vendor_id ?? '–'} />
            <Fact k="Payment terms" v={`${decision.payment_terms_days ?? 60} days${decision.msme_type ? ` (MSME ${decision.msme_type})` : ''}`} />
            <Fact k="Bank details" v="Locked; changes verified out of band" />
          </div>
        )}
        {status === 'pending' && decision.lane === 'vendor' && (
          <div>
            <Label className="mb-2">What the vendor is asked</Label>
            <ol className="space-y-1.5">
              {decision.vendor_asks.map((a, i) => (
                <li key={i} className="flex gap-3 text-sm">
                  <span className="font-mono text-xs text-ink-4">{i + 1}.</span>
                  <span>{a.ask}</span>
                </li>
              ))}
            </ol>
            {fixToken && latest && (
              <div className="mt-4 flex items-center gap-3">
                <Button variant="accent" onClick={() => nav(`/fix/${fixToken}`)}>
                  Open the vendor’s fix link
                </Button>
                <span className="font-mono text-xs text-ink-3">/fix/{fixToken}</span>
              </div>
            )}
          </div>
        )}
        {(decision.lane === 'internal' || status === 'rejected') && decision.owner_question && (
          <div className="mt-4 text-sm first:mt-0">
            <Label className="mb-1.5">Question for {decision.owner ?? 'Compliance'}</Label>
            <p className="text-[15px] leading-relaxed">{decision.owner_question}</p>
          </div>
        )}
        {decision.reviewer_signals.length > 0 && (
          <div className="mt-3 rounded border border-warn/30 bg-warn-soft/50 px-3 py-2 text-[13px] text-ink-2">
            <span className="mono-label mr-2 text-warn">Reviewer signal</span>
            {decision.reviewer_signals.join(' ')}
          </div>
        )}
        {decision.reasons.length > 1 && (
          <div className="mt-3 text-xs text-ink-3">
            Also found: {decision.reasons.slice(1).map((r) => REASONS[r.code] ?? r.code).join(' · ')}
          </div>
        )}
      </div>

      {readOnlyNote && (
        <div className="border-t border-line px-6 py-3 text-xs text-ink-3">
          Read-only view. Switch to the Procurement analyst or Finance lead view to act on this case.
        </div>
      )}
      {reviewing && (
        <div className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-4">
          {proposal?.note && (
            <div className="w-full rounded-md bg-bone px-3 py-2 text-[13px] text-ink-2">
              <span className="mono-label mr-2">Reason given by {labelOf(proposal.actor)}</span>“{proposal.note}”
            </div>
          )}
          <label className="w-full">
            <span className="mono-label mb-1 block">
              Reason {c.review_state === 'awaiting_owner' ? '(required)' : '(required to send back)'} · saved with the case
            </span>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
              placeholder={c.review_state === 'awaiting_owner' ? 'Why approve or reject? For example: called the vendor on the number on file…' : 'Why send it back?'}
              className="w-full resize-none rounded-md border border-line-2 bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
            />
          </label>
          <div className="flex gap-1 rounded-md bg-bone p-0.5">
            {ACTORS.map((a) => (
              <button
                key={a.id}
                onClick={() => setActor(a.id)}
                className={cx('rounded px-2.5 py-1 text-xs', actor === a.id ? 'bg-raised font-medium shadow-sm' : 'text-ink-3')}
              >
                {a.label}
              </button>
            ))}
          </div>
          <div className="flex-1" />
          {c.review_state === 'awaiting_owner' && (
            <>
              <Button variant="danger" disabled={!hasReason} onClick={() => act('propose_reject')}>
                Propose reject
              </Button>
              <Button disabled={!hasReason} onClick={() => act('propose_approve')}>
                Propose approve
              </Button>
            </>
          )}
          {c.review_state?.startsWith('proposed') && (
            <>
              <span className="text-xs text-ink-3">
                {c.review_state === 'proposed_approve' ? 'Approval' : 'Rejection'} proposed by {labelOf(d.reviews.at(-1)?.actor)} — a different person must confirm
              </span>
              <Button variant="secondary" disabled={!hasReason} onClick={() => act('decline')}>
                Send back
              </Button>
              <Button onClick={() => act('confirm')}>Confirm</Button>
            </>
          )}
          {c.review_state === 'awaiting_checker' && (
            <>
              <Button variant="secondary" disabled={!hasReason} onClick={() => act('decline')}>
                Send back to review
              </Button>
              <Button variant="danger" onClick={() => act('confirm')}>
                Confirm rejection
              </Button>
            </>
          )}
          {err && <div className="w-full text-xs text-bad">{err}</div>}
        </div>
      )}
    </Card>
  )
}

const MIN_REASON = 10
const labelOf = (id?: string) => ACTORS.find((a) => a.id === id)?.label ?? id ?? 'someone'

function Fact({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <Label className="mb-1">{k}</Label>
      <div className="font-medium">{v}</div>
    </div>
  )
}

function MessageView({ msg, decision }: { msg?: CaseDetail['messages'][number]; decision: Decision }) {
  if (!msg) return <div className="text-sm text-ink-3">No message.</div>
  return (
    <Card className="max-w-2xl">
      <div className="border-b border-line px-5 py-3">
        <div className="flex items-center justify-between">
          <Label>
            To {msg.to ?? 'the vendor'}
            {decision.status === 'rejected' ? ' · held until a second person confirms' : ''}
          </Label>
          <span className="rounded bg-bone px-1.5 py-px font-mono text-[10px] text-ink-3">{msg.source === 'gemini' ? 'written by Gemini' : 'template'}</span>
        </div>
        <div className="mt-1 font-medium">{msg.subject}</div>
      </div>
      <pre className="px-5 py-4 font-sans text-sm leading-relaxed whitespace-pre-wrap text-ink-2">{msg.body}</pre>
      <div className="border-t border-line px-5 py-2.5 text-[11px] text-ink-4">
        Facts come only from the reason codes. Registry values are never shown to the vendor. A rewrite that drops a fact is discarded.
        {decision.primary_reason?.startsWith('bank_change') && ' Bank-change replies go only to the email already on file.'}
      </div>
    </Card>
  )
}

function Audit({ d }: { d: CaseDetail }) {
  const items = useMemo(() => {
    const out: { ts: number; what: string; who: string }[] = []
    d.versions.forEach((v) => out.push({ ts: Date.parse(v.submitted_at) / 1000 || 0, what: `Submission v${v.version} received`, who: 'Vendor' }))
    d.runs.forEach((r) => {
      out.push({ ts: r.started_at, what: `Run ${r.id} started (${r.mode}, policy v${r.policy_version})`, who: 'System' })
      if (r.decision)
        out.push({
          ts: r.finished_at ?? r.started_at,
          what: `Decided ${r.decision.status}: ${REASONS[r.decision.primary_reason] ?? r.decision.primary_reason} · ${r.decision.checks} checks`,
          who: 'Rules',
        })
    })
    d.messages.forEach((m) => out.push({ ts: m.ts, what: `Vendor message drafted: “${m.subject}”`, who: m.source === 'gemini' ? 'Gemini' : 'Template' }))
    d.reviews.forEach((r) => out.push({ ts: r.ts, what: r.action.replace('_', ' '), who: labelOf(r.actor) }))
    return out.sort((a, b) => a.ts - b.ts)
  }, [d])
  return (
    <Card className="overflow-hidden">
      <table className="w-full text-sm">
        <tbody>
          {items.map((i, k) => (
            <tr key={k} className="border-b border-line last:border-0">
              <td className="w-44 px-4 py-2.5 font-mono text-[11px] whitespace-nowrap text-ink-3">{i.ts ? new Date(i.ts * 1000).toLocaleString() : '–'}</td>
              <td className="w-28 px-2 py-2.5 text-xs text-ink-3">{i.who}</td>
              <td className="px-4 py-2.5">{i.what}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
