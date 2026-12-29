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
globalThis.location = { href: 'http://localhost:5173/create-campaign', origin: 'http://localhost:5173', pathname: '/create-campaign', search: '', hash: '' }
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
const { default: CreateCampaign } = await import('../src/pages/CreateCampaign.jsx')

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
  for (let i = 0; i < 12; i++) await Promise.resolve()
}

test('CreateCampaign wizard validates step 1, appends transparency breakdown, updates live card preview, and submits', async () => {
  const origGet = api.get
  const origPost = api.post
  let postedBody = null

  api.get = async (url) => {
    if (url === '/api/auth/me') {
      return { data: { user: { id: 7, username: 'sudeep_creator', email: 's@example.com', is_admin: false, profile_complete: true } } }
    }
    throw new Error(`Unexpected GET ${url}`)
  }
  api.post = async (url, payload) => {
    if (url !== '/api/campaigns') throw new Error(`Unexpected POST ${url}`)
    postedBody = payload
    return { status: 201, data: { message: 'Campaign submitted for admin review.', campaign_id: 88, currency: 'INR', risk_flagged: false } }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/create-campaign'] },
          React.createElement(
            ToastProvider,
            null,
            React.createElement(
              AuthProvider,
              null,
              React.createElement(
                Routes,
                null,
                React.createElement(Route, { path: '/create-campaign', element: React.createElement(CreateCampaign) }),
                React.createElement(Route, { path: '/dashboard', element: React.createElement('div', null, 'DASHBOARD_LANDED') })
              )
            )
          )
        )
      )
      await flushMicrotasks()
    })

    // Stepping forward without valid step 1 inputs stays on Step 1 with clear error
    const nextStepBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Next: Transparency Plan'))[0]
    await React.act(async () => {
      nextStepBtn.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /between 3 and 150 characters/)

    // Fill title, description, and click INR goal preset ₹50,000
    const titleEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'campaign-title')[0]
    const descEl = findAll(container, (n) => n.tagName === 'TEXTAREA' && n.getAttribute('id') === 'campaign-description')[0]
    const preset50k = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === '₹50,000')[0]

    await React.act(async () => {
      setInputValue(titleEl, 'Rural Clinic Solar Grid')
      setInputValue(descEl, 'Clean solar inverter backup for primary healthcare clinic.')
      preset50k.dispatchEvent(makeEvent('click'))
    })
    // Live donor preview mirrors typed title and formatted INR target
    assert.match(container.textContent, /0% of ₹50,000/)

    // Advance to Step 2 and add itemized fund allocation + chronological milestone
    await React.act(async () => {
      nextStepBtn.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Step 2 of 3/)

    const expNameEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'alloc-expense-name')[0]
    const expAmtEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'alloc-amount')[0]
    await React.act(async () => {
      setInputValue(expNameEl, 'Solar hardware')
      setInputValue(expAmtEl, '40000')
    })
    const addAllocBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Allocation'))[0]
    await React.act(async () => {
      addAllocBtn.dispatchEvent(makeEvent('click'))
    })

    const msTitleEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'milestone-title')[0]
    const msDateEl = findAll(container, (n) => n.tagName === 'INPUT' && n.getAttribute('id') === 'milestone-date')[0]
    await React.act(async () => {
      setInputValue(msTitleEl, 'Installed in 21 days')
      setInputValue(msDateEl, '2027-02-01')
    })
    const addMsBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Milestone'))[0]
    await React.act(async () => {
      addMsBtn.dispatchEvent(makeEvent('click'))
    })

    const addPlanBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Add Breakdown'))[0]
    await React.act(async () => {
      addPlanBtn.dispatchEvent(makeEvent('click'))
    })

    // Advance to Step 3 review & submit
    const reviewBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent.includes('Next: Review'))[0]
    await React.act(async () => {
      reviewBtn.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Step 3 of 3/)
    assert.match(container.textContent, /Transparency Breakdown/)

    const form = findAll(container, (n) => n.tagName === 'FORM')[0]
    await React.act(async () => {
      form.dispatchEvent(makeEvent('submit'))
      await flushMicrotasks()
    })

    assert.ok(postedBody)
    assert.equal(postedBody.title, 'Rural Clinic Solar Grid')
    assert.equal(postedBody.goal_amount, 50000)
    assert.match(postedBody.description, /Solar hardware/)
    assert.equal(postedBody.transparency_plan.allocations[0].expense_name, 'Solar hardware')
    assert.equal(postedBody.transparency_plan.milestones[0].title, 'Installed in 21 days')
    assert.match(container.textContent, /DASHBOARD_LANDED/)
  } finally {
    api.get = origGet
    api.post = origPost
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
