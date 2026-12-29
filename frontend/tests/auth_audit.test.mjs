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
  setAttribute(k, v) { this.attributes[k] = String(v); if (k === 'disabled') this.disabled = true }
  getAttribute(k) { return this.attributes[k] ?? null }
  removeAttribute(k) { delete this.attributes[k]; if (k === 'disabled') this.disabled = false }
  hasAttribute(k) { return k in this.attributes }
  set textContent(v) { this.childNodes = []; if (v) this.appendChild(new DomText(String(v))) }
  get textContent() { return this.childNodes.map((c) => c.textContent || c.data || '').join('') }
  focus() { DOC.activeElement = this }
}

class DomText extends DomNode {
  constructor(data) { super(3); this.data = data }
  set nodeValue(v) { this.data = v }
  get nodeValue() { return this.data }
}

const sessionStore = new Map()
const localStore = new Map()
const windowListeners = {}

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
globalThis.location = { href: 'http://localhost:5173/admin/investigations', origin: 'http://localhost:5173', pathname: '/admin/investigations', search: '', hash: '' }
globalThis.addEventListener = (type, fn) => {
  (windowListeners[type] ??= []).push(fn)
  DOC.addEventListener(type, fn)
}
globalThis.removeEventListener = (type, fn) => {
  windowListeners[type] = (windowListeners[type] || []).filter((f) => f !== fn)
  DOC.removeEventListener(type, fn)
}
globalThis.dispatchEvent = (ev) => {
  for (const fn of [...(windowListeners[ev.type] || [])]) fn(ev)
}
globalThis.CustomEvent ??= class CustomEvent {
  constructor(type, opts = {}) { this.type = type; this.detail = opts.detail }
}
globalThis.sessionStorage = {
  getItem: (k) => sessionStore.get(k) ?? null,
  setItem: (k, v) => sessionStore.set(k, String(v)),
  removeItem: (k) => sessionStore.delete(k),
}
globalThis.localStorage = {
  getItem: (k) => localStore.get(k) ?? null,
  setItem: (k, v) => localStore.set(k, String(v)),
  removeItem: (k) => localStore.delete(k),
}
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
const { MemoryRouter, Routes, Route, useLocation } = await import('react-router-dom')
const { default: api } = await import('../src/api.js')
const { AuthProvider, useAuth } = await import('../src/context/AuthContext.jsx')
const { AdminRoute } = await import('../src/components/RouteGuards.jsx')
const { getV2Token, setV2Token, clearV2Token } = await import('../src/services/v2Api.ts')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const c of root.childNodes || []) findAll(c, pred, acc)
  return acc
}

function makeClick() {
  return { type: 'click', bubbles: true, cancelable: true, defaultPrevented: false, preventDefault() {}, stopPropagation() {} }
}

async function flushMicrotasks() {
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('AuthContext.logout clears user and v2 JWT even when backend fails, and syncs cross-tab logout', async () => {
  const origGet = api.get
  const origPost = api.post
  setV2Token('secret-admin-v2-jwt')

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: { id: 1, username: 'admin', is_admin: true } } }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url) => {
    if (url === '/api/auth/logout') throw new Error('Network offline 500')
    throw new Error(`Unexpected POST ${url}`)
  }

  function Probe() {
    const { user, logout } = useAuth()
    return React.createElement('div', null,
      React.createElement('span', null, user ? `USER:${user.username}` : 'ANON'),
      React.createElement('button', { type: 'button', onClick: () => void logout().catch(() => {}) }, 'LogoutBtn')
    )
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(AuthProvider, null, React.createElement(Probe)))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /USER:admin/)
    assert.equal(getV2Token(), 'secret-admin-v2-jwt')

    // Click Logout even though POST /api/auth/logout rejects -> must clear user AND v2 JWT!
    const btn = findAll(container, (n) => n.tagName === 'BUTTON')[0]
    await React.act(async () => {
      btn.dispatchEvent(makeClick())
      await flushMicrotasks()
    })
    assert.match(container.textContent, /ANON/)
    assert.equal(getV2Token(), '')
    assert.equal(sessionStore.has('crowdshield_v2_token'), false)
  } finally {
    clearV2Token()
    api.get = origGet
    api.post = origPost
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})

test('AdminRoute preserves intended redirect destination in location.state.from on login redirect', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: null } }
    throw new Error(`Unexpected GET ${url}`)
  }

  function LoginRedirectCapture() {
    const loc = useLocation()
    return React.createElement('div', null, `FROM:${loc.state?.from?.pathname || 'none'}`)
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/admin/investigations'] },
          React.createElement(
            AuthProvider,
            null,
            React.createElement(
              Routes,
              null,
              React.createElement(Route, { path: '/login', element: React.createElement(LoginRedirectCapture) }),
              React.createElement(Route, {
                path: '/admin/investigations',
                element: React.createElement(AdminRoute, null, React.createElement('div', null, 'SECRET')),
              })
            )
          )
        )
      )
      await flushMicrotasks()
    })
    assert.match(container.textContent, /FROM:\/admin\/investigations/)
    assert.doesNotMatch(container.textContent, /SECRET/)
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
