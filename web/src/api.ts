export type Evidence = { label: string; value: string; status?: string }
export type Finding = {
  id: string
  stage: number
  title: string
  result: 'pass' | 'fail' | 'warn' | 'info' | 'skip'
  outcome: null | 'reject' | 'pending_vendor' | 'pending_internal'
  code: string | null
  detail: string
  evidence: Evidence[]
  ask: string | null
  owner: string | null
  question: string | null
  doc: string | null
  reused: boolean
}
export type Ask = { check: string; code: string; ask: string; doc: string | null }
export type Decision = {
  status: 'approved' | 'pending' | 'rejected'
  lane: null | 'vendor' | 'internal' | 'reject'
  primary_reason: string
  headline: string
  reasons: { code: string; detail: string; outcome: string; check: string }[]
  vendor_asks: Ask[]
  owner: string | null
  owner_question: string | null
  needs_second_person: boolean
  reviewer_signals: string[]
  msme_type: string | null
  payment_terms_days: number | null
  counts: Record<string, number>
  reused: number
  checks: number
  vendor_id?: string
  fix_token?: string
}
export type Stage = { n: number; name: string; blurb: string }
export type CaseRow = {
  id: string
  source: string
  submission_id: string
  vendor_name: string
  constitution: string
  status: string
  lane: string | null
  primary_reason: string | null
  owner: string | null
  review_state: string | null
  current_version: number
  updated_at: number
  vendor_id: string | null
  duration_ms: number | null
  headline: string | null
  asks: number
  checks: number | null
  signals: number
  request: { type: string; vendor_id: string } | null
}
export type Run = {
  id: string
  version: number
  mode: string
  state: string
  started_at: number
  finished_at: number | null
  duration_ms: number | null
  policy_version: number
  decision: Decision | null
  result: { findings: Finding[]; decision: Decision; reads: Record<string, any> } | null
}
export type CaseDetail = {
  case: CaseRow
  versions: { version: number; submitted_at: string; submission: any; changed: string[] }[]
  runs: Run[]
  messages: { id: number; version: number; audience: string; subject: string; body: string; source: string; ts: number; to: string | null }[]
  reviews: { id: number; action: string; actor: string; note: string; ts: number }[]
  fix_link: { token: string; used_at: number | null } | null
}
export type Metrics = {
  cases: number
  approved: number
  pending: number
  rejected: number
  touchless: number
  touchless_rate: number
  median_seconds: number | null
  followup_rounds: number
  vendor_asks: number
  human_minutes: number
  hours_saved: number
  assumptions: Record<string, number>
  awaiting: { owner: number; checker: number; vendor: number }
}
export type Sample = {
  key: string
  submission_id: string
  vendor: string
  constitution: string
  documents: string[]
  msme: boolean
  case: { status: string; lane: string; primary_reason: string } | null
  demo: boolean
  request: { type: string; vendor_id: string } | null
}

export type EvalCase = {
  submission_id: string
  case: string
  version: number
  vendor: string
  kind: 'designed' | 'routine'
  bank_change: boolean
  expected: { status: string; reason: string }
  actual: { status: string; reason: string }
  match: boolean
  basic: string
  basic_problems: string[]
  checks: number
}
export type Evaluation = {
  computed_at: number
  duration_ms: number
  policy_today: string
  total: number
  matched: number
  status_matched: number
  confusion: Record<string, Record<string, number>>
  should_stop: number
  stopped: number
  false_approvals: string[]
  false_stops: string[]
  basic_approved: number
  basic_false_approvals: string[]
  cases: EvalCase[]
}
export type EvalStatus = { state: 'idle' | 'running' | 'done' | 'error'; done: number; total: number; error: string | null; result: Evaluation | null }

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = r.statusText
    try {
      msg = (await r.json()).detail ?? msg
    } catch {
      /* not json */
    }
    throw new Error(msg)
  }
  return r.json()
}

export const api = {
  meta: () => fetch('/api/meta').then(j<{ buyer: string; stages: Stage[]; policy_version: number; actors: Record<string, string> }>),
  samples: () => fetch('/api/samples').then(j<Sample[]>),
  cases: () => fetch('/api/cases').then(j<CaseRow[]>),
  case: (id: string) => fetch(`/api/cases/${id}`).then(j<CaseDetail>),
  metrics: () => fetch('/api/metrics').then(j<Metrics>),
  vendors: () => fetch('/api/vendor-master').then(j<any[]>),
  run: (sample: string) =>
    fetch('/api/runs', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ sample }) }).then(
      j<{ run_id: string; case_id: string; version: number }>,
    ),
  review: (id: string, action: string, actor: string, note = '') =>
    fetch(`/api/cases/${id}/review`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ action, actor, note }),
    }).then(j<CaseRow>),
  runWaiting: () => fetch('/api/runs/waiting', { method: 'POST' }).then(j<{ started: string[] }>),
  reset: () => fetch('/api/demo/reset', { method: 'POST' }).then(j<{ ok: boolean }>),
  fix: (token: string) => fetch(`/api/fix/${token}`).then(j<any>),
  submitFix: (token: string, body: FormData) =>
    fetch(`/api/fix/${token}`, { method: 'POST', body }).then(j<{ run_id: string; case_id: string; version: number }>),
  exportUrl: (id: string) => `/api/cases/${id}/export`,
  evaluation: () => fetch('/api/evaluation').then(j<EvalStatus>),
  runEvaluation: () => fetch('/api/evaluation/run', { method: 'POST' }).then(j<EvalStatus>),
  docUrl: (caseId: string, version: number, type: string) => `/api/cases/${caseId}/v/${version}/doc/${type}`,
}
