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
const { ToastProvider } = await import('../src/components/ui/index.ts')
const { default: Register } = await import('../src/pages/Register.jsx')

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

function setInputValue(input, value) {
  const valueSetter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
  if (valueSetter) valueSetter.call(input, value)
  else input.value = value
  input.dispatchEvent(makeEvent('input'))
  input.dispatchEvent(makeEvent('change'))
}

async function flushMicrotasks() {
  for (let i = 0; i < 10; i++) await Promise.resolve()
}

test('Register page has accessible password visibility toggles, validates mismatch, and submits PoW + keystroke baseline', async () => {
  const origGet = api.get
  const origPost = api.post
  let registeredPayload = null

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: null } }
    if (url === '/api/auth/config') return { data: { pow_difficulty: 1 } }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url, payload) => {
    if (url !== '/api/auth/register') throw new Error(`Unexpected POST ${url}`)
    registeredPayload = payload
    return { status: 201, data: { message: 'Created' } }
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
            ToastProvider,
            null,
            React.createElement(AuthProvider, null, React.createElement(Register))
          )
        )
      )
      await flushMicrotasks()
    })

    const userEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'register-username')[0]
    const emailEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'register-email')[0]
    const passEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'register-password')[0]
    const confirmEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'register-confirm')[0]
    const passToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'register-password')[0]
    const confirmToggle = findAll(container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'register-confirm')[0]
    const form = findAll(container, (n) => n.tagName === 'FORM')[0]

    assert.ok(passToggle, 'Expected eye toggle for registration password')
    assert.ok(confirmToggle, 'Expected eye toggle for confirm password')
    assert.equal(passEl.type, 'password')
    assert.equal(confirmEl.type, 'password')

    await React.act(async () => {
      passToggle.dispatchEvent(makeEvent('click'))
      confirmToggle.dispatchEvent(makeEvent('click'))
    })
    assert.equal(passEl.type, 'text')
    assert.equal(confirmEl.type, 'text')

    // Mismatched passwords show clean alert without hitting API
    await React.act(async () => {
      setInputValue(userEl, 'sudeep_creator')
      setInputValue(emailEl, 'sudeep@example.com')
      setInputValue(passEl, 'SecurePass123')
      setInputValue(confirmEl, 'WrongMatch')
    })
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /Passwords do not match/)
    assert.equal(registeredPayload, null)

    // Matching valid passwords submit PoW + keystroke baseline
    await React.act(async () => {
      setInputValue(confirmEl, 'SecurePass123')
    })
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
      await new Promise((r) => setTimeout(r, 40))
      await flushMicrotasks()
    })

    assert.ok(registeredPayload)
    assert.equal(registeredPayload.username, 'sudeep_creator')
    assert.equal(registeredPayload.email, 'sudeep@example.com')
    assert.ok(typeof registeredPayload.pow_nonce === 'number')
    assert.ok(registeredPayload.keystroke?.features)
    assert.match(container.textContent, /Account created/)
  } finally {
    api.get = origGet
    api.post = origPost
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
