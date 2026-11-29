import { createContext, useContext, useState, type ReactNode } from 'react'

export type RoleId = 'analyst' | 'lead' | 'exec' | 'vendor'

export type Role = {
  id: RoleId
  label: string
  person: string
  initials: string
  blurb: string
  home: string
  nav: { to: string; label: string; badge?: 'review' }[]
  guide: string[]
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
    ],
    guide: [
      'Open New run and run V01: watch the 9 stages fill in live, then see the vendor written to the vendor master.',
      'Run V06: every field looks fine, but the bank account belongs to another vendor. Propose a decision.',
      'Run V07, then open the vendor’s fix link from the decision card.',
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
    ],
    guide: [
      'Open a rejection waiting for you (for example Zenith Infra, struck off) and confirm it.',
      'If an analyst proposed a decision on V06, confirm it here. You can’t confirm a proposal you made yourself.',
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
      { to: '/overview', label: 'All runs' },
      { to: '/vendors', label: 'Vendor master' },
    ],
    guide: [
      'Read the outcome split and the top reasons cases stop.',
      'See where pending cases are waiting: on vendors, on an owner, or on a second person.',
      'Check that micro and small vendors were set up with 45-day payment terms.',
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
    guide: ['Pick a vendor with “Action needed”, open the link, and answer only what is asked.'],
    canAct: false,
  },
}

type Ctx = { role: Role; setRole: (r: RoleId) => void }
const RoleContext = createContext<Ctx>({ role: ROLES.analyst, setRole: () => {} })

export function RoleProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState<RoleId>(() => (localStorage.getItem('vetted.role') as RoleId) || 'analyst')
  const setRole = (r: RoleId) => {
    localStorage.setItem('vetted.role', r)
    setId(r)
  }
  return <RoleContext.Provider value={{ role: ROLES[id] ?? ROLES.analyst, setRole }}>{children}</RoleContext.Provider>
}

export const useRole = () => useContext(RoleContext)
