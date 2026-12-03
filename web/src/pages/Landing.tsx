import { MotionConfig, motion, useMotionTemplate, useMotionValue, useMotionValueEvent, useScroll, useTransform } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Metrics, type Sample } from '../api'
import { Mark } from '../Layout'
import { ROLES, useRole, type RoleId } from '../role'
import { cx } from '../ui'
import CaseRail from '../landing/CaseRail'
import StageStory from '../landing/StageStory'
import OverviewVideo, { playOverview } from '../landing/OverviewVideo'
import { CountUp, Glow, Magnetic, Marquee, Reveal, ScrollProgress, ScrollWords, Words, scrollToId, useSmoothScroll } from '../landing/fx'

const CHECKS_A = [
  'GSTIN check digit (mod 36)',
  'PAN 4th letter fits the business type',
  'GSTIN contains the PAN',
  'GST registration active',
  'Company active at MCA',
  'MSME size verified',
  'Penny drop: account holder name',
  'IFSC exists',
  'Bank account not used by another vendor',
]
const CHECKS_B = [
  'Right document in each slot',
  'Sharp enough to read',
  'No editing-software traces',
  'IDs on the page match the form',
  'State code matches the address',
  'No duplicate PAN or GSTIN',
  'No undisclosed related parties',
  '45-day terms for micro and small',
  'Second person confirms every rejection',
]

const PRINCIPLES = [
  { k: '01', t: 'Pending closes its own loop', d: 'The vendor gets a link with one question per missing item and nothing else. When they answer, only the checks their answer touches run again.' },
  { k: '02', t: 'The decision lands somewhere', d: 'An approved vendor is written to the vendor master with bank details locked and payment terms set: micro and small enterprises get the 45-day legal cap.' },
  { k: '03', t: 'Only hard evidence rejects', d: 'A cancelled GST, a struck-off company or a GSTIN that belongs to someone else. A second person confirms every rejection before the vendor hears.' },
  { k: '04', t: 'AI reads, rules decide', d: 'OCR reads the documents and an LLM only polishes the wording of messages. Every status comes from code and a written policy, so each decision can be replayed.' },
]

function Nav({ onOpen }: { onOpen: () => void }) {
  const { scrollY } = useScroll()
  const [scrolled, setScrolled] = useState(false)
  const [dark, setDark] = useState(false)
  useMotionValueEvent(scrollY, 'change', (v) => {
    setScrolled(v > 40)
    const r = document.getElementById('different')?.getBoundingClientRect()
    setDark(!!r && r.top < 40 && r.bottom > 40)
  })
  return (
    <header className="fixed inset-x-0 top-3 z-40 px-4">
      <div
        className={cx(
          'mx-auto flex items-center justify-between rounded-full border px-3 py-2 transition-all duration-500',
          !scrolled
            ? 'max-w-6xl border-transparent bg-transparent'
            : dark
              ? 'max-w-3xl border-white/10 bg-[#161618]/80 text-paper shadow-[0_8px_30px_-12px_rgba(0,0,0,0.6)] backdrop-blur-xl [&_nav]:text-white/70 [&>button:last-child]:bg-paper [&>button:last-child]:text-ink'
              : 'max-w-3xl border-line bg-paper/75 shadow-[0_8px_30px_-12px_rgba(0,0,0,0.15)] backdrop-blur-xl',
        )}
      >
        <Link to="/" className="flex items-center gap-2 pl-1.5">
          <Mark className="h-7 w-7" />
          <span className="text-[15px] font-semibold tracking-tight">Vetted</span>
        </Link>
        <nav className="hidden items-center gap-6 text-[13px] text-ink-2 md:flex">
          {[
            ['watch', 'Watch'],
            ['how', 'How it works'],
            ['different', 'Principles'],
            ['try', 'Try it'],
            ['views', 'Views'],
          ].map(([id, l]) => (
            <button key={id} onClick={() => (id === 'watch' ? playOverview() : scrollToId(id))} className="hover:text-ink">
              {l}
              {id === 'views' && <span className="text-ink-4"> (for judges)</span>}
            </button>
          ))}
        </nav>
        <button onClick={onOpen} className="rounded-full bg-ink px-4 py-2 text-[13px] font-medium text-paper transition-colors hover:bg-accent">
          Open workspace
        </button>
      </div>
    </header>
  )
}

function Hero() {
  const ref = useRef<HTMLElement>(null)
  const mx = useMotionValue(-1000)
  const my = useMotionValue(-1000)
  const spot = useMotionTemplate`radial-gradient(600px circle at ${mx}px ${my}px, rgba(0,94,255,0.10), transparent 60%)`
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end start'] })
  const textY = useTransform(scrollYProgress, [0, 1], [0, -120])
  const textO = useTransform(scrollYProgress, [0, 0.35], [1, 0])
  return (
    <section
      ref={ref}
      onMouseMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect()
        mx.set(e.clientX - r.left)
        my.set(e.clientY - r.top)
      }}
      className="relative overflow-hidden pt-32 pb-24 lg:pt-36"
    >
      {/* backdrop: aurora, grid, cursor light */}
      <div className="aurora pointer-events-none absolute inset-0">
        <span className="a1" />
        <span className="a2" />
        <span className="a3" />
      </div>
      <div className="dot-grid pointer-events-none absolute inset-0 opacity-60 [mask-image:radial-gradient(ellipse_70%_60%_at_50%_30%,black,transparent)]" />
      <motion.div style={{ background: spot }} className="pointer-events-none absolute inset-0" />

      <div className="relative mx-auto grid max-w-7xl items-center gap-x-14 gap-y-14 px-8 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
      <motion.div style={{ y: textY, opacity: textO }} className="text-center lg:text-left">
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6 }}
          className="mx-auto mb-7 inline-flex items-center lg:mx-0 gap-2 rounded-full border border-line bg-raised/80 py-1 pr-3 pl-1 text-[12px] text-ink-2 backdrop-blur"
        >
          <span className="rounded-full bg-ink px-2 py-0.5 font-mono text-[10px] tracking-wider text-paper uppercase">Live demo</span>
          A digital employee for vendor onboarding
        </motion.div>
        <h1 className="text-[clamp(44px,5.6vw,84px)] leading-[0.98] font-medium tracking-[-0.045em]">
          <Words text="Vendor onboarding," delay={0.15} />
          <br />
          <Words text="handled." delay={0.4} accentFrom={0} />
        </h1>
        <motion.p
          initial={{ opacity: 0, y: 16, filter: 'blur(6px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          transition={{ delay: 0.8, duration: 0.8 }}
          className="mx-auto mt-6 max-w-xl text-[17px] leading-relaxed text-ink-2 lg:mx-0"
        >
          Every new vendor is checked against their documents, the GST, PAN, company and MSME registries, their bank and your own vendor
          master. Clean ones are approved on their own. The rest get one specific question, sent to whoever can answer it.
        </motion.p>
        <motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.0, duration: 0.7 }} className="mt-8 flex items-center justify-center gap-3 lg:justify-start">
          <Magnetic>
            <button onClick={() => scrollToId('try')} className="group flex items-center gap-2 rounded-full bg-ink px-5 py-3 text-[14px] whitespace-nowrap sm:px-6 sm:py-3.5 sm:text-[15px] font-medium text-paper shadow-[0_10px_30px_-10px_rgba(0,0,0,0.5)] transition-colors hover:bg-accent">
              Run a live demo <span className="transition-transform group-hover:translate-x-1">→</span>
            </button>
          </Magnetic>
          <Magnetic>
            <button onClick={() => scrollToId('views')} className="rounded-full border border-line-2 bg-raised/70 px-5 py-3 text-[14px] whitespace-nowrap sm:px-6 sm:py-3.5 sm:text-[15px] font-medium backdrop-blur transition-colors hover:border-ink">
              Choose a view
            </button>
          </Magnetic>
        </motion.div>
      </motion.div>
      <OverviewVideo />
      </div>
    </section>
  )
}

export default function Landing() {
  useSmoothScroll()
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
    window.scrollTo(0, 0)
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
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen overflow-x-clip bg-paper">
        <ScrollProgress />
        <Nav onOpen={() => nav(role.home)} />
        <Hero />

        {/* checks ticker */}
        <section className="space-y-3 border-y border-line bg-bone/40 py-8">
          <Marquee items={CHECKS_A} speed={55} />
          <Marquee items={CHECKS_B} speed={60} reverse />
        </section>

        {/* numbers */}
        <section className="border-b border-line">
          <div className="mx-auto grid max-w-6xl grid-cols-2 px-8 md:grid-cols-4">
            {[
              { v: 9, s: '', l: 'stages for every vendor' },
              { v: 28, s: '', l: 'checks on a clean company' },
              { v: m?.touchless_rate ?? 0, s: '%', l: 'approved with no human touch' },
              { v: m?.hours_saved ?? 0, s: 'h', l: 'analyst time saved in this demo', d: 1 },
            ].map((x, i) => (
              <Reveal key={i} delay={i * 0.08} className="border-line py-14 not-first:pl-8 md:not-last:border-r">
                <div className="text-[56px] leading-none font-medium tracking-[-0.04em]">
                  <CountUp value={x.v} suffix={x.s} decimals={x.d ?? 0} />
                </div>
                <div className="mt-3 text-sm text-ink-3">{x.l}</div>
              </Reveal>
            ))}
          </div>
        </section>

        {/* how it works: pinned scroll story */}
        <section id="how" className="relative border-b border-line">
          <div className="mx-auto max-w-6xl px-8 pt-28">
            <Reveal>
              <div className="mono-label mb-4">How it works</div>
            </Reveal>
            <h2 className="max-w-3xl text-[clamp(36px,5vw,60px)] leading-[1.02] font-medium tracking-[-0.035em]">
              <Words text="One vendor. Nine stages." />
              <br />
              <span className="text-ink-4">
                <Words text="Scroll to run it." delay={0.3} />
              </span>
            </h2>
          </div>
          <StageStory />
        </section>

        {/* principles: dark band */}
        <section id="different" className="relative overflow-hidden bg-[#0b0b0c] text-paper">
          <div className="pointer-events-none absolute -top-40 left-1/2 h-[500px] w-[900px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,rgba(0,94,255,0.35),transparent)] blur-3xl" />
          <div className="relative mx-auto max-w-6xl px-8 py-32">
            <div className="mono-label mb-8 !text-white/40">Principles</div>
            <ScrollWords
              className="max-w-5xl text-[clamp(30px,4.4vw,58px)] leading-[1.12] font-medium tracking-[-0.03em]"
              text="AI reads the documents. Rules make the decision. A second person confirms every rejection. And the vendor only ever sees one clear question."
              highlight={['reads', 'Rules', 'second', 'one']}
            />
            <div className="mt-24 grid grid-cols-1 gap-4 md:grid-cols-2">
              {PRINCIPLES.map((x, i) => (
                <Reveal key={x.k} delay={i * 0.08}>
                  <Glow dark className="h-full rounded-2xl border border-white/10 bg-white/[0.03] p-8">
                    <div className="mb-10 font-mono text-[12px] text-white/35">{x.k}</div>
                    <div className="mb-2 text-[21px] font-medium tracking-tight">{x.t}</div>
                    <div className="max-w-md text-[14px] leading-relaxed text-white/55">{x.d}</div>
                  </Glow>
                </Reveal>
              ))}
            </div>
          </div>
        </section>

        {/* try it: horizontal rail */}
        <section id="try" className="border-b border-line bg-bone/30">
          <CaseRail samples={samples} busy={busy} onRun={runLive} />
        </section>

        {/* views (for judges) */}
        <section id="views" className="border-b border-line">
          <div className="mx-auto max-w-6xl px-8 py-32">
            <Reveal>
              <div className="mb-4 flex items-center gap-3">
                <span className="mono-label">Try it as</span>
                <span className="rounded-full border border-accent/25 bg-accent-soft px-2.5 py-0.5 font-mono text-[10px] tracking-wider text-accent uppercase">For judges</span>
              </div>
            </Reveal>
            <h2 className="mb-5 max-w-3xl text-[clamp(36px,5vw,60px)] leading-[1.02] font-medium tracking-[-0.035em]">
              <Words text="Four people touch every onboarding." />
            </h2>
            <Reveal delay={0.1}>
              <p className="mb-14 max-w-2xl text-[16px] leading-relaxed text-ink-2">
                Step into any of them. Each view has its own home page, its own menu and a short guide to what to try. You can switch at
                any time from the bottom of the sidebar. This switcher exists so you can see every side in one sitting; in a real rollout,
                each person’s sign-in would decide which view they get.
              </p>
            </Reveal>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {(Object.keys(ROLES) as RoleId[]).map((id, i) => {
                const r = ROLES[id]
                return (
                  <Reveal key={id} delay={i * 0.08}>
                    <Glow as="button" onClick={() => enterAs(id)} className="h-full w-full rounded-2xl border border-line bg-raised p-7 text-left transition-transform duration-300 hover:-translate-y-1">
                      <span className="flex items-start gap-4">
                        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-ink font-mono text-[11px] text-paper transition-colors group-hover:bg-accent">{r.initials}</span>
                        <span className="min-w-0 flex-1">
                          <span className="flex items-center justify-between">
                            <span className="text-[18px] font-medium tracking-tight">{r.label}</span>
                            <span className="text-sm text-ink-3 transition-all group-hover:translate-x-1 group-hover:text-accent">Enter →</span>
                          </span>
                          <span className="mt-0.5 block text-xs text-ink-3">{r.person}</span>
                          <span className="mt-3 block text-[14px] leading-relaxed text-ink-2">{r.blurb}</span>
                        </span>
                      </span>
                    </Glow>
                  </Reveal>
                )
              })}
            </div>
          </div>
        </section>

        {/* closing */}
        <section className="relative overflow-hidden">
          <div className="dot-grid pointer-events-none absolute inset-0 opacity-50 [mask-image:radial-gradient(ellipse_at_bottom,black,transparent_70%)]" />
          <div className="relative mx-auto max-w-6xl px-8 pt-32 text-center">
            <Reveal>
              <h2 className="mx-auto max-w-3xl text-[clamp(32px,4.4vw,52px)] leading-[1.05] font-medium tracking-[-0.035em]">
                The work behind every new vendor, done before anyone opens the file.
              </h2>
            </Reveal>
            <Reveal delay={0.15}>
              <div className="mt-10 flex justify-center">
                <Magnetic>
                  <button onClick={() => nav(role.home)} className="group flex items-center gap-2 rounded-full bg-ink px-7 py-4 text-[15px] font-medium text-paper transition-colors hover:bg-accent">
                    Open the workspace <span className="transition-transform group-hover:translate-x-1">→</span>
                  </button>
                </Magnetic>
              </div>
            </Reveal>
            <motion.div
              initial={{ y: '40%', opacity: 0 }}
              whileInView={{ y: '0%', opacity: 1 }}
              viewport={{ once: true }}
              transition={{ duration: 1.2, ease: [0.22, 1, 0.36, 1] }}
              className="wordmark mt-24 text-[clamp(120px,24vw,340px)] leading-[0.8] font-semibold tracking-[-0.06em] select-none"
            >
              Vetted
            </motion.div>
          </div>
          <footer className="relative border-t border-line">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-8 py-8 text-xs text-ink-3">
              <div className="flex items-center gap-2.5">
                <Mark className="h-5 w-5" compact />
                <span>Vetted · built for the Zamp AI Solutions Analyst case study (PS-2)</span>
              </div>
              <span>All companies, people, registries and banks are synthetic test data.</span>
            </div>
          </footer>
        </section>
      </div>
    </MotionConfig>
  )
}
