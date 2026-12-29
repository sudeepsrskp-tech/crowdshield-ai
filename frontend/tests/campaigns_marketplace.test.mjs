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
  get options() { return findAll(this, (n) => n !== this && n.tagName === 'OPTION') }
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
globalThis.location = { href: 'http://localhost:5173/campaigns', origin: 'http://localhost:5173', pathname: '/campaigns', search: '', hash: '' }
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
const { default: Campaigns } = await import('../src/pages/Campaigns.jsx')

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

test('Campaigns marketplace paginates >9 projects, computes live INR KPIs, and supports Reset Filters', async () => {
  const origGet = api.get
  const seenUrls = []
  const sampleCampaigns = Array.from({ length: 11 }, (_, idx) => ({
    id: idx + 1,
    title: `Community Project ${idx + 1}`,
    description: `Verified initiative #${idx + 1}`,
    currency: 'INR',
    current_amount: idx === 10 ? 25000 : 10000,
    goal_amount: idx === 10 ? 25000 : 50000,
    progress: idx === 10 ? 100 : 20,
    donation_count: 2,
    creator_name: 'creator_demo',
    is_funded: idx === 10,
  }))

  api.get = async (url) => {
    seenUrls.push(url)
    if (url.includes('filter=funded')) {
      return { data: [] }
    }
    return { data: sampleCampaigns }
  }

  const container = new DomElement('div')
  DOC.body.appendChild(container)
  const root = createRoot(container)
  try {
    await React.act(async () => {
      root.render(React.createElement(MemoryRouter, null, React.createElement(Campaigns)))
      await flushMicrotasks()
    })

    // Page 1 shows items 1..9 and pagination summary
    assert.match(container.textContent, /11 campaigns shown/)
    assert.match(container.textContent, /₹1,25,000/)
    assert.match(container.textContent, /Showing 1–9 of 11/)
    assert.match(container.textContent, /Community Project 1/)
    assert.doesNotMatch(container.textContent, /Community Project 11/)

    // Next page reveals items 10..11
    const nextBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Next')[0]
    await React.act(async () => {
      nextBtn.dispatchEvent(makeEvent('click'))
    })
    assert.match(container.textContent, /Showing 10–11 of 11/)
    assert.match(container.textContent, /Community Project 11/)

    // Empty filter state renders Reset Filters recovery button
    const fundedBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Funded')[0]
    await React.act(async () => {
      fundedBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /No campaigns match your current filters/)

    const resetBtn = findAll(container, (n) => n.tagName === 'BUTTON' && n.textContent === 'Reset Filters')[0]
    assert.ok(resetBtn)
    await React.act(async () => {
      resetBtn.dispatchEvent(makeEvent('click'))
      await flushMicrotasks()
    })
    assert.match(container.textContent, /11 campaigns shown/)
    assert.ok(seenUrls.some((u) => u.includes('filter=funded')))
  } finally {
    api.get = origGet
    await React.act(async () => { root.unmount() })
    DOC.body.removeChild(container)
  }
})
