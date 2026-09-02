// hooks/useKeystroke.js
//
// Captures raw keydown/keyup timing on a password input to build the
// keystroke biometric sample the backend compares against a user's
// baseline typing profile. Also solves the Proof-of-Work challenge
// (find a nonce so sha256(payload + nonce) starts with N hex zeros)
// before the login/register request is allowed to submit — this is a
// small, deliberate delay that makes scripted brute-force attempts
// expensive without affecting a real user's experience.

import { useRef, useCallback } from 'react'

export function useKeystroke() {
  const eventsRef = useRef([])
  const startRef = useRef(null)

  const reset = useCallback(() => {
    eventsRef.current = []
    startRef.current = null
  }, [])

  const bind = useCallback(() => {
    const now = () => {
      if (startRef.current === null) startRef.current = performance.now()
      return performance.now() - startRef.current
    }
    return {
      onKeyDown: (e) => {
        eventsRef.current.push({ key: e.key, type: 'down', t: now() })
      },
      onKeyUp: (e) => {
        eventsRef.current.push({ key: e.key, type: 'up', t: now() })
      },
    }
  }, [])

  const getEvents = useCallback(() => eventsRef.current, [])

  return { bind, getEvents, reset }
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
 * keystroke.payload_for_pow(sample, email), i.e. sorted-key JSON of
 * { email, key_count, avg_dwell_ms, avg_flight_ms, avg_total_ms }.
 */
export async function solvePow(sample, email, difficulty = 4) {
  const payload =
  `email=${email}` +
  `|key_count=${sample.key_count}` +
  `|avg_dwell_ms=${sample.avg_dwell_ms.toFixed(2)}` +
  `|avg_flight_ms=${sample.avg_flight_ms.toFixed(2)}` +
  `|avg_total_ms=${sample.avg_total_ms.toFixed(2)}`
  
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

/** Turn raw keydown/keyup events into the same dwell/flight features the backend computes. */
export function extractFeatures(events) {
  if (!events.length) return { key_count: 0, avg_dwell_ms: 0, avg_flight_ms: 0, avg_total_ms: 0 }

  const ordered = [...events].sort((a, b) => a.t - b.t)
  const downs = {}
  const dwellTimes = []
  const flightTimes = []
  let lastUp = null

  for (const e of ordered) {
    if (e.type === 'down') {
      downs[e.key] = e.t
      if (lastUp !== null) {
        const flight = e.t - lastUp
        if (flight >= 0 && flight < 3000) flightTimes.push(flight)
      }
    } else if (e.type === 'up') {
      if (e.key in downs) {
        const dwell = e.t - downs[e.key]
        if (dwell >= 0 && dwell < 2000) dwellTimes.push(dwell)
        delete downs[e.key]
      }
      lastUp = e.t
    }
  }

  const avg = (arr) => (arr.length ? arr.reduce((s, v) => s + v, 0) / arr.length : 0)
  const totalSpan = ordered.length > 1 ? ordered[ordered.length - 1].t - ordered[0].t : 0

  return {
    key_count: dwellTimes.length,
    avg_dwell_ms: Math.round(avg(dwellTimes) * 100) / 100,
    avg_flight_ms: Math.round(avg(flightTimes) * 100) / 100,
    avg_total_ms: Math.round(totalSpan * 100) / 100,
  }
}
