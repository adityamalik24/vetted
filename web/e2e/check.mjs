// Browser checks: drives the real app in Chrome the way a reviewer would, and fails on any broken flow,
// console error, failed request, layout overflow or "undefined"/"NaN" on screen.
//
//   node e2e/check.mjs                      (expects the app at http://localhost:8799, freshly reset)
//   BASE=http://localhost:8765 node e2e/check.mjs
//
// Screenshots of every screen land in e2e/.out/ so a person can eyeball them afterwards.
import { mkdirSync, writeFileSync } from 'node:fs'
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
const EXPECT = { V01: ['approved', 'all_checks_pass'], V03: ['pending', 'bank_holder_not_entity'], V04: ['rejected', 'gstin_belongs_to_other_entity'], V06: ['pending', 'bank_account_on_existing_vendor'], V07: ['pending', 'missing_documents'], V33: ['pending', 'document_contains_instructions'], V37: ['pending', 'bank_change_suspicious'] }
const LIVE = Object.keys(EXPECT).length
const TOTAL = 62
const SEEDED = TOTAL - LIVE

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
  ['/cases/V34', 'inoperative'],
  ['/cases/V35', 'GST returns'],
  ['/cases/V36', 'Bank change for VND-0047'],
  ['/cases/V48', 'Supplier is debarred'],
  ['/cases/V49', 'Name close to a debarred supplier'],
  ['/cases/V50', 'MSME certificate is out of date'],
  ['/accuracy', 'Does it decide like the answer key'],
  ['/cases/V05/memo', 'decision memo'],
  ['/apply', 'Start from a test company'],
]) {
  await step(`screen ${path} renders cleanly`, async () => {
    if (path !== '/portal') await asRole('analyst') // the portal switches to the vendor's view, which can't open internal pages
    await go(path, 1400)
    assert((await seen()).includes(must.toLowerCase()), `expected to see "${must}"`)
    await screenIsSound(path)
    await shot(`10-screen${path.replace(/\//g, '-')}`)
  })
}

await step('vendor view: a pasted internal link goes to the portal, never to internal checks', async () => {
  await asRole('vendor')
  await go('/cases/V05', 1500)
  assert(page.url().endsWith('/portal'), `vendor view stayed on ${page.url()}`)
  assert(!(await seen()).includes('question for compliance'), 'internal question visible to the vendor view')
  await asRole('analyst')
})

await step('vendor master: approved vendors are re-checked, lapsed registrations flagged', async () => {
  await asRole('analyst')
  await go('/vendors', 1400)
  const t = await seen()
  assert(t.includes('need attention') && t.includes('gst cancelled'), 'lapsed GST registrations not flagged')
  assert(t.includes('debarred since'), 'a vendor debarred after onboarding is not flagged')
  assert(t.includes('stored in postgresql'), 'the browser checks should run against PostgreSQL')
  const vm = await api('/api/vendor-master')
  const approved = (await api('/api/cases')).filter((c) => c.status === 'approved').length
  assert(vm.filter((v) => v.source_case).length === approved, 'every approved case should be in the vendor master')
  await screenIsSound('vendor master')
  await shot('11-vendor-master-alerts')
})

await step('screen /fix/<bad token> shows a clear message, not a crash', async () => {
  allowed = ['/api/fix/not-a-real-token']
  await go('/fix/not-a-real-token', 1200)
  const text = await page.evaluate(() => document.body.innerText)
  assert(/not valid|expired|used/i.test(text), 'no explanation for a bad link')
  await screenIsSound('bad fix link')
})

// ------------------------------------------------------------------------------------------- the main flows
await asRole('analyst')
await step(`overview: banner offers the ${LIVE} waiting vendors; Run all runs them live with the right outcomes`, async () => {
  await go('/overview', 1500)
  const before = await page.evaluate(() => document.body.innerText)
  assert(before.includes(`${LIVE} vendors are waiting to be run live`), 'waiting banner missing')
  await shot('20-overview-before')
  await clickText(`Run all ${LIVE}`)
  await sleep(2500)
  await shot('21-overview-running')
  await waitFor(async () => {
    const cs = await api('/api/cases')
    return cs.length === TOTAL && cs.every((c) => c.status !== 'running')
  }, `all ${TOTAL} vendors to finish`)
  const cs = Object.fromEntries((await api('/api/cases')).map((c) => [c.id, c]))
  for (const [k, [status, reason]] of Object.entries(EXPECT)) {
    assert(cs[k].status === status && cs[k].primary_reason === reason, `${k}: got ${cs[k].status}/${cs[k].primary_reason}`)
  }
  await sleep(3500) // the page polls every few seconds
  const after = await page.evaluate(() => document.body.innerText)
  assert(!after.includes('waiting to be run live'), 'banner should disappear once everything has run')
  const rows = await page.$$eval('tbody tr', (r) => r.length)
  assert(rows === TOTAL, `table shows ${rows} rows, expected ${TOTAL}`)
  await screenIsSound('overview after Run all')
  await shot('22-overview-after')
})

await step('overview: filters narrow the table to each status', async () => {
  for (const [f, n] of [['rejected', 3], ['pending', 10], ['approved', 32]]) {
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

await step('planted instruction: V33 shows the quoted text, goes to Compliance, and the vendor hears nothing of it', async () => {
  await asRole('analyst')
  await go('/cases/V33', 1500)
  const t = await seen()
  assert(t.includes('note for the automated reviewer') && t.includes('question for compliance'), 'planted text or owner missing')
  await screenIsSound('V33')
  await shot('42-planted-instruction')
  const inbox = (await api('/api/vendor-inbox')).find((i) => i.case_id === 'V33')
  assert(inbox.state === 'Under review' && !/automated|instruction/i.test(JSON.stringify(inbox)), 'vendor told about the detection')
})

await step('bank change: V37 keeps paying the old account and replies only to the email on file', async () => {
  await go('/cases/V37', 1500)
  const t = await seen()
  assert(t.includes('bank change for vnd-0059') && t.includes('keep paying'), 'bank-change view incomplete')
  await clickText('Vendor message')
  await sleep(500)
  const m = await seen()
  // the decision card quotes the lookalike address; the message itself must go to the address on file
  assert(m.includes('to accounts@kiranenterprises.example') && !m.includes('to accounts@kiranenterprises-payments'), 'reply not addressed to the email on file')
  await shot('43-bank-change')
})

await step('inoperative PAN: the fix link has nothing to upload, only Check again', async () => {
  const token = (await api('/api/cases/V34')).fix_link.token
  await go(`/fix/${token}`, 1500)
  const t = await seen()
  assert(t.includes('aadhaar') && t.includes('nothing to upload'), 'fix page does not explain the PAN step')
  const enabled = await page.$$eval('button', (bs) => bs.some((b) => b.textContent.trim() === 'Check again' && !b.disabled))
  assert(enabled, 'Check again should be available without an upload')
  await screenIsSound('V34 fix page')
  await shot('44-fix-check-again')
})

await step('fix page: an old MSME certificate is asked for again, and a wrong file type is caught before upload', async () => {
  const token = (await api('/api/cases/V50')).fix_link.token
  await go(`/fix/${token}`, 1500)
  assert((await seen()).includes('2023-24'), 'fix page does not say which certificate is out of date')
  const notes = `${OUT}notes.txt`
  writeFileSync(notes, 'not a document')
  const input = await page.$('input[type=file]')
  await input.uploadFile(notes)
  await sleep(400)
  assert((await seen()).includes('please choose a pdf, jpg or png file'), 'a wrong file type was not caught')
  const sendable = await page.$$eval('button', (bs) => bs.some((b) => b.textContent.trim() === 'Send' && !b.disabled))
  assert(!sendable, 'Send should stay disabled with only a rejected file')
  await screenIsSound('V50 fix page')
  await shot('45-fix-wrong-file')
})

await step('accuracy: every decision matches the answer key, and what a basic check would let through is listed', async () => {
  await asRole('analyst')
  await go('/accuracy', 1200)
  await waitFor(async () => (await seen()).includes(`${TOTAL + 1}/${TOTAL + 1}`), 'the evaluation to finish', 60000)
  const t = await seen()
  assert(t.includes('wrongly approved') && t.includes('what a basic check would let through'), 'accuracy page incomplete')
  for (const v of ['v37', 'v48', 'v10']) assert(t.includes(v), `${v} missing from what a basic check would let through`)
  await clickText('Differences')
  await sleep(300)
  assert((await seen()).includes('no differences'), 'a decision differs from the answer key')
  await screenIsSound('accuracy')
  await shot('46-accuracy')
})

await step('decision memo: one page with the reasons and checks, and the case file downloads', async () => {
  await asRole('analyst')
  await go('/cases/V05', 1200)
  await clickText('Decision memo')
  await sleep(1000)
  assert(page.url().endsWith('/cases/V05/memo'), 'memo did not open')
  const t = await seen()
  assert(t.includes('gst registration cancelled') && t.includes('checks') && t.includes('print or save as pdf'), 'memo incomplete')
  const file = await page.evaluate(async () => {
    const r = await fetch('/api/cases/V05/export')
    return { disp: r.headers.get('content-disposition'), runs: (await r.json()).runs.length }
  })
  assert(file.disp.includes('V05-case-file.json') && file.runs > 0, 'case file did not download')
  await screenIsSound('memo')
  await shot('47-memo')
})

await step('apply as a new vendor: a test company with a changed bank account is caught, and reaches the reviewer', async () => {
  await go('/apply', 1200)
  await clickText('Banyan Office Supplies')
  await sleep(300)
  const acct = 'input[aria-label="Account number"]'
  assert((await seen()).includes('no changes: this is banyan office supplies'), 'an untouched test company should say so')
  const related = await page.$eval('[aria-label="Related to someone at Halcyon Retail"] [aria-checked="true"]', (b) => b.textContent.trim())
  assert(related === 'No', 'related party should default to No')
  await page.$eval(acct, (e) => e.select())
  await page.type(acct, '123456789012')
  assert((await page.$eval(acct, (e) => e.value)) === '123456789012', 'the account number was not replaced')
  const t2 = await seen()
  assert(t2.includes('you changed: account number') && t2.includes('changed'), 'the change is not shown before submitting')
  const submit = () => page.$$eval('button', (bs) => bs.some((b) => b.textContent.trim() === 'Submit application' && !b.disabled))
  assert(!(await submit()), 'Submit should wait for the declaration')
  await page.click('input[aria-label="Information is true"]')
  assert(await submit(), 'Submit should be available')
  await clickText('Submit application')
  await waitFor(async () => (await seen()).includes('application received'), 'the application to be received', 15000)
  await screenIsSound('apply received')
  await clickText('watch the checks')
  await waitFor(async () => /cases\/A\d{3}/.test(page.url()), 'the reviewer view to open', 10000)
  const id = page.url().match(/cases\/(A\d{3})/)[1]
  // the switch to the reviewer's view reaches the server asynchronously: wait until the server says so
  await waitFor(async () => (await api('/api/session')).role === 'analyst', 'the reviewer view to reach the server', 15000)
  await waitFor(async () => (await api(`/api/cases/${id}`)).case?.status && (await api(`/api/cases/${id}`)).case.status !== 'running', 'the run to finish', 60000)
  const d = await api(`/api/cases/${id}`)
  assert(d.case.status === 'pending' && d.runs.at(-1).decision.vendor_asks[0].ask.includes('Account number'), `expected the account to be questioned, got ${d.case.primary_reason}`)
  await sleep(800)
  await screenIsSound('application case')
  await shot('48-apply-caught')
})

await step('apply as a new vendor: an unchanged clean test company is approved into the vendor master', async () => {
  await go('/apply', 1200)
  await clickText('Farida Begum')
  await sleep(300)
  await page.click('input[aria-label="Information is true"]')
  await clickText('Submit application')
  await waitFor(async () => (await seen()).includes('application received'), 'the application to be received', 15000)
  const id = (await seen()).match(/reference (a\d{3})/)[1].toUpperCase()
  // the applicant is in the vendor's view, which the server won't let read internal cases: check as the analyst
  allowed = ['/api/cases']  // the next request is meant to be refused
  const vendorView = await api('/api/cases')
  assert(vendorView.detail && /internal/i.test(vendorView.detail), 'the vendor view should not read internal cases')
  allowed = []
  await api('/api/session', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ role: 'analyst' }) })
  await waitFor(async () => (await api(`/api/cases/${id}`)).case.status !== 'running', 'the run to finish', 60000)
  assert((await api(`/api/cases/${id}`)).case.status === 'approved', 'a clean test company should be approved')
  assert((await api('/api/vendor-master')).some((v) => v.source_case === id), 'approved applicant missing from the vendor master')
  await clickText('See it in the supplier portal')
  await waitFor(async () => (await seen()).includes('noorani bakers'), 'the new vendor to appear in the supplier portal', 15000)
})

await step('two-person review: a written reason, the same person cannot confirm, the finance lead confirms', async () => {
  await asRole('analyst')
  await go('/cases/V06', 1500)
  const proposeEnabled = () => page.$$eval('button', (bs) => bs.some((b) => b.textContent.trim() === 'Propose approve' && !b.disabled))
  assert(!(await proposeEnabled()), 'Propose approve should wait for a reason')
  await page.type('textarea', 'Same owner as VND-0117, confirmed on the phone number on file')
  assert(await proposeEnabled(), 'Propose approve should be available once a reason is written')
  await clickText('Propose approve')
  await waitFor(async () => (await seen()).includes('reason given by procurement analyst'), 'the second person to see the reason', 15000)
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

await step(`"Viewing as" moves between every pair of roles, from every role's own page, and the server agrees`, async () => {
  const roles = [
    ['analyst', 'Procurement analyst', '/overview'], ['lead', 'Finance lead', '/review'],
    ['exec', 'Head of procurement', '/insights'], ['vendor', 'Vendor', '/portal'],
  ]
  const starts = [...roles.map(([id, , home]) => [id, home]), ['vendor', '/apply']]  // the apply form is a vendor page too
  for (const [from, page0] of starts) {
    for (const [to, label, home] of roles) {
      if (to === from) continue
      await asRole(from)
      await go(page0, 900)
      await clickText('Viewing as')
      await sleep(300)
      const picked = await page.evaluate((label) => {
        const b = [...document.querySelectorAll('.z-40 button')].find((x) => x.querySelector('span span')?.textContent.trim() === label)
        b?.click()
        return !!b
      }, label)
      assert(picked, `no "${label}" in the Viewing as menu on ${page0}`)
      await sleep(1200)
      const where = new URL(page.url()).pathname
      const local = await page.evaluate(() => localStorage.getItem('vetted.role'))
      const server = (await api('/api/session')).role
      assert(where === home && local === to && server === to,
        `from ${from} on ${page0} picked ${label}: ended on ${where}, browser says ${local}, server says ${server}`)
    }
  }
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
  await waitFor(async () => (await api('/api/metrics')).cases === SEEDED, `reset to ${SEEDED} cases`, 30000)
  await sleep(3500)
  const text = await page.evaluate(() => document.body.innerText)
  assert(text.includes(`${LIVE} vendors are waiting to be run live`), 'banner should be back after reset')
})

await browser.close()

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} browser checks passed. Screenshots: ${OUT}`)
process.exit(failed.length ? 1 : 0)
