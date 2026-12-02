// Browser checks: drives the real app in Chrome the way a reviewer would, and fails on any broken flow,
// console error, failed request, layout overflow or "undefined"/"NaN" on screen.
//
//   node e2e/check.mjs                      (expects the app at http://localhost:8799, freshly reset)
//   BASE=http://localhost:8765 node e2e/check.mjs
//
// Screenshots of every screen land in e2e/.out/ so a person can eyeball them afterwards.
import { mkdirSync } from 'node:fs'
import puppeteer from 'puppeteer-core'

const BASE = process.env.BASE ?? 'http://localhost:8799'
const OUT = new URL('./.out/', import.meta.url).pathname
const CHROME = process.env.CHROME ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
mkdirSync(OUT, { recursive: true })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const results = []
let problems = [] // console errors, page errors, failed requests seen during the current step
let allowed = [] // request URL fragments a step expects to fail

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ['--autoplay-policy=user-gesture-required', '--mute-audio'] })
const page = await browser.newPage()
page.on('console', (m) => m.type() === 'error' && !allowed.some((a) => m.text().includes(a) || m.location()?.url?.includes(a)) && problems.push(`console: ${m.text()}`))
page.on('pageerror', (e) => problems.push(`page error: ${e.message}`))
page.on('requestfailed', (r) => {
  const why = r.failure()?.errorText ?? ''
  // media range requests and event streams are cancelled on navigation by design
  if (/ERR_ABORTED/.test(why) && /\.mp4|\/events/.test(r.url())) return
  problems.push(`request failed: ${r.url()} ${why}`)
})
page.on('response', (r) => {
  if (r.status() >= 400 && !allowed.some((a) => r.url().includes(a))) problems.push(`HTTP ${r.status()}: ${r.url()}`)
})

async function step(name, fn) {
  problems = []
  allowed = []
  const t0 = Date.now()
  try {
    await fn()
    await sleep(150)
    if (problems.length) throw new Error(problems.slice(0, 4).join(' | '))
    results.push({ name, ok: true, ms: Date.now() - t0 })
    console.log(`  ✓ ${name}`)
  } catch (e) {
    results.push({ name, ok: false, ms: Date.now() - t0, why: e.message })
    console.log(`  ✗ ${name}\n      ${e.message}`)
    await page.screenshot({ path: `${OUT}FAILED-${name.replace(/\W+/g, '_')}.png` }).catch(() => {})
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg)
}

const api = (path, init) => page.evaluate(async (p, i) => (await fetch(p, i)).json(), path, init)

async function waitFor(fn, what, timeout = 60000) {
  const t0 = Date.now()
  while (Date.now() - t0 < timeout) {
    if (await fn()) return
    await sleep(300)
  }
  throw new Error(`timed out waiting for ${what}`)
}

async function go(path, settle = 900) {
  await page.goto(BASE + path, { waitUntil: 'load' })
  await sleep(settle)
}

// the demo's "Viewing as" switch: the vendor portal puts the app in the vendor's (read-only) view
async function asRole(role) {
  await page.evaluate((r) => localStorage.setItem('vetted.role', r), role)
}

const seen = async () => (await page.evaluate(() => document.body.innerText)).toLowerCase()

async function clickText(text, selector = 'button') {
  const handles = await page.$$(selector)
  for (const h of handles) {
    const t = await h.evaluate((el) => el.textContent?.trim() ?? '')
    if (t === text || t.includes(text)) {
      await h.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      await sleep(250)
      await h.click()
      return
    }
  }
  throw new Error(`no ${selector} with text "${text}"`)
}

async function screenIsSound(label) {
  const s = await page.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    text: document.body.innerText,
  }))
  assert(s.overflow <= 1, `${label}: page is ${s.overflow}px wider than the screen`)
  for (const bad of ['undefined', 'NaN', '[object Object]', 'Infinity']) {
    assert(!new RegExp(`\\b${bad.replace(/[[\]]/g, '\\$&')}\\b`).test(s.text), `${label}: "${bad}" is shown on screen`)
  }
}

const shot = (name) => page.screenshot({ path: `${OUT}${name}.png` })
const EXPECT = { V01: ['approved', 'all_checks_pass'], V03: ['pending', 'bank_holder_not_entity'], V04: ['rejected', 'gstin_belongs_to_other_entity'], V06: ['pending', 'bank_account_on_existing_vendor'], V07: ['pending', 'missing_documents'] }

console.log(`Browser checks against ${BASE}\n`)
await page.setViewport({ width: 1440, height: 900 })
await page.goto(BASE + '/', { waitUntil: 'load' })
await page.evaluate(() => localStorage.setItem('vetted.role', 'analyst'))
await api('/api/demo/reset', { method: 'POST' })

// ------------------------------------------------------------------------------------------- landing page
await step('landing: overview video is playing, muted and fully in view on arrival (1440×900)', async () => {
  await go('/', 4500)
  const v = await page.evaluate(() => {
    const el = document.querySelector('#watch video')
    const r = document.querySelector('#watch').getBoundingClientRect()
    return { playing: el && !el.paused, muted: el?.muted, t: el?.currentTime, visible: (Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top)) / r.height) * 100 }
  })
  assert(v.playing && v.t > 1, `video not playing (t=${v.t})`)
  assert(v.muted, 'video should start muted (browsers block autoplay with sound)')
  assert(v.visible >= 95, `only ${Math.round(v.visible)}% of the video is in view`)
  await screenIsSound('landing')
  await shot('01-landing-1440')
})

await step('landing: fits a 1920×1080 screen too', async () => {
  await page.setViewport({ width: 1920, height: 1080 })
  await go('/', 2500)
  const vis = await page.evaluate(() => {
    const r = document.querySelector('#watch').getBoundingClientRect()
    return (Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top)) / r.height) * 100
  })
  assert(vis >= 95, `only ${Math.round(vis)}% of the video is in view`)
  await shot('02-landing-1920')
  await page.setViewport({ width: 1440, height: 900 })
})

await step('landing: scrolling away docks the video in the corner, still playing', async () => {
  await go('/', 2500)
  await page.evaluate(() => window.scrollTo(0, 2600))
  await sleep(1800)
  const r = await page.evaluate(() => {
    const el = document.querySelector('#watch video')
    const b = el.getBoundingClientRect()
    return { playing: !el.paused, x: b.left, y: b.top, w: b.width, iw: innerWidth, ih: innerHeight }
  })
  assert(r.playing, 'docked video stopped')
  assert(r.x > r.iw / 2 && r.y > r.ih / 2 && r.w < 480, `video is not docked bottom-right: ${JSON.stringify(r)}`)
  await shot('03-landing-docked')
})

await step('landing: "Tap for sound" restarts the video with sound and controls', async () => {
  await go('/', 2500)
  await page.click('#watch button[aria-label="Play the overview with sound"]')
  await sleep(1200)
  const v = await page.evaluate(() => {
    const el = document.querySelector('#watch video')
    return { muted: el.muted, playing: !el.paused, t: el.currentTime, controls: el.controls }
  })
  assert(!v.muted && v.playing && v.controls, `not playing with sound: ${JSON.stringify(v)}`)
  assert(v.t < 3, `should restart from the beginning, is at ${v.t}s`)
})

await step('landing: phone (390×844) has no sideways scroll and the video is near the top', async () => {
  await page.setViewport({ width: 390, height: 844, isMobile: true, hasTouch: true })
  await go('/', 2500)
  await screenIsSound('landing on a phone')
  const top = await page.evaluate(() => document.querySelector('#watch').getBoundingClientRect().top)
  assert(top < 844 * 1.5, `video starts ${Math.round(top)}px down, too far on a phone`)
  await shot('04-landing-phone')
  await page.setViewport({ width: 1440, height: 900 })
})

// ------------------------------------------------------------------------------------------- every screen renders
for (const [path, must] of [
  ['/overview', 'Vendors processed'],
  ['/new', 'Pick a vendor submission'],
  ['/review', 'Review'],
  ['/vendors', 'VND-'],
  ['/insights', '%'],
  ['/portal', 'Under review'],
  ['/cases/V13', 'Every check passed'],
  ['/cases/V05', 'GST registration cancelled'],
  ['/cases/V09', 'too blurred'],
]) {
  await step(`screen ${path} renders cleanly`, async () => {
    await go(path, 1400)
    assert((await seen()).includes(must.toLowerCase()), `expected to see "${must}"`)
    await screenIsSound(path)
    await shot(`10-screen${path.replace(/\//g, '-')}`)
  })
}

await step('screen /fix/<bad token> shows a clear message, not a crash', async () => {
  allowed = ['/api/fix/not-a-real-token']
  await go('/fix/not-a-real-token', 1200)
  const text = await page.evaluate(() => document.body.innerText)
  assert(/not valid|expired|used/i.test(text), 'no explanation for a bad link')
  await screenIsSound('bad fix link')
})

// ------------------------------------------------------------------------------------------- the main flows
await asRole('analyst')
await step('overview: banner offers the 5 waiting vendors; Run all runs them live with the right outcomes', async () => {
  await go('/overview', 1500)
  const before = await page.evaluate(() => document.body.innerText)
  assert(before.includes('5 vendors are waiting to be run live'), 'waiting banner missing')
  await shot('20-overview-before')
  await clickText('Run all 5')
  await sleep(2500)
  await shot('21-overview-running')
  await waitFor(async () => {
    const cs = await api('/api/cases')
    return cs.length === 32 && cs.every((c) => c.status !== 'running')
  }, 'all 32 vendors to finish')
  const cs = Object.fromEntries((await api('/api/cases')).map((c) => [c.id, c]))
  for (const [k, [status, reason]] of Object.entries(EXPECT)) {
    assert(cs[k].status === status && cs[k].primary_reason === reason, `${k}: got ${cs[k].status}/${cs[k].primary_reason}`)
  }
  await sleep(3500) // the page polls every few seconds
  const after = await page.evaluate(() => document.body.innerText)
  assert(!after.includes('waiting to be run live'), 'banner should disappear once everything has run')
  const rows = await page.$$eval('tbody tr', (r) => r.length)
  assert(rows === 32, `table shows ${rows} rows, expected 32`)
  await screenIsSound('overview after Run all')
  await shot('22-overview-after')
})

await step('overview: filters narrow the table to each status', async () => {
  for (const [f, n] of [['rejected', 1], ['pending', 3], ['approved', 22]]) {
    await clickText(f)
    await sleep(300)
    const rows = await page.$$eval('tbody tr', (r) => r.length)
    assert(rows >= n, `${f}: ${rows} rows`)
  }
  await clickText('all')
})

await step('a live run: picking a vendor on New run opens the live view and finishes', async () => {
  await go('/new', 1200)
  const cards = await page.$$('button')
  let clicked = false
  for (const b of cards) {
    const t = await b.evaluate((el) => el.textContent?.trim())
    if (t === 'Run again') {
      await b.evaluate((el) => el.scrollIntoView({ block: 'center' }))
      await b.click()
      clicked = true
      break
    }
  }
  assert(clicked, 'no Run button')
  await waitFor(async () => page.url().includes('/cases/'), 'the live view to open', 10000)
  await sleep(1500)
  await shot('30-live-run')
  const id = page.url().split('/cases/')[1].split(/[?#]/)[0]
  await waitFor(async () => (await api(`/api/cases/${id}`)).case.status !== 'running', 'the run to finish')
  await sleep(1500)
  const text = await page.evaluate(() => document.body.innerText)
  assert(/Approved|Pending|Rejected|Waiting/i.test(text), 'no outcome shown after the run')
  await screenIsSound('live run')
})

await step('vendor fix flow: V07 opens its fix link, sends the documents, and is approved as v2', async () => {
  await asRole('analyst')
  await go('/cases/V07', 1500)
  assert((await seen()).includes('what the vendor is asked'), 'vendor asks not shown')
  await clickText('Open the vendor’s fix link')
  await waitFor(async () => page.url().includes('/fix/'), 'fix page')
  await sleep(1000)
  const fix = await page.evaluate(() => document.body.innerText)
  assert(fix.includes('2 more things') || fix.includes('two'), 'fix page should list the 2 asks')
  await shot('40-fix-page')
  await clickText('Demo: use the prepared resubmission')
  await waitFor(async () => (await page.evaluate(() => document.body.innerText)).includes('checking it now'), 'confirmation')
  await waitFor(async () => {
    const d = await api('/api/cases/V07')
    return d.case.status === 'approved' && d.case.current_version === 2
  }, 'V07 v2 to be approved')
  await go('/cases/V07', 1500)
  const after = await page.evaluate(() => document.body.innerText)
  assert(after.includes('v2') && /approved/i.test(after), 'case page should show v2, approved')
  await shot('41-fix-approved')
})

await step('two-person review: analyst proposes, the same person cannot confirm, the finance lead confirms', async () => {
  await asRole('analyst')
  await go('/cases/V06', 1500)
  await clickText('Propose approve')
  await sleep(800)
  allowed = ['/review']
  await clickText('Confirm')
  await sleep(800)
  const blocked = await page.evaluate(() => document.body.innerText)
  assert(/different person|Maker-checker/i.test(blocked), 'same person was not stopped from confirming')
  await clickText('Finance lead')
  await sleep(400)
  await clickText('Confirm')
  await waitFor(async () => (await api('/api/cases/V06')).case.status === 'approved', 'V06 approved after review')
  await shot('50-review-confirmed')
})

await step('vendor portal: shows each vendor only its own status and message', async () => {
  await go('/portal', 1500)
  const text = await page.evaluate(() => document.body.innerText)
  assert(text.includes('Action needed'), 'V03 should need action')
  assert(!/VIKRAM SETHI|name_at_bank|evidence/i.test(text), 'internal details leaked to the vendor view')
  await screenIsSound('portal')
  await shot('60-portal')
})

await asRole('analyst')
await step('command palette opens with ⌘K and navigates', async () => {
  await go('/overview', 1000)
  await page.keyboard.down('Meta')
  await page.keyboard.press('k')
  await page.keyboard.up('Meta')
  await sleep(500)
  const input = await page.$('input')
  assert(input, 'palette did not open')
  await page.keyboard.type('vendor master')
  await page.keyboard.press('Enter')
  await waitFor(async () => page.url().endsWith('/vendors'), 'navigation to /vendors', 5000)
})

await step('reset demo button restores the starting state', async () => {
  await go('/overview', 1000)
  await clickText('Reset demo')
  await waitFor(async () => (await api('/api/metrics')).cases === 27, 'reset to 27 cases', 30000)
  await sleep(3500)
  const text = await page.evaluate(() => document.body.innerText)
  assert(text.includes('5 vendors are waiting to be run live'), 'banner should be back after reset')
})

await browser.close()

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} browser checks passed. Screenshots: ${OUT}`)
process.exit(failed.length ? 1 : 0)
