import { RoleSwitcher } from '../Layout'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { DOCS } from '../labels'
import { useRole } from '../role'
import { Button, Card, Label, cx } from '../ui'

const FIELD_ASKS: Record<string, { field: string; label: string }> = {
  pan_is_individual: { field: 'vendor.pan', label: 'Business PAN' },
  pan_type_mismatch: { field: 'vendor.pan', label: 'Business PAN' },
  pan_name_mismatch: { field: 'vendor.pan', label: 'Business PAN' },
  pan_format: { field: 'vendor.pan', label: 'Business PAN' },
  pan_not_found: { field: 'vendor.pan', label: 'Business PAN' },
  gstin_format: { field: 'vendor.gstin', label: 'GSTIN' },
  gstin_pan_mismatch: { field: 'vendor.gstin', label: 'GSTIN' },
  gstin_not_found: { field: 'vendor.gstin', label: 'GSTIN' },
  gstin_state_mismatch: { field: 'vendor.gstin', label: 'GSTIN' },
  cin_format: { field: 'vendor.cin', label: 'CIN / LLPIN' },
  company_not_found: { field: 'vendor.cin', label: 'CIN / LLPIN' },
  msme_not_found: { field: 'vendor.msme_number', label: 'MSME number' },
  ifsc_format: { field: 'bank.ifsc', label: 'IFSC' },
  ifsc_unknown: { field: 'bank.ifsc', label: 'IFSC' },
  bank_account_not_verified: { field: 'bank.account_number', label: 'Account number' },
}
const DOC_FOR: Record<string, string> = { bank_holder_not_entity: 'cancelled_cheque', pan_is_individual: 'pan_card' }
const MAX_BYTES = 10 * 1024 * 1024
// the server checks the same and more (the file's contents); this only saves a wasted upload
const fileProblem = (f: File) =>
  !/\.(pdf|png|jpe?g)$/i.test(f.name) ? 'Please choose a PDF, JPG or PNG file.' : f.size > MAX_BYTES ? 'That file is over 10 MB. Please choose a smaller scan.' : null

export default function FixPage() {
  const { token = '' } = useParams()
  const [v, setV] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [files, setFiles] = useState<Record<string, File>>({})
  const [fields, setFields] = useState<Record<string, string>>({})
  const [fileErr, setFileErr] = useState<Record<string, string>>({})
  const [sent, setSent] = useState<{ case_id: string; run_id: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const { setRole } = useRole()
  const nav = useNavigate()

  useEffect(() => {
    api.fix(token).then(setV).catch((e) => setErr(e.message))
  }, [token])

  const slotsFor = (a: any): string[] => {
    if (a.doc) return [a.doc]
    if (DOC_FOR[a.code]) return [DOC_FOR[a.code]]
    return []
  }

  // Asks the vendor answers outside this page (linking PAN and Aadhaar): nothing to upload, just check again.
  const elsewhere = (a: any) => !slotsFor(a).length && !FIELD_ASKS[a.code]
  const onlyElsewhere = !!v?.asks.length && v.asks.every(elsewhere)
  const ready = onlyElsewhere || !!Object.keys(files).length || !!Object.keys(fields).length

  const submit = async (useSample = false) => {
    setBusy(true)
    const fd = new FormData()
    if (useSample) fd.append('use_sample', 'true')
    Object.entries(files).forEach(([k, f]) => fd.append(k, f))
    Object.entries(fields).forEach(([k, val]) => fd.append(k, val))
    try {
      setSent(await api.submitFix(token, fd))
    } catch (e: any) {
      setErr(e.message)
    }
    setBusy(false)
  }

  return (
    <div className="min-h-screen bg-bone/60">
      <div className="border-b border-line bg-paper">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-6 py-4">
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
      <div className="mx-auto max-w-2xl px-6 py-10">
        {err && <Card className="p-6 text-sm text-bad">{err}</Card>}
        {!v && !err && <div className="text-sm text-ink-3">Loading…</div>}
        {v && !sent && (
          <>
            <h1 className="mb-2 text-[26px] font-medium tracking-tight">
              Hi {v.contact.split(' ')[0]}, we need {v.asks.length === 1 ? 'one more thing' : `${v.asks.length} more things`}
            </h1>
            <p className="mb-8 text-[15px] text-ink-2">
              Everything else in your application for {v.vendor} is already checked. Send only what’s listed below.
            </p>
            {v.used ? (
              <Card className="p-6 text-sm">This link has already been used. Thank you!</Card>
            ) : (
              <div className="space-y-3">
                {v.asks.map((a: any, i: number) => {
                  const slots = slotsFor(a)
                  const fa = FIELD_ASKS[a.code]
                  return (
                    <Card key={i} className="p-5">
                      <div className="flex gap-4">
                        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[11px] text-paper">{i + 1}</span>
                        <div className="flex-1 space-y-3">
                          <p className="text-[15px] leading-relaxed">{a.ask}</p>
                          {elsewhere(a) && (
                            <p className="rounded-md bg-bone px-3 py-2 text-[13px] text-ink-3">Nothing to upload here. Press Check again once it’s done.</p>
                          )}
                          {fa && (
                            <label className="block">
                              <Label className="mb-1">{fa.label}</Label>
                              <input
                                className="w-full rounded-md border border-line-2 bg-paper px-3 py-2 font-mono text-sm outline-none focus:border-accent"
                                value={fields[fa.field] ?? ''}
                                onChange={(e) => setFields({ ...fields, [fa.field]: e.target.value.toUpperCase() })}
                              />
                            </label>
                          )}
                          {slots.map((t) => (
                            <label
                              key={t}
                              className={cx(
                                'flex cursor-pointer items-center justify-between rounded-md border border-dashed px-4 py-3 text-sm',
                                files[t] ? 'border-good bg-good-soft/50' : 'border-line-2 hover:border-ink-4',
                              )}
                            >
                              <span>
                                <span className="font-medium">{DOCS[t] ?? t}</span>
                                <span className="ml-2 text-ink-3">{files[t] ? files[t].name : 'PDF, JPG or PNG'}</span>
                              </span>
                              <span className="text-accent">{files[t] ? 'Change' : 'Upload'}</span>
                              <input
                                type="file"
                                accept=".pdf,.png,.jpg,.jpeg"
                                className="hidden"
                                onChange={(e) => {
                                  const f = e.target.files?.[0]
                                  if (!f) return
                                  const problem = fileProblem(f)
                                  setFileErr({ ...fileErr, [t]: problem ?? '' })
                                  if (problem) {
                                    const rest = { ...files }
                                    delete rest[t]
                                    setFiles(rest)
                                  } else setFiles({ ...files, [t]: f })
                                }}
                              />
                            </label>
                          ))}
                          {slots.map((t) => fileErr[t] && <p key={`${t}-err`} className="text-[13px] text-bad">{fileErr[t]}</p>)}
                        </div>
                      </div>
                    </Card>
                  )
                })}
                <div className="flex items-center justify-between pt-4">
                  {v.sample_fix ? (
                    <button onClick={() => submit(true)} disabled={busy} className="text-xs text-ink-3 underline hover:text-ink">
                      Demo: use the prepared resubmission
                    </button>
                  ) : (
                    <span />
                  )}
                  <Button onClick={() => submit(false)} disabled={busy || !ready}>
                    {busy ? 'Sending…' : onlyElsewhere ? 'Check again' : 'Send'}
                  </Button>
                </div>
                <p className="pt-2 text-[13px] leading-relaxed text-ink-3">
                  What happens next: we re-check only what you send, usually within a minute, and email you the result. Your other
                  details are already verified and won’t be asked for again. This link works once.
                </p>
              </div>
            )}
          </>
        )}
        {sent && (
          <Card className="rise p-8 text-center">
            <div className="mx-auto mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-good text-white">✓</div>
            <h2 className="mb-2 text-xl font-medium">Thanks, we’re checking it now</h2>
            <p className="mb-6 text-sm text-ink-2">You’ll hear back by email shortly. You don’t need to do anything else.</p>
            <button
              onClick={() => {
                setRole('analyst')
                nav(`/cases/${sent.case_id}?run=${sent.run_id}`)
              }}
              className="text-xs text-ink-3 underline"
            >
              Demo: watch the re-check in the reviewer’s view →
            </button>
          </Card>
        )}
      </div>
    </div>
  )
}
