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
globalThis.location = { href: 'http://localhost:5173/dashboard', origin: 'http://localhost:5173', pathname: '/dashboard', search: '', hash: '' }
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
      const indexCandidate = path.resolve(parentDir, specifier, 'index.ts')
      if (fs.existsSync(indexCandidate)) {
        return { url: pathToFileURL(indexCandidate).href, shortCircuit: true }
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
const { AuthProvider } = await import('../src/context/AuthContext.jsx')
const { ToastProvider } = await import('../src/components/ui/index.ts')
const { default: Dashboard } = await import('../src/pages/Dashboard.jsx')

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

test('Dashboard supports error retry, ConfirmModal campaign delete, receipt modal, and password visibility toggles', async () => {
  const origGet = api.get
  const origDelete = api.delete
  let statsAttempt = 0
  const deletedIds = []

  api.get = async (url) => {
    if (url === '/api/auth/me') {
      return { data: { user: { id: 3, username: 'sudeep', email: 'sudeep@example.com', full_name: 'Sudeep G', profile_complete: true, is_admin: false } } }
    }
    if (url === '/api/campaigns/mine') {
      return {
        data: [
          { id: 50, title: 'Clean Water Well', description: 'Rural pump', goal_amount: 50000, current_amount: 0, currency: 'INR', progress: 0, donation_count: 0, status: 'pending' },
        ],
      }
    }
    if (url === '/api/donations/mine') {
      return {
        data: [
          { id: 9, campaign_id: 21, campaign_title: 'Solar School Kit', amount: 2500, currency: 'INR', payment_method: 'upi', payment_status: 'paid', review_status: 'cleared', is_suspicious: 0, tx_hash: '0x1111222233334444555566667777888899990000', donated_at: '2026-12-20T09:00:00Z' },
        ],
      }
    }
    if (url === '/api/payments/mine') return { data: [] }
    if (url === '/api/payments/config') return { data: { sandbox: true } }
    if (url === '/api/notifications') return { data: [] }
    if (url === '/api/stats') {
      statsAttempt += 1
      if (statsAttempt === 1) throw { response: { data: { error: 'Stats temporary failure' } } }
      return { data: [{ date: '2026-12-20', amount: 2500, suspicious: false, tx_hash: '0xabc' }] }
    }
    throw new Error(`Unexpected GET ${url}`)
  }

  api.delete = async (url) => {
    deletedIds.push(url)
    return { data: { message: 'Campaign removed' } }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/dashboard'] },
          React.createElement(
            ToastProvider,
            null,
            React.createElement(AuthProvider, null, React.createElement(Dashboard))
          )
        )
      )
      await flushMicrotasks()
    })

    // First attempt -> shows ErrorState + Retry button
    assert.match(container.textContent, /Stats temporary failure/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    assert.ok(retryBtn)

    await React.act(async () => {
      clickEl(retryBtn)
      await flushMicrotasks()
    })

    assert.match(container.textContent, /₹2,500/)
    assert.match(container.textContent, /Donation Activity & Verification/)

    // Switch to My Campaigns and open ConfirmModal before deleting
    const campaignsBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('My Campaigns'))[0]
    await React.act(async () => {
      clickEl(campaignsBtn)
    })
    assert.match(container.textContent, /Clean Water Well/)

    const deleteBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Delete')[0]
    await React.act(async () => {
      clickEl(deleteBtn)
    })
    assert.equal(deletedIds.length, 0, 'Campaign must NOT delete before ConfirmModal confirmation')
    assert.match(container.textContent, /permanently delete "Clean Water Well"/)

    const confirmDeleteBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Delete Campaign'))[0]
    await React.act(async () => {
      clickEl(confirmDeleteBtn)
      await flushMicrotasks()
    })
    assert.deepEqual(deletedIds, ['/api/campaigns/50'])

    // Switch to My Donations and inspect Receipt modal
    const donationsBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('My Donations'))[0]
    await React.act(async () => {
      clickEl(donationsBtn)
    })
    const receiptBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Receipt')[0]
    await React.act(async () => {
      clickEl(receiptBtn)
    })
    assert.match(container.textContent, /Donation Receipt/)
    assert.match(container.textContent, /REC-000009/)
    assert.match(container.textContent, /Solar School Kit/)

    const closeBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Close')[0]
    await React.act(async () => {
      clickEl(closeBtn)
    })

    // Switch to Password tab and verify eye toggle works on all 3 password inputs
    const passwordBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Password'))[0]
    await React.act(async () => {
      clickEl(passwordBtn)
    })
    const currToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'current-password')[0]
    const newToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'new-password')[0]
    const confirmToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'confirm-new-password')[0]
    assert.ok(currToggle && newToggle && confirmToggle)
    await React.act(async () => {
      clickEl(newToggle)
    })
    const newInput = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'new-password')[0]
    assert.equal(newInput.type, 'text')
  } finally {
    api.get = origGet
    api.delete = origDelete
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
