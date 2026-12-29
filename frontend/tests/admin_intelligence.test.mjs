import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { registerHooks } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import esbuild from 'esbuild'

let DOC
class DomNode {
  constructor(nodeType) {
    this.nodeType = nodeType
    this.childNodes = []
    this.parentNode = null
    this.ownerDocument = DOC
    this._listeners = {}
  }
  get firstChild() { return this.childNodes[0] || null }
  get nextSibling() {
    if (!this.parentNode) return null
    const siblings = this.parentNode.childNodes
    return siblings[siblings.indexOf(this) + 1] || null
  }
  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child)
    child.parentNode = this
    this.childNodes.push(child)
    return child
  }
  insertBefore(child, ref) {
    if (!ref) return this.appendChild(child)
    if (child.parentNode) child.parentNode.removeChild(child)
    child.parentNode = this
    const idx = this.childNodes.indexOf(ref)
    this.childNodes.splice(idx >= 0 ? idx : this.childNodes.length, 0, child)
    return child
  }
  removeChild(child) {
    const idx = this.childNodes.indexOf(child)
    if (idx >= 0) this.childNodes.splice(idx, 1)
    child.parentNode = null
    return child
  }
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn) }
  removeEventListener(type, fn) { this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn) }
  dispatchEvent(ev) {
    ev.target ??= this
    ev.currentTarget = this
    for (const fn of [...(this._listeners[ev.type] || [])]) fn(ev)
    if (this.parentNode && !ev.cancelBubble && ev.bubbles !== false) this.parentNode.dispatchEvent(ev)
    return !ev.defaultPrevented
  }
}

class DomElement extends DomNode {
  constructor(tagName) {
    super(1)
    this.tagName = tagName.toUpperCase()
    this.nodeName = this.tagName
    this.attributes = {}
    this.style = {}
    this._value = ''
    this.type = this.tagName === 'INPUT' ? 'text' : ''
    this.disabled = false
  }
  get value() { return this._value }
  set value(v) { this._value = v == null ? '' : String(v) }
  setAttribute(k, v) {
    this.attributes[k] = String(v)
    if (k === 'type') this.type = String(v)
    if (k === 'value') this.value = String(v)
    if (k === 'disabled') this.disabled = true
  }
  getAttribute(k) {
    if (k === 'type' && this.type) return this.type
    return this.attributes[k] ?? null
  }
  removeAttribute(k) {
    delete this.attributes[k]
    if (k === 'disabled') this.disabled = false
  }
  hasAttribute(k) { return k in this.attributes }
  set textContent(v) {
    this.childNodes = []
    if (v) this.appendChild(new DomText(String(v)))
  }
  get textContent() { return this.childNodes.map((c) => c.textContent || c.data || '').join('') }
  focus() { DOC.activeElement = this }
}

class DomText extends DomNode {
  constructor(data) { super(3); this.data = data }
  set nodeValue(v) { this.data = v }
  get nodeValue() { return this.data }
}

DOC = {
  nodeType: 9,
  ownerDocument: null,
  oninput: null,
  onchange: null,
  onsubmit: null,
  _listeners: {},
  addEventListener(type, fn) { (this._listeners[type] ??= []).push(fn) },
  removeEventListener(type, fn) { this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn) },
  createElement: (tag) => new DomElement(tag),
  createElementNS: (_ns, tag) => new DomElement(tag),
  createTextNode: (text) => new DomText(text),
  createComment: () => new DomNode(8),
  activeElement: null,
  defaultView: null,
}
DOC.documentElement = new DomElement('html')
DOC.body = new DomElement('body')
DOC.documentElement.appendChild(DOC.body)
DOC.defaultView = globalThis

globalThis.window = globalThis
globalThis.location = { href: 'http://localhost:5173/admin', origin: 'http://localhost:5173', pathname: '/admin', search: '', hash: '' }
globalThis.addEventListener = (type, fn) => DOC.addEventListener(type, fn)
globalThis.removeEventListener = (type, fn) => DOC.removeEventListener(type, fn)
globalThis.document = DOC
globalThis.Node = { ELEMENT_NODE: 1, TEXT_NODE: 3, COMMENT_NODE: 8, DOCUMENT_NODE: 9 }
globalThis.Element = DomElement
globalThis.HTMLIFrameElement = class {}
globalThis.HTMLElement = DomElement
globalThis.HTMLInputElement = DomElement
globalThis.navigator ??= { userAgent: 'node' }
globalThis.IS_REACT_ACT_ENVIRONMENT = true

registerHooks({
  resolve(specifier, context, nextResolve) {
    if ((specifier.startsWith('./') || specifier.startsWith('../')) && !path.extname(specifier) && context.parentURL) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL))
      for (const ext of ['.tsx', '.ts', '.jsx', '.js']) {
        const candidate = path.resolve(parentDir, specifier + ext)
        if (fs.existsSync(candidate)) {
          return { url: pathToFileURL(candidate).href, shortCircuit: true }
        }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.tsx') || url.endsWith('.ts') || url.endsWith('.jsx') || url.endsWith('/api.js')) {
      const source = fs.readFileSync(fileURLToPath(url), 'utf8')
      const loader = url.endsWith('.tsx') ? 'tsx' : url.endsWith('.ts') ? 'ts' : url.endsWith('.jsx') ? 'jsx' : 'js'
      const transformed = esbuild.transformSync(source, {
        loader,
        jsx: 'automatic',
        format: 'esm',
        define: { 'import.meta.env': '{}' },
      })
      return { format: 'module', source: transformed.code, shortCircuit: true }
    }
    return nextLoad(url, context)
  },
})

const React = await import('react')
const { createRoot } = await import('react-dom/client')
const { MemoryRouter } = await import('react-router-dom')
const { default: api } = await import('../src/api.js')
const { ToastProvider } = await import('../src/components/ui/ToastProvider.tsx')
const { default: AdminPanel } = await import('../src/pages/AdminPanel.jsx')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function clickEl(el) {
  el.dispatchEvent({
    type: 'click',
    bubbles: true,
    cancelable: true,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true },
    stopPropagation() { this.cancelBubble = true },
  })
}

async function flushMicrotasks() {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('AdminPanel protects refunds/unblocks with ConfirmModal, renders RiskGauge, and paginates audit logs', async () => {
  const origGet = api.get
  const origPost = api.post
  let statsAttempt = 0
  const postUrls = []

  const sampleLogs = Array.from({ length: 10 }, (_, idx) => ({
    id: idx + 1,
    created_at: '2026-12-22T12:00:00Z',
    username: `user_${idx + 1}`,
    event_type: 'login',
    key_count: 10,
    avg_dwell_ms: 95.2,
    avg_flight_ms: 110.4,
    pause_count: 0,
    backspace_count: 0,
    long_press_count: 0,
    distance_score: 0.35,
    match_status: 'match',
    is_suspicious: 0,
    pow_hash: `0000abcdef${idx}99887766`,
  }))

  api.get = async (url) => {
    if (url === '/api/admin/stats') {
      statsAttempt += 1
      if (statsAttempt === 1) throw { response: { data: { error: 'Admin telemetry offline' } } }
      return {
        data: {
          total_donations: 10, suspicious_count: 2, total_amount: 50000, avg_amount: 5000,
          blockchain_count: 4, pending_campaigns: 1, currently_blocked_users: 1, unread_alerts: 1,
          pending_risk_events: 1, pending_payments: 0,
          ml: { model_loaded: true, mode: 'IsolationForest', n_estimators: 100, contamination: 0.1 },
        },
      }
    }
    if (url === '/api/admin/donations') {
      return {
        data: [
          { id: 10, donor_name: 'donor1', campaign_title: 'Solar Aid', amount: 2500, payment_method: 'upi', payment_status: 'paid', anomaly_score: -0.45, risk_level: 'Low', reason_codes: [], review_status: 'none', is_suspicious: 0, donated_at: '2026-12-22T10:00:00Z', tx_hash: '' },
        ],
      }
    }
    if (url === '/api/admin/users') {
      return { data: [{ id: 2, username: 'locked_user', email: 'locked@example.com', is_admin: 0, profile_complete: 1, donation_count: 1, currently_blocked: 1, created_at: '2026-12-01T00:00:00Z' }] }
    }
    if (url === '/api/admin/login-blocks') {
      return { data: [{ id: 7, username: 'locked_user', email: 'locked@example.com', blocked_until: '2026-12-27T00:00:00Z', reason: '3 failed password attempts' }] }
    }
    if (url === '/api/admin/keystroke-logs') {
      return { data: sampleLogs }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.post = async (url) => {
    postUrls.push(url)
    return { data: { message: 'Action completed' } }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(MemoryRouter, null, React.createElement(ToastProvider, null, React.createElement(AdminPanel)))
      )
      await flushMicrotasks()
    })

    // First load failed -> Retry recovers cleanly and shows RiskGauge + human-review note
    assert.match(container.textContent, /Admin telemetry offline/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    await React.act(async () => {
      clickEl(retryBtn)
      await flushMicrotasks()
    })
    assert.match(container.textContent, /20%/)
    assert.match(container.textContent, /never treated as automatic proof of fraud/i)

    // Donations tab -> Refund opens ConfirmModal instead of calling API immediately
    const donationsTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent === 'Donations')[0]
    await React.act(async () => {
      clickEl(donationsTab)
      await flushMicrotasks()
    })
    const refundBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Refund')[0]
    await React.act(async () => {
      clickEl(refundBtn)
    })
    assert.equal(postUrls.length, 0)
    assert.match(container.textContent, /Confirm Donation Refund/)

    const confirmRefundBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Refund Donation'))[0]
    await React.act(async () => {
      clickEl(confirmRefundBtn)
      await flushMicrotasks()
    })
    assert.ok(postUrls.includes('/api/admin/donations/10/refund'))

    // Users & Blocks tab -> Unblock opens ConfirmModal before calling unblock endpoint
    const usersTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent === 'Users & Blocks')[0]
    await React.act(async () => {
      clickEl(usersTab)
      await flushMicrotasks()
    })
    const unblockBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Unblock')[0]
    await React.act(async () => {
      clickEl(unblockBtn)
    })
    assert.match(container.textContent, /Unblock User Account/)
    const confirmUnblockBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Unblock Account'))[0]
    await React.act(async () => {
      clickEl(confirmUnblockBtn)
      await flushMicrotasks()
    })
    assert.ok(postUrls.includes('/api/admin/login-blocks/7/unblock'))

    // Keystroke / PoW Logs -> paginates 10 items (8 per page)
    const logsTab = findAll(container, (n) => String(n.attributes?.class || '').includes('tab') && n.textContent === 'Keystroke / PoW Logs')[0]
    await React.act(async () => {
      clickEl(logsTab)
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Showing 1–8 of 10/)
    assert.doesNotMatch(container.textContent, /user_10/)
    const nextBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Next')[0]
    await React.act(async () => {
      clickEl(nextBtn)
    })
    assert.match(container.textContent, /Showing 9–10 of 10/)
    assert.match(container.textContent, /user_10/)
  } finally {
    api.get = origGet
    api.post = origPost
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
