import { motion, useReducedMotion, useSpring, useTransform } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { cx } from '../ui'
import { scrollToId } from './fx'

const SRC = '/media/vetted-overview.mp4'
const POSTER = '/media/vetted-overview-poster.jpg'

/** Lets other parts of the page (nav, palette) bring the video up with sound. */
export function playOverview() {
  scrollToId('watch', { center: true })
  window.dispatchEvent(new Event('vetted:play-overview'))
}

/**
 * The overview video, as the hero's visual. It starts playing muted as soon as the page opens (browsers only allow
 * muted autoplay; the captions are burned in, so it reads fine without sound). "Tap for sound" restarts it from the
 * top with audio. Scrolling away docks it as a mini player in the corner; the same <video> element moves between
 * the two positions, so playback never restarts.
 */
export default function OverviewVideo() {
  const slot = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const reduce = useReducedMotion()
  const [inView, setInView] = useState(true)
  const [started, setStarted] = useState(false)
  const [muted, setMuted] = useState(true)
  const [ended, setEnded] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  const [progress, setProgress] = useState(0)

  // swings in from a slight 3D angle on arrival and settles flat
  const tilt = useSpring(reduce ? 0 : 1, { stiffness: 40, damping: 16 })
  useEffect(() => {
    const t = setTimeout(() => tilt.set(0), 350)
    return () => clearTimeout(t)
  }, [tilt])
  const rotateY = useTransform(tilt, [0, 1], [0, -16])
  const rotateX = useTransform(tilt, [0, 1], [0, 6])
  const scale = useTransform(tilt, [0, 1], [1, 0.9])
  const opacity = useTransform(tilt, [0, 1], [1, 0])

  useEffect(() => {
    const el = slot.current
    if (!el) return
    const io = new IntersectionObserver(
      ([e]) => {
        const seen = e.intersectionRatio > 0.35
        setInView(seen)
        if (seen) setDismissed(false)
      },
      { threshold: [0, 0.35, 1] },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [])

  // muted autoplay on arrival (skipped for people who ask for reduced motion)
  useEffect(() => {
    const v = video.current
    if (!v || reduce) return
    v.muted = true
    v.play().catch(() => {})
  }, [reduce])

  const withSound = () => {
    const v = video.current
    if (!v) return
    v.currentTime = 0
    v.muted = false
    setMuted(false)
    setEnded(false)
    setDismissed(false)
    v.play().catch(() => {
      v.muted = true
      setMuted(true)
      v.play().catch(() => {})
    })
  }
  useEffect(() => {
    const go = () => setTimeout(withSound, 600)
    window.addEventListener('vetted:play-overview', go)
    return () => window.removeEventListener('vetted:play-overview', go)
  }, [])

  const docked = started && !ended && !inView && !dismissed

  return (
    <div id="watch" className="relative mx-auto w-full max-w-4xl lg:max-w-none">
      <div className="pointer-events-none absolute -inset-x-16 -inset-y-14 -z-10 rounded-[50%] bg-[radial-gradient(closest-side,rgba(0,94,255,0.22),transparent)] blur-2xl" />
      {/* the slot keeps the space while the player is docked */}
      <div ref={slot} className="relative aspect-video w-full">
        {docked && (
          <div className="absolute inset-0 flex items-center justify-center rounded-2xl border border-dashed border-line-2 bg-bone/40 text-sm text-ink-3">
            Playing in the corner ↘
          </div>
        )}
        <motion.div
          layout
          transition={{ type: 'spring', stiffness: 260, damping: 30 }}
          // perspective lives on the element itself: a perspective on an ancestor would break position: fixed when docked
          style={docked ? { aspectRatio: '16 / 9' } : { rotateX, rotateY, scale, opacity, transformPerspective: 1400 }}
          className={cx(
            'group z-50 overflow-hidden bg-ink',
            docked
              ? 'fixed right-5 bottom-5 w-[min(400px,calc(100vw-40px))] rounded-xl shadow-[0_24px_60px_-12px_rgba(0,0,0,0.5)] ring-1 ring-black/10'
              : 'absolute inset-0 rounded-2xl border border-line shadow-[0_2px_4px_rgba(0,0,0,0.04),0_50px_120px_-40px_rgba(0,30,90,0.45)]',
          )}
        >
          <video
            ref={video}
            src={SRC}
            poster={POSTER}
            muted
            playsInline
            preload="auto"
            controls={!muted}
            onPlay={() => setStarted(true)}
            onEnded={() => setEnded(true)}
            onTimeUpdate={(e) => setProgress(e.currentTarget.currentTime / (e.currentTarget.duration || 1))}
            className="h-full w-full object-cover"
          />

          {/* muted: the whole frame turns the sound on, with a pill that says so */}
          {muted && !ended && (
            <button onClick={withSound} aria-label="Play the overview with sound" className="absolute inset-0 text-left">
              <span
                className={cx(
                  'absolute top-3 left-3 flex items-center gap-2 rounded-full bg-black/60 font-medium text-white backdrop-blur transition-colors group-hover:bg-accent',
                  docked ? 'px-2.5 py-1 text-[11px]' : 'px-3.5 py-2 text-[13px] sm:top-5 sm:left-5',
                )}
              >
                <span className="relative flex h-2 w-2">
                  <span className="absolute inset-0 animate-ping rounded-full bg-white/70 [animation-duration:1.8s]" />
                  <span className="relative h-2 w-2 rounded-full bg-white" />
                </span>
                <svg viewBox="0 0 24 24" className={docked ? 'h-3 w-3' : 'h-4 w-4'} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M11 5L6 9H3v6h3l5 4V5z" fill="currentColor" />
                  <path d="M16 9.5a4 4 0 010 5M18.5 7a7.5 7.5 0 010 10" />
                </svg>
                {started ? 'Tap for sound' : 'Play with sound'}
              </span>
              {!started && (
                <span className="absolute inset-0 flex items-center justify-center">
                  <span className="flex h-20 w-20 items-center justify-center rounded-full bg-ink text-paper shadow-[0_20px_50px_-10px_rgba(0,0,0,0.6)]">
                    <svg viewBox="0 0 24 24" className="ml-1 h-8 w-8" fill="currentColor">
                      <path d="M8 5.5v13l11-6.5z" />
                    </svg>
                  </span>
                </span>
              )}
              <span className="absolute inset-x-0 bottom-0 h-[3px] bg-white/15">
                <span className="block h-full bg-accent" style={{ width: `${progress * 100}%` }} />
              </span>
            </button>
          )}

          {/* replay */}
          {ended && !docked && (
            <button onClick={withSound} className="absolute inset-0 flex items-center justify-center bg-black/40 text-[15px] font-medium text-white backdrop-blur-[2px]">
              ↺ Watch again, with sound
            </button>
          )}

          {/* mini-player controls */}
          {docked && (
            <div className="absolute top-2 right-2 flex gap-1.5 opacity-0 transition-opacity group-hover:opacity-100">
              <button
                onClick={() => scrollToId('watch', { center: true })}
                title="Back to the full-size video"
                className="flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-white backdrop-blur hover:bg-black/80"
              >
                <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M9.5 2.5h4v4M6.5 13.5h-4v-4M13.5 2.5L9 7M2.5 13.5L7 9" />
                </svg>
              </button>
              <button
                onClick={() => {
                  video.current?.pause()
                  setDismissed(true)
                }}
                title="Close"
                className="flex h-7 w-7 items-center justify-center rounded-full bg-black/60 text-white backdrop-blur hover:bg-black/80"
              >
                <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M4 4l8 8M12 4l-8 8" />
                </svg>
              </button>
            </div>
          )}
        </motion.div>
      </div>
    </div>
  )
}
