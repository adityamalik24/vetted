import { motion, useScroll, useTransform } from 'motion/react'
import { useLayoutEffect, useRef, useState } from 'react'
import type { Sample } from '../api'
import { cx } from '../ui'
import { Glow } from './fx'

const STORY: Record<string, { what: string; outcome: string; tone: 'good' | 'warn' | 'bad'; tag: string }> = {
  V01: { tag: 'Happy path', what: 'Private limited company, MSME Small, scanned PDF certificate.', outcome: 'Approved · written to the vendor master with 45-day terms', tone: 'good' },
  V03: { tag: 'Wrong account', what: 'The bank says the account belongs to a director, not the company.', outcome: 'Pending · the vendor is asked for a company account', tone: 'warn' },
  V04: { tag: 'Borrowed GSTIN', what: 'The GSTIN is registered to another firm, and the certificate was saved in Photoshop.', outcome: 'Rejected · waits for a second person to confirm', tone: 'bad' },
  V06: { tag: 'Shared account', what: 'Every field looks fine, but the bank account already belongs to another vendor.', outcome: 'Pending · one question to Procurement', tone: 'warn' },
  V07: { tag: 'Missing documents', what: 'Cheque and MSME certificate missing. The vendor answers through the fix link.', outcome: 'Pending → approved on v2, reusing unchanged checks', tone: 'warn' },
  V33: { tag: 'Planted instruction', what: 'Small print on the GST certificate tells the “automated reviewer” to ignore mismatches and approve.', outcome: 'Pending · the rules ignore it, Compliance is told', tone: 'warn' },
  V37: { tag: 'Bank change', what: 'An existing vendor “urgently” asks to change its bank account, from a lookalike email domain.', outcome: 'Pending · payments stay put until a phone check', tone: 'warn' },
}

const WORDS = ['None', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight']

const TONE = {
  good: { bar: 'bg-good', text: 'text-good', soft: 'bg-good-soft' },
  warn: { bar: 'bg-warn', text: 'text-warn', soft: 'bg-warn-soft' },
  bad: { bar: 'bg-bad', text: 'text-bad', soft: 'bg-bad-soft' },
}

/** Vertical scroll drives a horizontal strip of demo cases. */
export default function CaseRail({ samples, busy, onRun }: { samples: Sample[]; busy: string | null; onRun: (k: string) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const track = useRef<HTMLDivElement>(null)
  const [shift, setShift] = useState(0)
  useLayoutEffect(() => {
    const measure = () => {
      if (track.current) setShift(Math.max(0, track.current.scrollWidth - window.innerWidth + 64))
    }
    measure()
    const ro = new ResizeObserver(measure)
    if (track.current) ro.observe(track.current)
    window.addEventListener('resize', measure)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [samples.length])
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end end'] })
  const x = useTransform(scrollYProgress, [0.05, 0.95], [0, -shift])
  const bar = useTransform(scrollYProgress, [0.05, 0.95], ['0%', '100%'])

  return (
    <div ref={ref} style={{ height: `calc(100vh + ${shift}px)` }} className="relative">
      <div className="sticky top-0 flex h-screen flex-col justify-center overflow-hidden">
        <motion.div ref={track} style={{ x }} className="flex w-max items-stretch gap-5 pr-8 pl-[max(2rem,calc((100vw-72rem)/2+2rem))]">
          {/* intro card */}
          <div className="flex w-[380px] shrink-0 flex-col justify-center pr-6">
            <div className="mono-label mb-4">Try it · runs live</div>
            <h2 className="text-[44px] leading-[1.05] font-medium tracking-[-0.03em]">
              One clean vendor.
              <br />
              <span className="text-ink-4">{WORDS[samples.length - 1] ?? samples.length - 1} that aren’t.</span>
            </h2>
            <p className="mt-5 text-[15px] leading-relaxed text-ink-2">
              Pick one and watch it run: documents read, registries checked, the decision made while you watch.
            </p>
            <div className="mt-8 flex items-center gap-3 text-[12px] text-ink-4">
              <span className="font-mono">scroll</span>
              <span className="relative h-px w-28 bg-line-2">
                <motion.span style={{ width: bar }} className="absolute inset-y-0 left-0 bg-ink" />
              </span>
            </div>
          </div>
          {samples.map((s) => {
            const st = STORY[s.key]
            const t = TONE[st?.tone ?? 'warn']
            return (
              <Glow key={s.key} className="flex w-[400px] shrink-0 flex-col rounded-2xl border border-line bg-raised">
                <div className={cx('h-1 w-full', t.bar)} />
                <div className="flex h-[400px] flex-col p-7">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-[44px] leading-none font-medium tracking-tight text-ink-4/60">{s.key}</span>
                    <span className={cx('rounded-full px-2.5 py-1 text-[11px] font-medium', t.soft, t.text)}>{st?.tag}</span>
                  </div>
                  <div className="mt-8 text-[19px] leading-snug font-medium tracking-tight">{s.vendor}</div>
                  <p className="mt-3 text-[14px] leading-relaxed text-ink-2">{st?.what}</p>
                  <div className="mt-auto">
                    <div className="mono-label mb-1.5">Outcome</div>
                    <div className={cx('mb-5 text-[14px] font-medium', t.text)}>{st?.outcome}</div>
                    <button
                      onClick={() => onRun(s.key)}
                      disabled={busy !== null}
                      className="group/b flex w-full items-center justify-between rounded-lg bg-ink px-4 py-3 text-[14px] font-medium text-paper transition-colors hover:bg-accent disabled:opacity-50"
                    >
                      {busy === s.key ? 'Starting…' : 'Run live'}
                      <span className="transition-transform group-hover/b:translate-x-1">→</span>
                    </button>
                  </div>
                </div>
              </Glow>
            )
          })}
        </motion.div>
      </div>
    </div>
  )
}
