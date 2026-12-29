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
    this.disabled = false
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v)
    if (k === 'disabled') this.disabled = true
  }
  getAttribute(k) { return this.attributes[k] ?? null }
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
globalThis.location = { href: 'http://localhost:5173/', origin: 'http://localhost:5173', pathname: '/', search: '', hash: '' }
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
const { default: Navbar } = await import('../src/components/Navbar.jsx')
const { default: Footer } = await import('../src/components/Footer.jsx')
const { default: Home } = await import('../src/pages/Home.jsx')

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
  for (let i = 0; i < 10; i++) await Promise.resolve()
}

test('Home Landing Page displays live API telemetry, interactive walkthrough, and error recovery', async () => {
  const origGet = api.get
  let attempt = 0
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: null } }
    if (url === '/api/blockchain-status') {
      return { data: { enabled: true, connected: true, network: 'Sepolia', block: 7123456, total_txns: 9 } }
    }
    if (url === '/api/campaigns') {
      attempt += 1
      if (attempt === 1) throw { response: { data: { error: 'Temporary database outage' } } }
      return {
        data: [
          {
            id: 101,
            title: 'Solar Clinic Backup',
            description: 'Clean solar microgrid for rural health clinic.',
            current_amount: 45000,
            goal_amount: 100000,
            currency: 'INR',
            progress: 45,
            donation_count: 12,
            creator_name: 'ananya',
            is_funded: false,
          },
        ],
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
          null,
          React.createElement(
            AuthProvider,
            null,
            React.createElement('div', null, React.createElement(Navbar), React.createElement(Home), React.createElement(Footer))
          )
        )
      )
      await flushMicrotasks()
    })

    // First attempt failed -> honest error alert + Retry button visible, never fake stats
    assert.match(container.textContent, /CrowdShield AI/)
    assert.match(container.textContent, /Temporary database outage/)
    const retryBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Retry')[0]
    assert.ok(retryBtn)

    // Retry loads featured campaign & real INR totals + Sepolia block info
    await React.act(async () => {
      clickEl(retryBtn)
      await flushMicrotasks()
    })

    const text = container.textContent
    assert.match(text, /Solar Clinic Backup/)
    assert.match(text, /₹45,000/)
    assert.match(text, /12/)
    assert.match(text, /Live · Sepolia/)
    assert.match(text, /Block #7123456/)

    // Interactive walkthrough tab switches active layer explanation
    const mlTab = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('role') === 'tab' && n.textContent.includes('ML + Donor Graph Screening'))[0]
    assert.ok(mlTab)
    await React.act(async () => {
      clickEl(mlTab)
    })
    assert.match(container.textContent, /never automatic proof of fraud/i)

    // Interactive mobile menu toggle in Navbar updates aria-expanded cleanly
    const navToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-label') === 'Toggle navigation menu')[0]
    assert.equal(navToggle.getAttribute('aria-expanded'), 'false')
    await React.act(async () => {
      clickEl(navToggle)
    })
    assert.equal(navToggle.getAttribute('aria-expanded'), 'true')
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
