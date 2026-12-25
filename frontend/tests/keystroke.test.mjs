import test from 'node:test'
import assert from 'node:assert/strict'
import { extractFeatures, solvePow, EMPTY_FEATURES } from '../src/hooks/useKeystroke.js'

function makeEvents({ count = 8, dwell = 90, flight = 110, backspaces = 0, longPressDwell = null, pauseAfter = null } = {}) {
  const events = []
  let t = 0
  for (let i = 0; i < count; i++) {
    const key = `Key${String.fromCharCode(65 + (i % 26))}`
    const d = longPressDwell !== null && i === 2 ? longPressDwell : dwell
    events.push({ key, type: 'down', t })
    events.push({ key, type: 'up', t: t + d })
    t += d
    if (backspaces > 0 && i === 3) {
      for (let b = 0; b < backspaces; b++) {
        t += 120
        events.push({ key: 'Backspace', type: 'down', t })
        events.push({ key: 'Backspace', type: 'up', t: t + 75 })
        t += 75
      }
      t += 220
    } else {
      t += pauseAfter !== null && i === 3 ? pauseAfter : flight
    }
  }
  return events
}

test('extractFeatures captures normal dwell, flight, and pace', () => {
  const f = extractFeatures(makeEvents())
  assert.equal(f.key_count, 8)
  assert.equal(f.avg_dwell_ms, 90)
  assert.equal(f.avg_flight_ms, 110)
  assert.equal(f.pause_count, 0)
  assert.equal(f.backspace_count, 0)
  assert.equal(f.long_press_count, 0)
  assert.ok(f.pace_ms_per_key > 0)
})

test('extractFeatures tracks typos/backspaces without inflating char dwell/flight', () => {
  const f = extractFeatures(makeEvents({ count: 10, dwell: 90, flight: 110, backspaces: 2 }))
  assert.equal(f.key_count, 10)
  assert.equal(f.backspace_count, 2)
  assert.equal(f.avg_dwell_ms, 90)
  assert.equal(f.avg_flight_ms, 110)
})

test('extractFeatures detects long key presses and typing pauses', () => {
  const f = extractFeatures(makeEvents({ longPressDwell: 800, pauseAfter: 750 }))
  assert.equal(f.long_press_count, 1)
  assert.equal(f.max_dwell_ms, 800)
  assert.equal(f.pause_count, 1)
  assert.equal(f.avg_pause_ms, 750)
  // Single accidental long press is winsorized so avg_dwell_ms stays protected
  assert.ok(f.avg_dwell_ms < 200)

  // Sustained long key presses preserve full dwell average
  const sustained = extractFeatures(makeEvents({ count: 6, dwell: 900, flight: 110 }))
  assert.equal(sustained.long_press_count, 6)
  assert.equal(sustained.avg_dwell_ms, 900)
})

test('extractFeatures ignores Unidentified synthetic autofill events', () => {
  const f = extractFeatures([
    { key: 'Unidentified', type: 'down', t: 0 },
    { key: 'Unidentified', type: 'up', t: 0.8 },
    { key: '', type: 'down', t: 5 },
    { key: '', type: 'up', t: 5.5 },
  ])
  assert.equal(f.key_count, 0)
  assert.equal(f.avg_dwell_ms, 0)
})

test('solvePow produces valid nonce for empty fallback features', async () => {
  const nonce = await solvePow(EMPTY_FEATURES, 'alice@example.com', 3)
  assert.equal(typeof nonce, 'number')
  assert.ok(nonce >= 0)
})
