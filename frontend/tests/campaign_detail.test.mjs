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
globalThis.location = { href: 'http://localhost:5173/campaigns/1', origin: 'http://localhost:5173', pathname: '/campaigns/1', search: '', hash: '' }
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
const { MemoryRouter, Routes, Route } = await import('react-router-dom')
const { default: api } = await import('../src/api.js')
const { AuthProvider } = await import('../src/context/AuthContext.jsx')
const { ToastProvider } = await import('../src/components/ui/ToastProvider.tsx')
const { default: CampaignDetail } = await import('../src/pages/CampaignDetail.jsx')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function makeEvent(type) {
  return {
    type,
    bubbles: true,
    cancelable: true,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true },
    stopPropagation() { this.cancelBubble = true },
  }
}

async function flushMicrotasks() {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('CampaignDetail supports error Retry, ledger pagination, and opening donor receipt modal', async () => {
  const origGet = api.get
  let attempt = 0
  const donationsList = Array.from({ length: 8 }, (_, idx) => ({
    id: idx + 10,
    donor_name: `donor_${idx + 1}`,
    amount: 500,
    currency: 'INR',
    payment_method: 'upi',
    payment_status: 'paid',
    donated_at: '2026-12-22T10:00:00Z',
    tx_hash: `0xabc${idx}00001111222233334444555566667777`,
    is_suspicious: 0,
  }))

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 5, username: 'donor_a', is_admin: false, profile_complete: true } } }
    if (url === '/api/payments/config') {
      return { data: { sandbox: true, configured: true, supported_methods: [{ id: 'upi', label: 'UPI', description: 'Demo UPI' }] } }
    }
    if (url === '/api/campaigns/1') {
      attempt += 1
      if (attempt === 1) throw { response: { data: { error: 'Campaign fetch failed cleanly' } } }
      return {
        data: {
          campaign: {
            id: 1, title: 'Village Clean Water', description: 'Solar pump station.', creator_name: 'alice',
            created_at: '2026-12-20T10:00:00Z', status: 'approved', is_active: 1, is_funded: false,
            progress: 40, currency: 'INR', current_amount: 4000, goal_amount: 10000, donation_count: 8,
          },
          donations: donationsList,
          etherscan_base: 'https://sepolia.etherscan.io/tx/',
        },
      }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/campaigns/1'] },
          React.createElement(
            ToastProvider,
            null,
            React.createElement(
              AuthProvider,
              null,
              React.createElement(Routes, null, React.createElement(Route, { path: '/campaigns/:id', element: React.createElement(CampaignDetail) }))
            )
          )
        )
      )
      await flushMicrotasks()
    })

    // First fetch fails -> Retry button recovers cleanly
    assert.match(container.textContent, /Campaign fetch failed cleanly/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    assert.ok(retryBtn)

    await React.act(async () => {
      retryBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })

    assert.match(container.textContent, /Village Clean Water/)
    assert.match(container.textContent, /Showing 1–6 of 8/)
    assert.match(container.textContent, /donor_1/)
    assert.doesNotMatch(container.textContent, /donor_8/)

    // Next page reveals donor_7 and donor_8
    const nextBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Next')[0]
    await React.act(async () => {
      nextBtn.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Showing 7–8 of 8/)
    assert.match(container.textContent, /donor_8/)

    // Receipt button opens DonationReceiptModal for selected ledger row
    const receiptBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Receipt')[0]
    await React.act(async () => {
      receiptBtn.dispatchEvent(makeEvent('click'))
    })
    const dialog = findAll(container, (n) => n.getAttribute?.('role') === 'dialog')[0]
    assert.ok(dialog)
    assert.match(dialog.textContent, /Donation Receipt/)
    assert.match(dialog.textContent, /REC-000016/)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
