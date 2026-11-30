import { motion, useScroll, useSpring, useTransform } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { ResultIcon, cx } from '../ui'
import { STAGES } from './StageStory'

const FEED = [
  [0, 'Required documents uploaded'],
  [1, 'GST certificate: right document, readable'],
  [2, 'Cancelled cheque: IDs match the form'],
  [3, 'GSTIN contains the PAN'],
  [4, 'Company active at the Registrar (MCA)'],
  [4, 'MSME registration verified · Small'],
  [5, 'Account holder is the vendor'],
  [6, 'Not already a vendor'],
] as const

/** The product, tilted back in 3D, that straightens up as you scroll. */
export default function HeroWindow() {
  const ref = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start end', 'start 0.2'] })
  const p = useSpring(scrollYProgress, { stiffness: 120, damping: 26, mass: 0.4 })
  const rotateX = useTransform(p, [0, 1], [32, 0])
  const scale = useTransform(p, [0, 1], [0.86, 1])
  const y = useTransform(p, [0, 1], [60, 0])
  const glow = useTransform(p, [0, 1], [0.25, 0.7])

  const [step, setStep] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setStep((s) => (s + 1) % (FEED.length + 5)), 650)
    return () => clearInterval(t)
  }, [])
  const shown = FEED.slice(0, Math.min(step, FEED.length))
  const done = step >= FEED.length
  const stageNow = done ? 9 : FEED[Math.min(step, FEED.length - 1)][0]

  return (
    <div ref={ref} className="relative mx-auto mt-20 max-w-5xl [perspective:1400px]">
      <motion.div style={{ opacity: glow }} className="absolute -inset-x-20 -top-10 -bottom-20 -z-10 rounded-[50%] bg-[radial-gradient(closest-side,rgba(0,94,255,0.28),transparent)] blur-2xl" />
      <motion.div
        style={{ rotateX, scale, y, transformOrigin: 'center top' }}
        className="overflow-hidden rounded-2xl border border-line bg-raised shadow-[0_2px_4px_rgba(0,0,0,0.04),0_50px_120px_-40px_rgba(0,30,90,0.45)]"
      >
        {/* window chrome */}
        <div className="flex items-center gap-2 border-b border-line bg-bone/60 px-4 py-2.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
          <div className="mx-auto rounded-md border border-line bg-raised px-16 py-1 font-mono text-[11px] text-ink-4">vetted.app/cases/V01</div>
        </div>
        <div className="grid grid-cols-[210px_minmax(0,1fr)] max-md:grid-cols-1">
          {/* stage rail */}
          <div className="border-r border-line px-5 py-5 max-md:hidden">
            <div className="mono-label mb-4">Stages</div>
            {STAGES.map((s, k) => (
              <div key={s.t} className="flex items-center gap-2.5 py-[5px] text-[13px]">
                <span
                  className={cx(
                    'h-2 w-2 rounded-full transition-all duration-300',
                    k < stageNow ? 'bg-good' : k === stageNow ? 'pulse bg-accent' : 'bg-line-2',
                  )}
                />
                <span className={cx('transition-colors', k === stageNow ? 'font-medium text-ink' : k < stageNow ? 'text-ink-2' : 'text-ink-4')}>{s.t}</span>
              </div>
            ))}
          </div>
          {/* feed */}
          <div className="min-w-0">
            <div className="flex items-center justify-between border-b border-line px-6 py-4">
              <div className="min-w-0">
                <div className="truncate text-[15px] font-medium">Vertex Packaging Solutions Pvt Ltd</div>
                <div className="font-mono text-[11px] text-ink-4">SUB-V01 · Private Limited Company · MSME Small</div>
              </div>
              {done ? (
                <motion.span
                  initial={{ scale: 0.6, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  transition={{ type: 'spring', stiffness: 500, damping: 20 }}
                  className="inline-flex items-center gap-1.5 rounded-full bg-good-soft px-3 py-1 text-xs font-medium text-good"
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-good" /> Approved
                </motion.span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-3 py-1 text-xs font-medium text-accent">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-accent" /> Running
                </span>
              )}
            </div>
            <div className="h-[372px] space-y-1.5 overflow-hidden px-6 py-4">
              {shown.map(([s, c], k) => (
                <motion.div
                  key={k}
                  initial={{ opacity: 0, y: 10, filter: 'blur(4px)' }}
                  animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                  transition={{ duration: 0.35 }}
                  className="flex items-center gap-3 rounded-lg border border-line px-3.5 py-2.5"
                >
                  <ResultIcon result="pass" />
                  <span className="flex-1 truncate text-[13px]">{c}</span>
                  <span className="font-mono text-[10px] text-ink-4">{STAGES[s].t}</span>
                </motion.div>
              ))}
              {!done && (
                <div className="flex items-center gap-3 rounded-lg border border-dashed border-line-2 px-3.5 py-2.5">
                  <ResultIcon result="info" running />
                  <span className="text-[13px] text-ink-3">{STAGES[stageNow].t}…</span>
                </div>
              )}
              {done && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mt-3 rounded-lg bg-ink px-4 py-3 text-[13px] text-paper">
                  <span className="mr-2 font-mono text-[10px] tracking-widest text-white/50 uppercase">Act</span>
                  Written to the vendor master · bank locked · 45-day terms
                </motion.div>
              )}
            </div>
          </div>
        </div>
      </motion.div>
    </div>
  )
}
