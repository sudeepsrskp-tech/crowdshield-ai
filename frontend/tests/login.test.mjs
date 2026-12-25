import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { registerHooks } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import esbuild from 'esbuild'

// Minimal DOM harness so we can mount the real <Login /> React tree with createRoot
// and dispatch real click, change, and form submit events without external test deps.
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
  addEventListener(type, fn) {
    (this._listeners[type] ??= []).push(fn)
  }
  removeEventListener(type, fn) {
    this._listeners[type] = (this._listeners[type] || []).filter((f) => f !== fn)
  }
  dispatchEvent(ev) {
    ev.target ??= this
    ev.currentTarget = this
    for (const fn of [...(this._listeners[ev.type] || [])]) {
      fn(ev)
    }
    if (this.parentNode && !ev.cancelBubble && ev.bubbles !== false) {
      this.parentNode.dispatchEvent(ev)
    }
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
    this.type = ''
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
  get textContent() {
    return this.childNodes.map((c) => c.textContent || c.data || '').join('')
  }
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
  dispatchEvent(ev) {
    ev.currentTarget = this
    for (const fn of [...(this._listeners[ev.type] || [])]) fn(ev)
  },
  createElement: (tag) => new DomElement(tag),
  createElementNS: (_ns, tag) => new DomElement(tag),
  createTextNode: (text) => new DomText(text),
  createComment: () => new DomNode(8),
  activeElement: null,
  defaultView: null,
}
const WIN_LOCATION = { href: 'http://localhost:5173/login', origin: 'http://localhost:5173', pathname: '/login', search: '', hash: '' }
DOC.location = WIN_LOCATION
DOC.documentElement = new DomElement('html')
DOC.body = new DomElement('body')
DOC.documentElement.appendChild(DOC.body)
DOC.defaultView = globalThis

globalThis.window = globalThis
globalThis.location = WIN_LOCATION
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
      for (const ext of ['.jsx', '.js']) {
        const candidate = path.resolve(parentDir, specifier + ext)
        if (fs.existsSync(candidate)) {
          return { url: pathToFileURL(candidate).href, shortCircuit: true }
        }
      }
    }
    return nextResolve(specifier, context)
  },
  load(url, context, nextLoad) {
    if (url.endsWith('.jsx') || url.endsWith('/api.js')) {
      const source = fs.readFileSync(fileURLToPath(url), 'utf8')
      const transformed = esbuild.transformSync(source, {
        loader: url.endsWith('.jsx') ? 'jsx' : 'js',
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
const { default: Login } = await import('../src/pages/Login.jsx')

function findAll(root, pred, acc = []) {
  if (!root) return acc
  if (pred(root)) acc.push(root)
  for (const child of root.childNodes || []) findAll(child, pred, acc)
  return acc
}

function findFirst(root, pred) {
  return findAll(root, pred)[0] || null
}

function makeEvent(type, extra = {}) {
  return {
    type,
    bubbles: true,
    cancelable: true,
    defaultPrevented: false,
    preventDefault() { this.defaultPrevented = true },
    stopPropagation() { this.cancelBubble = true },
    ...extra,
  }
}

async function setInputValue(input, value) {
  const valueSetter = Object.getOwnPropertyDescriptor(DomElement.prototype, 'value')?.set
  if (valueSetter) valueSetter.call(input, value)
  else input.value = value
  input.dispatchEvent(makeEvent('input'))
  input.dispatchEvent(makeEvent('change'))
}

async function flushMicrotasks() {
  for (let i = 0; i < 10; i++) {
    await Promise.resolve()
  }
}

async function mountLogin() {
  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  await React.act(async () => {
    root.render(
      React.createElement(
        MemoryRouter,
        { initialEntries: ['/login'] },
        React.createElement(AuthProvider, null, React.createElement(Login))
      )
    )
    await flushMicrotasks()
  })
  return {
    container,
    async unmount() {
      await React.act(async () => { root.unmount() })
      DOC.body.removeChild(container)
    },
  }
}

test('Interactive Login page eye icon toggles password visibility between hidden and visible', async () => {
  const origGet = api.get
  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: null } }
    if (url === '/api/auth/config') return { data: { pow_difficulty: 2 } }
    throw new Error(`Unexpected GET ${url}`)
  }

  const mounted = await mountLogin()
  try {
    const passwordInput = findFirst(mounted.container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'login-password')
    const toggleBtn = findFirst(mounted.container, (n) => n.tagName === 'BUTTON' && n.getAttribute('aria-controls') === 'login-password')

    assert.ok(passwordInput, 'Expected #login-password input')
    assert.ok(toggleBtn, 'Expected eye toggle button for #login-password')
    assert.equal(passwordInput.type, 'password')
    assert.equal(toggleBtn.getAttribute('aria-label'), 'Show password')
    assert.equal(toggleBtn.getAttribute('aria-pressed'), 'false')

    await React.act(async () => {
      await setInputValue(passwordInput, 'TypedSecret!1')
    })
    assert.equal(passwordInput.value, 'TypedSecret!1')
    assert.equal(passwordInput.type, 'password')

    // Click eye icon -> should reveal entered password
    await React.act(async () => {
      toggleBtn.dispatchEvent(makeEvent('click'))
    })
    assert.equal(passwordInput.type, 'text')
    assert.equal(passwordInput.value, 'TypedSecret!1')
    assert.equal(toggleBtn.getAttribute('aria-label'), 'Hide password')
    assert.equal(toggleBtn.getAttribute('aria-pressed'), 'true')

    // Click eye icon again -> should hide password again
    await React.act(async () => {
      toggleBtn.dispatchEvent(makeEvent('click'))
    })
    assert.equal(passwordInput.type, 'password')
    assert.equal(passwordInput.value, 'TypedSecret!1')
    assert.equal(toggleBtn.getAttribute('aria-label'), 'Show password')
    assert.equal(toggleBtn.getAttribute('aria-pressed'), 'false')
  } finally {
    api.get = origGet
    await mounted.unmount()
  }
})

test('Interactive Login page shows remaining lockout time at top of screen and allows sign-in after 6h expiry', async () => {
  const origGet = api.get
  const origPost = api.post
  let postAttempts = 0
  let authMeChecksAfterMount = 0
  let lastPayload = null
  let expired6hBlock = false

  api.get = async (url) => {
    if (url === '/api/auth/me') {
      if (postAttempts > 0) authMeChecksAfterMount += 1
      return { data: { user: expired6hBlock ? { id: 11, username: 'alice', email: 'alice@example.com', is_admin: false } : null } }
    }
    if (url === '/api/auth/config') return { data: { pow_difficulty: 1, max_failed_login_attempts: 3 } }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url, payload) => {
    if (url !== '/api/auth/login') throw new Error(`Unexpected POST ${url}`)
    postAttempts += 1
    lastPayload = payload
    if (!expired6hBlock) {
      const remainingSecs = postAttempts === 1 ? 21600 : 13500
      const err = new Error('Forbidden')
      err.response = {
        status: 403,
        data: {
          error: 'Your account is blocked. Please try again later.',
          is_blocked: true,
          blocked_until: new Date(Date.now() + remainingSecs * 1000).toISOString(),
          remaining_seconds: remainingSecs,
        },
      }
      throw err
    }
    return { status: 200, data: { authenticated: true, biometric_status: 'match', user: { id: 11, username: 'alice' } } }
  }

  const mounted = await mountLogin()
  try {
    const emailInput = findFirst(mounted.container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'login-email')
    const passwordInput = findFirst(mounted.container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'login-password')
    const form = findFirst(mounted.container, (n) => n.tagName === 'FORM')
    const submitBtn = findFirst(mounted.container, (n) => n.tagName === 'BUTTON' && n.getAttribute('type') === 'submit')

    // Rapid double-submit for the same attempt should only send once and render one notification
    await React.act(async () => {
      await setInputValue(emailInput, 'alice@example.com')
      await setInputValue(passwordInput, 'SecretPassword!')
      form.dispatchEvent(makeEvent('submit'))
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
      await new Promise((r) => setTimeout(r, 40))
      await flushMicrotasks()
    })

    assert.equal(postAttempts, 1)
    assert.equal(authMeChecksAfterMount, 0, 'Blocked user must stay signed out')
    assert.equal(lastPayload.email, 'alice@example.com')
    assert.equal(lastPayload.password, 'SecretPassword!')
    assert.equal(submitBtn.disabled, false)

    const authCard = findFirst(mounted.container, (n) => String(n.attributes?.class || '').includes('auth-card'))
    const alerts = findAll(mounted.container, (n) => n.tagName === 'DIV' && String(n.attributes?.class || '').includes('alert'))
    assert.equal(alerts.length, 1, 'Expected exactly one alert on the login screen')
    const alertEl = alerts[0]
    assert.equal(alertEl.getAttribute('role'), 'alert')
    assert.equal(authCard.childNodes[0], alertEl, 'Expected blocked alert at the top of the login screen')

    const alertText = alertEl.childNodes[1]?.textContent || alertEl.textContent
    assert.equal(alertText, 'Your account is blocked. Remaining lockout time: 6 hours.')

    const lower = alertText.toLowerCase()
    for (const sensitive of ['keystroke', 'biometric', 'suspicious', 'distance', 'threshold', 'anomaly', 'proof']) {
      assert.ok(!lower.includes(sensitive), `Expected alert not to reveal "${sensitive}"`)
    }

    // Retry while blocked shows updated remaining lockout time (3h 45m), single alert, still signed out
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
      await new Promise((r) => setTimeout(r, 40))
      await flushMicrotasks()
    })
    assert.equal(postAttempts, 2)
    assert.equal(authMeChecksAfterMount, 0)
    const alertsSecond = findAll(mounted.container, (n) => n.tagName === 'DIV' && String(n.attributes?.class || '').includes('alert'))
    assert.equal(alertsSecond.length, 1)
    assert.equal(alertsSecond[0].childNodes[1]?.textContent, 'Your account is blocked. Remaining lockout time: 3 hours 45 minutes.')

    // After 6 hours pass -> backend auto-expires and Sign In succeeds
    expired6hBlock = true
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
      await new Promise((r) => setTimeout(r, 40))
      await flushMicrotasks()
    })
    assert.equal(postAttempts, 3)
    assert.equal(authMeChecksAfterMount, 1)
  } finally {
    api.get = origGet
    api.post = origPost
    await mounted.unmount()
  }
})

test('Interactive Login page shows remaining password attempts countdown (3, 2, 1) and blocks for 6h after 3rd failure', async () => {
  const origGet = api.get
  const origPost = api.post
  let attempts = 0

  api.get = async (url) => {
    if (url === '/api/auth/me') return { data: { user: null } }
    if (url === '/api/auth/config') return { data: { pow_difficulty: 1, max_failed_login_attempts: 3 } }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url) => {
    if (url !== '/api/auth/login') throw new Error(`Unexpected POST ${url}`)
    attempts += 1
    if (attempts === 1) {
      const err = new Error('Unauthorized')
      err.response = { status: 401, data: { error: 'Invalid email or password. 2 attempts remaining.', remaining_attempts: 2 } }
      throw err
    }
    if (attempts === 2) {
      const err = new Error('Unauthorized')
      err.response = { status: 401, data: { error: 'Invalid email or password. 1 attempt remaining.', remaining_attempts: 1 } }
      throw err
    }
    const err = new Error('Forbidden')
    err.response = { status: 403, data: { error: 'Your account is blocked. Please try again later.', is_blocked: true, remaining_seconds: 21540 } }
    throw err
  }

  const mounted = await mountLogin()
  try {
    const emailInput = findFirst(mounted.container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'login-email')
    const passwordInput = findFirst(mounted.container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'login-password')
    const form = findFirst(mounted.container, (n) => n.tagName === 'FORM')

    // Before first attempt -> 3 attempts remaining shown cleanly with 0 alerts
    assert.match(mounted.container.textContent, /3 attempts remaining/)
    assert.equal(findAll(mounted.container, (n) => n.tagName === 'DIV' && String(n.attributes?.class || '').includes('alert')).length, 0)

    const submitOnce = async (pwd) => {
      await React.act(async () => {
        await setInputValue(emailInput, 'alice@example.com')
        await setInputValue(passwordInput, pwd)
        form.dispatchEvent(makeEvent('submit'))
        await flushMicrotasks()
        await new Promise((r) => setTimeout(r, 40))
        await flushMicrotasks()
      })
    }

    // Failure 1 -> 2 attempts remaining
    await submitOnce('WrongPass1!')
    assert.match(mounted.container.textContent, /2 attempts remaining/)
    assert.doesNotMatch(mounted.container.textContent, /3 attempts remaining/)

    // Clearing password while retyping keeps countdown visible
    await React.act(async () => {
      await setInputValue(passwordInput, '')
    })
    assert.match(mounted.container.textContent, /2 attempts remaining/)

    // Failure 2 -> 1 attempt remaining
    await submitOnce('WrongPass2!')
    assert.match(mounted.container.textContent, /1 attempt remaining/)

    // Failure 3 -> blocked alert with remaining lockout time at top of login screen, single notification
    await submitOnce('WrongPass3!')
    const authCard = findFirst(mounted.container, (n) => String(n.attributes?.class || '').includes('auth-card'))
    const alerts = findAll(mounted.container, (n) => n.tagName === 'DIV' && String(n.attributes?.class || '').includes('alert'))
    assert.equal(alerts.length, 1)
    assert.equal(alerts[0].getAttribute('role'), 'alert')
    assert.equal(authCard.childNodes[0], alerts[0])
    assert.equal(alerts[0].childNodes[1]?.textContent, 'Your account is blocked. Remaining lockout time: 5 hours 59 minutes.')

    // Subsequent attempt (4th) stays rejected and shows single blocked alert
    await submitOnce('SecretPass123!')
    assert.equal(attempts, 4)
    const alertsAfter = findAll(mounted.container, (n) => n.tagName === 'DIV' && String(n.attributes?.class || '').includes('alert'))
    assert.equal(alertsAfter.length, 1)
    assert.equal(alertsAfter[0].childNodes[1]?.textContent, 'Your account is blocked. Remaining lockout time: 5 hours 59 minutes.')
  } finally {
    api.get = origGet
    api.post = origPost
    await mounted.unmount()
  }
})
