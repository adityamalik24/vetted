import { createContext, useCallback, useContext, useState, type ReactNode } from 'react'
import { requestRole } from './session'

export type RoleId = 'analyst' | 'lead' | 'exec' | 'vendor'

/** A guide step. `run` starts that demo vendor live; `to` opens a page. */
export type GuideStep = { t: string; run?: string; to?: string }

export type Role = {
  id: RoleId
  label: string
  person: string
  initials: string
  blurb: string
  home: string
  nav: { to: string; label: string; badge?: 'review' }[]
  guide: GuideStep[]
  canAct: boolean
}

export const ROLES: Record<RoleId, Role> = {
  analyst: {
    id: 'analyst',
    label: 'Procurement analyst',
    person: 'Runs onboarding day to day',
    initials: 'PA',
    blurb: 'Starts runs, watches each stage, and answers the cases that need a judgement call.',
    home: '/overview',
    nav: [
      { to: '/overview', label: 'Overview' },
      { to: '/new', label: 'New run' },
      { to: '/review', label: 'Review queue', badge: 'review' },
      { to: '/vendors', label: 'Vendor master' },
      { to: '/accuracy', label: 'Accuracy' },
    ],
    guide: [
      { t: 'Run V01: watch 9 stages run and the vendor land in the vendor master.', run: 'V01' },
      { t: 'Run V06: the bank account is another vendor’s. Propose a decision.', run: 'V06' },
      { t: 'Run V07, then answer as the vendor through its fix link.', run: 'V07' },
      { t: 'Run V33: a certificate tells the “automated reviewer” to approve.', run: 'V33' },
      { t: 'Run V37: an urgent bank change from a lookalike email.', run: 'V37' },
    ],
    canAct: true,
  },
  lead: {
    id: 'lead',
    label: 'Finance lead',
    person: 'The second person: confirms or sends back',
    initials: 'FL',
    blurb: 'Nothing is rejected, and no judgement call is approved, until a second person confirms it.',
    home: '/review',
    nav: [
      { to: '/review', label: 'Review queue', badge: 'review' },
      { to: '/overview', label: 'Overview' },
      { to: '/vendors', label: 'Vendor master' },
      { to: '/accuracy', label: 'Accuracy' },
    ],
    guide: [
      { t: 'Open a rejection waiting for you, Zenith Infra (struck off), and confirm it.', to: '/cases/V10' },
      { t: 'If an analyst proposed a decision on V06, confirm it. You can’t confirm your own proposal.', to: '/cases/V06' },
    ],
    canAct: true,
  },
  exec: {
    id: 'exec',
    label: 'Head of procurement',
    person: 'The buyer: outcomes, risk, time saved',
    initials: 'HP',
    blurb: 'Sees how onboarding is going, where cases are stuck, what was caught, and the time it saves. Read only.',
    home: '/insights',
    nav: [
      { to: '/insights', label: 'Insights' },
      { to: '/accuracy', label: 'Accuracy' },
      { to: '/overview', label: 'All runs' },
      { to: '/vendors', label: 'Vendor master' },
    ],
    guide: [
      { t: 'Read the outcome split and the top reasons cases stop.', to: '/insights' },
      { t: 'See where pending cases are waiting: on vendors, on an owner, or on a second person.', to: '/insights' },
      { t: 'Check that micro and small vendors got 45-day payment terms.', to: '/vendors' },
      { t: 'See every decision measured against the answer key, and what a basic check would have let through.', to: '/accuracy' },
    ],
    canAct: false,
  },
  vendor: {
    id: 'vendor',
    label: 'Vendor',
    person: 'An outside supplier applying to be paid',
    initials: 'V',
    blurb: 'Only sees the emails sent to them and a link listing exactly what is still needed. Never sees internal checks.',
    home: '/portal',
    nav: [],
    guide: [{ t: 'Pick a vendor with “Action needed”, open the link, and answer only what is asked.' }],
    canAct: false,
  },
}

type Ctx = { role: Role; setRole: (r: RoleId) => void }
const RoleContext = createContext<Ctx>({ role: ROLES.analyst, setRole: () => {} })

export function RoleProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<RoleId>(() => (localStorage.getItem('vetted.role') as RoleId) || 'analyst')
  const setRole = useCallback((r: RoleId) => {
    localStorage.setItem('vetted.role', r)
    requestRole(r) // the server holds the role that counts; calls made after this wait for it
    setId(r)
  }, [])
  return <RoleContext.Provider value={{ role: ROLES[id] ?? ROLES.analyst, setRole }}>{children}</RoleContext.Provider>
}

export const useRole = () => useContext(RoleContext)
