import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Metrics, type Sample } from '../api'
import { Mark } from '../Layout'
import { ROLES, useRole, type RoleId } from '../role'
import { Button, Label, ResultIcon, cx } from '../ui'

const HEADLINE = 'Vendor onboarding, handled.'

const STAGES = [
  ['Completeness', 'Required fields and the documents this business type needs'],
  ['Documents', 'Right document in each slot, sharp enough to read, edit-software stamps'],
  ['Read documents', 'OCR reads the IDs on every page and compares them with the form'],
  ['IDs and cross-checks', 'GSTIN check digit and state, PAN holder type, GSTIN contains the PAN'],
  ['Registries', 'GST status and legal name, PAN, company status at MCA, MSME'],
  ['Bank account', 'IFSC and a penny-drop check of the account holder’s name'],
  ['Vendor master', 'Duplicate PAN, GSTIN or bank account; related parties'],
  ['Decide', 'Rules turn the findings into one status and one headline reason'],
  ['Act', 'Write the vendor record, send the fix link, route to an owner, log it'],
]

const DIFFERENT = [
  {
    k: '01',
    t: 'Pending closes its own loop',
    d: 'The vendor gets a link with one question per missing item and nothing else. When they answer, only the checks their answer touches run again.',
  },
  {
    k: '02',
    t: 'The decision lands somewhere',
    d: 'An approved vendor is written to the vendor master with bank details locked and payment terms set: micro and small enterprises get the 45-day legal cap.',
  },
  {
    k: '03',
    t: 'Only hard evidence rejects',
    d: 'A cancelled GST, a struck-off company or a GSTIN that belongs to someone else. A second person confirms every rejection before the vendor hears.',
  },
  {
    k: '04',
    t: 'AI reads, rules decide',
    d: 'OCR reads the documents and Claude writes the messages. Every status comes from code and a written policy, so each decision can be replayed.',
  },
]

const DEMO_STORY: Record<string, { what: string; outcome: string; tone: string }> = {
  V01: { what: 'Private limited company, MSME Small, scanned PDF certificate', outcome: 'Approved · written to the vendor master with 45-day terms', tone: 'good' },
  V03: { what: 'The bank says the account belongs to a director, not the company', outcome: 'Pending · the vendor is asked for a company account', tone: 'warn' },
  V04: { what: 'The GSTIN is registered to another firm; certificate saved in Photoshop', outcome: 'Rejected · waits for a second person to confirm', tone: 'bad' },
  V06: { what: 'Every field looks fine, but the bank account already belongs to another vendor', outcome: 'Pending · one question to Procurement', tone: 'warn' },
  V07: { what: 'Cheque and MSME certificate missing; the vendor answers through the fix link', outcome: 'Pending → approved on v2, reusing unchanged checks', tone: 'warn' },
}

/** A looping illustration of one run, built from the real check names. */
const PREVIEW = [
  { s: 'Completeness', c: 'Required documents uploaded', r: 'pass' },
  { s: 'Documents', c: 'GST certificate: right document, readable', r: 'pass' },
  { s: 'Read documents', c: 'Cancelled cheque: IDs match the form', r: 'pass' },
  { s: 'IDs and cross-checks', c: 'GSTIN contains the PAN', r: 'pass' },
  { s: 'Registries', c: 'Company active at the Registrar (MCA)', r: 'pass' },
  { s: 'Bank account', c: 'Account holder is the vendor', r: 'pass' },
  { s: 'Vendor master', c: 'Not already a vendor', r: 'pass' },
]

function useTyped(text: string, speed = 55) {
  const [n, setN] = useState(0)
  useEffect(() => {
    if (n >= text.length) return
    const t = setTimeout(() => setN(n + 1), speed)
    return () => clearTimeout(t)
  }, [n, text, speed])
  return text.slice(0, n)
}

function RunPreview() {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setStep((s) => (s + 1) % (PREVIEW.length + 4)), 700)
    return () => clearInterval(t)
  }, [])
  const shown = PREVIEW.slice(0, Math.min(step, PREVIEW.length))
  const done = step >= PREVIEW.length
  return (
    <div className="rounded-xl border border-line bg-raised shadow-[0_1px_2px_rgba(0,0,0,0.04),0_12px_40px_-12px_rgba(0,0,0,0.12)]">
      <div className="flex items-center justify-between border-b border-line px-5 py-3">
        <div>
          <div className="text-sm font-medium">Vertex Packaging Solutions Pvt Ltd</div>
          <div className="font-mono text-[11px] text-ink-4">SUB-V01 · Private Limited Company</div>
        </div>
        {done ? (
          <span className="rise inline-flex items-center gap-1.5 rounded-full bg-good-soft px-2.5 py-1 text-xs font-medium text-good">
            <span className="h-1.5 w-1.5 rounded-full bg-good" />
            Approved
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
            Running
          </span>
        )}
      </div>
      <div className="h-[340px] space-y-1.5 overflow-hidden px-5 py-4">
        {shown.map((p, i) => (
          <div key={i} className="rise flex items-center gap-3 rounded-md border border-line px-3 py-2">
            <ResultIcon result={p.r} />
            <span className="flex-1 truncate text-[13px]">{p.c}</span>
            <span className="font-mono text-[10px] text-ink-4">{p.s}</span>
          </div>
        ))}
        {!done && (
          <div className="flex items-center gap-3 rounded-md border border-dashed border-line-2 px-3 py-2">
            <ResultIcon result="info" running />
            <span className="text-[13px] text-ink-3">{PREVIEW[Math.min(step, PREVIEW.length - 1)].s}…</span>
          </div>
        )}
      </div>
      <div className={cx('border-t border-line bg-bone/50 px-5 py-3 text-xs transition-opacity', done ? 'opacity-100' : 'opacity-0')}>
        <span className="mono-label mr-2">Act</span>
        Written to the vendor master · bank locked · 45-day terms (MSME Small)
      </div>
    </div>
  )
}

export default function Landing() {
  const typed = useTyped(HEADLINE)
  const nav = useNavigate()
  const [m, setM] = useState<Metrics | null>(null)
  const [samples, setSamples] = useState<Sample[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const { role, setRole } = useRole()
  const enterAs = (id: RoleId) => {
    setRole(id)
    nav(ROLES[id].home)
  }
  useEffect(() => {
    api.metrics().then(setM)
    api.samples().then((s) => setSamples(s.filter((x) => x.demo)))
  }, [])

  const runLive = async (key: string) => {
    setBusy(key)
    setRole('analyst')
    const r = await api.run(key)
    nav(`/cases/${r.case_id}?run=${r.run_id}`)
  }

  return (
    <div className="min-h-screen bg-paper">
      {/* nav */}
      <header className="sticky top-0 z-20 border-b border-line bg-paper/85 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-8 py-3.5">
          <Link to="/" className="flex items-center gap-2.5">
            <Mark className="h-7 w-7" />
            <span className="text-[15px] font-semibold tracking-tight">Vetted</span>
          </Link>
          <nav className="hidden items-center gap-7 text-sm text-ink-2 md:flex">
            <a href="#views" className="hover:text-ink">Views <span className="text-ink-4">(for judges)</span></a>
            <a href="#how" className="hover:text-ink">How it works</a>
            <a href="#different" className="hover:text-ink">Principles</a>
            <a href="#try" className="hover:text-ink">Try it</a>
          </nav>
          <Button onClick={() => nav(role.home)}>Open workspace</Button>
        </div>
      </header>

      {/* hero */}
      <section className="relative overflow-hidden border-b border-line">
        <div className="dot-grid pointer-events-none absolute inset-0 opacity-50 [mask-image:linear-gradient(to_bottom,black,transparent_85%)]" />
        <div className="relative mx-auto grid max-w-6xl grid-cols-1 items-center gap-14 px-8 pt-20 pb-24 lg:grid-cols-[1.05fr_1fr]">
          <div>
            <Label className="mb-5">Vendor onboarding · submission to approval</Label>
            <h1 className="min-h-[2.2em] text-[56px] leading-[1.04] font-medium tracking-[-0.035em]">
              {typed}
              <span className="caret" />
            </h1>
            <p className="mt-6 max-w-xl text-[17px] leading-relaxed text-ink-2">
              Every new vendor is checked against their documents, the GST, PAN, company and MSME registries, their bank and your
              own vendor master. Clean ones are approved on their own. The rest get one specific question, sent to whoever can answer it.
            </p>
            <div className="mt-9 flex items-center gap-3">
              <Button className="px-5 py-2.5" onClick={() => document.getElementById('try')?.scrollIntoView({ behavior: 'smooth' })}>
                Run a live demo
              </Button>
              <Button variant="secondary" className="px-5 py-2.5" onClick={() => document.getElementById('views')?.scrollIntoView({ behavior: 'smooth' })}>
                Choose a view
              </Button>
            </div>
          </div>
          <RunPreview />
        </div>
      </section>

      {/* numbers */}
      <section className="border-b border-line bg-bone/40">
        <div className="mx-auto grid max-w-6xl grid-cols-2 px-8 md:grid-cols-4">
          {[
            ['9', 'stages per vendor'],
            [m ? `${m.touchless_rate}%` : '–', 'approved with no human touch'],
            [m ? `${m.hours_saved}h` : '–', 'analyst time saved so far'],
            ['1', 'question per person who’s needed'],
          ].map(([v, l], i) => (
            <div key={i} className="border-line py-8 pl-0 not-first:pl-8 md:not-last:border-r">
              <div className="text-[40px] leading-none font-medium tracking-tight tabular-nums">{v}</div>
              <div className="mt-2 text-sm text-ink-3">{l}</div>
            </div>
          ))}
        </div>
      </section>

      {/* views */}
      <section id="views" className="border-b border-line">
        <div className="mx-auto max-w-6xl px-8 py-24">
          <div className="mb-4 flex items-center gap-3">
            <Label>Try it as</Label>
            <span className="rounded-full border border-accent/25 bg-accent-soft px-2.5 py-0.5 font-mono text-[10px] tracking-wider text-accent uppercase">
              For judges
            </span>
          </div>
          <h2 className="mb-4 max-w-2xl text-[36px] leading-tight font-medium tracking-[-0.025em]">Four people touch every onboarding.</h2>
          <p className="mb-12 max-w-2xl text-[16px] leading-relaxed text-ink-2">
            Step into any of them. Each view has its own home page, its own menu and a short guide to what to try. You can switch at any
            time from the bottom of the sidebar. This switcher exists so you can see every side in one sitting; in a real rollout, each
            person’s sign-in would decide which view they get.
          </p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {(Object.keys(ROLES) as RoleId[]).map((id) => {
              const r = ROLES[id]
              return (
                <button
                  key={id}
                  onClick={() => enterAs(id)}
                  className="group flex items-start gap-4 rounded-xl border border-line bg-raised p-6 text-left transition-colors hover:border-ink"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[11px] text-paper">
                    {r.initials}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center justify-between">
                      <span className="text-[17px] font-medium tracking-tight">{r.label}</span>
                      <span className="text-sm text-ink-3 transition-transform group-hover:translate-x-0.5 group-hover:text-ink">Enter →</span>
                    </span>
                    <span className="mt-0.5 block text-xs text-ink-3">{r.person}</span>
                    <span className="mt-3 block text-[14px] leading-relaxed text-ink-2">{r.blurb}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </div>
      </section>

      {/* how it works */}
      <section id="how" className="border-b border-line">
        <div className="mx-auto max-w-6xl px-8 py-24">
          <Label className="mb-4">How it works</Label>
          <h2 className="mb-4 max-w-2xl text-[36px] leading-tight font-medium tracking-[-0.025em]">Nine stages, every time, in the open.</h2>
          <p className="mb-12 max-w-2xl text-[16px] leading-relaxed text-ink-2">
            Each stage is a set of checks. Each check leaves a finding with its evidence, so anyone can see why a vendor was approved, held
            or rejected.
          </p>
          <div className="grid grid-cols-1 overflow-hidden rounded-xl border border-line bg-raised sm:grid-cols-3">
            {STAGES.map(([t, d], i) => (
              <div key={t} className="border-line p-6 [&:not(:nth-child(3n))]:sm:border-r [&:nth-child(-n+6)]:border-b">
                <div className="mb-6 font-mono text-[12px] text-ink-4">{String(i + 1).padStart(2, '0')}</div>
                <div className="mb-1.5 text-[15px] font-medium">{t}</div>
                <div className="text-[13px] leading-relaxed text-ink-3">{d}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* what's different */}
      <section id="different" className="border-b border-line bg-ink text-paper">
        <div className="mx-auto max-w-6xl px-8 py-24">
          <div className="mono-label mb-4 !text-ink-4">Principles</div>
          <h2 className="mb-14 max-w-2xl text-[36px] leading-tight font-medium tracking-[-0.025em]">
            Built for the person behind the workflow.
          </h2>
          <div className="grid grid-cols-1 gap-px overflow-hidden rounded-xl bg-white/10 md:grid-cols-2">
            {DIFFERENT.map((x) => (
              <div key={x.k} className="bg-ink p-8">
                <div className="mb-8 font-mono text-[12px] text-ink-4">{x.k}</div>
                <div className="mb-2 text-[19px] font-medium tracking-tight">{x.t}</div>
                <div className="max-w-md text-[14px] leading-relaxed text-white/60">{x.d}</div>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* try it */}
      <section id="try" className="border-b border-line">
        <div className="mx-auto max-w-6xl px-8 py-24">
          <Label className="mb-4">Try it</Label>
          <h2 className="mb-4 max-w-2xl text-[36px] leading-tight font-medium tracking-[-0.025em]">Run a real case and watch it decide.</h2>
          <p className="mb-12 max-w-2xl text-[16px] leading-relaxed text-ink-2">
            One happy path and four edge cases. Each one runs live: the documents are read, the registries checked and the decision made
            while you watch.
          </p>
          <div className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-raised">
            {samples.map((s) => {
              const st = DEMO_STORY[s.key]
              return (
                <div key={s.key} className="flex items-center gap-6 px-6 py-5 transition-colors hover:bg-bone/40">
                  <div className="w-10 font-mono text-xs text-ink-4">{s.key}</div>
                  <div className="min-w-0 flex-1">
                    <div className="font-medium">{s.vendor}</div>
                    <div className="mt-0.5 text-sm text-ink-3">{st?.what}</div>
                  </div>
                  <div
                    className={cx(
                      'hidden w-72 text-right text-[13px] md:block',
                      st?.tone === 'good' ? 'text-good' : st?.tone === 'bad' ? 'text-bad' : 'text-warn',
                    )}
                  >
                    {st?.outcome}
                  </div>
                  <Button onClick={() => runLive(s.key)} disabled={busy !== null}>
                    {busy === s.key ? 'Starting…' : 'Run live →'}
                  </Button>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* footer */}
      <footer>
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-8 py-10 text-xs text-ink-3">
          <div className="flex items-center gap-2.5">
            <Mark className="h-5 w-5" />
            <span>Vetted · built for the Zamp AI Solutions Analyst case study (PS-2)</span>
          </div>
          <span>All companies, people, registries and banks are synthetic test data.</span>
        </div>
      </footer>
    </div>
  )
}
