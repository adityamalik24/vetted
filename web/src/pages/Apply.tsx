import { RoleSwitcher } from '../Layout'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type AppForm, type TestCompany } from '../api'
import { DOCS, REASONS } from '../labels'
import { useRole } from '../role'
import { Button, Card, Label, StatusPill, cx } from '../ui'

const TYPES = ['Private Limited Company', 'Limited Liability Partnership', 'Partnership Firm', 'Proprietorship']
const MAX_BYTES = 10 * 1024 * 1024
const LABELS: Record<string, string> = {
  'vendor.legal_name': 'Legal name', 'vendor.trade_name': 'Trade name', 'vendor.constitution': 'Type of business', 'vendor.pan': 'PAN',
  'vendor.gstin': 'GSTIN', 'vendor.cin': 'CIN', 'vendor.llpin': 'LLPIN', 'vendor.msme_number': 'MSME number',
  'vendor.msme_declared': 'MSME registered', 'vendor.goods_or_services': 'What you supply', 'address.line1': 'Address',
  'address.city': 'City', 'address.state': 'State', 'address.pincode': 'PIN code', 'contact.name': 'Contact name',
  'contact.designation': 'Designation', 'contact.email': 'Email', 'contact.phone': 'Phone',
  'bank.account_holder_name': 'Account holder name', 'bank.account_number': 'Account number', 'bank.ifsc': 'IFSC',
  'bank.bank_name': 'Bank', 'bank.branch': 'Branch',
}
const fileProblem = (f: File) =>
  !/\.(pdf|png|jpe?g)$/i.test(f.name) ? 'Please choose a PDF, JPG or PNG file.' : f.size > MAX_BYTES ? 'That file is over 10 MB.' : null

const blank = (): AppForm => ({
  vendor: { legal_name: '', trade_name: '', constitution: '', pan: '', gstin: '', cin: '', llpin: '', msme_number: '', goods_or_services: '', msme_declared: false },
  address: { line1: '', city: '', state: '', pincode: '' },
  contact: { name: '', designation: '', email: '', phone: '' },
  bank: { account_holder_name: '', account_number: '', ifsc: '', bank_name: '', branch: '', account_type: 'Current' },
  related_party: false,
})

/** A document slot: the test company's file, the vendor's own upload, or nothing. */
type Slot = { kind: 'test' } | { kind: 'file'; file: File } | { kind: 'none' }

export default function Apply() {
  const [companies, setCompanies] = useState<TestCompany[]>([])
  const [states, setStates] = useState<string[]>([])
  const [required, setRequired] = useState<Record<string, string[]>>({})
  const [test, setTest] = useState<TestCompany | null>(null)
  const [form, setForm] = useState<AppForm>(blank)
  const [slots, setSlots] = useState<Record<string, Slot>>({})
  const [fileErr, setFileErr] = useState<Record<string, string>>({})
  const [truthful, setTruthful] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [sent, setSent] = useState<{ case_id: string; run_id: string } | null>(null)
  const { setRole } = useRole()
  const nav = useNavigate()

  // Applying is something a vendor does: arrive in the vendor's view (only on arrival, so the switcher still works).
  useEffect(() => {
    setRole('vendor')
  }, [setRole])
  useEffect(() => {
    api.testCompanies().then(setCompanies).catch((e) => setErr(e.message))
    api.meta().then((m) => {
      setStates(m.states)
      setRequired(m.required_documents)
    })
  }, [])

  const v = form.vendor
  const docTypes = useMemo(() => {
    const need = [...(required[v.constitution] ?? [])]
    if (v.msme_declared) need.push(...(required.if_msme_declared ?? []))
    return need
  }, [required, v.constitution, v.msme_declared])
  const company = v.constitution === 'Private Limited Company'
  const llp = v.constitution === 'Limited Liability Partnership'

  const slot = (d: string): Slot => slots[d] ?? { kind: 'none' }
  // what the tester changed compared with the test company: shown on each field and summed up above Submit
  const ch = (section: 'vendor' | 'address' | 'contact' | 'bank', key: string) =>
    !!test && String((form[section] as Record<string, unknown>)[key] ?? '') !== String((test.form[section] as Record<string, unknown>)[key] ?? '')
  const changes = test
    ? (Object.entries(LABELS) as [string, string][]).filter(([path]) => {
        const [section, key] = path.split('.') as ['vendor' | 'address' | 'contact' | 'bank', string]
        return ch(section, key)
      }).map(([, label]) => label)
    : []
  const docsChanged = test ? docTypes.filter((d) => slot(d).kind !== 'test') : []

  const pick = (t: TestCompany | null) => {
    if ((changes.length || docsChanged.length) && !window.confirm('Switching discards the changes you made to this application. Continue?')) return
    setTest(t)
    setForm(t ? structuredClone(t.form) : blank())
    setSlots(t ? Object.fromEntries(t.documents.map((d) => [d, { kind: 'test' } as Slot])) : {})
    setFileErr({})
    setErr(null)
  }
  const set = (section: keyof AppForm, key: string, value: string | boolean) =>
    setForm((f) => ({ ...f, [section]: { ...(f[section] as Record<string, unknown>), [key]: value } }))

  const submit = async () => {
    setBusy(true)
    setErr(null)
    const fd = new FormData()
    fd.append('form', JSON.stringify({ ...form, information_is_true: truthful }))
    if (test) fd.append('test_company', test.key)
    const useTest = docTypes.filter((d) => slot(d).kind === 'test')
    fd.append('use_test_docs', useTest.join(','))
    docTypes.forEach((d) => {
      const s = slot(d)
      if (s.kind === 'file') fd.append(d, s.file)
    })
    try {
      setSent(await api.apply(fd))
      window.scrollTo(0, 0)
    } catch (e: any) {
      setErr(e.message)
    }
    setBusy(false)
  }

  return (
    <div className="min-h-screen bg-bone/60">
      <div className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-3xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-[#1f3a5f] text-[12px] font-semibold text-white">HR</span>
            <div className="text-sm font-medium">Halcyon Retail · Vendor onboarding</div>
          </div>
          <div className="flex items-center gap-4">
            <Link to="/portal" className="mono-label hover:!text-ink">← Supplier portal</Link>
            <div className="w-56">
              <RoleSwitcher compact />
            </div>
          </div>
        </div>
      </div>

      <div className="mx-auto max-w-3xl px-6 py-10">
        {sent ? (
          <Card className="rise p-8 text-center">
            <div className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-good text-white">✓</div>
            <h1 className="mb-2 text-xl font-medium">Application received</h1>
            <p className="mb-6 text-sm text-ink-2">
              We’re checking it now. You’ll hear back by email, and the supplier portal shows its status. Reference {sent.case_id}.
            </p>
            <div className="flex flex-wrap justify-center gap-3">
              <Button variant="secondary" onClick={() => nav('/portal')}>
                See it in the supplier portal
              </Button>
              <Button
                onClick={() => {
                  setRole('analyst')
                  nav(`/cases/${sent.case_id}?run=${sent.run_id}`)
                }}
              >
                Demo: watch the checks in the reviewer’s view →
              </Button>
            </div>
            <button onClick={() => (setSent(null), pick(test))} className="mt-6 text-xs text-ink-3 underline hover:text-ink">
              Apply again
            </button>
          </Card>
        ) : (
          <>
            <h1 className="mb-2 text-[26px] font-medium tracking-tight">Apply to become a Halcyon Retail supplier</h1>
            <p className="mb-8 text-[15px] text-ink-2">
              Tell us about your business and upload the documents listed below. We check everything automatically and tell you exactly what,
              if anything, is still needed.
            </p>

            <Card className="mb-6 border-accent/30 p-5">
              <div className="mb-1 flex items-baseline justify-between">
                <span className="text-[15px] font-medium">Trying it out? Start from a test company</span>
                <span className="mono-label !text-accent">For judges</span>
              </div>
              <p className="mb-4 text-[13px] leading-relaxed text-ink-2">
                The government registries here are simulated, so a real PAN or GSTIN won’t be found. These fictional businesses are registered, each in a
                known situation. Pick one to fill the form and attach its documents, then change anything: every check, including the registry and bank
                checks, runs on what you submit.
              </p>
              <div className="grid grid-cols-2 gap-2">
                {companies.map((t) => (
                  <button
                    key={t.key}
                    onClick={() => pick(t)}
                    className={cx(
                      'rounded-lg border px-3 py-2.5 text-left transition-colors',
                      test?.key === t.key ? 'border-accent bg-accent-soft/60' : 'border-line hover:border-line-2 hover:bg-bone/60',
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[13px] leading-snug font-medium">{t.name}</span>
                      <StatusPill status={t.expected_status} />
                    </div>
                    <div className="mt-1 text-xs leading-snug text-ink-3">{t.situation}</div>
                    {t.expected_reason !== 'all_checks_pass' && <div className="mt-0.5 text-xs text-ink-4">Expect: {REASONS[t.expected_reason] ?? t.expected_reason}</div>}
                  </button>
                ))}
              </div>
              {test && (
                <button onClick={() => pick(null)} className="mt-3 text-xs text-ink-3 underline hover:text-ink">
                  Clear and start blank
                </button>
              )}
            </Card>

            <div className="space-y-5">
              <Section title="Your business">
                <Field label="Legal name" value={v.legal_name} changed={ch('vendor', 'legal_name')} onChange={(x) => set('vendor', 'legal_name', x)} wide />
                <Field label="Trade name" value={v.trade_name} changed={ch('vendor', 'trade_name')} onChange={(x) => set('vendor', 'trade_name', x)} />
                <label className="block">
                  <Label className="mb-1">Type of business</Label>
                  <select
                    aria-label="Type of business"
                    value={v.constitution}
                    onChange={(e) => set('vendor', 'constitution', e.target.value)}
                    className="w-full rounded-md border border-line-2 bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
                  >
                    <option value="">Choose…</option>
                    {TYPES.map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                </label>
                <Field label="PAN" value={v.pan} changed={ch('vendor', 'pan')} onChange={(x) => set('vendor', 'pan', x.toUpperCase())} mono />
                <Field label="GSTIN" value={v.gstin} changed={ch('vendor', 'gstin')} onChange={(x) => set('vendor', 'gstin', x.toUpperCase())} mono />
                {company && <Field label="CIN" value={v.cin} changed={ch('vendor', 'cin')} onChange={(x) => set('vendor', 'cin', x.toUpperCase())} mono />}
                {llp && <Field label="LLPIN" value={v.llpin} changed={ch('vendor', 'llpin')} onChange={(x) => set('vendor', 'llpin', x.toUpperCase())} mono />}
                <Field label="What you supply" value={v.goods_or_services} changed={ch('vendor', 'goods_or_services')} onChange={(x) => set('vendor', 'goods_or_services', x)} wide />
                <label className="col-span-2 flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={v.msme_declared} onChange={(e) => set('vendor', 'msme_declared', e.target.checked)} />
                  We are registered as an MSME
                </label>
                {v.msme_declared && <Field label="MSME number" value={v.msme_number} changed={ch('vendor', 'msme_number')} onChange={(x) => set('vendor', 'msme_number', x.toUpperCase())} mono />}
              </Section>

              <Section title="Registered address">
                <Field label="Address" value={form.address.line1} changed={ch('address', 'line1')} onChange={(x) => set('address', 'line1', x)} wide />
                <Field label="City" value={form.address.city} changed={ch('address', 'city')} onChange={(x) => set('address', 'city', x)} />
                <label className="block">
                  <Label className="mb-1">State</Label>
                  <select
                    aria-label="State"
                    value={form.address.state}
                    onChange={(e) => set('address', 'state', e.target.value)}
                    className="w-full rounded-md border border-line-2 bg-paper px-3 py-2 text-sm outline-none focus:border-accent"
                  >
                    <option value="">Choose…</option>
                    {states.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </label>
                <Field label="PIN code" value={form.address.pincode} changed={ch('address', 'pincode')} onChange={(x) => set('address', 'pincode', x)} mono />
              </Section>

              <Section title="Contact">
                <Field label="Name" value={form.contact.name} changed={ch('contact', 'name')} onChange={(x) => set('contact', 'name', x)} />
                <Field label="Designation" value={form.contact.designation} changed={ch('contact', 'designation')} onChange={(x) => set('contact', 'designation', x)} />
                <Field label="Email" value={form.contact.email} changed={ch('contact', 'email')} onChange={(x) => set('contact', 'email', x)} />
                <Field label="Phone" value={form.contact.phone} changed={ch('contact', 'phone')} onChange={(x) => set('contact', 'phone', x)} />
              </Section>

              <Section title="Bank account for payments">
                <Field label="Account holder name" value={form.bank.account_holder_name} changed={ch('bank', 'account_holder_name')} onChange={(x) => set('bank', 'account_holder_name', x)} wide />
                <Field label="Account number" value={form.bank.account_number} changed={ch('bank', 'account_number')} onChange={(x) => set('bank', 'account_number', x)} mono />
                <Field label="IFSC" value={form.bank.ifsc} changed={ch('bank', 'ifsc')} onChange={(x) => set('bank', 'ifsc', x.toUpperCase())} mono />
                <Field label="Bank" value={form.bank.bank_name} changed={ch('bank', 'bank_name')} onChange={(x) => set('bank', 'bank_name', x)} />
                <Field label="Branch" value={form.bank.branch} changed={ch('bank', 'branch')} onChange={(x) => set('bank', 'branch', x)} />
              </Section>

              <Card className="p-5">
                <div className="mb-3 text-[15px] font-medium">Documents</div>
                {!v.constitution ? (
                  <p className="text-sm text-ink-3">Choose the type of business to see which documents we need.</p>
                ) : (
                  <div className="space-y-2">
                    {docTypes.map((d) => {
                      const s = slot(d)
                      return (
                        <div key={d}>
                          <div
                            className={cx(
                              'flex items-center justify-between gap-3 rounded-md border border-dashed px-4 py-3 text-sm',
                              s.kind === 'none' ? 'border-line-2' : 'border-good bg-good-soft/40',
                            )}
                          >
                            <span className="min-w-0">
                              <span className="font-medium">{DOCS[d] ?? d}</span>
                              <span className="ml-2 text-ink-3">
                                {s.kind === 'test' ? 'test company’s document' : s.kind === 'file' ? s.file.name : 'not attached · PDF, JPG or PNG'}
                              </span>
                            </span>
                            <span className="flex shrink-0 items-center gap-3 text-[13px]">
                              {s.kind === 'test' && test && (
                                <a href={api.testDocUrl(test.key, d)} download className="text-ink-3 underline hover:text-ink">
                                  Download
                                </a>
                              )}
                              {s.kind !== 'none' && (
                                <button onClick={() => setSlots({ ...slots, [d]: { kind: 'none' } })} className="text-ink-3 underline hover:text-ink">
                                  Remove
                                </button>
                              )}
                              <label className="cursor-pointer text-accent">
                                {s.kind === 'none' ? 'Upload' : 'Replace'}
                                <input
                                  type="file"
                                  accept=".pdf,.png,.jpg,.jpeg"
                                  className="hidden"
                                  onChange={(e) => {
                                    const f = e.target.files?.[0]
                                    if (!f) return
                                    const problem = fileProblem(f)
                                    setFileErr({ ...fileErr, [d]: problem ?? '' })
                                    if (!problem) setSlots({ ...slots, [d]: { kind: 'file', file: f } })
                                  }}
                                />
                              </label>
                            </span>
                          </div>
                          {fileErr[d] && <p className="mt-1 text-[13px] text-bad">{fileErr[d]}</p>}
                        </div>
                      )
                    })}
                  </div>
                )}
              </Card>

              <Card className="space-y-3 p-5 text-sm">
                <div>
                  <div className="mb-1.5">Is anyone at Halcyon Retail related to this business (a director, partner or family member)?</div>
                  <div className="flex gap-1 rounded-md bg-bone p-0.5" role="radiogroup" aria-label="Related to someone at Halcyon Retail">
                    {[
                      [false, 'No'],
                      [true, 'Yes'],
                    ].map(([val, label]) => (
                      <button
                        key={String(val)}
                        type="button"
                        role="radio"
                        aria-checked={form.related_party === val}
                        onClick={() => setForm({ ...form, related_party: val as boolean })}
                        className={cx('rounded px-4 py-1 text-xs', form.related_party === val ? 'bg-raised font-medium shadow-sm' : 'text-ink-3')}
                      >
                        {label as string}
                      </button>
                    ))}
                  </div>
                </div>
                <label className="flex items-start gap-2">
                  <input
                    type="checkbox"
                    aria-label="Information is true"
                    className="mt-0.5"
                    checked={truthful}
                    onChange={(e) => setTruthful(e.target.checked)}
                  />
                  The information above is true, and the documents are genuine
                </label>
              </Card>

              {test && (
                <div className={cx('rounded-md px-4 py-2.5 text-sm', changes.length || docsChanged.length ? 'bg-accent-soft text-ink' : 'bg-bone text-ink-2')}>
                  {changes.length || docsChanged.length ? (
                    <>
                      <span className="font-medium">You changed:</span>{' '}
                      {[...changes, ...docsChanged.map((d) => `${DOCS[d] ?? d} (${slot(d).kind === 'file' ? 'your upload' : 'removed'})`)].join(', ')}
                    </>
                  ) : (
                    <>No changes: this is {test.name} exactly as registered. Change any field or document to see what gets caught.</>
                  )}
                </div>
              )}
              {err && <Card className="p-4 text-sm text-bad">{err}</Card>}
              <div className="flex items-center justify-between">
                <span className="text-xs text-ink-3">We check only what you send; anything missing gets one clear question.</span>
                <Button onClick={submit} disabled={busy || !v.legal_name.trim() || !v.constitution || !truthful}>
                  {busy ? 'Sending…' : 'Submit application'}
                </Button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card className="p-5">
      <div className="mb-3 text-[15px] font-medium">{title}</div>
      <div className="grid grid-cols-2 gap-3">{children}</div>
    </Card>
  )
}

function Field({ label, value, onChange, mono, wide, changed }: { label: string; value: string; onChange: (v: string) => void; mono?: boolean; wide?: boolean; changed?: boolean }) {
  return (
    <label className={cx('block', wide && 'col-span-2')}>
      <Label className="mb-1">
        {label}
        {changed && <span className="ml-2 rounded bg-accent-soft px-1.5 py-px font-mono text-[10px] text-accent normal-case">changed</span>}
      </Label>
      <input
        aria-label={label}
        value={value}
        maxLength={200}
        onChange={(e) => onChange(e.target.value)}
        className={cx('w-full rounded-md border bg-paper px-3 py-2 text-sm outline-none focus:border-accent', changed ? 'border-accent' : 'border-line-2', mono && 'font-mono')}
      />
    </label>
  )
}
