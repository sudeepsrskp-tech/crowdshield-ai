// hooks/useKeystroke.js
//
// Incrementally measures aggregate keystroke timing features (hold duration,
// inter-key flight, pauses, long presses, and correction behavior) in memory
// without retaining raw keystroke sequences or password characters.
// Also solves the SHA-256 Proof-of-Work challenge before auth submission.

import { useRef, useCallback } from 'react'

const IGNORED_KEYS = new Set([
  '', 'Unidentified',
  'Shift', 'ShiftLeft', 'ShiftRight',
  'Control', 'ControlLeft', 'ControlRight',
  'Alt', 'AltLeft', 'AltRight',
  'Meta', 'MetaLeft', 'MetaRight',
  'CapsLock', 'Tab', 'Enter', 'Escape',
  'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight',
])
const CORRECTION_KEYS = new Set(['Backspace', 'Delete'])
const LONG_PRESS_THRESHOLD_MS = 450
const DWELL_CAP_FOR_SINGLE_OUTLIER_MS = 600
const DWELL_CAP_FOR_SUSTAINED_MS = 2500
const MAX_DWELL_MS = 10000
const MAX_FLIGHT_MS = 2000
const PAUSE_THRESHOLD_MS = 500
const MAX_PAUSE_MS = 5000
const MAX_GAP_MS = 1500

export const EMPTY_FEATURES = {
  key_count: 0,
  avg_dwell_ms: 0,
  avg_flight_ms: 0,
  avg_total_ms: 0,
  pace_ms_per_key: 0,
  pause_count: 0,
  avg_pause_ms: 0,
  backspace_count: 0,
  long_press_count: 0,
  max_dwell_ms: 0,
}

function createTrackerState() {
  return {
    startT: null,
    downs: new Map(), // transient held keys only; cleared on keyup
    dwellTimes: [],
    flightTimes: [],
    pauseTimes: [],
    lastCharUp: null,
    lastAnyUp: null,
    prevCharEventT: null,
    activeSpan: 0,
    backspaceCount: 0,
    longPressCount: 0,
    maxDwellMs: 0,
    sawCorrection: false,
  }
}

function finalizeTracker(state) {
  const keyCount = state.dwellTimes.length
  const effectiveDwells =
    state.longPressCount === 1 && keyCount >= 3
      ? state.dwellTimes.map((d) => Math.min(d, DWELL_CAP_FOR_SINGLE_OUTLIER_MS))
      : state.dwellTimes
  const avg = (arr) => (arr.length ? arr.reduce((s, v) => s + v, 0) / arr.length : 0)
  const avgDwell = avg(effectiveDwells)
  const avgFlight = avg(state.flightTimes)
  const pauseCount = state.pauseTimes.length
  const avgPause = avg(state.pauseTimes)
  const nonPauseFlight = state.flightTimes.reduce((s, f) => s + Math.min(f, PAUSE_THRESHOLD_MS), 0)
  const dwellSum = effectiveDwells.reduce((s, d) => s + d, 0)
  const paceMsPerKey = keyCount ? (dwellSum + nonPauseFlight) / keyCount : 0

  return {
    key_count: keyCount,
    avg_dwell_ms: Math.round(avgDwell * 100) / 100,
    avg_flight_ms: Math.round(avgFlight * 100) / 100,
    avg_total_ms: Math.round(state.activeSpan * 100) / 100,
    pace_ms_per_key: Math.round(paceMsPerKey * 100) / 100,
    pause_count: pauseCount,
    avg_pause_ms: Math.round(avgPause * 100) / 100,
    backspace_count: state.backspaceCount,
    long_press_count: state.longPressCount,
    max_dwell_ms: Math.round(state.maxDwellMs * 100) / 100,
  }
}

function processKeyEvent(state, key, type, t) {
  const isCorrection = CORRECTION_KEYS.has(key)

  if (type === 'down') {
    if (state.lastAnyUp !== null) {
      const pauseGap = t - state.lastAnyUp
      if (pauseGap >= PAUSE_THRESHOLD_MS && pauseGap < MAX_PAUSE_MS) {
        state.pauseTimes.push(pauseGap)
      }
    }

    if (isCorrection) {
      state.backspaceCount += 1
      state.sawCorrection = true
      if (!state.downs.has(key)) state.downs.set(key, t)
    } else {
      if (state.prevCharEventT !== null && t > state.prevCharEventT) {
        state.activeSpan += Math.min(t - state.prevCharEventT, MAX_GAP_MS)
      }
      state.prevCharEventT = t

      if (!state.downs.has(key)) state.downs.set(key, t)
      if (state.lastCharUp !== null && !state.sawCorrection) {
        const flight = t - state.lastCharUp
        if (flight >= 0 && flight < MAX_FLIGHT_MS) state.flightTimes.push(flight)
      }
    }
  } else if (type === 'up') {
    if (isCorrection) {
      state.downs.delete(key)
      state.lastAnyUp = t
    } else {
      if (state.prevCharEventT !== null && t > state.prevCharEventT) {
        state.activeSpan += Math.min(t - state.prevCharEventT, MAX_GAP_MS)
      }
      state.prevCharEventT = t

      if (state.downs.has(key)) {
        const dwell = t - state.downs.get(key)
        state.downs.delete(key)
        if (dwell >= 0 && dwell < MAX_DWELL_MS) {
          state.dwellTimes.push(Math.min(dwell, DWELL_CAP_FOR_SUSTAINED_MS))
          if (dwell > state.maxDwellMs) state.maxDwellMs = dwell
          if (dwell >= LONG_PRESS_THRESHOLD_MS) state.longPressCount += 1
        }
      }
      state.lastCharUp = t
      state.lastAnyUp = t
      state.sawCorrection = false
    }
  }
}

export function useKeystroke() {
  const stateRef = useRef(createTrackerState())

  const reset = useCallback(() => {
    stateRef.current = createTrackerState()
  }, [])

  const bind = useCallback(() => {
    const now = () => {
      const s = stateRef.current
      if (s.startT === null) s.startT = performance.now()
      return performance.now() - s.startT
    }
    return {
      onKeyDown: (e) => {
        if (e.repeat) return
        if (!e.key && !e.code) return
        const code = e.code || e.key
        if (IGNORED_KEYS.has(e.key) || IGNORED_KEYS.has(code)) return
        const key = CORRECTION_KEYS.has(e.key) ? e.key : code
        processKeyEvent(stateRef.current, key, 'down', now())
      },
      onKeyUp: (e) => {
        if (!e.key && !e.code) return
        const code = e.code || e.key
        if (IGNORED_KEYS.has(e.key) || IGNORED_KEYS.has(code)) return
        const key = CORRECTION_KEYS.has(e.key) ? e.key : code
        processKeyEvent(stateRef.current, key, 'up', now())
      },
    }
  }, [])

  const getFeatures = useCallback(() => finalizeTracker(stateRef.current), [])

  return { bind, getFeatures, reset }
}

/** SHA-256 hex digest using the browser's built-in SubtleCrypto (no deps). */
async function sha256Hex(message) {
  const data = new TextEncoder().encode(message)
  const hashBuffer = await crypto.subtle.digest('SHA-256', data)
  return Array.from(new Uint8Array(hashBuffer))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

/**
 * Solve the Proof-of-Work challenge client-side.
 * Must produce the exact same payload string the backend builds via
 * keystroke.payload_for_pow(sample, email).
 */
export async function solvePow(sample, email, difficulty = 4) {
  const payload =
    `email=${email}` +
    `|key_count=${Number(sample.key_count || 0)}` +
    `|avg_dwell_ms=${Number(sample.avg_dwell_ms || 0).toFixed(2)}` +
    `|avg_flight_ms=${Number(sample.avg_flight_ms || 0).toFixed(2)}` +
    `|avg_total_ms=${Number(sample.avg_total_ms || 0).toFixed(2)}` +
    `|pause_count=${Number(sample.pause_count || 0)}` +
    `|avg_pause_ms=${Number(sample.avg_pause_ms || 0).toFixed(2)}` +
    `|backspace_count=${Number(sample.backspace_count || 0)}` +
    `|long_press_count=${Number(sample.long_press_count || 0)}`

  const target = '0'.repeat(difficulty)
  let nonce = 0
  // Capped so a real browser never hangs noticeably (difficulty 4 ≈ tens of ms).
  while (nonce < 2_000_000) {
    const hash = await sha256Hex(`${payload}${nonce}`)
    if (hash.startsWith(target)) return nonce
    nonce++
  }
  return nonce
}

/** Pure helper mirroring backend keystroke.extract_features for tests & parity checks. */
export function extractFeatures(events) {
  if (!events || !events.length) return { ...EMPTY_FEATURES }

  const filtered = events.filter(
    (e) => e && !IGNORED_KEYS.has(e.key) && (e.type === 'down' || e.type === 'up') && typeof e.t === 'number'
  )
  if (!filtered.length) return { ...EMPTY_FEATURES }

  const ordered = [...filtered].sort((a, b) => a.t - b.t)
  const state = createTrackerState()
  for (const e of ordered) {
    processKeyEvent(state, e.key, e.type, e.t)
  }
  return finalizeTracker(state)
}
