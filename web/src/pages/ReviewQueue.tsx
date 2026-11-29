import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type CaseRow } from '../api'
import { PageHeader } from '../Layout'
import { REASONS, ago } from '../labels'
import { Card, Empty, Label, StatusPill } from '../ui'
import { useRole } from '../role'

export default function ReviewQueue() {
  const [cases, setCases] = useState<CaseRow[]>([])
  const [questions, setQuestions] = useState<Record<string, string>>({})
  const nav = useNavigate()
  const { role } = useRole()
  useEffect(() => {
    const load = () =>
      api.cases().then(async (cs) => {
        const q = cs.filter((c) => c.review_state && c.review_state !== 'confirmed')
        setCases(q)
        const qs: Record<string, string> = {}
        await Promise.all(
          q.map((c) =>
            api.case(c.id).then((d) => {
              qs[c.id] = d.runs.at(-1)?.decision?.owner_question ?? ''
            }),
          ),
        )
        setQuestions(qs)
      })
    load()
    const t = setInterval(load, 4000)
    return () => clearInterval(t)
  }, [])
  const confirm = cases.filter((c) => c.review_state === 'awaiting_checker' || c.review_state?.startsWith('proposed'))
  const decide = cases.filter((c) => c.review_state === 'awaiting_owner')
  const secConfirm = { title: 'Needs a second person to confirm', who: 'Finance lead', items: confirm }
  const secDecide = { title: 'Needs a decision', who: 'Procurement analyst', items: decide }
  const sections = role.id === 'lead' ? [secConfirm, secDecide] : [secDecide, secConfirm]
  const state = (s: string | null) =>
    s === 'awaiting_checker' ? 'Confirm rejection' : s === 'awaiting_owner' ? 'Decide' : s?.startsWith('proposed') ? 'Second person to confirm' : s
  return (
    <div>
      <PageHeader eyebrow="Review queue" title="Cases that need a person" />
      <div className="px-10 py-8">
        <p className="mb-6 max-w-2xl text-[15px] leading-relaxed text-ink-2">
          Only cases that need judgement land here, each with one specific question. Every approval or rejection made here needs two
          different people: one proposes, the other confirms.
        </p>
        {cases.length === 0 ? (
          <Empty>Nothing waiting. Every case is either decided or with the vendor.</Empty>
        ) : (
          <div className="space-y-10">
            {sections.map((sec) => (
              <section key={sec.title}>
                <div className="mb-3 flex items-baseline justify-between">
                  <h2 className="text-lg font-medium tracking-tight">{sec.title}</h2>
                  <Label>{sec.items.length} · {sec.who}</Label>
                </div>
                {sec.items.length === 0 ? (
                  <Empty>Nothing here right now.</Empty>
                ) : (
                  <div className="space-y-2">
                    {sec.items.map((c) => (
                      <Card key={c.id} className="cursor-pointer px-5 py-4 hover:border-line-2">
                        <div onClick={() => nav(`/cases/${c.id}`)} className="flex items-start gap-5">
                          <div className="min-w-0 flex-1">
                            <div className="flex items-center gap-3">
                              <span className="font-medium">{c.vendor_name}</span>
                              <StatusPill status={c.status} lane={c.lane} />
                              <span className="text-xs text-ink-3">{REASONS[c.primary_reason ?? ''] ?? ''}</span>
                            </div>
                            <p className="mt-2 text-[14px] leading-relaxed text-ink-2">{questions[c.id]}</p>
                          </div>
                          <div className="w-44 text-right">
                            <Label className="mb-1">{c.owner ?? 'Owner'}</Label>
                            <div className="text-sm font-medium">{state(c.review_state)}</div>
                            <div className="mt-1 text-xs text-ink-4">{ago(c.updated_at)}</div>
                          </div>
                        </div>
                      </Card>
                    ))}
                  </div>
                )}
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
