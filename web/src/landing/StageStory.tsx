import { AnimatePresence, animate, motion, useMotionValueEvent, useScroll, useTransform } from 'motion/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { cx } from '../ui'

/* Everything below is V01's real (synthetic) data, as the pipeline sees it. */
const V = {
  name: 'Vertex Packaging Solutions Private Limited',
  gstin: '27DKQCV9385U1ZY',
  pan: 'DKQCV9385U',
  cin: 'U17029MH2018PTC153811',
  ifsc: 'XBCB0669530',
  acct: '••••••••••• 6181',
  bankName: 'VERTEX PACKAGING SOLUTIONS PVT LTD',
}

export const STAGES = [
  { t: 'Completeness', d: 'Every form field, and the documents this business type needs.' },
  { t: 'Documents', d: 'Right document in each slot, sharp enough to read, no editing traces.' },
  { t: 'Read documents', d: 'OCR reads the IDs on every page and compares them with the form.' },
  { t: 'ID rules', d: 'GSTIN check digit and state, PAN type, and the PAN inside the GSTIN.' },
  { t: 'Registries', d: 'GST, PAN, company status at MCA and MSME, looked up live.' },
  { t: 'Bank account', d: 'A ₹1 penny drop returns the real account holder’s name.' },
  { t: 'Vendor master', d: 'Already a vendor? Bank account used by someone else? Related parties?' },
  { t: 'Decide', d: 'Fixed rules turn the findings into one status and one reason.' },
  { t: 'Act', d: 'Write the vendor record, send the fix link, or route to an owner.' },
]

export default function StageStory() {
  const ref = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end end'] })
  const [i, setI] = useState(0)
  useMotionValueEvent(scrollYProgress, 'change', (p) => setI(Math.min(STAGES.length - 1, Math.max(0, Math.floor(p * STAGES.length)))))
  const fill = useTransform(scrollYProgress, [0, 1], ['0%', '100%'])

  return (
    <div ref={ref} style={{ height: `${STAGES.length * 60 + 100}vh` }} className="relative">
      <div className="sticky top-0 flex h-screen items-center overflow-hidden">
        <div className="dot-grid pointer-events-none absolute inset-0 opacity-40 [mask-image:radial-gradient(ellipse_at_center,black,transparent_70%)]" />
        <div className="relative mx-auto grid w-full max-w-6xl grid-cols-1 items-center gap-12 px-8 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
          {/* stage rail */}
          <div className="hidden lg:block">
            <div className="mono-label mb-6">SUB-V01 · Vertex Packaging · live pipeline</div>
            <div className="relative pl-7">
              <div className="absolute top-2 bottom-2 left-[7px] w-px bg-line" />
              <motion.div style={{ height: fill }} className="absolute top-2 left-[7px] w-px bg-accent" />
              {STAGES.map((s, k) => (
                <div key={s.t} className="relative py-[7px]">
                  <span
                    className={cx(
                      'absolute top-[13px] -left-7 h-[15px] w-[15px] rounded-full border-2 transition-all duration-300',
                      k < i ? 'border-accent bg-accent' : k === i ? 'pulse border-accent bg-paper' : 'border-line-2 bg-paper',
                    )}
                  />
                  <div className={cx('flex items-baseline gap-3 transition-all duration-300', k === i ? 'translate-x-1' : '')}>
                    <span className={cx('font-mono text-[11px] transition-colors', k <= i ? 'text-accent' : 'text-ink-4')}>{String(k + 1).padStart(2, '0')}</span>
                    <span className={cx('text-[19px] tracking-tight transition-colors duration-300', k === i ? 'font-medium text-ink' : k < i ? 'text-ink-3' : 'text-ink-4')}>{s.t}</span>
                  </div>
                  <AnimatePresence initial={false}>
                    {k === i && (
                      <motion.div
                        initial={{ height: 0, opacity: 0 }}
                        animate={{ height: 'auto', opacity: 1 }}
                        exit={{ height: 0, opacity: 0 }}
                        transition={{ duration: 0.35 }}
                        className="overflow-hidden pl-8 text-[14px] leading-relaxed text-ink-3"
                      >
                        <div className="pt-1 pb-1">{s.d}</div>
                      </motion.div>
                    )}
                  </AnimatePresence>
                </div>
              ))}
            </div>
          </div>

          {/* stage visual */}
          <div>
            <div className="mb-3 flex items-center justify-between lg:hidden">
              <span className="text-lg font-medium">{STAGES[i].t}</span>
              <span className="font-mono text-xs text-ink-4">{String(i + 1).padStart(2, '0')} / 09</span>
            </div>
            <div className="relative h-[460px] overflow-hidden rounded-2xl border border-line bg-raised shadow-[0_1px_2px_rgba(0,0,0,0.04),0_30px_80px_-30px_rgba(0,40,120,0.25)]">
              <div className="flex items-center gap-2 border-b border-line px-5 py-3">
                <span className="h-2.5 w-2.5 rounded-full bg-line-2" />
                <span className="h-2.5 w-2.5 rounded-full bg-line-2" />
                <span className="h-2.5 w-2.5 rounded-full bg-line-2" />
                <span className="ml-3 font-mono text-[11px] text-ink-4">stage {String(i + 1).padStart(2, '0')} · {STAGES[i].t.toLowerCase()}</span>
                <span className="ml-auto inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" /> live
                </span>
              </div>
              <AnimatePresence mode="wait">
                <motion.div
                  key={i}
                  initial={{ opacity: 0, y: 24, filter: 'blur(8px)' }}
                  animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                  exit={{ opacity: 0, y: -16, filter: 'blur(6px)' }}
                  transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
                  className="absolute inset-x-0 top-[45px] bottom-0 p-7"
                >
                  {VISUALS[i]()}
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ small pieces */

const stag = (k: number, base = 0.08) => ({
  initial: { opacity: 0, x: -10 },
  animate: { opacity: 1, x: 0 },
  transition: { delay: 0.15 + k * base, duration: 0.35 },
})

function Tick({ delay = 0, tone = 'good' }: { delay?: number; tone?: 'good' | 'warn' }) {
  return (
    <motion.span
      initial={{ scale: 0 }}
      animate={{ scale: 1 }}
      transition={{ delay, type: 'spring', stiffness: 500, damping: 22 }}
      className={cx('flex h-5 w-5 shrink-0 items-center justify-center rounded-full', tone === 'good' ? 'bg-good-soft text-good' : 'bg-warn-soft text-warn')}
    >
      <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
        <motion.path d="M3.5 8.5l3 3 6-7" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: delay + 0.1, duration: 0.3 }} />
      </svg>
    </motion.span>
  )
}

function Row({ k, children, right }: { k: number; children: ReactNode; right?: ReactNode }) {
  return (
    <motion.div {...stag(k)} className="flex items-center gap-3 rounded-lg border border-line px-3.5 py-2.5">
      <Tick delay={0.25 + k * 0.08} />
      <span className="flex-1 truncate text-[14px]">{children}</span>
      {right && <span className="font-mono text-[11px] text-ink-4">{right}</span>}
    </motion.div>
  )
}

function Num({ to, dur = 1.1 }: { to: number; dur?: number }) {
  const [v, setV] = useState(0)
  useEffect(() => {
    const c = animate(0, to, { duration: dur, ease: 'easeOut', onUpdate: (x) => setV(Math.round(x)) })
    return () => c.stop()
  }, [to, dur])
  return <>{v}</>
}

function DocMock({ scan }: { scan?: boolean }) {
  return (
    <div className="relative h-full overflow-hidden rounded-lg border border-line bg-[#fbfaf7] p-4 font-mono text-[10px] leading-relaxed text-ink-3">
      <div className="mb-1 text-center text-[9px] tracking-widest text-ink-4">GOVERNMENT OF INDIA</div>
      <div className="mb-3 text-center text-[11px] font-semibold text-ink-2">FORM GST REG-06 · Registration Certificate</div>
      <div className="space-y-1.5">
        <div>
          Registration Number <span data-hit className="rounded bg-accent/10 px-1 text-ink outline outline-accent/40">{V.gstin}</span>
        </div>
        <div>
          Legal Name <span className="text-ink-2">{V.name.toUpperCase()}</span>
        </div>
        <div>Trade Name VERTEX PACKAGING</div>
        <div>Constitution Private Limited Company</div>
        <div>Address Plot 14, MIDC Bhosari, Pune 411026</div>
        <div>Date of Liability 14/03/2018</div>
      </div>
      <div className="absolute right-4 bottom-4 h-12 w-12 rounded-full border border-dashed border-ink-4/50" />
      {scan && (
        <motion.div
          initial={{ top: '-10%' }}
          animate={{ top: '105%' }}
          transition={{ duration: 1.6, repeat: Infinity, repeatDelay: 0.3, ease: 'easeInOut' }}
          className="absolute inset-x-0 h-10 bg-gradient-to-b from-transparent via-accent/20 to-transparent"
        >
          <div className="absolute inset-x-0 bottom-1/2 h-px bg-accent shadow-[0_0_12px_2px_rgba(0,94,255,0.6)]" />
        </motion.div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------------ one visual per stage */

const VISUALS: (() => ReactNode)[] = [
  // 1 completeness
  () => (
    <div className="flex h-full flex-col">
      <div className="mb-4 flex items-baseline justify-between">
        <div className="text-[15px] font-medium">Private limited company + MSME declared</div>
        <div className="font-mono text-xs text-ink-4">
          <Num to={5} /> / 5 documents
        </div>
      </div>
      <div className="space-y-2">
        {['GST certificate', 'PAN card', 'Certificate of incorporation', 'Cancelled cheque', 'MSME certificate'].map((d, k) => (
          <Row key={d} k={k} right={k === 0 ? 'pdf' : 'png'}>
            {d}
          </Row>
        ))}
      </div>
      <motion.div {...stag(6)} className="mt-auto rounded-lg bg-bone/70 px-4 py-3 text-[13px] text-ink-2">
        All <span className="font-medium text-ink">10 required form fields</span> filled, including CIN and MSME number.
      </motion.div>
    </div>
  ),
  // 2 documents
  () => (
    <div className="grid h-full grid-cols-[1fr_1fr] gap-5">
      <DocMock />
      <div className="flex flex-col gap-3">
        <motion.div {...stag(0)} className="rounded-lg border border-line p-4">
          <div className="mono-label mb-2">Sharpness</div>
          <div className="text-[32px] leading-none font-medium tabular-nums">
            <Num to={412} />
          </div>
          <div className="relative mt-3 h-2 rounded-full bg-bone">
            <motion.div initial={{ width: 0 }} animate={{ width: '82%' }} transition={{ duration: 1.1, ease: 'easeOut' }} className="h-full rounded-full bg-good" />
            <div className="absolute top-[-4px] left-[30%] h-4 w-px bg-ink-3" />
          </div>
          <div className="mt-1.5 text-[11px] text-ink-4">needs 150 to be read</div>
        </motion.div>
        <motion.div {...stag(2)} className="flex items-center gap-2 rounded-lg border border-line px-3 py-2.5 text-[13px]">
          <Tick delay={0.4} /> Recognised as a GST certificate
        </motion.div>
        <motion.div {...stag(3)} className="flex items-center gap-2 rounded-lg border border-line px-3 py-2.5 text-[13px]">
          <Tick delay={0.5} /> No editing software in the file
        </motion.div>
        <motion.div {...stag(4)} className="text-[12px] leading-relaxed text-ink-3">
          A blurry photo only ever gets a polite “please upload again”. Never a rejection.
        </motion.div>
      </div>
    </div>
  ),
  // 3 read
  () => (
    <div className="grid h-full grid-cols-[1fr_1fr] gap-5">
      <DocMock scan />
      <div className="flex flex-col gap-2.5">
        <div className="mono-label">Read from page vs typed on form</div>
        {[
          ['GSTIN', V.gstin],
          ['Legal name', 'VERTEX PACKAGING SOLUTIONS…'],
          ['PAN (PAN card)', V.pan],
          ['CIN (incorporation)', V.cin],
        ].map(([k, v], n) => (
          <motion.div key={k} {...stag(n, 0.18)} className="rounded-lg border border-line px-3 py-2">
            <div className="flex items-center justify-between">
              <span className="text-[12px] text-ink-3">{k}</span>
              <span className="rounded-full bg-good-soft px-2 py-px text-[10px] font-medium text-good">match</span>
            </div>
            <div className="mt-0.5 truncate font-mono text-[12px]">{v}</div>
          </motion.div>
        ))}
        <div className="mt-auto text-[12px] leading-relaxed text-ink-3">OCR reads are compared, never “corrected”: an O read as 0 counts as close, not a match.</div>
      </div>
    </div>
  ),
  // 4 id rules
  () => {
    const parts = [
      { s: '27', l: 'State', v: 'Maharashtra', c: 'bg-[#eaf1ff] text-accent' },
      { s: 'DKQCV9385U', l: 'PAN', v: 'same as PAN card', c: 'bg-[#efe9ff] text-[#5b3fd1]' },
      { s: '1', l: 'Entity', v: '1st registration', c: 'bg-bone text-ink-2' },
      { s: 'Z', l: 'Default', v: 'always Z', c: 'bg-bone text-ink-2' },
      { s: 'Y', l: 'Check digit', v: 'mod-36 ✓', c: 'bg-good-soft text-good' },
    ]
    return (
      <div className="flex h-full flex-col">
        <div className="mono-label mb-4">GSTIN, taken apart</div>
        <div className="flex flex-wrap gap-2">
          {parts.map((p, k) => (
            <motion.div key={k} initial={{ opacity: 0, y: 16, rotateX: -60 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ delay: 0.1 + k * 0.12, type: 'spring', stiffness: 260, damping: 20 }}>
              <div className={cx('rounded-lg px-3 py-2.5 font-mono text-[22px] font-medium tracking-wider', p.c)}>{p.s}</div>
              <div className="mt-1.5 text-[11px] font-medium">{p.l}</div>
              <div className="text-[11px] text-ink-4">{p.v}</div>
            </motion.div>
          ))}
        </div>
        <div className="mt-6 space-y-2">
          <Row k={6}>
            PAN 4th letter <span className="font-mono font-medium">C</span> = company, matches “Private Limited”
          </Row>
          <Row k={7}>State code 27 matches the Pune address</Row>
          <Row k={8}>CIN and IFSC formats valid</Row>
        </div>
      </div>
    )
  },
  // 5 registries
  () => (
    <div className="flex h-full flex-col gap-2.5">
      <div className="mono-label mb-1">Looked up live</div>
      {[
        ['GSTN', 'GST registration', 'Active · name matches'],
        ['Income Tax', 'PAN', 'Valid · company'],
        ['MCA', 'Company status', 'Active since 2018'],
        ['MSME', 'MSME registration', 'Small enterprise'],
      ].map(([src, what, res], k) => (
        <motion.div key={src} {...stag(k, 0.22)} className="flex items-center gap-4 rounded-lg border border-line px-4 py-3">
          <span className="w-20 font-mono text-[11px] text-ink-4">{src}</span>
          <span className="flex-1 text-[14px]">{what}</span>
          <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.5 + k * 0.22 }} className="flex items-center gap-2 text-[13px] text-good">
            {res} <Tick delay={0.5 + k * 0.22} />
          </motion.span>
        </motion.div>
      ))}
      <motion.div {...stag(6)} className="mt-auto rounded-lg bg-accent-soft/70 px-4 py-3 text-[13px] text-ink-2">
        Small enterprise → payment terms capped at <span className="font-medium text-accent">45 days</span> by law (MSMED Act s.15).
      </motion.div>
    </div>
  ),
  // 6 bank
  () => (
    <div className="flex h-full flex-col">
      <div className="mono-label mb-5">Penny drop</div>
      <div className="relative flex items-center justify-between rounded-xl border border-line px-5 py-5">
        <div>
          <div className="text-[11px] text-ink-4">Halcyon Retail</div>
          <div className="text-[22px] font-medium">₹1.00</div>
        </div>
        <div className="relative mx-6 h-px flex-1 bg-line-2">
          <motion.span
            initial={{ left: '0%' }}
            animate={{ left: '100%' }}
            transition={{ duration: 1.1, repeat: Infinity, repeatDelay: 0.6, ease: 'easeInOut' }}
            className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent shadow-[0_0_14px_3px_rgba(0,94,255,0.5)]"
          />
        </div>
        <div className="text-right">
          <div className="font-mono text-[11px] text-ink-4">{V.ifsc}</div>
          <div className="font-mono text-[13px]">{V.acct}</div>
        </div>
      </div>
      <motion.div {...stag(3)} className="mt-5 rounded-xl border border-line px-5 py-4">
        <div className="mono-label mb-1.5">Bank says the account holder is</div>
        <Typed text={V.bankName} />
      </motion.div>
      <motion.div {...stag(8)} className="mt-3 flex items-center gap-3 rounded-lg bg-good-soft px-4 py-3 text-[13px] text-good">
        <Tick delay={1.1} /> Same entity as the vendor (“Pvt Ltd” = “Private Limited”)
      </motion.div>
      <div className="mt-auto text-[12px] text-ink-3">A director’s personal account would stop here and ask for the company’s account instead.</div>
    </div>
  ),
  // 7 vendor master
  () => (
    <div className="grid h-full grid-cols-[1fr_1fr] gap-5">
      <div className="relative overflow-hidden rounded-lg border border-line">
        <motion.div animate={{ y: ['0%', '-50%'] }} transition={{ duration: 6, repeat: Infinity, ease: 'linear' }} className="space-y-px">
          {[...VM, ...VM].map((v, k) => (
            <div key={k} className="flex justify-between bg-raised px-3 py-1.5 font-mono text-[10px] text-ink-3">
              <span>{v[0]}</span>
              <span className="truncate pl-3">{v[1]}</span>
            </div>
          ))}
        </motion.div>
        <motion.div
          animate={{ top: ['0%', '92%', '0%'] }}
          transition={{ duration: 2.4, repeat: Infinity, ease: 'easeInOut' }}
          className="absolute inset-x-0 h-7 border-y border-accent/40 bg-accent/10"
        />
        <div className="pointer-events-none absolute inset-0 [background:linear-gradient(#fff,transparent_18%,transparent_82%,#fff)]" />
      </div>
      <div className="flex flex-col gap-2.5">
        <div className="mono-label">Against Halcyon’s 29 vendors</div>
        <Row k={1}>No vendor with this PAN</Row>
        <Row k={2}>No vendor with this GSTIN</Row>
        <Row k={3}>Bank account not used by anyone</Row>
        <Row k={4}>No shared directors or contacts</Row>
        <div className="mt-auto text-[12px] leading-relaxed text-ink-3">This is the check that catches an existing supplier’s bank account on a “new” vendor.</div>
      </div>
    </div>
  ),
  // 8 decide
  () => (
    <div className="flex h-full flex-col items-center justify-center text-center">
      <div className="mb-6 flex gap-8">
        {[
          ['checks passed', 28, 'text-ink'],
          ['to reject', 0, 'text-ink-4'],
          ['questions', 0, 'text-ink-4'],
        ].map(([l, n, c]) => (
          <div key={l as string}>
            <div className={cx('text-[44px] leading-none font-medium tabular-nums', c as string)}>
              <Num to={n as number} />
            </div>
            <div className="mt-1 text-[12px] text-ink-3">{l}</div>
          </div>
        ))}
      </div>
      <motion.div
        initial={{ scale: 2.2, opacity: 0, rotate: -8 }}
        animate={{ scale: 1, opacity: 1, rotate: -4 }}
        transition={{ delay: 1.0, type: 'spring', stiffness: 380, damping: 18 }}
        className="rounded-xl border-[3px] border-good px-8 py-3 text-[34px] font-semibold tracking-tight text-good"
      >
        APPROVED
      </motion.div>
      <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.4 }} className="mt-6 max-w-sm text-[13px] text-ink-3">
        Decided by written rules, not by a model. The same findings always give the same answer.
      </motion.div>
    </div>
  ),
  // 9 act
  () => (
    <div className="flex h-full flex-col">
      <motion.div initial={{ opacity: 0, y: 30, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ type: 'spring', stiffness: 200, damping: 22 }} className="rounded-xl border border-ink bg-raised p-5 shadow-[0_20px_50px_-20px_rgba(0,0,0,0.25)]">
        <div className="mb-3 flex items-center justify-between">
          <span className="mono-label">Vendor master · new record</span>
          <span className="rounded-full bg-good-soft px-2 py-0.5 text-[11px] font-medium text-good">Active</span>
        </div>
        <div className="text-[18px] font-medium">Vertex Packaging Solutions Pvt Ltd</div>
        <div className="mt-4 grid grid-cols-3 gap-3 text-[12px]">
          {[
            ['Payment terms', '45 days'],
            ['Bank details', '🔒 Locked'],
            ['MSME', 'Small'],
          ].map(([k, v], n) => (
            <motion.div key={k} {...stag(n + 1, 0.15)} className="rounded-lg bg-bone/70 px-3 py-2">
              <div className="text-ink-4">{k}</div>
              <div className="mt-0.5 font-medium">{v}</div>
            </motion.div>
          ))}
        </div>
      </motion.div>
      <div className="mt-4 space-y-2">
        <Row k={5}>Welcome email sent to the vendor</Row>
        <Row k={6}>Every finding saved to the audit trail</Row>
      </div>
      <motion.div {...stag(9)} className="mt-auto text-[12px] leading-relaxed text-ink-3">
        Not clean? The same stage sends the vendor a fix link with one question per item, or routes one question to the right person.
      </motion.div>
    </div>
  ),
]

const VM = [
  ['VND-0007', 'Bluewave Polymers Pvt Ltd'],
  ['VND-0011', 'Bluewave Enterprises'],
  ['VND-0015', 'Evergreen Polymers'],
  ['VND-0019', 'Harmony Industries LLP'],
  ['VND-0023', 'Ruby Displays Pvt Ltd'],
  ['VND-0027', 'Crescent Cold Chain Pvt Ltd'],
  ['VND-0031', 'Summit Polymers Pvt Ltd'],
  ['VND-0035', 'Polaris Polymers'],
  ['VND-0039', 'Pioneer Foods Pvt Ltd'],
  ['VND-0043', 'Silverline Technologies'],
  ['VND-0047', 'Prism Enterprises'],
  ['VND-0117', 'Prime Housekeeping Services'],
]

function Typed({ text }: { text: string }) {
  const [n, setN] = useState(0)
  useEffect(() => {
    if (n >= text.length) return
    const t = setTimeout(() => setN(n + 1), n === 0 ? 500 : 28)
    return () => clearTimeout(t)
  }, [n, text])
  return (
    <div className="font-mono text-[16px] font-medium">
      {text.slice(0, n)}
      <span className="caret" />
    </div>
  )
}
