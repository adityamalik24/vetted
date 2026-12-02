import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type Sample } from '../api'
import { PageHeader } from '../Layout'
import { DOCS, REASONS } from '../labels'
import { Button, Card, Label, StatusPill, cx } from '../ui'

export default function NewRun() {
  const [samples, setSamples] = useState<Sample[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const nav = useNavigate()
  useEffect(() => {
    api.samples().then(setSamples)
  }, [])

  const run = async (key: string) => {
    setBusy(key)
    const r = await api.run(key)
    nav(`/cases/${r.case_id}?run=${r.run_id}`)
  }

  const demo = samples.filter((s) => s.demo)
  const rest = samples.filter((s) => !s.demo)

  const Row = ({ s }: { s: Sample }) => (
    <Card className="flex items-center gap-5 px-5 py-4 transition-colors hover:border-line-2">
      <div className="w-14 font-mono text-xs text-ink-4">{s.key}</div>
      <div className="min-w-0 flex-1">
        <div className="font-medium">{s.vendor}</div>
        <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-ink-3">
          {s.request ? (
            <span className="rounded bg-warn-soft px-1.5 py-px text-warn">Bank change for {s.request.vendor_id}</span>
          ) : (
            <span>{s.constitution}</span>
          )}
          {s.msme && <span className="rounded bg-bone px-1.5 py-px">MSME</span>}
          <span className="text-ink-4">·</span>
          {s.documents.map((d) => (
            <span key={d} className="rounded border border-line px-1.5 py-px text-[11px]">
              {DOCS[d] ?? d}
            </span>
          ))}
        </div>
      </div>
      <div className="w-56 text-right text-xs text-ink-3">
        {s.case ? (
          <div className="flex flex-col items-end gap-1">
            <StatusPill status={s.case.status} lane={s.case.lane} />
            <span>{REASONS[s.case.primary_reason] ?? ''}</span>
          </div>
        ) : (
          'Not run yet'
        )}
      </div>
      <Button variant={s.case ? 'secondary' : 'primary'} onClick={() => run(s.key)} disabled={busy !== null}>
        {busy === s.key ? 'Starting…' : s.case ? 'Run again' : 'Run'}
      </Button>
    </Card>
  )

  return (
    <div>
      <PageHeader eyebrow="New run" title="Pick a vendor submission to process">
        <Button variant="secondary" onClick={() => nav('/apply')}>
          Apply as a new vendor →
        </Button>
      </PageHeader>
      <div className="px-10 py-8">
        <p className="mb-8 max-w-2xl text-[15px] leading-relaxed text-ink-2">
          Each submission is a form (JSON) plus uploaded documents: scans, phone photos and PDFs. The run reads the documents, checks
          the registries and the vendor master, then decides.
        </p>
        <div className={cx('mb-3 flex items-baseline justify-between')}>
          <h2 className="text-lg font-medium tracking-tight">Demo cases</h2>
          <Label>Happy path and {Math.max(0, demo.length - 1)} edge cases</Label>
        </div>
        <div className="mb-10 flex flex-col gap-2">
          {demo.map((s) => (
            <Row key={s.key} s={s} />
          ))}
        </div>
        <div className="mb-3 flex items-baseline justify-between">
          <h2 className="text-lg font-medium tracking-tight">More test cases</h2>
          <Label>Already in the history</Label>
        </div>
        <div className="flex flex-col gap-2">
          {rest.map((s) => (
            <Row key={s.key} s={s} />
          ))}
        </div>
      </div>
    </div>
  )
}
