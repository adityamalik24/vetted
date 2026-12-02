import Lenis from 'lenis'
import { animate, motion, useInView, useMotionTemplate, useMotionValue, useScroll, useSpring, useTransform, type MotionValue } from 'motion/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { cx } from '../ui'

/* ------------------------------------------------------------------ smooth scroll */

let lenis: Lenis | null = null

export function useSmoothScroll() {
  useEffect(() => {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const l = new Lenis({ duration: 1.15, smoothWheel: true, anchors: { offset: -64 } })
    lenis = l
    let id = 0
    const raf = (t: number) => {
      l.raf(t)
      id = requestAnimationFrame(raf)
    }
    id = requestAnimationFrame(raf)
    return () => {
      cancelAnimationFrame(id)
      l.destroy()
      lenis = null
    }
  }, [])
}

export function scrollToId(id: string, { center = false } = {}) {
  const el = document.getElementById(id)
  if (!el) return
  const offset = center ? -Math.max(64, (window.innerHeight - el.getBoundingClientRect().height) / 2) : -64
  if (lenis) lenis.scrollTo(el, { offset })
  else window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY + offset, behavior: 'smooth' })
}

/* ------------------------------------------------------------------ progress bar */

export function ScrollProgress() {
  const { scrollYProgress } = useScroll()
  const scaleX = useSpring(scrollYProgress, { stiffness: 220, damping: 32, mass: 0.3 })
  return <motion.div style={{ scaleX }} className="fixed inset-x-0 top-0 z-50 h-[2px] origin-left bg-accent" />
}

/* ------------------------------------------------------------------ reveals */

const EASE = [0.22, 1, 0.36, 1] as const

export function Reveal({ children, delay = 0, className, y = 28 }: { children: ReactNode; delay?: number; className?: string; y?: number }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y, filter: 'blur(8px)' }}
      whileInView={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
      viewport={{ once: true, margin: '-12% 0px' }}
      transition={{ duration: 0.9, delay, ease: EASE }}
    >
      {children}
    </motion.div>
  )
}

/** Headline that rises in word by word. */
export function Words({ text, className, delay = 0, stagger = 0.06, accentFrom }: { text: string; className?: string; delay?: number; stagger?: number; accentFrom?: number }) {
  const words = text.split(' ')
  return (
    <span className={className}>
      {words.map((w, i) => (
        <span key={i} className="inline-block overflow-hidden pb-[0.12em] align-top">
          <motion.span
            className={cx('inline-block', accentFrom !== undefined && i >= accentFrom && 'text-shimmer')}
            initial={{ y: '105%', opacity: 0, filter: 'blur(6px)' }}
            whileInView={{ y: '0%', opacity: 1, filter: 'blur(0px)' }}
            viewport={{ once: true }}
            transition={{ duration: 0.85, delay: delay + i * stagger, ease: EASE }}
          >
            {w}
            {i < words.length - 1 ? ' ' : ''}
          </motion.span>
        </span>
      ))}
    </span>
  )
}

/** Paragraph whose words light up as it scrolls through the viewport. */
export function ScrollWords({ text, className, highlight = [] }: { text: string; className?: string; highlight?: string[] }) {
  const ref = useRef<HTMLParagraphElement>(null)
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start 0.85', 'end 0.45'] })
  const words = text.split(' ')
  return (
    <p ref={ref} className={className}>
      {words.map((w, i) => (
        <LitWord key={i} p={scrollYProgress} range={[i / words.length, (i + 1) / words.length]} hot={highlight.includes(w.replace(/[.,]/g, ''))}>
          {w}
        </LitWord>
      ))}
    </p>
  )
}

function LitWord({ p, range, children, hot }: { p: MotionValue<number>; range: [number, number]; children: string; hot: boolean }) {
  const opacity = useTransform(p, range, [0.14, 1])
  return (
    <motion.span style={{ opacity }} className={cx('mr-[0.25em] inline-block', hot && 'text-[#7fb0ff]')}>
      {children}
    </motion.span>
  )
}

/* ------------------------------------------------------------------ cursor glow card */

export function Glow({ children, className, dark, onClick, as = 'div' }: { children: ReactNode; className?: string; dark?: boolean; onClick?: () => void; as?: 'div' | 'button' }) {
  const x = useMotionValue(-400)
  const y = useMotionValue(-400)
  const bg = useMotionTemplate`radial-gradient(420px circle at ${x}px ${y}px, ${dark ? 'rgba(80,140,255,0.16)' : 'rgba(0,94,255,0.08)'}, transparent 65%)`
  const ring = useMotionTemplate`radial-gradient(260px circle at ${x}px ${y}px, ${dark ? 'rgba(120,170,255,0.7)' : 'rgba(0,94,255,0.55)'}, transparent 70%)`
  const Comp = as === 'button' ? motion.button : motion.div
  return (
    <Comp
      onClick={onClick}
      onMouseMove={(e: React.MouseEvent<HTMLElement>) => {
        const r = e.currentTarget.getBoundingClientRect()
        x.set(e.clientX - r.left)
        y.set(e.clientY - r.top)
      }}
      onMouseLeave={() => {
        x.set(-400)
        y.set(-400)
      }}
      className={cx('group relative overflow-hidden', className)}
    >
      {/* border glow: a masked gradient sitting in the 1px border */}
      <motion.span
        aria-hidden
        style={{ background: ring }}
        className="pointer-events-none absolute inset-0 rounded-[inherit] p-px opacity-0 transition-opacity duration-300 [mask-composite:exclude] [mask:linear-gradient(#000_0_0)_content-box,linear-gradient(#000_0_0)] group-hover:opacity-100"
      />
      <motion.span aria-hidden style={{ background: bg }} className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
      <span className="relative block">{children}</span>
    </Comp>
  )
}

/* ------------------------------------------------------------------ numbers */

export function CountUp({ value, suffix = '', decimals = 0 }: { value: number; suffix?: string; decimals?: number }) {
  const ref = useRef<HTMLSpanElement>(null)
  const inView = useInView(ref, { once: true, margin: '-10% 0px' })
  const [shown, setShown] = useState(0)
  useEffect(() => {
    if (!inView) return
    const c = animate(0, value, { duration: 1.6, ease: EASE, onUpdate: setShown })
    return () => c.stop()
  }, [inView, value])
  return (
    <span ref={ref} className="tabular-nums">
      {shown.toFixed(decimals)}
      {suffix}
    </span>
  )
}

/* ------------------------------------------------------------------ marquee */

export function Marquee({ items, reverse, speed = 40 }: { items: string[]; reverse?: boolean; speed?: number }) {
  const row = [...items, ...items]
  return (
    <div className="relative flex overflow-hidden [mask-image:linear-gradient(90deg,transparent,black_12%,black_88%,transparent)]">
      <div className={cx('flex shrink-0 gap-3 pr-3', reverse ? 'marquee-rev' : 'marquee')} style={{ animationDuration: `${speed}s` }}>
        {row.map((t, i) => (
          <span key={i} className="flex shrink-0 items-center gap-2 rounded-full border border-line bg-raised px-4 py-2 text-[13px] whitespace-nowrap text-ink-2">
            <span className="h-1.5 w-1.5 rounded-full bg-good" />
            {t}
          </span>
        ))}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------------ magnetic button */

export function Magnetic({ children, className }: { children: ReactNode; className?: string }) {
  const x = useSpring(0, { stiffness: 260, damping: 18 })
  const y = useSpring(0, { stiffness: 260, damping: 18 })
  return (
    <motion.span
      className={cx('inline-block', className)}
      style={{ x, y }}
      onMouseMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect()
        x.set((e.clientX - r.left - r.width / 2) * 0.25)
        y.set((e.clientY - r.top - r.height / 2) * 0.35)
      }}
      onMouseLeave={() => {
        x.set(0)
        y.set(0)
      }}
    >
      {children}
    </motion.span>
  )
}
