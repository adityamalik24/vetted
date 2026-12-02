import { useEffect, useState } from 'react'
import type { Decision, Finding, Stage } from './api'

export type StageState = 'idle' | 'running' | 'pass' | 'fail' | 'warn'
export type RunView = {
  stages: Stage[]
  stageState: Record<number, StageState>
  findings: Finding[]
  decision: Decision | null
  done: boolean
  error: string | null
  changed: string[]
  startedAt: number | null
  durationMs: number | null
}

const empty: RunView = { stages: [], stageState: {}, findings: [], decision: null, done: false, error: null, changed: [], startedAt: null, durationMs: null }

/** Streams a run's events (Server-Sent Events). Replays from the start, so it also works for finished runs. */
export function useRunStream(runId: string | null): RunView {
  const [state, setState] = useState<{ id: string | null; view: RunView }>({ id: null, view: empty })
  useEffect(() => {
    if (!runId) return
    // each update starts from this run's view, so a new run id never shows the previous run's events
    const setV = (f: (s: RunView) => RunView) => setState((s) => ({ id: runId, view: f(s.id === runId ? s.view : empty) }))
    const es = new EventSource(`/api/runs/${runId}/events`)
    es.addEventListener('start', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      setV((s) => ({ ...s, stages: d.stages, changed: d.changed ?? [], startedAt: d._ts }))
    })
    es.addEventListener('stage', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      setV((s) => ({ ...s, stageState: { ...s.stageState, [d.n]: d.state } }))
    })
    es.addEventListener('check', (e) => {
      const d = JSON.parse((e as MessageEvent).data) as Finding
      setV((s) => ({ ...s, findings: [...s.findings.filter((f) => f.id !== d.id), d] }))
    })
    es.addEventListener('done', (e) => {
      const d = JSON.parse((e as MessageEvent).data)
      setV((s) => ({ ...s, decision: d.decision, done: true, durationMs: d.duration_ms }))
      es.close()
    })
    es.addEventListener('error', (e) => {
      const data = (e as MessageEvent).data
      if (data) {
        setV((s) => ({ ...s, error: JSON.parse(data).message, done: true }))
        es.close()
      }
    })
    return () => es.close()
  }, [runId])
  return state.id === runId ? state.view : empty
}

export function stageStateFromFindings(findings: Finding[], decision: Decision | null): Record<number, StageState> {
  const out: Record<number, StageState> = {}
  for (let n = 1; n <= 9; n++) {
    const fs = findings.filter((f) => f.stage === n)
    if (n === 8 && decision) out[n] = decision.status === 'approved' ? 'pass' : decision.status === 'rejected' ? 'fail' : 'warn'
    else if (!fs.length) out[n] = decision ? 'pass' : 'idle'
    else if (fs.some((f) => f.result === 'fail' && f.outcome === 'reject')) out[n] = 'fail'
    else out[n] = fs.some((f) => f.result === 'fail' || f.result === 'warn') ? 'warn' : 'pass'
  }
  return out
}
